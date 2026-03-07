from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .config import Settings
from .db_sqlite import SQLiteStore
from .schemas import BaseNote, NoteType, SyncState
from .utils.jsonl import append_jsonl

ASSISTANT_SECTIONS = ("AI Summary", "AI Links", "Extracted Tasks")


class LockTimeoutError(RuntimeError):
    """Raised when a note cannot be locked within the configured timeout."""


@dataclass(slots=True)
class MarkdownDocument:
    path: Path
    frontmatter: dict[str, Any]
    body: str


class LockFile:
    def __init__(self, lock_path: Path, timeout_seconds: float) -> None:
        self.lock_path = lock_path
        self.timeout_seconds = timeout_seconds
        self.fd: int | None = None

    def __enter__(self) -> "LockFile":
        deadline = time.monotonic() + self.timeout_seconds
        while True:
            try:
                self.fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode())
                return self
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise LockTimeoutError(f"Could not acquire lock for {self.lock_path}")
                time.sleep(0.05)

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.fd is not None:
            os.close(self.fd)
        if self.lock_path.exists():
            self.lock_path.unlink()


class ObsidianSync:
    def __init__(self, settings: Settings, store: SQLiteStore) -> None:
        self.settings = settings
        self.store = store

    def relative_path_for_note(self, note: BaseNote) -> Path:
        namespace = Path(self.settings.vault_namespace)
        if note.type == NoteType.DAILY_PLAN:
            plan_date = getattr(note, "plan_date", note.id.replace("daily/", ""))
            return namespace / "Daily" / f"{plan_date}.md"
        if note.type == NoteType.CAPTURE_NOTE:
            return namespace / "Inbox" / f"{note.id.replace('/', '_')}.md"
        if note.type == NoteType.REVIEW_NOTE:
            review_date = getattr(note, "review_date", note.id.replace("review/", ""))
            return namespace / "Reviews" / f"{review_date}-{note.id.replace('/', '_')}.md"
        if note.type == NoteType.WEEKLY_REVIEW_NOTE:
            week_start = getattr(note, "week_start", note.id.replace("weekly/", ""))
            return namespace / "Weekly" / f"{week_start}-{note.id.replace('/', '_')}.md"
        if note.type == NoteType.PROFILE_FACT:
            category = self._slugify(getattr(note, "category", "general"))
            field_name = self._slugify(getattr(note, "field_name", note.id))
            return namespace / "Profile" / category / f"{field_name}.md"
        if note.type == NoteType.HABIT_RULE:
            habit_name = self._slugify(getattr(note, "habit_name", note.id))
            return namespace / "Rules" / f"{habit_name}.md"
        return namespace / "Inbox" / f"{note.id.replace('/', '_')}.md"

    def load_markdown(self, path: Path) -> MarkdownDocument:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if text.startswith("---\n"):
            _, frontmatter_text, body = text.split("---", 2)
            frontmatter = yaml.safe_load(frontmatter_text) or {}
            return MarkdownDocument(path=path, frontmatter=frontmatter, body=body.lstrip("\n"))
        return MarkdownDocument(path=path, frontmatter={}, body=text)

    def render_markdown(
        self,
        frontmatter: dict[str, Any],
        body: str,
        assistant_sections: dict[str, str] | None = None,
    ) -> str:
        payload = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
        merged_body = self._merge_assistant_sections(body, assistant_sections or {})
        return f"---\n{payload}\n---\n\n{merged_body.strip()}\n"

    def upsert_note(
        self,
        note: BaseNote,
        body: str | None = None,
        assistant_sections: dict[str, str] | None = None,
    ) -> Path:
        relative_path = self.relative_path_for_note(note)
        path = self.settings.obsidian_vault_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = path.with_suffix(path.suffix + ".lock")

        existing = self.load_markdown(path) if path.exists() else MarkdownDocument(path, {}, "")
        body_to_use = body if body is not None else existing.body or self._default_body(note)
        content = self.render_markdown(note.frontmatter(), body_to_use, assistant_sections)

        try:
            with LockFile(lock_path, self.settings.note_lock_timeout_seconds):
                if path.exists():
                    timestamp = int(time.time())
                    backup_path = self.settings.backups_dir / f"{path.stem}-{timestamp}.md"
                    shutil.copy2(path, backup_path)
                path.write_text(content, encoding="utf-8")
        except LockTimeoutError as exc:
            append_jsonl(
                self.settings.retry_queue_path,
                {
                    "queued_at": time.time(),
                    "relative_path": str(relative_path),
                    "reason": str(exc),
                    "frontmatter": note.frontmatter(),
                    "body": body_to_use,
                    "assistant_sections": assistant_sections or {},
                },
            )
            raise

        self.store.save_sync_state(
            SyncState(
                key=f"mtime:{relative_path}",
                value={"path": str(relative_path), "mtime": path.stat().st_mtime},
            )
        )
        return path

    def incremental_sync_paths(self) -> list[Path]:
        namespace = self.settings.obsidian_namespace_path
        if not namespace.exists():
            return []
        changed: list[Path] = []
        for path in namespace.rglob("*.md"):
            relative = path.relative_to(self.settings.obsidian_vault_path)
            state = self.store.get_sync_state(f"mtime:{relative}")
            mtime = path.stat().st_mtime
            previous = state.value.get("mtime") if state else None
            if previous != mtime:
                changed.append(path)
                self.store.save_sync_state(
                    SyncState(
                        key=f"mtime:{relative}",
                        value={"path": str(relative), "mtime": mtime},
                    )
                )
        return changed

    def _default_body(self, note: BaseNote) -> str:
        if note.type == NoteType.DAILY_PLAN:
            return "# Plan\n\n## Top 3\n\n## Time Blocks\n"
        if note.type == NoteType.REVIEW_NOTE:
            return "# Review\n\n## Wins\n\n## Blockers\n"
        if note.type == NoteType.WEEKLY_REVIEW_NOTE:
            return "# Weekly Review\n\n## Gaps\n\n## Hypotheses\n\n## Focus Update\n"
        if note.type == NoteType.PROFILE_FACT:
            value = getattr(note, "field_value", "")
            return f"# {getattr(note, 'field_name', 'Profile Fact')}\n\n{value}\n"
        if note.type == NoteType.HABIT_RULE:
            return f"# {getattr(note, 'habit_name', 'Habit Rule')}\n"
        return "# Capture\n"

    def _merge_assistant_sections(self, body: str, sections: dict[str, str]) -> str:
        content = body.strip()
        for title, section_body in sections.items():
            heading = f"## {title}"
            if heading in content:
                before, _, after = content.partition(heading)
                remainder = after.split("\n## ", 1)
                tail = f"\n## {remainder[1]}" if len(remainder) > 1 else ""
                content = f"{before.rstrip()}\n\n{heading}\n{section_body.strip()}{tail}"
                continue
            if content:
                content += "\n\n"
            content += f"{heading}\n{section_body.strip()}"
        return content.strip()

    @staticmethod
    def _slugify(value: str) -> str:
        return "".join(char.lower() if char.isalnum() else "-" for char in value).strip("-")
