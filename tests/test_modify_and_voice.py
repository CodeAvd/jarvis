from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path


def test_modify_happy_path_updates_sqlite_and_note(orchestrator, store):
    plan_response = orchestrator.handle_text("modify-1", "/plan")
    assert plan_response.plan is not None
    action = plan_response.plan.actions[0]

    start = orchestrator.handle_callback("modify-1", f"plan:modify:{action.action_id}", message_id=42)
    assert start.kind == "modify_choice"

    choose = orchestrator.handle_callback("modify-1", "modify:choice:shorten")
    assert choose.kind == "modify_prompt"

    proposal = orchestrator.handle_text("modify-1", "сократи на 30 минут")
    assert proposal.kind == "modify_proposal"

    applied = orchestrator.handle_callback("modify-1", "modify:apply")
    assert applied.kind == "plan"
    assert applied.plan is not None
    persisted = store.get_daily_plan(plan_response.note_id or "")
    assert persisted is not None
    assert any("Shortened block" in item for item in persisted.admin_tasks)
    note_path = orchestrator.sync.settings.obsidian_vault_path / orchestrator.sync.relative_path_for_note(persisted)
    assert note_path.exists()
    assert "Shortened block" in note_path.read_text(encoding="utf-8")


def test_modify_cancel_path_does_not_mutate_plan(orchestrator, store):
    plan_response = orchestrator.handle_text("modify-2", "/plan")
    assert plan_response.plan is not None
    before = store.get_daily_plan(plan_response.note_id or "")
    assert before is not None

    orchestrator.handle_callback("modify-2", f"plan:modify:{plan_response.plan.actions[0].action_id}")
    cancelled = orchestrator.handle_callback("modify-2", "modify:cancel")
    assert cancelled.kind == "modify_cancelled"

    after = store.get_daily_plan(plan_response.note_id or "")
    assert after is not None
    assert after.model_dump(mode="python") == before.model_dump(mode="python")


def test_modify_retry_path_asks_once_then_requires_retry(orchestrator):
    plan_response = orchestrator.handle_text("modify-3", "/plan")
    assert plan_response.plan is not None
    action = plan_response.plan.actions[0]

    orchestrator.handle_callback("modify-3", f"plan:modify:{action.action_id}")
    orchestrator.handle_callback("modify-3", "modify:choice:shorten")

    first = orchestrator.handle_text("modify-3", "сделай поменьше")
    assert first.kind == "modify_prompt"

    second = orchestrator.handle_text("modify-3", "ещё меньше")
    assert second.kind == "modify_retry"


def test_voice_disabled_path_returns_controlled_message(orchestrator, settings):
    response = orchestrator.handle_voice(
        "voice-1",
        transcript=None,
        raw_ref=str(settings.audio_dir / "inbox" / "x.ogg"),
        error="voice_feature_disabled",
    )

    assert response.kind == "voice_error"
    assert "текстом" in response.text.lower()


def test_capture_note_persists_telegram_provenance(orchestrator, store):
    response = orchestrator.handle_text(
        "capture-chat",
        "запомни это как заметку",
        source_user_id="123456",
        source_message_id=88,
    )

    assert response.kind == "capture"
    note = store.list_capture_notes()[0]
    assert note.raw_ref == "telegram:chat:capture-chat:message:88"
    assert note.source_chat_id == "capture-chat"
    assert note.source_user_id == "123456"
    assert note.source_message_id == 88


def test_voice_capture_persists_audio_ref_and_telegram_ids(orchestrator, store, settings):
    response = orchestrator.handle_voice(
        "voice-chat",
        transcript="запомни это как голосовую заметку",
        raw_ref=str(settings.audio_dir / "inbox" / "voice.ogg"),
        source_user_id="555",
        source_message_id=17,
    )

    assert response.kind == "capture"
    note = store.list_capture_notes()[0]
    assert Path(note.raw_ref).name == "voice.ogg"
    assert note.source_chat_id == "voice-chat"
    assert note.source_user_id == "555"
    assert note.source_message_id == 17


def test_modify_hard_constraint_path_returns_proposal_only(orchestrator, store):
    plan_response = orchestrator.handle_text("modify-locked", "/plan")
    assert plan_response.plan is not None
    locked = plan_response.plan.model_copy(deep=True)
    locked.time_blocks[0].locked = True
    locked.actions[0].linked_block_id = locked.time_blocks[0].block_id
    store.save_daily_plan(locked)
    orchestrator.sync.upsert_note(locked)

    orchestrator.handle_callback("modify-locked", f"plan:modify:{locked.actions[0].action_id}")
    orchestrator.handle_callback("modify-locked", "modify:choice:remove")
    proposal = orchestrator.handle_text("modify-locked", "убери")

    assert proposal.kind == "modify_proposal"
    assert proposal.payload == {"blocked": True}


def test_move_tomorrow_apply_updates_follow_up_plan(orchestrator, store):
    plan_response = orchestrator.handle_text("modify-4", "/plan")
    assert plan_response.plan is not None
    action = plan_response.plan.actions[0]

    orchestrator.handle_callback("modify-4", f"plan:modify:{action.action_id}")
    orchestrator.handle_callback("modify-4", "modify:choice:move_tomorrow")
    proposal = orchestrator.handle_text("modify-4", "перенеси на завтра")
    assert proposal.kind == "modify_proposal"

    orchestrator.handle_callback("modify-4", "modify:apply")
    tomorrow = store.get_daily_plan(f"daily/{(date.today() + timedelta(days=1)).isoformat()}")
    assert tomorrow is not None
    assert tomorrow.top_3
