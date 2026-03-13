from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PrivacyLevel(str, Enum):
    PRIVATE = "private"
    RESTRICTED = "restricted"
    EXPORTABLE = "exportable"


class NoteStatus(str, Enum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


class NoteSource(str, Enum):
    SYSTEM = "system"
    TELEGRAM = "telegram"
    FILE_SCAN = "file_scan"
    MANUAL = "manual"


class NoteType(str, Enum):
    DAILY_PLAN = "daily_plan"
    CAPTURE_NOTE = "capture_note"
    REVIEW_NOTE = "review_note"
    WEEKLY_REVIEW_NOTE = "weekly_review_note"
    PROFILE_FACT = "profile_fact"
    HABIT_RULE = "habit_rule"


class IntentType(str, Enum):
    COMMAND = "COMMAND"
    SCHEDULE_UPDATE = "SCHEDULE_UPDATE"
    JOURNAL_ENTRY = "JOURNAL_ENTRY"
    HABIT_LOG = "HABIT_LOG"
    METRIC_UPDATE = "METRIC_UPDATE"
    PROFILE_UPDATE = "PROFILE_UPDATE"
    GENERAL_QUERY = "GENERAL_QUERY"
    EMERGENCY = "EMERGENCY"


class InputKind(str, Enum):
    TEXT = "text"
    VOICE = "voice"
    COMMAND = "command"
    BUTTON = "button"


class ConversationStateType(str, Enum):
    IDLE = "idle"
    AWAITING_ENERGY = "awaiting_energy"
    AWAITING_SLEEP_HOURS = "awaiting_sleep_hours"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    AWAITING_REVIEW_SCORE = "awaiting_review_score"
    AWAITING_TEXT = "awaiting_text"
    AWAITING_MODIFY_CHOICE = "awaiting_modify_choice"
    AWAITING_MODIFY_INPUT = "awaiting_modify_input"
    AWAITING_MODIFY_CONFIRM = "awaiting_modify_confirm"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TaskStatus(str, Enum):
    OPEN = "open"
    DONE = "done"
    SKIPPED = "skipped"


class PlanActionStatus(str, Enum):
    PENDING = "pending"
    DONE = "done"
    SKIPPED = "skipped"
    MODIFY_REQUESTED = "modify_requested"


class SuggestedActionType(str, Enum):
    JOURNAL_ONLY = "journal_only"
    UPDATE_TOMORROW_PLAN = "update_tomorrow_plan"
    CREATE_TASK = "create_task"
    APPEND_REVIEW_CONTEXT = "append_review_context"
    UPDATE_HABIT_STATE = "update_habit_state"


class PlanEditOperation(str, Enum):
    MOVE_TOMORROW = "move_tomorrow"
    SHORTEN = "shorten"
    SPLIT = "split"
    REMOVE = "remove"


class TimeBlock(BaseModel):
    block_id: str = Field(default_factory=lambda: f"block/{uuid4().hex[:10]}")
    label: str
    start: str
    end: str
    category: str
    locked: bool = False


class PlanAction(BaseModel):
    action_id: str
    label: str
    status: PlanActionStatus = PlanActionStatus.PENDING
    source: str = "planner"
    linked_block_id: str | None = None


class ExtractedTask(BaseModel):
    id: str = Field(default_factory=lambda: f"task/{uuid4().hex[:12]}")
    title: str
    status: TaskStatus = TaskStatus.OPEN
    priority: int = 2
    due_date: str | None = None
    source_note_id: str | None = None
    project: str | None = None


class BaseNote(BaseModel):
    id: str
    version: int = 1
    type: NoteType
    source: NoteSource
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    privacy_level: PrivacyLevel = PrivacyLevel.PRIVATE
    status: NoteStatus = NoteStatus.ACTIVE
    tags: list[str] = Field(default_factory=list)
    confidence: float = 1.0

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float) -> float:
        return max(0.0, min(1.0, value))

    def frontmatter(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=True)


class DailyPlan(BaseNote):
    type: NoteType = NoteType.DAILY_PLAN
    plan_date: str
    energy_score: int = 5
    recovery_mode: bool = False
    hard_constraints: list[str] = Field(default_factory=list)
    top_3: list[str] = Field(default_factory=list)
    time_blocks: list[TimeBlock] = Field(default_factory=list)
    movement: str = ""
    admin_tasks: list[str] = Field(default_factory=list)
    reflection_prompt: str = ""
    why_this_plan: str = ""
    actions: list[PlanAction] = Field(default_factory=list)

    @field_validator("energy_score")
    @classmethod
    def validate_energy_score(cls, value: int) -> int:
        return max(0, min(10, value))


class CaptureNote(BaseNote):
    type: NoteType = NoteType.CAPTURE_NOTE
    captured_at: datetime = Field(default_factory=utc_now)
    input_kind: InputKind = InputKind.TEXT
    intent: IntentType = IntentType.JOURNAL_ENTRY
    secondary_intents: list[IntentType] = Field(default_factory=list)
    suggested_actions: list[SuggestedActionType] = Field(default_factory=list)
    raw_ref: str = ""
    raw_excerpt: str = ""
    source_chat_id: str | None = None
    source_user_id: str | None = None
    source_message_id: int | None = None
    mood: str | None = None
    energy_score: int | None = None
    people: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    tasks_extracted: list[ExtractedTask] = Field(default_factory=list)
    requires_confirmation: bool = False


class ReviewNote(BaseNote):
    type: NoteType = NoteType.REVIEW_NOTE
    review_date: str
    day_score: int | None = None
    wins: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    carry_over: list[str] = Field(default_factory=list)
    sleep_hours: float | None = None
    substances: list[str] = Field(default_factory=list)
    tomorrow_adjustment: str = ""


class WeeklyReviewNote(BaseNote):
    type: NoteType = NoteType.WEEKLY_REVIEW_NOTE
    week_start: str
    week_end: str
    wins: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    carry_over: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    hypotheses: list["WeeklyHypothesis"] = Field(default_factory=list)
    linked_days: list[str] = Field(default_factory=list)
    non_negotiables: list[str] = Field(default_factory=list)
    summary: str = ""
    focus_update: str = ""


class WeeklyHypothesis(BaseModel):
    title: str
    observation: str
    experiment: str
    success_metric: str
    risk: str
    related_days: list[str] = Field(default_factory=list)


class ProfileFact(BaseNote):
    type: NoteType = NoteType.PROFILE_FACT
    category: str
    field_name: str
    field_value: str
    evidence_source: str = ""
    last_confirmed_at: datetime | None = None


class HabitRule(BaseNote):
    type: NoteType = NoteType.HABIT_RULE
    habit_name: str
    minimum_viable_version: str
    cadence: str
    success_metric: str
    rollback_rule: str


class IntentDecision(BaseModel):
    primary_intent: IntentType
    secondary_intents: list[IntentType] = Field(default_factory=list)
    suggested_actions: list[SuggestedActionType] = Field(default_factory=list)
    confidence: float = 1.0
    requires_confirmation: bool = False
    time_refs: list[str] = Field(default_factory=list)
    entity_hints: list[str] = Field(default_factory=list)


class SafetyEvent(BaseModel):
    id: str = Field(default_factory=lambda: f"safety/{uuid4().hex[:12]}")
    trigger_type: str
    severity: Severity
    response_template: str
    escalated_at: datetime = Field(default_factory=utc_now)
    local_excerpt_ref: str = ""


class ConversationState(BaseModel):
    chat_id: str
    state_type: ConversationStateType = ConversationStateType.IDLE
    expected_field: str | None = None
    prompt_text: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime | None = None


class ManifestEntry(BaseModel):
    id: str = Field(default_factory=lambda: f"manifest/{uuid4().hex[:12]}")
    path: str
    wave: str
    file_type: str
    status: str
    excluded_reason: str | None = None
    privacy_level: PrivacyLevel = PrivacyLevel.PRIVATE
    indexed_at: datetime | None = None
    summary: str | None = None


class SyncState(BaseModel):
    key: str
    value: dict[str, Any]
    updated_at: datetime = Field(default_factory=utc_now)


class UsageEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: f"usage/{uuid4().hex[:12]}")
    service: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlanEditDecision(BaseModel):
    operation: PlanEditOperation
    target_action_id: str
    target_date: str | None = None
    duration_delta_minutes: int | None = None
    split_parts: list[str] = Field(default_factory=list)
    replacement_label: str | None = None
    requires_confirmation: bool = False
    rationale: str = ""


class PlanModificationProposal(BaseModel):
    plan_id: str
    action_id: str
    summary: str
    updated_top_3: list[str] = Field(default_factory=list)
    updated_time_blocks: list[TimeBlock] = Field(default_factory=list)
    updated_admin_tasks: list[str] = Field(default_factory=list)
    blocked_by_hard_constraint: bool = False
    warning: str | None = None


class StoredTask(BaseModel):
    id: str
    title: str
    status: TaskStatus = TaskStatus.OPEN
    priority: int = 2
    due_date: str | None = None
    source_note_id: str | None = None
    project: str | None = None
    updated_at: datetime = Field(default_factory=utc_now)


class MemoryExtraction(BaseModel):
    profile_facts: list[ProfileFact] = Field(default_factory=list)
    tasks: list[StoredTask] = Field(default_factory=list)
    people: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    energy_hint: int | None = None
    mood: str | None = None
    requires_confirmation: bool = False
