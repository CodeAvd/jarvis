from __future__ import annotations

from datetime import date

from jarvis.schemas import DailyPlan, TimeBlock


def test_orchestrator_energy_fsm(orchestrator, store):
    prompt = orchestrator.handle_text("1", "/checkin")
    assert prompt.kind == "prompt"

    response = orchestrator.handle_text("1", "7")
    assert response.kind == "plan"
    plan = store.get_daily_plan(response.note_id or "")
    assert plan is not None
    assert plan.energy_score == 7
    note_path = orchestrator.sync.settings.obsidian_vault_path / orchestrator.sync.relative_path_for_note(plan)
    assert note_path.exists()


def test_plan_and_checkin_use_same_persistence_path(orchestrator):
    direct = orchestrator.handle_text("2", "/plan")
    assert direct.kind == "plan"

    orchestrator.handle_text("3", "/checkin")
    from_checkin = orchestrator.handle_text("3", "6")
    assert from_checkin.kind == "plan"
    assert direct.note_id == f"daily/{date.today().isoformat()}"
    assert from_checkin.note_id == direct.note_id


def test_plan_reuses_explicit_energy_for_existing_daily_plan(orchestrator, store):
    orchestrator.handle_text("4", "/checkin")
    first = orchestrator.handle_text("4", "7")
    assert first.kind == "plan"

    second = orchestrator.handle_text("4", "/plan")
    assert second.kind == "plan"

    persisted = store.get_daily_plan(f"daily/{date.today().isoformat()}")
    assert persisted is not None
    assert persisted.energy_score == 7


def test_callback_done_is_idempotent_and_updates_note(orchestrator, store):
    response = orchestrator.handle_text("5", "/plan")
    assert response.plan is not None
    action_id = response.plan.actions[0].action_id

    first = orchestrator.handle_callback("5", f"plan:done:{action_id}")
    second = orchestrator.handle_callback("5", f"plan:done:{action_id}")

    assert first.kind == "plan"
    assert second.kind == "plan"
    plan = store.get_daily_plan(response.note_id or "")
    assert plan is not None
    done_actions = [action for action in plan.actions if action.status.value == "done"]
    assert len(done_actions) == 1
    note_path = orchestrator.sync.settings.obsidian_vault_path / orchestrator.sync.relative_path_for_note(plan)
    assert "[done]" in note_path.read_text(encoding="utf-8").lower()


def test_plan_rebuilds_actions_for_legacy_stored_plan(orchestrator, store):
    legacy = DailyPlan(
        id=f"daily/{date.today().isoformat()}",
        source="system",
        plan_date=date.today().isoformat(),
        top_3=["Legacy focus", "Admin", "Recovery"],
        time_blocks=[
            TimeBlock(label="Legacy focus", start="09:00", end="10:00", category="deep_work"),
            TimeBlock(label="Admin", start="10:15", end="10:45", category="admin"),
            TimeBlock(label="Recovery", start="11:00", end="11:20", category="recovery"),
        ],
        movement="Walk",
        admin_tasks=["Keep inbox small"],
        reflection_prompt="What worked?",
        why_this_plan="Legacy stored plan",
        actions=[],
    )
    store.save_daily_plan(legacy)

    response = orchestrator.handle_text("legacy-plan", "/plan")

    assert response.kind == "plan"
    assert response.plan is not None
    assert response.plan.actions


def test_greeting_returns_help_and_does_not_create_capture(orchestrator, store):
    response = orchestrator.handle_text("hello-user", "привет")

    assert response.kind == "help"
    assert "Jarvis" in response.text
    assert store.list_capture_notes() == []


def test_help_query_returns_help_and_does_not_create_capture(orchestrator, store):
    response = orchestrator.handle_text("hello-user", "что?")

    assert response.kind == "help"
    assert "/checkin" in response.text
    assert store.list_capture_notes() == []


def test_combined_help_query_returns_help_and_does_not_create_capture(orchestrator, store):
    response = orchestrator.handle_text("hello-user", "привет, что умеешь?")

    assert response.kind == "help"
    assert "/weekly" in response.text
    assert "Modify" in response.text
    assert store.list_capture_notes() == []


def test_presence_query_returns_help_and_does_not_create_capture(orchestrator, store):
    response = orchestrator.handle_text("hello-user", "Ты тут?")

    assert response.kind == "help"
    assert "/health" in response.text
    assert store.list_capture_notes() == []


def test_help_quick_action_routes_to_plan(orchestrator):
    response = orchestrator.handle_callback("help-user", "help:plan")

    assert response.kind == "plan"
    assert response.plan is not None


def test_help_quick_action_routes_to_checkin(orchestrator):
    response = orchestrator.handle_callback("help-user", "help:checkin")

    assert response.kind == "prompt"
    assert "энергию" in response.text


def test_help_quick_action_routes_to_health(orchestrator):
    response = orchestrator.handle_callback("help-user", "help:health")

    assert response.kind == "health"
    assert response.parse_mode == "MarkdownV2"


def test_help_logs_non_persistent_interaction(orchestrator):
    response = orchestrator.handle_text("help-logger", "привет, что умеешь?")

    assert response.kind == "help"
    assert "выключены" in response.text
    log_path = orchestrator.sync.settings.logs_dir / "non_persistent_interactions.jsonl"
    assert log_path.exists()
    assert "general_help_query" in log_path.read_text(encoding="utf-8")
