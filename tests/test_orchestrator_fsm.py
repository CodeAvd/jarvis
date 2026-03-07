from __future__ import annotations

from datetime import date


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
