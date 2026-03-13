from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field

from .llm_gateway import LLMGateway
from .schemas import (
    ConversationState,
    ConversationStateType,
    IntentDecision,
    IntentType,
    PlanEditDecision,
    PlanEditOperation,
    SuggestedActionType,
)
from .utils.redaction import Redactor


class _RouterResponse(BaseModel):
    primary_intent: IntentType
    secondary_intents: list[IntentType] = Field(default_factory=list)
    suggested_actions: list[SuggestedActionType] = Field(default_factory=list)
    confidence: float = 0.8
    requires_confirmation: bool = False
    time_refs: list[str] = Field(default_factory=list)
    entity_hints: list[str] = Field(default_factory=list)


class _PlanEditResponse(BaseModel):
    operation: PlanEditOperation
    target_action_id: str
    target_date: str | None = None
    duration_delta_minutes: int | None = None
    split_parts: list[str] = Field(default_factory=list)
    replacement_label: str | None = None
    requires_confirmation: bool = False
    rationale: str = ""


class LLMRouter:
    LOG_RE = re.compile(r"\b(запомни|сохрани это|save this|remember this|запиши это|залогируй)\b", re.IGNORECASE)
    SCHEDULE_RE = re.compile(r"\b(сегодня|завтра|распис|schedule|calendar|meeting|в\s+\d{1,2}[:.]\d{2})\b", re.IGNORECASE)
    HABIT_RE = re.compile(r"\b(зарядк|gym|зал|алког|hookah|никотин|привычк|сон)\b", re.IGNORECASE)
    METRIC_RE = re.compile(r"\b(\d{1,2})(?:/10|ч(?:ас|аса|асов)?|kg|кг)?\b", re.IGNORECASE)
    YES_NO_RE = re.compile(r"^(да|нет|yes|no|ага|неа)$", re.IGNORECASE)
    FATIGUE_RE = re.compile(r"\b(устал|устала|разбит|не вывез|без сил|измотан|перегор)\b", re.IGNORECASE)
    RESCHEDULE_RE = re.compile(r"\b(перенес|перенести|перенесем|давай завтра|завтра сделаю|забил)\b", re.IGNORECASE)
    JOURNAL_RE = re.compile(r"\b(чувств|эмоц|устал|рад|трев|бесит|блин|капец|ремонт|обои)\b", re.IGNORECASE)
    GREETING_RE = re.compile(r"\b(привет|хай|hello|hi|hey|здравствуй|здравствуйте)\b", re.IGNORECASE)
    HELP_QUERY_RE = re.compile(
        r"\b(что умеешь|чем можешь помочь|как пользоваться|какие команды|help|помощь|что ты умеешь|что можешь|что делаешь)\b",
        re.IGNORECASE,
    )
    PRESENCE_RE = re.compile(r"\b(ты тут|ты на месте|ты здесь|are you there)\b", re.IGNORECASE)
    MINUTES_RE = re.compile(r"(\d{1,3})\s*(мин(?:ут|ута|уты)?|minute|min)\b", re.IGNORECASE)
    SPLIT_RE = re.compile(r"\b(на|into)\s*(\d)\s*(част|parts?)\b", re.IGNORECASE)
    QUOTED_PARTS_RE = re.compile(r"\"([^\"]+)\"|'([^']+)'")

    def __init__(self, gateway: LLMGateway, redactor: Redactor) -> None:
        self.gateway = gateway
        self.redactor = redactor

    def route(self, text: str, state: ConversationState | None = None) -> IntentDecision:
        deterministic = self._deterministic_route(text, state)
        if deterministic:
            return deterministic
        if self.gateway.is_available():
            try:
                return self._llm_route(text)
            except Exception:
                return IntentDecision(
                    primary_intent=IntentType.JOURNAL_ENTRY,
                    suggested_actions=[SuggestedActionType.JOURNAL_ONLY],
                    confidence=0.5,
                )
        return IntentDecision(
            primary_intent=IntentType.JOURNAL_ENTRY,
            suggested_actions=[SuggestedActionType.JOURNAL_ONLY],
            confidence=0.55,
        )

    def route_plan_edit(self, text: str, context: dict[str, object]) -> PlanEditDecision:
        deterministic = self._deterministic_plan_edit(text, context)
        if deterministic and not deterministic.requires_confirmation:
            return deterministic
        if self.gateway.is_available():
            try:
                return self._llm_plan_edit(text, context)
            except Exception:
                if deterministic:
                    return deterministic
        if deterministic:
            return deterministic
        return PlanEditDecision(
            operation=PlanEditOperation(context.get("operation", PlanEditOperation.SHORTEN)),
            target_action_id=str(context.get("action_id", "")),
            requires_confirmation=True,
            rationale="Нужна одна короткая уточняющая фраза, чтобы собрать правку без догадок.",
        )

    def _deterministic_route(
        self,
        text: str,
        state: ConversationState | None,
    ) -> IntentDecision | None:
        stripped = text.strip()
        if stripped.startswith("/"):
            return IntentDecision(primary_intent=IntentType.COMMAND, confidence=1.0)
        if state and state.state_type == ConversationStateType.AWAITING_ENERGY and stripped.isdigit():
            return IntentDecision(
                primary_intent=IntentType.METRIC_UPDATE,
                confidence=0.99,
                entity_hints=["energy_score"],
            )
        if state and state.state_type == ConversationStateType.AWAITING_CONFIRMATION and self.YES_NO_RE.match(stripped):
            return IntentDecision(
                primary_intent=IntentType.PROFILE_UPDATE,
                confidence=0.95,
                entity_hints=["confirmation"],
            )
        if self.LOG_RE.search(text):
            return IntentDecision(
                primary_intent=IntentType.JOURNAL_ENTRY,
                suggested_actions=[SuggestedActionType.JOURNAL_ONLY],
                confidence=0.9,
                entity_hints=["explicit_memory_request"],
            )
        if self.SCHEDULE_RE.search(text) and (self.RESCHEDULE_RE.search(text) or self.FATIGUE_RE.search(text)):
            return IntentDecision(
                primary_intent=IntentType.SCHEDULE_UPDATE,
                secondary_intents=[IntentType.JOURNAL_ENTRY] if self.JOURNAL_RE.search(text) else [],
                suggested_actions=[
                    SuggestedActionType.UPDATE_TOMORROW_PLAN,
                    SuggestedActionType.APPEND_REVIEW_CONTEXT,
                ],
                confidence=0.92,
                time_refs=["tomorrow"] if "завтра" in text.lower() else [],
            )
        if self.HABIT_RE.search(text):
            secondary = [IntentType.JOURNAL_ENTRY] if self.JOURNAL_RE.search(text) else []
            return IntentDecision(
                primary_intent=IntentType.HABIT_LOG,
                secondary_intents=secondary,
                suggested_actions=[SuggestedActionType.UPDATE_HABIT_STATE],
                confidence=0.85,
            )
        if self.METRIC_RE.fullmatch(stripped):
            return IntentDecision(primary_intent=IntentType.METRIC_UPDATE, confidence=0.8)
        if self.SCHEDULE_RE.search(text):
            return IntentDecision(
                primary_intent=IntentType.SCHEDULE_UPDATE,
                secondary_intents=[IntentType.JOURNAL_ENTRY] if self.JOURNAL_RE.search(text) else [],
                suggested_actions=[SuggestedActionType.APPEND_REVIEW_CONTEXT],
                confidence=0.82,
            )
        if self._is_general_help_query(text):
            return IntentDecision(
                primary_intent=IntentType.GENERAL_QUERY,
                confidence=0.95,
                entity_hints=["general_help_query"],
            )
        if self.JOURNAL_RE.search(text):
            return IntentDecision(
                primary_intent=IntentType.JOURNAL_ENTRY,
                suggested_actions=[SuggestedActionType.JOURNAL_ONLY],
                confidence=0.72,
            )
        return None

    def _is_general_help_query(self, text: str) -> bool:
        lowered = text.strip().lower()
        if not lowered:
            return False
        if lowered in {"что", "что?", "чё", "чё?", "help", "помощь"}:
            return True
        if self.HELP_QUERY_RE.search(lowered) or self.PRESENCE_RE.search(lowered):
            return True
        if self.GREETING_RE.search(lowered):
            cleaned = re.sub(r"[!?,.]", " ", lowered)
            tokens = [token for token in cleaned.split() if token]
            if len(tokens) <= 4:
                return True
        return False

    def _deterministic_plan_edit(self, text: str, context: dict[str, object]) -> PlanEditDecision | None:
        raw_operation = context.get("operation")
        if not raw_operation:
            return None
        operation = raw_operation if isinstance(raw_operation, PlanEditOperation) else PlanEditOperation(str(raw_operation))
        action_id = str(context.get("action_id", ""))
        label = str(context.get("action_label", "")).strip()
        stripped = text.strip()
        replacement_label = label

        if operation == PlanEditOperation.MOVE_TOMORROW:
            if stripped and stripped.lower() not in {"завтра", "перенеси", "перенести"}:
                replacement_label = stripped[:120]
            return PlanEditDecision(
                operation=operation,
                target_action_id=action_id,
                target_date=(date.today() + timedelta(days=1)).isoformat(),
                replacement_label=replacement_label,
                rationale="Перенос на завтра подготовлен.",
            )

        if operation == PlanEditOperation.REMOVE:
            return PlanEditDecision(
                operation=operation,
                target_action_id=action_id,
                replacement_label=label,
                rationale="Задача будет убрана из активного плана.",
            )

        if operation == PlanEditOperation.SHORTEN:
            duration = self._extract_minutes(stripped)
            if duration is None:
                return PlanEditDecision(
                    operation=operation,
                    target_action_id=action_id,
                    replacement_label=label,
                    requires_confirmation=True,
                    rationale="Укажи, на сколько минут сократить блок. Например: 30 минут.",
                )
            if stripped and not stripped.isdigit():
                replacement_label = stripped[:120]
            return PlanEditDecision(
                operation=operation,
                target_action_id=action_id,
                duration_delta_minutes=duration,
                replacement_label=replacement_label,
                rationale=f"Блок будет сокращён на {duration} минут.",
            )

        if operation == PlanEditOperation.SPLIT:
            split_parts = self._extract_split_parts(stripped, fallback_label=label)
            if not split_parts:
                return PlanEditDecision(
                    operation=operation,
                    target_action_id=action_id,
                    requires_confirmation=True,
                    rationale="Напиши, как разбить задачу. Например: «подготовка, реализация».",
                )
            return PlanEditDecision(
                operation=operation,
                target_action_id=action_id,
                split_parts=split_parts,
                replacement_label=split_parts[0],
                rationale="Задача будет разбита на части.",
            )
        return None

    def _llm_route(self, text: str) -> IntentDecision:
        redacted_text = self.redactor.redact_for_cloud(text).redacted_text
        response = self.gateway.complete_structured(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Classify the user's message into one primary intent and optional secondary intents. "
                        "Also choose suggested_actions from the allowed enum. "
                        "Prefer JOURNAL_ENTRY unless the message clearly changes schedule, metrics, habits, profile, or is emergency."
                    ),
                },
                {"role": "user", "content": redacted_text},
            ],
            response_model=_RouterResponse,
            model_alias="router_model",
            metadata={"service": "router"},
        )
        return IntentDecision.model_validate(response.model_dump())

    def _llm_plan_edit(self, text: str, context: dict[str, object]) -> PlanEditDecision:
        redacted_text = self.redactor.redact_for_cloud(text).redacted_text
        redacted_context = self._redact_context(context)
        response = self.gateway.complete_structured(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Parse a plan-edit request for one already-selected operation. "
                        "Allowed operations: move_tomorrow, shorten, split, remove. "
                        "Return requires_confirmation=true only when the text is too ambiguous to safely propose a diff."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Context: {redacted_context}\n"
                        f"User edit request: {redacted_text}"
                    ),
                },
            ],
            response_model=_PlanEditResponse,
            model_alias="router_model",
            metadata={"service": "router_plan_edit"},
        )
        payload = response.model_dump()
        payload["target_action_id"] = payload.get("target_action_id") or str(context.get("action_id", ""))
        if not payload.get("target_date") and payload["operation"] == PlanEditOperation.MOVE_TOMORROW:
            payload["target_date"] = (date.today() + timedelta(days=1)).isoformat()
        return PlanEditDecision.model_validate(payload)

    def _extract_minutes(self, text: str) -> int | None:
        if not text:
            return None
        match = self.MINUTES_RE.search(text)
        if match:
            return max(10, min(180, int(match.group(1))))
        if "полчас" in text.lower():
            return 30
        if "час" in text.lower():
            return 60
        return None

    def _extract_split_parts(self, text: str, *, fallback_label: str) -> list[str]:
        quoted = [item[0] or item[1] for item in self.QUOTED_PARTS_RE.findall(text)]
        if len(quoted) >= 2:
            return quoted[:3]
        explicit = [item.strip(" -") for item in re.split(r"[,;/]| и ", text) if item.strip(" -")]
        explicit = [item for item in explicit if item.lower() not in {"разбить", "на", "части", "split"}]
        if len(explicit) >= 2:
            return explicit[:3]
        match = self.SPLIT_RE.search(text)
        if match:
            count = max(2, min(3, int(match.group(2))))
            return [f"{fallback_label} — part {index}" for index in range(1, count + 1)]
        if text.strip():
            return [f"{fallback_label} — part 1", f"{text.strip()}"]
        return []

    def _redact_context(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redactor.redact_for_cloud(value).redacted_text
        if isinstance(value, dict):
            return {str(key): self._redact_context(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._redact_context(item) for item in value]
        return value
