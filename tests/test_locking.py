from __future__ import annotations

import pytest

from jarvis.obsidian_sync import LockTimeoutError
from jarvis.schemas import DailyPlan


def test_lock_timeout_queues_retry(sync, settings):
    sync.settings.note_lock_timeout_seconds = 0.1
    plan = DailyPlan(
        id="daily/2026-03-08",
        source="system",
        plan_date="2026-03-08",
    )
    path = settings.obsidian_vault_path / sync.relative_path_for_note(plan)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.write_text("locked", encoding="utf-8")

    with pytest.raises(LockTimeoutError):
        sync.upsert_note(plan)

    assert settings.retry_queue_path.exists()
    assert "daily/2026-03-08" in settings.retry_queue_path.read_text(encoding="utf-8")
