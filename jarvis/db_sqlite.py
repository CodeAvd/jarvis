from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, TypeVar

from pydantic import BaseModel

from .schemas import (
    CaptureNote,
    ConversationState,
    DailyPlan,
    ManifestEntry,
    ProfileFact,
    ReviewNote,
    SafetyEvent,
    StoredTask,
    TaskStatus,
    SyncState,
    UsageEvent,
    WeeklyReviewNote,
)

T = TypeVar("T", bound=BaseModel)


class SQLiteStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    @contextmanager
    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _migrate(self) -> None:
        statements = [
            """
            CREATE TABLE IF NOT EXISTS daily_plans (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS capture_notes (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS profile_facts (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS review_notes (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS weekly_review_notes (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS safety_events (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS manifests (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS tasks (
              id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS conversation_state (
              chat_id TEXT PRIMARY KEY,
              state_type TEXT NOT NULL,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              expires_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sync_state (
              key TEXT PRIMARY KEY,
              value_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS usage_events (
              event_id TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
        ]
        with self.connect() as connection:
            for statement in statements:
                connection.execute(statement)

    def _save_model(
        self,
        table: str,
        model: BaseModel,
        primary_key_field: str = "id",
        payload_column: str = "payload_json",
    ) -> None:
        payload = model.model_dump(mode="json")
        key = payload[primary_key_field]
        updated_at = payload.get("updated_at") or payload.get("escalated_at")
        query = f"""
            INSERT INTO {table} ({primary_key_field}, {payload_column}, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT({primary_key_field}) DO UPDATE SET
              {payload_column}=excluded.{payload_column},
              updated_at=excluded.updated_at
        """
        with self.connect() as connection:
            connection.execute(query, (key, json.dumps(payload), str(updated_at)))

    def _load_one(self, table: str, key: str, model_cls: Callable[..., T], key_column: str = "id") -> T | None:
        query = f"SELECT payload_json FROM {table} WHERE {key_column} = ?"
        with self.connect() as connection:
            row = connection.execute(query, (key,)).fetchone()
        if not row:
            return None
        return model_cls.model_validate_json(row["payload_json"])

    def _load_many(self, table: str, model_cls: Callable[..., T]) -> list[T]:
        query = f"SELECT payload_json FROM {table} ORDER BY updated_at DESC"
        with self.connect() as connection:
            rows = connection.execute(query).fetchall()
        return [model_cls.model_validate_json(row["payload_json"]) for row in rows]

    def save_daily_plan(self, plan: DailyPlan) -> None:
        self._save_model("daily_plans", plan)

    def get_daily_plan(self, plan_id: str) -> DailyPlan | None:
        return self._load_one("daily_plans", plan_id, DailyPlan)

    def save_capture_note(self, note: CaptureNote) -> None:
        self._save_model("capture_notes", note)

    def list_capture_notes(self) -> list[CaptureNote]:
        return self._load_many("capture_notes", CaptureNote)

    def save_profile_fact(self, fact: ProfileFact) -> None:
        self._save_model("profile_facts", fact)

    def list_profile_facts(self) -> list[ProfileFact]:
        return self._load_many("profile_facts", ProfileFact)

    def save_review_note(self, note: ReviewNote) -> None:
        self._save_model("review_notes", note)

    def list_review_notes(self) -> list[ReviewNote]:
        return self._load_many("review_notes", ReviewNote)

    def save_weekly_review_note(self, note: WeeklyReviewNote) -> None:
        self._save_model("weekly_review_notes", note)

    def list_weekly_review_notes(self) -> list[WeeklyReviewNote]:
        return self._load_many("weekly_review_notes", WeeklyReviewNote)

    def save_safety_event(self, event: SafetyEvent) -> None:
        self._save_model("safety_events", event)

    def list_safety_events(self) -> list[SafetyEvent]:
        return self._load_many("safety_events", SafetyEvent)

    def save_task(self, task: StoredTask) -> None:
        self._save_model("tasks", task)

    def list_open_tasks(self) -> list[StoredTask]:
        tasks = self._load_many("tasks", StoredTask)
        return [task for task in tasks if task.status == TaskStatus.OPEN]

    def save_manifest_entry(self, entry: ManifestEntry) -> None:
        self._save_model("manifests", entry)

    def list_manifests(self) -> list[ManifestEntry]:
        return self._load_many("manifests", ManifestEntry)

    def save_conversation_state(self, state: ConversationState) -> None:
        payload = state.model_dump(mode="json")
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO conversation_state (chat_id, state_type, payload_json, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                  state_type=excluded.state_type,
                  payload_json=excluded.payload_json,
                  updated_at=excluded.updated_at,
                  expires_at=excluded.expires_at
                """,
                (
                    state.chat_id,
                    state.state_type.value,
                    json.dumps(payload),
                    str(state.updated_at),
                    str(state.expires_at) if state.expires_at else None,
                ),
            )

    def get_conversation_state(self, chat_id: str) -> ConversationState | None:
        return self._load_one("conversation_state", chat_id, ConversationState, key_column="chat_id")

    def clear_conversation_state(self, chat_id: str) -> None:
        with self.connect() as connection:
            connection.execute("DELETE FROM conversation_state WHERE chat_id = ?", (chat_id,))

    def save_sync_state(self, sync_state: SyncState) -> None:
        payload = sync_state.model_dump(mode="json")
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO sync_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                  value_json=excluded.value_json,
                  updated_at=excluded.updated_at
                """,
                (sync_state.key, json.dumps(payload["value"]), str(sync_state.updated_at)),
            )

    def get_sync_state(self, key: str) -> SyncState | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT value_json, updated_at FROM sync_state WHERE key = ?",
                (key,),
            ).fetchone()
        if not row:
            return None
        return SyncState(key=key, value=json.loads(row["value_json"]), updated_at=row["updated_at"])

    def save_usage_event(self, event: UsageEvent) -> None:
        self._save_model(
            "usage_events",
            event,
            primary_key_field="event_id",
        )

    def list_usage_events(self) -> list[UsageEvent]:
        return self._load_many("usage_events", UsageEvent)
