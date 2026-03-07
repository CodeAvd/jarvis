from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ..config import Settings
from ..db_sqlite import SQLiteStore
from ..llm_gateway import LLMGateway
from ..schemas import (
    DailyPlan,
    MemoryExtraction,
    PlanAction,
    PlanActionStatus,
    PlanEditDecision,
    PlanEditOperation,
    PlanModificationProposal,
    SuggestedActionType,
    TaskStatus,
    TimeBlock,
)
from ..utils.jsonl import append_jsonl


class PlannerContractError(RuntimeError):
    """Raised when the live planner cannot satisfy the strict output contract."""


@dataclass(slots=True)
class PlannerGenerationResult:
    ok: bool
    plan: DailyPlan | None = None
    source: str = "none"
    user_message: str | None = None
    failure_reason: str | None = None


class _PlannerResponseRaw(BaseModel):
    energy_score: int | str
    recovery_mode: bool | str
    hard_constraints: list[Any] | str = Field(default_factory=list)
    top_3: list[Any] | str = Field(default_factory=list)
    time_blocks: list[Any] = Field(default_factory=list)
    movement: str
    admin_tasks: list[Any] | str = Field(default_factory=list)
    reflection_prompt: str
    why_this_plan: str


class PlannerService:
    TIME_RANGE_RE = re.compile(
        r"^\s*(?P<start>\d{1,2}:\d{2})\s*[-–]\s*(?P<end>\d{1,2}:\d{2}|End of day|end of day|\+\+?|.+?)\s*:\s*(?P<label>.+?)\s*$"
    )
    TIME_RANGE_WITH_CATEGORY_RE = re.compile(
        r"^\s*(?P<start>\d{1,2}:\d{2})\s*[-–]\s*(?P<end>\d{1,2}:\d{2}|End of day|end of day)\s+(?P<category>[^:]+?)\s*:\s*(?P<label>.+?)\s*$"
    )
    PART_OF_DAY_RE = re.compile(
        r"^\s*(?P<start>Утро|День|Вечер|Ночь|Morning|Afternoon|Evening|Night)\s*:\s*(?P<label>.+?)\s*$",
        re.IGNORECASE,
    )
    OPEN_ENDED_RE = re.compile(r"^\s*(?P<start>\d{1,2}:\d{2})\+\s*:\s*(?P<label>.+?)\s*$")
    DURATION_RE = re.compile(r"\((?P<duration>[^()]+)\)")
    FATIGUE_RE = re.compile(r"\b(устал|устала|перегор|не вывез|разбит|без сил|измотан)\b", re.IGNORECASE)
    GO_RE = re.compile(r"\b(go|гошк\w*|golang|go-task)\b", re.IGNORECASE)
    LIVE_FAILURE_MESSAGE = (
        "План временно не сгенерирован live-моделью: ответ не прошёл строгую проверку контракта. "
        "Я ничего не записал как успешный live-plan. Проверь `.data/logs/planner_failures.jsonl`."
    )

    def __init__(self, *, settings: Settings, gateway: LLMGateway, store: SQLiteStore) -> None:
        self.settings = settings
        self.gateway = gateway
        self.store = store

    def generate_plan(
        self,
        *,
        target_date: date | None = None,
        energy_score: int | None = None,
    ) -> DailyPlan:
        result = self.generate_plan_result(target_date=target_date, energy_score=energy_score)
        if not result.ok or not result.plan:
            raise PlannerContractError(result.failure_reason or "Planner generation failed")
        return result.plan

    def generate_plan_result(
        self,
        *,
        target_date: date | None = None,
        energy_score: int | None = None,
    ) -> PlannerGenerationResult:
        target_date = target_date or date.today()
        existing_plan = self.store.get_daily_plan(f"daily/{target_date.isoformat()}")
        if energy_score is None and existing_plan is not None:
            return PlannerGenerationResult(
                ok=True,
                plan=self._ensure_actions(existing_plan.model_copy(deep=True)),
                source="stored",
            )
        resolved_energy_score = self._resolve_energy_score(target_date=target_date, energy_score=energy_score)
        hard_constraints = self.load_hard_constraints()
        pending_tasks = [task.title for task in self.store.list_open_tasks()[:5]]
        recent_reviews = [note.tomorrow_adjustment for note in self.store.list_review_notes()[:3]]

        if self.gateway.is_available():
            try:
                plan = self._generate_live_plan(
                    target_date=target_date,
                    energy_score=resolved_energy_score,
                    hard_constraints=hard_constraints,
                    pending_tasks=pending_tasks,
                    recent_reviews=recent_reviews,
                )
                return PlannerGenerationResult(ok=True, plan=plan, source="live")
            except PlannerContractError as exc:
                return PlannerGenerationResult(
                    ok=False,
                    source="live_failed",
                    user_message=self.LIVE_FAILURE_MESSAGE,
                    failure_reason=str(exc),
                )

        return PlannerGenerationResult(
            ok=True,
            plan=self._generate_heuristic_plan(target_date, resolved_energy_score, hard_constraints, pending_tasks),
            source="heuristic",
        )

    def _resolve_energy_score(self, *, target_date: date, energy_score: int | None) -> int | None:
        if energy_score is not None:
            return energy_score
        existing_plan = self.store.get_daily_plan(f"daily/{target_date.isoformat()}")
        if existing_plan is not None:
            return existing_plan.energy_score
        return None

    def load_hard_constraints(self) -> list[str]:
        profile_facts = self.store.list_profile_facts()
        return [
            fact.field_value
            for fact in profile_facts
            if fact.category in {"hard_constraint", "career", "work"}
        ][:5]

    def _generate_live_plan(
        self,
        *,
        target_date: date,
        energy_score: int | None,
        hard_constraints: list[str],
        pending_tasks: list[str],
        recent_reviews: list[str],
    ) -> DailyPlan:
        try:
            raw_response = self.gateway.complete_structured(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Generate a recovery-first daily plan. "
                            "Hard limits: max 3 top tasks, 1 deep work block, 1 movement, 1 recovery. "
                            "Return `time_blocks` only as a JSON array of objects with keys "
                            "`label`, `start`, `end`, `category`. "
                            "Never return `time_blocks` as strings. "
                            "Categories must be one of: `deep_work`, `movement`, `recovery`, `admin`, `general`. "
                            "If energy <= 4, produce a minimum viable day. "
                            "Return at least 3 time blocks."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Date: {target_date.isoformat()}\n"
                            f"Energy: {energy_score}\n"
                            f"Hard constraints: {hard_constraints}\n"
                            f"Pending tasks: {pending_tasks}\n"
                            f"Recent review notes: {recent_reviews}\n"
                            "Example time block: "
                            '{"label":"Go task","start":"09:00","end":"10:30","category":"deep_work"}'
                        ),
                    },
                ],
                response_model=_PlannerResponseRaw,
                model_alias="planner_model",
                metadata={"service": "planner"},
            )
        except Exception as exc:  # pragma: no cover - exercised in live smoke only
            append_jsonl(
                self.settings.logs_dir / "planner_failures.jsonl",
                {
                    "target_date": target_date.isoformat(),
                    "stage": "gateway_call",
                    "reason": str(exc),
                },
            )
            raise PlannerContractError(f"Planner live call failed: {exc}") from exc
        raw_payload = raw_response.model_dump(mode="python")
        append_jsonl(
            self.settings.logs_dir / "planner_raw.jsonl",
            {"target_date": target_date.isoformat(), "payload": raw_payload},
        )

        try:
            return self._finalize_live_plan(target_date, raw_payload)
        except (ValidationError, PlannerContractError, ValueError) as exc:
            append_jsonl(
                self.settings.logs_dir / "planner_validation_failures.jsonl",
                {
                    "target_date": target_date.isoformat(),
                    "stage": "initial_validation",
                    "reason": str(exc),
                    "raw_payload": raw_payload,
                },
            )
            repaired_payload = self._repair_live_payload(
                target_date=target_date,
                raw_payload=raw_payload,
                reason=str(exc),
            )
            try:
                return self._finalize_live_plan(target_date, repaired_payload)
            except (ValidationError, PlannerContractError, ValueError) as repair_exc:
                append_jsonl(
                    self.settings.logs_dir / "planner_failures.jsonl",
                    {
                        "target_date": target_date.isoformat(),
                        "reason": str(repair_exc),
                        "raw_payload": raw_payload,
                        "repaired_payload": repaired_payload,
                    },
                )
                raise PlannerContractError(str(repair_exc)) from repair_exc

    def _finalize_live_plan(self, target_date: date, payload: dict[str, Any]) -> DailyPlan:
        normalized = self._normalize_payload(payload)
        append_jsonl(
            self.settings.logs_dir / "planner_normalized.jsonl",
            {"target_date": target_date.isoformat(), "payload": normalized},
        )
        plan = DailyPlan(
            id=f"daily/{target_date.isoformat()}",
            source="system",
            plan_date=target_date.isoformat(),
            **normalized,
        )
        return self._ensure_actions(plan)

    def _repair_live_payload(
        self,
        *,
        target_date: date,
        raw_payload: dict[str, Any],
        reason: str,
    ) -> dict[str, Any]:
        locally_repaired = self._repair_payload_locally(raw_payload)
        append_jsonl(
            self.settings.logs_dir / "planner_repair_local.jsonl",
            {
                "target_date": target_date.isoformat(),
                "reason": reason,
                "payload": locally_repaired,
            },
        )
        try:
            self._normalize_payload(locally_repaired)
            return locally_repaired
        except PlannerContractError:
            pass

        repaired = self.gateway.complete_structured(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Repair the planner response to match the strict schema. "
                        "Return at least 3 usable `time_blocks` as JSON objects with "
                        "`label`, `start`, `end`, `category`. "
                        "If blocks are missing, infer them from top_3, movement and recovery mode. "
                        "Do not return `time_blocks` as strings."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Target date: {target_date.isoformat()}\n"
                        f"Validation failure: {reason}\n"
                        f"Payload to repair: {json.dumps(raw_payload, ensure_ascii=False)}"
                    ),
                },
            ],
            response_model=_PlannerResponseRaw,
            model_alias="planner_model",
            metadata={"service": "planner_repair"},
        ).model_dump(mode="python")
        append_jsonl(
            self.settings.logs_dir / "planner_repair_raw.jsonl",
            {"target_date": target_date.isoformat(), "payload": repaired, "reason": reason},
        )
        return repaired

    def _generate_heuristic_plan(
        self,
        target_date: date,
        energy_score: int | None,
        hard_constraints: list[str],
        pending_tasks: list[str],
    ) -> DailyPlan:
        score = 4 if energy_score is None else max(0, min(10, energy_score))
        recovery_mode = score <= 4
        top_3 = pending_tasks[:3] or ["1 учебный блок", "1 рабочий блок", "1 блок восстановления"]
        time_blocks = [
            TimeBlock(label="Recovery", start="09:00", end="09:30", category="recovery"),
            TimeBlock(label="Focus", start="10:00", end="11:30", category="deep_work"),
            TimeBlock(label="Movement", start="18:00", end="18:30", category="movement"),
        ]
        if recovery_mode:
            time_blocks[1] = TimeBlock(label="Minimum viable work", start="11:00", end="12:00", category="deep_work")
        plan = DailyPlan(
            id=f"daily/{target_date.isoformat()}",
            source="system",
            plan_date=target_date.isoformat(),
            energy_score=score,
            recovery_mode=recovery_mode,
            hard_constraints=hard_constraints,
            top_3=top_3,
            time_blocks=time_blocks,
            movement="10-20 min walk or light exercise",
            admin_tasks=["Check critical messages only", "Update one task status"],
            reflection_prompt="Что реально дало энергию, а что забрало?",
            why_this_plan="План ограничен до 3 задач и одного фокус-блока, чтобы не сорвать recovery-first режим.",
        )
        return self._ensure_actions(plan)

    def apply_action_status(
        self,
        *,
        plan_id: str,
        action_id: str,
        status: PlanActionStatus,
        source: str = "telegram",
    ) -> DailyPlan:
        plan = self._ensure_actions(self._require_existing_plan(plan_id).model_copy(deep=True))
        updated = False
        for action in plan.actions:
            if action.action_id != action_id:
                continue
            if action.status == status and action.source == source:
                return plan
            action.status = status
            action.source = source
            updated = True
            break
        if not updated:
            raise PlannerContractError(f"Unknown action_id: {action_id}")
        return plan

    def apply_low_energy_mode(self, *, plan_id: str) -> DailyPlan:
        plan = self._ensure_actions(self._require_existing_plan(plan_id).model_copy(deep=True))
        plan.recovery_mode = True
        for block in plan.time_blocks:
            if block.category != "deep_work" or block.locked:
                continue
            if not block.label.lower().startswith("reduced:"):
                block.label = f"Reduced: {block.label}"
            break
        reminder = "Recovery override from Telegram: keep the day lighter."
        if reminder not in plan.admin_tasks:
            plan.admin_tasks.append(reminder)
        return self._ensure_actions(plan)

    def flag_modify_request(self, *, plan_id: str, action_id: str) -> DailyPlan:
        return self.apply_action_status(
            plan_id=plan_id,
            action_id=action_id,
            status=PlanActionStatus.MODIFY_REQUESTED,
            source="telegram",
        )

    def propose_action_edit(
        self,
        *,
        plan_id: str,
        action_id: str,
        decision: PlanEditDecision,
    ) -> PlanModificationProposal:
        plan = self._ensure_actions(self._require_existing_plan(plan_id).model_copy(deep=True))
        target_action = next((action for action in plan.actions if action.action_id == action_id), None)
        if target_action is None:
            raise PlannerContractError(f"Unknown action_id: {action_id}")
        target_block = next(
            (block for block in plan.time_blocks if block.block_id == target_action.linked_block_id),
            self._match_block_for_action(plan.time_blocks, target_action.label, 1),
        )
        blocked = bool(target_block and target_block.locked) or self._is_hard_constraint_label(target_action.label, plan.hard_constraints)
        updated_top_3 = list(plan.top_3)
        updated_time_blocks = [block.model_copy(deep=True) for block in plan.time_blocks]
        updated_admin_tasks = list(plan.admin_tasks)
        warning: str | None = None
        summary = decision.rationale or "Подготовил diff для изменения задачи."

        if blocked:
            warning = "Эта задача упирается в locked block или hard constraints. Автоматически не применяю."
            return PlanModificationProposal(
                plan_id=plan.id,
                action_id=action_id,
                summary=summary,
                updated_top_3=updated_top_3,
                updated_time_blocks=updated_time_blocks,
                updated_admin_tasks=updated_admin_tasks,
                blocked_by_hard_constraint=True,
                warning=warning,
            )

        if decision.operation == PlanEditOperation.REMOVE:
            updated_top_3 = [item for item in updated_top_3 if item != target_action.label]
            updated_time_blocks = [block for block in updated_time_blocks if block.block_id != target_action.linked_block_id]
            updated_admin_tasks.append(f"Removed from active day: {target_action.label}")
            summary = f"Уберу `{target_action.label}` из текущего дня и сохраню это как сознательное сокращение."

        elif decision.operation == PlanEditOperation.SHORTEN:
            updated_time_blocks = [
                self._shorten_block(block, decision.duration_delta_minutes or 30)
                if block.block_id == target_action.linked_block_id
                else block
                for block in updated_time_blocks
            ]
            updated_admin_tasks.append(
                f"Shortened block for {target_action.label} by {decision.duration_delta_minutes or 30} min"
            )
            summary = f"Сокращу `{target_action.label}` и уменьшу объём блока без удаления задачи из фокуса."

        elif decision.operation == PlanEditOperation.SPLIT:
            parts = decision.split_parts or [target_action.label, f"{target_action.label} — part 2"]
            updated_top_3 = self._replace_action_with_parts(updated_top_3, target_action.label, parts)
            updated_time_blocks = self._split_time_blocks(
                updated_time_blocks,
                target_action.linked_block_id,
                parts,
            )
            updated_admin_tasks.append(f"Split task into {len(parts)} parts: {', '.join(parts[:3])}")
            summary = f"Разобью `{target_action.label}` на более лёгкие части и оставлю только следующий шаг в явном фокусе."

        elif decision.operation == PlanEditOperation.MOVE_TOMORROW:
            updated_top_3 = [item for item in updated_top_3 if item != target_action.label]
            updated_time_blocks = [block for block in updated_time_blocks if block.block_id != target_action.linked_block_id]
            carry_label = decision.replacement_label or target_action.label
            updated_admin_tasks.append(f"Move to tomorrow: {carry_label}")
            summary = f"Сниму `{target_action.label}` с сегодняшнего дня и перенесу как carry-over на завтра."

        updated_top_3 = updated_top_3[:3]
        if not updated_top_3:
            updated_top_3 = ["Keep recovery-first baseline", "Close one admin loop", "Protect energy"]
        return PlanModificationProposal(
            plan_id=plan.id,
            action_id=action_id,
            summary=summary,
            updated_top_3=updated_top_3,
            updated_time_blocks=updated_time_blocks,
            updated_admin_tasks=updated_admin_tasks,
            blocked_by_hard_constraint=False,
            warning=warning,
        )

    def apply_action_edit(
        self,
        *,
        proposal: PlanModificationProposal,
        decision: PlanEditDecision,
    ) -> tuple[DailyPlan, DailyPlan | None]:
        plan = self._ensure_actions(self._require_existing_plan(proposal.plan_id).model_copy(deep=True))
        if proposal.blocked_by_hard_constraint:
            raise PlannerContractError("Blocked proposal cannot be applied")
        plan.top_3 = proposal.updated_top_3
        plan.time_blocks = [block.model_copy(deep=True) for block in proposal.updated_time_blocks]
        plan.admin_tasks = list(proposal.updated_admin_tasks)
        plan = self._ensure_actions(plan)

        follow_up_plan: DailyPlan | None = None
        if decision.operation == PlanEditOperation.MOVE_TOMORROW:
            carry_label = decision.replacement_label or self._action_label(plan, proposal.action_id) or "Carry over"
            follow_up_plan = self._apply_move_to_tomorrow(carry_label)

        return plan, follow_up_plan

    def mutate_tomorrow_plan(
        self,
        *,
        raw_text: str,
        decision,
        extraction: MemoryExtraction,
    ) -> tuple[DailyPlan | None, str | None]:
        if SuggestedActionType.UPDATE_TOMORROW_PLAN not in decision.suggested_actions:
            return None, None

        target_date = date.today() + timedelta(days=1)
        plan_id = f"daily/{target_date.isoformat()}"
        existing = self.store.get_daily_plan(plan_id)
        if existing is None:
            generated = self.generate_plan_result(
                target_date=target_date,
                energy_score=self._infer_mutation_energy(raw_text, extraction.energy_hint),
            )
            if not generated.ok or not generated.plan:
                return None, "Сохранил это как контекст, но не смог подготовить завтрашний план."
            plan = generated.plan.model_copy(deep=True)
        else:
            plan = existing.model_copy(deep=True)

        editable_blocks = [
            block
            for block in plan.time_blocks
            if not block.locked and block.category in {"deep_work", "general", "admin"}
        ]
        if not editable_blocks:
            return None, "Записал это в журнал, но не изменил завтрашний план: подходящих мягких блоков нет."

        if plan.hard_constraints and all(block.locked for block in plan.time_blocks):
            return None, "Записал это в журнал. Завтрашний план не менял: он целиком упирается в hard constraints."

        rescheduled_label = self._derive_reschedule_label(raw_text, extraction)
        if rescheduled_label:
            editable_blocks[0].label = rescheduled_label
            self._replace_top_item(plan, rescheduled_label)

        if self.FATIGUE_RE.search(raw_text):
            plan.recovery_mode = True
            fatigue_note = "Fatigue-aware adjustment: keep recovery-first mode tomorrow."
            if fatigue_note not in plan.admin_tasks:
                plan.admin_tasks.append(fatigue_note)

        if SuggestedActionType.APPEND_REVIEW_CONTEXT in decision.suggested_actions:
            context_note = f"Carry context from message: {raw_text.strip()[:120]}"
            if context_note not in plan.admin_tasks:
                plan.admin_tasks.append(context_note)

        plan = self._ensure_actions(plan)
        summary = "Сохранил сообщение и мягко скорректировал завтрашний план."
        if rescheduled_label:
            summary += f" Главный перенос: {rescheduled_label}."
        if plan.recovery_mode:
            summary += " Режим завтра сделан более лёгким."
        return plan, summary

    def _normalize_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_blocks = self._coerce_time_block_items(payload.get("time_blocks"))
        time_blocks = [self._normalize_time_block(item) for item in raw_blocks]
        if not time_blocks:
            raise PlannerContractError("Planner returned no usable time blocks")

        normalized = {
            "energy_score": self._normalize_energy(payload.get("energy_score")),
            "recovery_mode": self._normalize_bool(payload.get("recovery_mode")),
            "hard_constraints": self._normalize_string_list(payload.get("hard_constraints")),
            "top_3": self._normalize_string_list(payload.get("top_3"), max_items=3),
            "time_blocks": [block.model_dump(mode="python") for block in time_blocks],
            "movement": str(payload.get("movement", "")).strip(),
            "admin_tasks": self._normalize_string_list(payload.get("admin_tasks")),
            "reflection_prompt": str(payload.get("reflection_prompt", "")).strip(),
            "why_this_plan": str(payload.get("why_this_plan", "")).strip(),
        }
        if not normalized["top_3"]:
            raise PlannerContractError("Planner returned empty top_3 after normalization")
        if not normalized["movement"]:
            raise PlannerContractError("Planner returned empty movement guidance")
        if not normalized["reflection_prompt"] or not normalized["why_this_plan"]:
            raise PlannerContractError("Planner returned incomplete explanation fields")
        return normalized

    def _normalize_time_block(self, block: Any) -> TimeBlock:
        if isinstance(block, TimeBlock):
            return block
        if isinstance(block, dict):
            raw = {key: str(value).strip() for key, value in block.items() if value is not None}
            if {"label", "start", "end"} <= raw.keys():
                category = raw.get("category") or self._infer_category(raw["label"])
                return TimeBlock(
                    label=raw["label"],
                    start=raw["start"],
                    end=raw["end"],
                    category=category,
                )
            raise PlannerContractError(f"Incomplete time block object: {block}")
        if isinstance(block, str):
            json_like = block.strip()
            if json_like.startswith("{") and json_like.endswith("}"):
                try:
                    return self._normalize_time_block(json.loads(json_like))
                except json.JSONDecodeError as exc:
                    raise PlannerContractError(f"Invalid JSON-like time block string: {block}") from exc
            parsed = self._parse_time_block_string(block)
            if parsed:
                return parsed
            raise PlannerContractError(f"Unparseable time block string: {block}")
        raise PlannerContractError(f"Unsupported time block format: {type(block).__name__}")

    def _parse_time_block_string(self, raw_value: str) -> TimeBlock | None:
        value = raw_value.strip()
        range_category_match = self.TIME_RANGE_WITH_CATEGORY_RE.match(value)
        if range_category_match:
            label = range_category_match.group("label").strip()
            return TimeBlock(
                label=label,
                start=range_category_match.group("start").strip(),
                end=range_category_match.group("end").strip(),
                category=self._normalize_category(range_category_match.group("category").strip(), label),
            )

        range_match = self.TIME_RANGE_RE.match(value)
        if range_match:
            label = range_match.group("label").strip()
            return TimeBlock(
                label=label,
                start=range_match.group("start").strip(),
                end=range_match.group("end").strip().rstrip("+"),
                category=self._infer_category(label),
            )

        part_match = self.PART_OF_DAY_RE.match(value)
        if part_match:
            label = part_match.group("label").strip()
            duration_match = self.DURATION_RE.search(label)
            duration = duration_match.group("duration").strip() if duration_match else ""
            clean_label = self.DURATION_RE.sub("", label).strip(" -")
            return TimeBlock(
                label=clean_label or label,
                start=part_match.group("start").strip(),
                end=duration or part_match.group("start").strip(),
                category=self._infer_category(clean_label or label),
            )

        open_match = self.OPEN_ENDED_RE.match(value)
        if open_match:
            label = open_match.group("label").strip()
            return TimeBlock(
                label=label,
                start=open_match.group("start").strip(),
                end="open",
                category=self._infer_category(label),
            )
        return None

    def _coerce_time_block_items(self, value: Any) -> list[Any]:
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError:
                    parsed = None
                if isinstance(parsed, list):
                    return parsed
            return [line.strip(" -") for line in stripped.splitlines() if line.strip(" -")]
        return [value]

    def _repair_payload_locally(self, payload: dict[str, Any]) -> dict[str, Any]:
        repaired = dict(payload)
        parsed_blocks: list[TimeBlock] = []
        for item in self._coerce_time_block_items(payload.get("time_blocks")):
            try:
                parsed_blocks.append(self._normalize_time_block(item))
            except PlannerContractError:
                continue

        if len(parsed_blocks) < 3:
            parsed_blocks = self._build_time_blocks_from_payload(payload, parsed_blocks)
        repaired["time_blocks"] = [block.model_dump(mode="python") for block in parsed_blocks]
        return repaired

    def _build_time_blocks_from_payload(
        self,
        payload: dict[str, Any],
        existing_blocks: list[TimeBlock],
    ) -> list[TimeBlock]:
        blocks = list(existing_blocks)
        top_items = self._normalize_string_list(payload.get("top_3"), max_items=3)
        admin_items = self._normalize_string_list(payload.get("admin_tasks"))
        movement_text = str(payload.get("movement", "")).strip()
        recovery_mode = self._normalize_bool(payload.get("recovery_mode"))

        def has_category(category: str) -> bool:
            return any(block.category == category for block in blocks)

        def add_block(label: str, start: str, end: str, category: str) -> None:
            if not label.strip():
                return
            if any(block.label == label and block.start == start and block.end == end for block in blocks):
                return
            blocks.append(TimeBlock(label=label.strip(), start=start, end=end, category=category))

        primary_focus = next(
            (
                item
                for item in top_items
                if self._infer_category(item) not in {"movement", "admin", "recovery"}
            ),
            top_items[0] if top_items else "Primary focus block",
        )
        movement_label = movement_text or next(
            (item for item in top_items if self._infer_category(item) == "movement"),
            "Light movement",
        )
        admin_label = admin_items[0] if admin_items else "Critical messages and admin cleanup"
        recovery_label = (
            "Recovery / no-screen reset" if recovery_mode else "Reset and low-stim recovery"
        )

        if not has_category("deep_work"):
            add_block(primary_focus, "09:00", "10:30", "deep_work")
        if not has_category("movement"):
            add_block(movement_label, "10:45", "11:05", "movement")
        if not has_category("admin"):
            add_block(admin_label, "11:15", "11:35", "admin")
        if not has_category("recovery"):
            add_block(recovery_label, "11:45", "12:15", "recovery")

        if len(blocks) < 3:
            for extra in top_items:
                add_block(extra, "13:00", "13:30", self._infer_category(extra))
                if len(blocks) >= 3:
                    break
        return blocks

    def _ensure_actions(self, plan: DailyPlan) -> DailyPlan:
        existing = {action.action_id: action for action in plan.actions}
        rebuilt: list[PlanAction] = []
        for index, item in enumerate(plan.top_3, start=1):
            linked_block = self._match_block_for_action(plan.time_blocks, item, index)
            action_id = f"{plan.id}:action:{index}"
            prior = existing.get(action_id)
            rebuilt.append(
                PlanAction(
                    action_id=action_id,
                    label=item,
                    status=prior.status if prior else PlanActionStatus.PENDING,
                    source=prior.source if prior else "planner",
                    linked_block_id=linked_block.block_id if linked_block else (prior.linked_block_id if prior else None),
                )
            )
        plan.actions = rebuilt
        return plan

    def _match_block_for_action(
        self,
        blocks: list[TimeBlock],
        label: str,
        ordinal: int,
    ) -> TimeBlock | None:
        category = self._infer_category(label)
        for block in blocks:
            if block.category == category:
                return block
        if ordinal - 1 < len(blocks):
            return blocks[ordinal - 1]
        return blocks[0] if blocks else None

    def _replace_top_item(self, plan: DailyPlan, label: str) -> None:
        if label in plan.top_3:
            return
        if not plan.top_3:
            plan.top_3 = [label]
            return
        plan.top_3[0] = label

    def _replace_action_with_parts(self, items: list[str], original: str, parts: list[str]) -> list[str]:
        if not items:
            return parts[:3]
        replaced: list[str] = []
        inserted = False
        for item in items:
            if item == original and not inserted:
                replaced.extend(parts[:2])
                inserted = True
            else:
                replaced.append(item)
        if not inserted:
            replaced = parts[:2] + replaced
        deduped: list[str] = []
        for item in replaced:
            if item not in deduped:
                deduped.append(item)
        return deduped[:3]

    def _split_time_blocks(
        self,
        blocks: list[TimeBlock],
        linked_block_id: str | None,
        parts: list[str],
    ) -> list[TimeBlock]:
        if not linked_block_id:
            return blocks
        split_blocks: list[TimeBlock] = []
        for block in blocks:
            if block.block_id != linked_block_id:
                split_blocks.append(block)
                continue
            if len(parts) < 2:
                split_blocks.append(block.model_copy(update={"label": parts[0]}))
                continue
            midpoint = self._midpoint_time(block.start, block.end)
            if midpoint is None:
                split_blocks.append(block.model_copy(update={"label": parts[0]}))
                split_blocks.append(
                    TimeBlock(
                        label=parts[1],
                        start=block.end,
                        end=block.end,
                        category=block.category,
                    )
                )
                continue
            split_blocks.append(
                block.model_copy(update={"label": parts[0], "end": midpoint})
            )
            split_blocks.append(
                TimeBlock(
                    label=parts[1],
                    start=midpoint,
                    end=block.end,
                    category=block.category,
                )
            )
        return split_blocks

    def _shorten_block(self, block: TimeBlock, delta_minutes: int) -> TimeBlock:
        end_minutes = self._to_minutes(block.end)
        start_minutes = self._to_minutes(block.start)
        if end_minutes is None or start_minutes is None:
            return block.model_copy(update={"label": f"Shortened: {block.label}"})
        new_end = max(start_minutes + 15, end_minutes - delta_minutes)
        return block.model_copy(update={"end": self._from_minutes(new_end)})

    def _midpoint_time(self, start: str, end: str) -> str | None:
        start_minutes = self._to_minutes(start)
        end_minutes = self._to_minutes(end)
        if start_minutes is None or end_minutes is None or end_minutes <= start_minutes:
            return None
        return self._from_minutes(start_minutes + ((end_minutes - start_minutes) // 2))

    def _apply_move_to_tomorrow(self, label: str) -> DailyPlan:
        target_date = date.today() + timedelta(days=1)
        plan_id = f"daily/{target_date.isoformat()}"
        existing = self.store.get_daily_plan(plan_id)
        if existing is None:
            generated = self.generate_plan_result(target_date=target_date)
            if not generated.ok or generated.plan is None:
                raise PlannerContractError("Could not prepare tomorrow plan for move_tomorrow")
            plan = generated.plan.model_copy(deep=True)
        else:
            plan = existing.model_copy(deep=True)
        if label not in plan.top_3:
            plan.top_3 = [label] + [item for item in plan.top_3 if item != label]
            plan.top_3 = plan.top_3[:3]
        carry_note = f"Carry-over from previous day: {label}"
        if carry_note not in plan.admin_tasks:
            plan.admin_tasks.append(carry_note)
        return self._ensure_actions(plan)

    def _action_label(self, plan: DailyPlan, action_id: str) -> str | None:
        for action in plan.actions:
            if action.action_id == action_id:
                return action.label
        return None

    def _derive_reschedule_label(self, raw_text: str, extraction: MemoryExtraction) -> str | None:
        for task in extraction.tasks:
            if task.status == TaskStatus.OPEN:
                return f"Вернуться к {task.title}"
        if self.GO_RE.search(raw_text):
            return "Вернуться к Go задаче"
        if "обои" in raw_text.lower():
            return "Закрыть главный фокус без перегруза"
        return None

    def _is_hard_constraint_label(self, label: str, hard_constraints: list[str]) -> bool:
        needle = label.lower().strip()
        for constraint in hard_constraints:
            hay = constraint.lower().strip()
            if not hay:
                continue
            if needle in hay or hay in needle:
                return True
        return False

    def _infer_mutation_energy(self, raw_text: str, energy_hint: int | None) -> int | None:
        if energy_hint is not None:
            return max(0, min(10, energy_hint))
        if self.FATIGUE_RE.search(raw_text):
            return 4
        return None

    def _require_existing_plan(self, plan_id: str) -> DailyPlan:
        plan = self.store.get_daily_plan(plan_id)
        if plan is None:
            raise PlannerContractError(f"Plan not found: {plan_id}")
        return plan

    @staticmethod
    def _normalize_energy(value: Any) -> int:
        if isinstance(value, int):
            return max(0, min(10, value))
        digits = re.findall(r"\d+", str(value))
        if not digits:
            raise PlannerContractError(f"Invalid energy_score: {value}")
        return max(0, min(10, int(digits[0])))

    @staticmethod
    def _normalize_bool(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        lowered = str(value).strip().lower()
        if lowered in {"true", "1", "yes", "да"}:
            return True
        if lowered in {"false", "0", "no", "нет"}:
            return False
        raise PlannerContractError(f"Invalid recovery_mode: {value}")

    def _normalize_string_list(self, value: Any, *, max_items: int | None = None) -> list[str]:
        if isinstance(value, list):
            items = [str(item).strip() for item in value if str(item).strip()]
        elif isinstance(value, str):
            splitters = "\n" if "\n" in value else ","
            items = [item.strip(" -") for item in value.split(splitters) if item.strip(" -")]
        elif value is None:
            items = []
        else:
            items = [str(value).strip()]
        return items[:max_items] if max_items else items

    @staticmethod
    def _infer_category(label: str) -> str:
        lowered = label.lower()
        if any(token in lowered for token in ("deep", "focus", "go", "code", "работ")):
            return "deep_work"
        if any(token in lowered for token in ("заряд", "walk", "stretch", "mobility", "movement", "зал", "прогул")):
            return "movement"
        if any(token in lowered for token in ("recover", "rest", "восстан", "отдых", "sleep", "сон")):
            return "recovery"
        if any(token in lowered for token in ("admin", "email", "review", "сообщ", "почт")):
            return "admin"
        return "general"

    @staticmethod
    def _to_minutes(value: str) -> int | None:
        match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
        if not match:
            return None
        return int(match.group(1)) * 60 + int(match.group(2))

    @staticmethod
    def _from_minutes(value: int) -> str:
        hours, minutes = divmod(max(0, value), 60)
        return f"{hours:02d}:{minutes:02d}"

    def _normalize_category(self, raw_category: str, label: str) -> str:
        category = raw_category.strip().lower().replace(" ", "_")
        if category in {"deep_work", "movement", "recovery", "admin", "general"}:
            return category
        return self._infer_category(f"{raw_category} {label}")
