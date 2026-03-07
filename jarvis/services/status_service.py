from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import Settings
from ..db_sqlite import SQLiteStore
from ..memory_vector import MemoryVectorStore


class StatusService:
    def __init__(
        self,
        *,
        settings: Settings,
        store: SQLiteStore,
        vector_store: MemoryVectorStore,
    ) -> None:
        self.settings = settings
        self.store = store
        self.vector_store = vector_store

    def snapshot(self) -> dict[str, object]:
        today = datetime.now(ZoneInfo(self.settings.timezone)).date()
        usage_events = [
            event
            for event in self.store.list_usage_events()
            if event.created_at.astimezone(ZoneInfo(self.settings.timezone)).date() == today
        ]
        prompt_tokens = sum(event.prompt_tokens for event in usage_events)
        completion_tokens = sum(event.completion_tokens for event in usage_events)
        total_tokens = sum(event.total_tokens for event in usage_events)
        estimated_cost_usd = round(sum(event.estimated_cost_usd for event in usage_events), 8)
        scanner_sync = self.store.get_sync_state("scanner:last_run")
        scanner_status = scanner_sync.value if scanner_sync else {"status": "not_started", "mode": "none"}

        return {
            "bot": "configured" if self.settings.telegram_bot_token else "missing_token",
            "sqlite": "ok" if self.settings.sqlite_path.exists() else "missing",
            "chroma": "ok" if self.settings.chroma_path.exists() else "missing",
            "scanner": scanner_status,
            "counts": {
                "profile_facts": len(self.store.list_profile_facts()),
                "capture_notes": len(self.store.list_capture_notes()),
                "review_notes": len(self.store.list_review_notes()),
                "weekly_review_notes": len(self.store.list_weekly_review_notes()),
                "manifests": len(self.store.list_manifests()),
                "vector_items": self.vector_store.count(),
            },
            "usage_today": {
                "events": len(usage_events),
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "estimated_cost_usd": estimated_cost_usd,
            },
            "latest_errors": {
                "planner": self._read_last_json_line(self.settings.logs_dir / "planner_failures.jsonl"),
                "router": self._read_last_json_line(self.settings.logs_dir / "llm_errors.jsonl", service_prefix="router"),
                "review": self._read_last_json_line(self.settings.logs_dir / "llm_errors.jsonl", service_prefix="review"),
            },
        }

    @staticmethod
    def _read_last_json_line(path: Path, service_prefix: str | None = None) -> dict[str, object] | None:
        if not path.exists():
            return None
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for line in reversed(lines):
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if service_prefix and not str(payload.get("metadata", {}).get("service", "")).startswith(service_prefix):
                continue
            return payload
        return None
