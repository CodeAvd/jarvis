from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta

from jarvis.schemas import ReviewNote, UsageEvent


def test_weekly_creates_note(orchestrator, store):
    start = date.today() - timedelta(days=6)
    for offset in range(7):
        note_date = start + timedelta(days=offset)
        store.save_review_note(
            ReviewNote(
                id=f"review/test-{offset}",
                source="telegram",
                review_date=note_date.isoformat(),
                wins=["делал зарядку"],
                blockers=["устал после ремонта"],
                carry_over=["Go task"],
                tomorrow_adjustment="Сделать день легче",
            )
        )

    response = orchestrator.handle_text("weekly-1", "/weekly")

    assert response.kind == "weekly"
    weekly_notes = store.list_weekly_review_notes()
    assert weekly_notes
    assert len(weekly_notes[0].hypotheses) == 3
    assert weekly_notes[0].linked_days
    note_path = orchestrator.sync.settings.obsidian_vault_path / orchestrator.sync.relative_path_for_note(weekly_notes[0])
    assert note_path.exists()
    assert "[[" in note_path.read_text(encoding="utf-8")

def test_health_reports_usage_snapshot(orchestrator, store):
    store.save_usage_event(
        UsageEvent(
            service="planner",
            model="openrouter/google/gemini-3.1-flash-lite-preview",
            prompt_tokens=100,
            completion_tokens=25,
            total_tokens=125,
            estimated_cost_usd=0.00125,
        )
    )

    response = orchestrator.handle_text("health-1", "/health")

    assert response.kind == "health"
    assert response.parse_mode == "MarkdownV2"
    assert "100 prompt" in response.text
    assert "$0\\.00125" in response.text


def test_health_maintenance_creates_backup_and_updates_sync(orchestrator, settings):
    old_log = settings.logs_dir / "old.jsonl"
    old_log.write_text('{"event":"old"}\n', encoding="utf-8")
    old_ts = datetime.now(UTC).timestamp() - (30 * 24 * 60 * 60)
    os.utime(old_log, (old_ts, old_ts))

    retry_entry = settings.retry_queue_path
    retry_entry.write_text('{"queued_at": 1.0, "payload":"old"}\n', encoding="utf-8")

    confirm = orchestrator.handle_callback("health-2", "health:maintenance")
    assert confirm.kind == "health_maintenance_confirm"

    response = orchestrator.handle_callback("health-2", "health:maintenance:confirm")
    assert response.kind == "health"
    backups = list(settings.backups_dir.glob("maintenance-*.db"))
    assert backups
    assert not old_log.exists()
    assert not retry_entry.exists()
    maintenance = orchestrator.store.get_sync_state("maintenance:last_run")
    assert maintenance is not None
