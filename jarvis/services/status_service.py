from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import Settings
from ..db_sqlite import SQLiteStore
from ..memory_vector import MemoryVectorStore
from ..schemas import CaptureNote, DailyPlan, SyncState, UsageEvent


class StatusService:
    def __init__(
        self,
        *,
        settings: Settings,
        store: SQLiteStore,
        vector_store: MemoryVectorStore,
        started_at: datetime | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.vector_store = vector_store
        self.started_at = started_at or datetime.now(UTC)

    def snapshot(self) -> dict[str, object]:
        local_tz = ZoneInfo(self.settings.timezone)
        now = datetime.now(local_tz)
        today = now.date()
        usage_events = self.store.list_usage_events()
        usage_today = [event for event in usage_events if self._to_local_date(event, local_tz) == today]
        usage_week = [
            event
            for event in usage_events
            if now - event.created_at.astimezone(local_tz) <= timedelta(days=7)
        ]
        scanner_sync = self.store.get_sync_state("scanner:last_run")
        maintenance_sync = self.store.get_sync_state("maintenance:last_run")
        counts = self._counts()
        energy_score, recovery_mode = self._owner_battery()

        return {
            "brain_state": {
                **counts,
                "obsidian_note_count": self._count_obsidian_notes(),
                "scanner_status": (scanner_sync.value if scanner_sync else {}).get("status", "not_started"),
                "scanner_last_run": (scanner_sync.value if scanner_sync else {}).get("indexed_at")
                or (scanner_sync.value if scanner_sync else {}).get("finished_at"),
                "maintenance_last_run": maintenance_sync.value if maintenance_sync else None,
            },
            "token_economy": {
                "today": self._usage_totals(usage_today),
                "last_7_days": self._usage_totals(usage_week),
            },
            "owner_battery": {
                "energy_score": energy_score,
                "recovery_protocol": "active" if recovery_mode else "inactive",
            },
            "system": {
                "bot_status": "configured" if self.settings.telegram_bot_token else "missing_token",
                "sqlite_status": "ok" if self.settings.sqlite_path.exists() else "missing",
                "chroma_status": "ok" if self.settings.chroma_path.exists() else "missing",
                "uptime_seconds": int((datetime.now(UTC) - self.started_at).total_seconds()),
                "app_version": self._app_version(),
                "git_commit_short": self._git_commit_short(),
            },
            "latest_errors": {
                "planner": self._read_last_json_line(self.settings.logs_dir / "planner_failures.jsonl"),
                "router": self._read_last_json_line(self.settings.logs_dir / "llm_errors.jsonl", service_prefix="router"),
                "review": self._read_last_json_line(self.settings.logs_dir / "llm_errors.jsonl", service_prefix="review"),
            },
        }

    def run_maintenance(self) -> dict[str, object]:
        started_at = datetime.now(UTC)
        timestamp = started_at.strftime("%Y%m%d-%H%M%S")
        backup_path = self.settings.backups_dir / f"maintenance-{timestamp}.db"
        logs_deleted = self._prune_old_log_files(older_than_days=14)
        retry_pruned = self._prune_retry_queue(older_than_days=14)
        if self.settings.sqlite_path.exists():
            shutil.copy2(self.settings.sqlite_path, backup_path)
        summary = {
            "started_at": started_at.isoformat(),
            "backup_path": str(backup_path) if backup_path.exists() else None,
            "logs_deleted": logs_deleted,
            "retry_entries_pruned": retry_pruned,
        }
        self.store.save_sync_state(SyncState(key="maintenance:last_run", value=summary))
        return summary

    def _counts(self) -> dict[str, int]:
        return {
            "profile_facts": len(self.store.list_profile_facts()),
            "capture_notes": len(self.store.list_capture_notes()),
            "review_notes": len(self.store.list_review_notes()),
            "weekly_notes": len(self.store.list_weekly_review_notes()),
            "manifests": len(self.store.list_manifests()),
            "vector_items": self.vector_store.count(),
        }

    def _owner_battery(self) -> tuple[int | None, bool]:
        today_plan = self.store.get_daily_plan(f"daily/{datetime.now(ZoneInfo(self.settings.timezone)).date().isoformat()}")
        if today_plan is not None:
            return today_plan.energy_score, today_plan.recovery_mode
        for note in self.store.list_capture_notes():
            if note.energy_score is not None:
                return note.energy_score, note.energy_score <= 4
        return None, False

    def _count_obsidian_notes(self) -> int:
        if not self.settings.obsidian_namespace_path.exists():
            return 0
        return sum(1 for _ in self.settings.obsidian_namespace_path.rglob("*.md"))

    @staticmethod
    def _usage_totals(events: list[UsageEvent]) -> dict[str, float | int]:
        return {
            "events": len(events),
            "prompt_tokens": sum(event.prompt_tokens for event in events),
            "completion_tokens": sum(event.completion_tokens for event in events),
            "total_tokens": sum(event.total_tokens for event in events),
            "estimated_cost_usd": round(sum(event.estimated_cost_usd for event in events), 8),
        }

    @staticmethod
    def _to_local_date(event: UsageEvent, local_tz: ZoneInfo):
        return event.created_at.astimezone(local_tz).date()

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

    def _prune_old_log_files(self, *, older_than_days: int) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
        deleted = 0
        for path in self.settings.logs_dir.glob("*.jsonl"):
            modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
            if modified < cutoff:
                path.unlink(missing_ok=True)
                deleted += 1
        return deleted

    def _prune_retry_queue(self, *, older_than_days: int) -> int:
        path = self.settings.retry_queue_path
        if not path.exists():
            return 0
        cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
        kept: list[str] = []
        pruned = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                kept.append(line)
                continue
            queued_at = payload.get("queued_at")
            if queued_at is None:
                kept.append(line)
                continue
            queued_dt = datetime.fromtimestamp(float(queued_at), UTC)
            if queued_dt < cutoff:
                pruned += 1
                continue
            kept.append(line)
        if kept:
            path.write_text("\n".join(kept) + "\n", encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
        return pruned

    def _app_version(self) -> str:
        try:
            return version("jarvis-v1")
        except PackageNotFoundError:
            return "0.1.0-local"

    def _git_commit_short(self) -> str:
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=self.settings.repo_root,
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError):
            return "local-unversioned"
        return result.stdout.strip() or "local-unversioned"
