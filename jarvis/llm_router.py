from __future__ import annotations

import re

from pydantic import BaseModel, Field

from .llm_gateway import LLMGateway
from .schemas import (
    ConversationState,
    ConversationStateType,
    IntentDecision,
    IntentType,
    SuggestedActionType,
)


class _RouterResponse(BaseModel):
    primary_intent: IntentType
    secondary_intents: list[IntentType] = Field(default_factory=list)
    suggested_actions: list[SuggestedActionType] = Field(default_factory=list)
    confidence: float = 0.8
    requires_confirmation: bool = False
    time_refs: list[str] = Field(default_factory=list)
    entity_hints: list[str] = Field(default_factory=list)


class LLMRouter:
    SCHEDULE_RE = re.compile(r"\b(сегодня|завтра|распис|schedule|calendar|meeting|в\s+\d{1,2}[:.]\d{2})\b", re.IGNORECASE)
    HABIT_RE = re.compile(r"\b(зарядк|gym|зал|алког|hookah|никотин|привычк|сон)\b", re.IGNORECASE)
    METRIC_RE = re.compile(r"\b(\d{1,2})(?:/10|ч(?:ас|аса|асов)?|kg|кг)?\b", re.IGNORECASE)
    YES_NO_RE = re.compile(r"^(да|нет|yes|no|ага|неа)$", re.IGNORECASE)
    FATIGUE_RE = re.compile(r"\b(устал|устала|разбит|не вывез|без сил|измотан|перегор)\b", re.IGNORECASE)
    RESCHEDULE_RE = re.compile(r"\b(перенес|перенести|перенесем|давай завтра|завтра сделаю|забил)\b", re.IGNORECASE)
    JOURNAL_RE = re.compile(r"\b(чувств|эмоц|устал|рад|трев|бесит|блин|капец|ремонт|обои)\b", re.IGNORECASE)

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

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
        if self.JOURNAL_RE.search(text):
            return IntentDecision(
                primary_intent=IntentType.JOURNAL_ENTRY,
                suggested_actions=[SuggestedActionType.JOURNAL_ONLY],
                confidence=0.72,
            )
        return None

    def _llm_route(self, text: str) -> IntentDecision:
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
                {"role": "user", "content": text},
            ],
            response_model=_RouterResponse,
            model_alias="router_model",
            metadata={"service": "router"},
        )
        return IntentDecision.model_validate(response.model_dump())
