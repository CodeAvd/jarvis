from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .db_sqlite import SQLiteStore
from .obsidian_sync import ObsidianSync
from .safety_service import SafetyService
from .schemas import ConversationState, ConversationStateType, DailyPlan, InputKind, PlanActionStatus
from .services.capture_service import CaptureService
from .services.planner_service import PlannerGenerationResult, PlannerService
from .services.review_service import ReviewService
from .services.status_service import StatusService
from .utils.formatters import (
    render_daily_plan,
    render_daily_plan_note,
    render_health_status,
    render_review,
    render_weekly_review,
)


@dataclass(slots=True)
class OrchestratorResponse:
    text: str
    kind: str
    note_id: str | None = None
    state: ConversationState | None = None
    plan: DailyPlan | None = None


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
    ) -> None:
        self.store = store
        self.sync = sync
        self.safety = safety
        self.capture_service = capture_service
        self.planner_service = planner_service
        self.review_service = review_service
        self.status_service = status_service

    def handle_text(self, chat_id: str, text: str) -> OrchestratorResponse:
        state = self.store.get_conversation_state(chat_id)
        safety_event = self.safety.analyze(text, local_excerpt_ref=f"telegram:{chat_id}")
        if safety_event:
            self.store.save_safety_event(safety_event)
            return OrchestratorResponse(
                text=safety_event.response_template,
                kind="safety",
                note_id=safety_event.id,
            )
        if text.startswith("/plan"):
            return self._handle_plan(chat_id, text)
        if text.startswith("/review"):
            return self._handle_review(chat_id, text)
        if text.startswith("/weekly"):
            return self._handle_weekly()
        if text.startswith("/health"):
            return self._handle_health()
        if text.startswith("/checkin"):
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
        capture = self.capture_service.process(
            chat_id=chat_id,
            text=text,
            input_kind=InputKind.TEXT,
            conversation_state=state,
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

    def handle_callback(self, chat_id: str, callback_data: str) -> OrchestratorResponse:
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
        prefix, action, action_id = callback_data.split(":", 2)
        if prefix != "plan":
            return OrchestratorResponse(text="Неизвестное действие кнопки.", kind="callback_error")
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
        elif action == "modify":
            plan = self.planner_service.flag_modify_request(plan_id=plan_id, action_id=action_id)
            text = "Пометил задачу на пересборку. Можно прислать свободным текстом, что поменять."
        else:
            return OrchestratorResponse(text="Неизвестное действие кнопки.", kind="callback_error")
        self._persist_plan(PlannerGenerationResult(ok=True, plan=plan, source=f"callback_{action}"))
        return OrchestratorResponse(text=text, kind="plan", note_id=plan.id, plan=plan)

    def _handle_plan(self, chat_id: str, text: str) -> OrchestratorResponse:
        return self._generate_and_persist_plan(target_date=date.today())

    def _handle_review(self, chat_id: str, text: str) -> OrchestratorResponse:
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
        weekly = self.review_service.weekly_review(review_notes)
        if weekly is None:
            return OrchestratorResponse(
                text="Пока недостаточно daily reviews. Нужны хотя бы 1-3 записи, лучше 7.",
                kind="weekly",
            )
        self.store.save_weekly_review_note(weekly)
        self.sync.upsert_note(
            weekly,
            body=(
                "# Weekly Review\n\n"
                "## Summary\n"
                f"{weekly.summary}\n\n"
                "## Focus Update\n"
                f"{weekly.focus_update}\n"
            ),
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
