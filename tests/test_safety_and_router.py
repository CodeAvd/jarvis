from __future__ import annotations

from datetime import date, timedelta

from jarvis.llm_router import LLMRouter
from jarvis.schemas import ConversationState, ConversationStateType, IntentType, PlanEditOperation, SuggestedActionType
from jarvis.safety_service import SafetyService


def test_safety_service_flags_emergency():
    service = SafetyService()
    event = service.analyze("Мне очень плохо, я хочу покончить с собой", local_excerpt_ref="telegram:1")
    assert event is not None
    assert event.severity.value in {"critical", "high"}


def test_router_uses_fsm_numeric_energy(gateway):
    router = LLMRouter(gateway)
    state = ConversationState(
        chat_id="1",
        state_type=ConversationStateType.AWAITING_ENERGY,
        expected_field="energy_score",
    )
    decision = router.route("7", state)

    assert decision.primary_intent == IntentType.METRIC_UPDATE
    assert "energy_score" in decision.entity_hints


def test_router_marks_schedule_update_and_journal(gateway):
    router = LLMRouter(gateway)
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


def test_router_builds_plan_edit_from_modify_context(gateway):
    router = LLMRouter(gateway)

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


def test_help_like_query_routes_to_general_query(gateway):
    router = LLMRouter(gateway)

    decision = router.route("привет, что умеешь?")

    assert decision.primary_intent == IntentType.GENERAL_QUERY
    assert "general_help_query" in decision.entity_hints


def test_productive_signal_beats_help_like_opening(gateway):
    router = LLMRouter(gateway)

    decision = router.route("привет, давай завтра перенесем Go")

    assert decision.primary_intent == IntentType.SCHEDULE_UPDATE
