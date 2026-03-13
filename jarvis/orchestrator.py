from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from .db_sqlite import SQLiteStore
from .obsidian_sync import ObsidianSync
from .safety_service import SafetyService
from .schemas import (
    ConversationState,
    ConversationStateType,
    DailyPlan,
    InputKind,
    IntentType,
    PlanEditDecision,
    PlanModificationProposal,
    PlanActionStatus,
)
from .services.capture_service import CaptureService
from .services.help_service import HelpService
from .services.planner_service import PlannerGenerationResult, PlannerService
from .services.review_service import ReviewService
from .services.status_service import StatusService
from .services.voice_service import VoiceTranscriptionService
from .utils.formatters import (
    render_daily_plan,
    render_daily_plan_note,
    render_health_status,
    render_modify_proposal,
    render_review,
    render_weekly_review,
    render_weekly_review_note,
)


@dataclass(slots=True)
class OrchestratorResponse:
    text: str
    kind: str
    note_id: str | None = None
    state: ConversationState | None = None
    plan: DailyPlan | None = None
    parse_mode: str = "HTML"
    payload: dict[str, Any] | None = None


class JarvisOrchestrator:
    def __init__(
        self,
        *,
        store: SQLiteStore,
        sync: ObsidianSync,
        safety: SafetyService,
        capture_service: CaptureService,
        planner_service: PlannerService,
        review_service: ReviewService,
        status_service: StatusService,
        help_service: HelpService,
        voice_service: VoiceTranscriptionService | None = None,
    ) -> None:
        self.store = store
        self.sync = sync
        self.safety = safety
        self.capture_service = capture_service
        self.planner_service = planner_service
        self.review_service = review_service
        self.status_service = status_service
        self.help_service = help_service
        self.voice_service = voice_service

    def handle_text(
        self,
        chat_id: str,
        text: str,
        *,
        source_user_id: str | None = None,
        source_message_id: int | None = None,
    ) -> OrchestratorResponse:
        return self._handle_user_input(
            chat_id=chat_id,
            text=text,
            input_kind=InputKind.TEXT,
            source_user_id=source_user_id,
            source_message_id=source_message_id,
        )

    def handle_voice(
        self,
        chat_id: str,
        *,
        transcript: str | None,
        raw_ref: str,
        error: str | None = None,
        source_user_id: str | None = None,
        source_message_id: int | None = None,
    ) -> OrchestratorResponse:
        if error or not transcript:
            return OrchestratorResponse(
                text="Не смог получить transcript из голосового. Аудио сохранено локально, но план не менял. Повтори коротко текстом.",
                kind="voice_error",
                payload={"raw_ref": raw_ref, "error": error or "empty_transcript"},
            )
        return self._handle_user_input(
            chat_id=chat_id,
            text=transcript,
            input_kind=InputKind.VOICE,
            raw_ref=raw_ref,
            source_user_id=source_user_id,
            source_message_id=source_message_id,
        )

    def _handle_user_input(
        self,
        *,
        chat_id: str,
        text: str,
        input_kind: InputKind,
        raw_ref: str | None = None,
        source_user_id: str | None = None,
        source_message_id: int | None = None,
    ) -> OrchestratorResponse:
        state = self.store.get_conversation_state(chat_id)
        safety_event = self.safety.analyze(text, local_excerpt_ref=f"telegram:{chat_id}")
        if safety_event:
            self.store.save_safety_event(safety_event)
            return OrchestratorResponse(
                text=safety_event.response_template,
                kind="safety",
                note_id=safety_event.id,
            )
        if input_kind == InputKind.TEXT and text.startswith("/start"):
            return self._handle_start()
        if input_kind == InputKind.TEXT and text.startswith("/help"):
            return self._handle_help()
        if input_kind == InputKind.TEXT and text.startswith("/plan"):
            return self._handle_plan()
        if input_kind == InputKind.TEXT and text.startswith("/review"):
            return self._handle_review(text)
        if input_kind == InputKind.TEXT and text.startswith("/weekly"):
            return self._handle_weekly()
        if input_kind == InputKind.TEXT and text.startswith("/health"):
            return self._handle_health()
        if input_kind == InputKind.TEXT and text.startswith("/checkin"):
            conversation_state = ConversationState(
                chat_id=chat_id,
                state_type=ConversationStateType.AWAITING_ENERGY,
                expected_field="energy_score",
                prompt_text="Оцени энергию от 1 до 10",
            )
            self.store.save_conversation_state(conversation_state)
            return OrchestratorResponse(
                text=conversation_state.prompt_text or "Оцени энергию от 1 до 10",
                kind="prompt",
                state=conversation_state,
            )
        if state and state.state_type == ConversationStateType.AWAITING_ENERGY and text.strip().isdigit():
            self.store.clear_conversation_state(chat_id)
            return self._generate_and_persist_plan(energy_score=int(text.strip()))
        if state and state.state_type == ConversationStateType.AWAITING_MODIFY_INPUT:
            return self._handle_modify_input(
                chat_id=chat_id,
                text=text,
                state=state,
                input_kind=input_kind,
                raw_ref=raw_ref,
            )
        if state and state.state_type == ConversationStateType.AWAITING_MODIFY_CONFIRM:
            return OrchestratorResponse(
                text="Для этой правки уже собран diff. Используй кнопки Apply, Retry или Отмена.",
                kind="modify_waiting_confirm",
                state=state,
                payload={"blocked": bool((state.payload or {}).get("proposal", {}).get("blocked_by_hard_constraint"))},
            )
        decision = self.capture_service.router.route(text, state)
        if decision.primary_intent == IntentType.GENERAL_QUERY:
            self.help_service.log_non_persistent_interaction(
                chat_id=chat_id,
                text=text,
                reason="general_help_query",
            )
            return self._handle_help()
        capture = self.capture_service.process(
            chat_id=chat_id,
            text=text,
            input_kind=input_kind,
            conversation_state=state,
            raw_ref=raw_ref,
            source_user_id=source_user_id,
            source_message_id=source_message_id,
            decision=decision,
        )
        if capture.mutated_plan is not None:
            self._persist_plan(
                PlannerGenerationResult(ok=True, plan=capture.mutated_plan, source="capture_mutation")
            )
        return OrchestratorResponse(
            text=capture.user_message,
            kind="capture",
            note_id=capture.note.id,
        )

    def handle_callback(
        self,
        chat_id: str,
        callback_data: str,
        *,
        message_id: int | None = None,
    ) -> OrchestratorResponse:
        if callback_data == "help:plan":
            return self._handle_plan()
        if callback_data == "help:checkin":
            conversation_state = ConversationState(
                chat_id=chat_id,
                state_type=ConversationStateType.AWAITING_ENERGY,
                expected_field="energy_score",
                prompt_text="Оцени энергию от 1 до 10",
            )
            self.store.save_conversation_state(conversation_state)
            return OrchestratorResponse(
                text=conversation_state.prompt_text or "Оцени энергию от 1 до 10",
                kind="prompt",
                state=conversation_state,
            )
        if callback_data == "help:weekly":
            return self._handle_weekly()
        if callback_data == "help:health":
            return self._handle_health()
        if callback_data == "plan:low_energy":
            plan_id = f"daily/{date.today().isoformat()}"
            plan = self.planner_service.apply_low_energy_mode(plan_id=plan_id)
            self._persist_plan(PlannerGenerationResult(ok=True, plan=plan, source="callback_low_energy"))
            return OrchestratorResponse(
                text="Сделал план легче и включил recovery-first режим.",
                kind="plan",
                note_id=plan.id,
                plan=plan,
            )
        if callback_data == "health:refresh":
            return self._handle_health()
        if callback_data == "health:maintenance":
            return OrchestratorResponse(
                text="Подтверди maintenance: backup SQLite, prune старых логов и retry queue.",
                kind="health_maintenance_confirm",
            )
        if callback_data == "health:maintenance:confirm":
            summary = self.status_service.run_maintenance()
            response = self._handle_health()
            response.text = f"{response.text}\n\n*Maintenance*\n• Backup: `{summary['backup_path'] or 'none'}`\n• Logs deleted: {summary['logs_deleted']}\n• Retry entries pruned: {summary['retry_entries_pruned']}"
            return response
        if callback_data == "health:maintenance:cancel":
            return OrchestratorResponse(text="Maintenance отменён.", kind="health_maintenance_cancelled")
        if callback_data == "modify:cancel":
            self.store.clear_conversation_state(chat_id)
            return OrchestratorResponse(text="Редактирование отменено. План не менял.", kind="modify_cancelled")
        if callback_data == "modify:apply":
            return self._apply_modify_proposal(chat_id)
        if callback_data == "modify:retry":
            return self._retry_modify_input(chat_id)
        if callback_data.startswith("modify:choice:"):
            return self._handle_modify_choice(chat_id, callback_data.rsplit(":", 1)[-1])

        if callback_data.startswith("plan:"):
            prefix, action, action_id = callback_data.split(":", 2)
            if prefix != "plan":
                return OrchestratorResponse(text="Неизвестное действие кнопки.", kind="callback_error")
            if action == "modify":
                return self._start_modify_flow(chat_id, action_id, message_id=message_id)
            plan_id = action_id.split(":action:", 1)[0]
            if action == "done":
                plan = self.planner_service.apply_action_status(
                    plan_id=plan_id,
                    action_id=action_id,
                    status=PlanActionStatus.DONE,
                )
                text = "Отметил задачу как выполненную."
            elif action == "skip":
                plan = self.planner_service.apply_action_status(
                    plan_id=plan_id,
                    action_id=action_id,
                    status=PlanActionStatus.SKIPPED,
                )
                text = "Отметил задачу как пропущенную."
            else:
                return OrchestratorResponse(text="Неизвестное действие кнопки.", kind="callback_error")
            self._persist_plan(PlannerGenerationResult(ok=True, plan=plan, source=f"callback_{action}"))
            return OrchestratorResponse(text=text, kind="plan", note_id=plan.id, plan=plan)

        return OrchestratorResponse(text="Неизвестное действие кнопки.", kind="callback_error")

    def _start_modify_flow(self, chat_id: str, action_id: str, *, message_id: int | None) -> OrchestratorResponse:
        plan_id = action_id.split(":action:", 1)[0]
        plan = self.store.get_daily_plan(plan_id)
        if plan is None:
            return OrchestratorResponse(text="План не найден. Сначала запроси /plan.", kind="modify_error")
        action = next((item for item in plan.actions if item.action_id == action_id), None)
        if action is None:
            return OrchestratorResponse(text="Задача для редактирования не найдена.", kind="modify_error")
        state = ConversationState(
            chat_id=chat_id,
            state_type=ConversationStateType.AWAITING_MODIFY_CHOICE,
            expected_field="modify_operation",
            prompt_text=f"Как меняем `{action.label}`?",
            payload={
                "plan_id": plan_id,
                "action_id": action.action_id,
                "action_label": action.label,
                "linked_block_id": action.linked_block_id,
                "original_message_id": message_id,
            },
        )
        self.store.save_conversation_state(state)
        return OrchestratorResponse(
            text=f"Как меняем задачу `{action.label}`? Выбери тип правки ниже.",
            kind="modify_choice",
            state=state,
        )

    def _handle_modify_choice(self, chat_id: str, raw_operation: str) -> OrchestratorResponse:
        state = self.store.get_conversation_state(chat_id)
        if state is None or state.state_type != ConversationStateType.AWAITING_MODIFY_CHOICE:
            return OrchestratorResponse(text="Нет активной правки. Сначала нажми Modify у задачи.", kind="modify_error")
        payload = dict(state.payload)
        payload["operation"] = raw_operation
        payload["clarification_asked"] = False
        prompt = self._modify_prompt(raw_operation, str(payload.get("action_label", "")))
        next_state = ConversationState(
            chat_id=chat_id,
            state_type=ConversationStateType.AWAITING_MODIFY_INPUT,
            expected_field="modify_text",
            prompt_text=prompt,
            payload=payload,
        )
        self.store.save_conversation_state(next_state)
        return OrchestratorResponse(text=prompt, kind="modify_prompt", state=next_state)

    def _handle_modify_input(
        self,
        *,
        chat_id: str,
        text: str,
        state: ConversationState,
        input_kind: InputKind,
        raw_ref: str | None,
    ) -> OrchestratorResponse:
        decision = self.capture_service.router.route_plan_edit(text, state.payload)
        if decision.requires_confirmation and not state.payload.get("clarification_asked"):
            payload = dict(state.payload)
            payload["clarification_asked"] = True
            payload["last_input"] = text
            payload["last_input_kind"] = input_kind.value
            if raw_ref:
                payload["last_raw_ref"] = raw_ref
            next_state = ConversationState(
                chat_id=chat_id,
                state_type=ConversationStateType.AWAITING_MODIFY_INPUT,
                expected_field="modify_text",
                prompt_text=decision.rationale,
                payload=payload,
            )
            self.store.save_conversation_state(next_state)
            return OrchestratorResponse(text=decision.rationale, kind="modify_prompt", state=next_state)
        if decision.requires_confirmation:
            payload = dict(state.payload)
            payload["modify_retry_reason"] = decision.rationale
            next_state = ConversationState(
                chat_id=chat_id,
                state_type=ConversationStateType.AWAITING_MODIFY_CONFIRM,
                expected_field="modify_confirmation",
                prompt_text="Не смог безопасно собрать diff. Нажми Retry и сформулируй правку короче.",
                payload=payload,
            )
            self.store.save_conversation_state(next_state)
            return OrchestratorResponse(
                text="Не смог безопасно собрать diff. Нажми Retry и сформулируй правку короче.",
                kind="modify_retry",
                state=next_state,
                payload={"blocked": True},
            )

        proposal = self.planner_service.propose_action_edit(
            plan_id=str(state.payload["plan_id"]),
            action_id=str(state.payload["action_id"]),
            decision=decision,
        )
        confirm_state = ConversationState(
            chat_id=chat_id,
            state_type=ConversationStateType.AWAITING_MODIFY_CONFIRM,
            expected_field="modify_confirmation",
            prompt_text="Применить это изменение?",
            payload={
                **state.payload,
                "decision": decision.model_dump(mode="json"),
                "proposal": proposal.model_dump(mode="json"),
            },
        )
        self.store.save_conversation_state(confirm_state)
        return OrchestratorResponse(
            text=render_modify_proposal(proposal),
            kind="modify_proposal",
            state=confirm_state,
            payload={"blocked": proposal.blocked_by_hard_constraint},
        )

    def _apply_modify_proposal(self, chat_id: str) -> OrchestratorResponse:
        state = self.store.get_conversation_state(chat_id)
        if state is None or state.state_type != ConversationStateType.AWAITING_MODIFY_CONFIRM:
            return OrchestratorResponse(text="Нет собранной правки для применения.", kind="modify_error")
        if "proposal" not in state.payload or "decision" not in state.payload:
            return OrchestratorResponse(text="Дифф для правки не найден. Нажми Modify заново.", kind="modify_error")
        proposal = PlanModificationProposal.model_validate(state.payload["proposal"])
        decision = PlanEditDecision.model_validate(state.payload["decision"])
        current_plan, follow_up_plan = self.planner_service.apply_action_edit(proposal=proposal, decision=decision)
        self._persist_plan(PlannerGenerationResult(ok=True, plan=current_plan, source="modify_apply"))
        if follow_up_plan is not None:
            self._persist_plan(PlannerGenerationResult(ok=True, plan=follow_up_plan, source="modify_follow_up"))
        self.store.clear_conversation_state(chat_id)
        text = "Применил правку и обновил план."
        if follow_up_plan is not None:
            text += " Завтрашний план тоже обновлён."
        return OrchestratorResponse(text=text, kind="plan", note_id=current_plan.id, plan=current_plan)

    def _retry_modify_input(self, chat_id: str) -> OrchestratorResponse:
        state = self.store.get_conversation_state(chat_id)
        if state is None:
            return OrchestratorResponse(text="Нет активной правки для повтора.", kind="modify_error")
        payload = dict(state.payload)
        payload.pop("decision", None)
        payload.pop("proposal", None)
        payload["clarification_asked"] = False
        next_state = ConversationState(
            chat_id=chat_id,
            state_type=ConversationStateType.AWAITING_MODIFY_INPUT,
            expected_field="modify_text",
            prompt_text=self._modify_prompt(str(payload.get("operation", "")), str(payload.get("action_label", ""))),
            payload=payload,
        )
        self.store.save_conversation_state(next_state)
        return OrchestratorResponse(text=next_state.prompt_text or "Опиши правку ещё раз.", kind="modify_prompt", state=next_state)

    def _handle_plan(self) -> OrchestratorResponse:
        return self._generate_and_persist_plan(target_date=date.today())

    def _handle_start(self) -> OrchestratorResponse:
        return OrchestratorResponse(text=self.help_service.render_help_text(), kind="help")

    def _handle_help(self) -> OrchestratorResponse:
        return OrchestratorResponse(text=self.help_service.render_help_text(), kind="help")

    def _handle_review(self, text: str) -> OrchestratorResponse:
        review_text = text.replace("/review", "", 1).strip() or "День был смешанным, нужен более лёгкий старт завтра."
        review = self.review_service.evening_review(review_text)
        self.store.save_review_note(review)
        self.sync.upsert_note(review)
        return OrchestratorResponse(
            text=render_review(review),
            kind="review",
            note_id=review.id,
        )

    def _handle_weekly(self) -> OrchestratorResponse:
        review_notes = self.store.list_review_notes()[:7]
        weekly = self.review_service.weekly_review(
            review_notes,
            hard_constraints=self.planner_service.load_hard_constraints(),
        )
        if weekly is None:
            return OrchestratorResponse(
                text="Пока недостаточно daily reviews. Нужны хотя бы 1-3 записи, лучше 7.",
                kind="weekly",
            )
        self.store.save_weekly_review_note(weekly)
        self.sync.upsert_note(
            weekly,
            body=render_weekly_review_note(weekly),
        )
        return OrchestratorResponse(
            text=render_weekly_review(weekly),
            kind="weekly",
            note_id=weekly.id,
        )

    def _handle_health(self) -> OrchestratorResponse:
        snapshot = self.status_service.snapshot()
        return OrchestratorResponse(
            text=render_health_status(snapshot),
            kind="health",
            parse_mode="MarkdownV2",
        )

    def _generate_and_persist_plan(
        self,
        *,
        target_date: date | None = None,
        energy_score: int | None = None,
    ) -> OrchestratorResponse:
        result = self.planner_service.generate_plan_result(
            target_date=target_date,
            energy_score=energy_score,
        )
        if not result.ok or not result.plan:
            return OrchestratorResponse(
                text=result.user_message or "План временно не сгенерирован.",
                kind="planner_error",
            )

        self._persist_plan(result)
        return OrchestratorResponse(
            text=render_daily_plan(result.plan),
            kind="plan",
            note_id=result.plan.id,
            plan=result.plan,
        )

    def _persist_plan(self, result: PlannerGenerationResult) -> None:
        if not result.plan:
            return
        self.store.save_daily_plan(result.plan)
        self.sync.upsert_note(
            result.plan,
            body=render_daily_plan_note(result.plan),
            assistant_sections={"AI Summary": f"Planner source: {result.source}"},
        )

    def _modify_prompt(self, raw_operation: str, action_label: str) -> str:
        prompts = {
            "move_tomorrow": f"Опиши, что переносим по задаче `{action_label}`. Можно коротко: «перенеси на завтра без вечернего блока».",
            "shorten": f"На сколько сокращаем `{action_label}`? Например: `30 минут`.",
            "split": f"На какие части разбиваем `{action_label}`? Например: `подготовка, реализация`.",
            "remove": f"Если хочешь, коротко напиши причину удаления `{action_label}`. Можно просто: `убери`.",
        }
        return prompts.get(raw_operation, f"Опиши, как меняем `{action_label}`.")
