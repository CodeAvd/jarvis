from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from jarvis.llm_router import LLMRouter
from jarvis.schemas import ConversationState, ConversationStateType, IntentType, PlanEditOperation, SuggestedActionType
from jarvis.safety_service import SafetyService


class RouterProbeGateway:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def is_available(self) -> bool:
        return True

    def complete_structured(self, **kwargs):
        self.calls.append(kwargs)
        response_model = kwargs["response_model"]
        if response_model.__name__ == "_RouterResponse":
            return response_model(
                primary_intent=IntentType.JOURNAL_ENTRY,
                secondary_intents=[],
                suggested_actions=[SuggestedActionType.JOURNAL_ONLY],
                confidence=0.7,
                requires_confirmation=False,
                time_refs=[],
                entity_hints=[],
            )
        return response_model(
            operation=PlanEditOperation.SHORTEN,
            target_action_id="daily/2026-03-07:action:1",
            duration_delta_minutes=30,
            replacement_label="Focus",
            requires_confirmation=False,
            rationale="ok",
        )


def test_safety_service_flags_emergency():
    service = SafetyService()
    event = service.analyze("Мне очень плохо, я хочу покончить с собой", local_excerpt_ref="telegram:1")
    assert event is not None
    assert event.severity.value in {"critical", "high"}


def test_router_uses_fsm_numeric_energy(gateway, redactor):
    router = LLMRouter(gateway, redactor)
    state = ConversationState(
        chat_id="1",
        state_type=ConversationStateType.AWAITING_ENERGY,
        expected_field="energy_score",
    )
    decision = router.route("7", state)

    assert decision.primary_intent == IntentType.METRIC_UPDATE
    assert "energy_score" in decision.entity_hints


def test_router_marks_schedule_update_and_journal(gateway, redactor):
    router = LLMRouter(gateway, redactor)
    decision = router.route("Блин, я так устал после ремонта, забил на гошку, давай завтра перенесем")

    assert decision.primary_intent == IntentType.SCHEDULE_UPDATE
    assert IntentType.JOURNAL_ENTRY in decision.secondary_intents
    assert SuggestedActionType.UPDATE_TOMORROW_PLAN in decision.suggested_actions
    assert SuggestedActionType.APPEND_REVIEW_CONTEXT in decision.suggested_actions


def test_free_text_mutates_tomorrow_plan(orchestrator, store):
    response = orchestrator.handle_text(
        "free-text-1",
        "Блин, я так устал сегодня клеить обои, забил на гошку, давай завтра перенесем",
    )

    assert response.kind == "capture"
    tomorrow = date.today() + timedelta(days=1)
    plan = store.get_daily_plan(f"daily/{tomorrow.isoformat()}")
    assert plan is not None
    assert plan.recovery_mode is True
    assert any("Go" in item or "go" in item.lower() for item in plan.top_3)


def test_router_builds_plan_edit_from_modify_context(gateway, redactor):
    router = LLMRouter(gateway, redactor)

    decision = router.route_plan_edit(
        "сократи на 30 минут",
        {
            "operation": PlanEditOperation.SHORTEN,
            "action_id": "daily/2026-03-07:action:1",
            "action_label": "Go Sprint",
        },
    )

    assert decision.operation == PlanEditOperation.SHORTEN
    assert decision.duration_delta_minutes == 30
    assert decision.requires_confirmation is False


def test_help_like_query_routes_to_general_query(gateway, redactor):
    router = LLMRouter(gateway, redactor)

    decision = router.route("привет, что умеешь?")

    assert decision.primary_intent == IntentType.GENERAL_QUERY
    assert "general_help_query" in decision.entity_hints


def test_productive_signal_beats_help_like_opening(gateway, redactor):
    router = LLMRouter(gateway, redactor)

    decision = router.route("привет, давай завтра перенесем Go")

    assert decision.primary_intent == IntentType.SCHEDULE_UPDATE


def test_router_redacts_llm_fallback_text_before_cloud_call(settings, redactor):
    router = LLMRouter(RouterProbeGateway(), redactor)

    router.route("мой email foo@example.com и путь /Users/grisaavdeev/private")

    user_message = router.gateway.calls[0]["messages"][1]["content"]
    assert "<EMAIL>" in user_message
    assert "<LOCAL_PATH>" in user_message
    assert "foo@example.com" not in user_message


def test_router_redacts_plan_edit_context_before_cloud_call(redactor):
    gateway = RouterProbeGateway()
    router = LLMRouter(gateway, redactor)

    router.route_plan_edit(
        "сократи блок, мой номер +79991234567",
        {
            "operation": PlanEditOperation.SHORTEN,
            "action_id": "daily/2026-03-07:action:1",
            "action_label": "Call /Users/grisaavdeev/client",
        },
    )

    user_message = gateway.calls[0]["messages"][1]["content"]
    assert "<PHONE>" in user_message
    assert "<LOCAL_PATH>" in user_message
    assert "+79991234567" not in user_message
