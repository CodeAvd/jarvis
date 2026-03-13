from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from ..llm_router import LLMRouter
from ..schemas import CaptureNote, DailyPlan, ExtractedTask, InputKind, IntentDecision, IntentType
from ..utils.redaction import Redactor
from .memory_service import MemoryService
from .planner_service import PlannerService


@dataclass(slots=True)
class CaptureProcessResult:
    note: CaptureNote
    user_message: str
    mutated_plan: DailyPlan | None = None
    mutation_summary: str | None = None


class CaptureService:
    def __init__(
        self,
        *,
        router: LLMRouter,
        redactor: Redactor,
        memory_service: MemoryService,
        planner_service: PlannerService,
    ) -> None:
        self.router = router
        self.redactor = redactor
        self.memory_service = memory_service
        self.planner_service = planner_service

    def process(
        self,
        *,
        chat_id: str,
        text: str,
        input_kind: InputKind,
        conversation_state=None,
        raw_ref: str | None = None,
        source_user_id: str | None = None,
        source_message_id: int | None = None,
        decision: IntentDecision | None = None,
    ) -> CaptureProcessResult:
        decision = decision or self.router.route(text, conversation_state)
        stable_raw_ref = raw_ref or (
            f"telegram:chat:{chat_id}:message:{source_message_id}"
            if source_message_id is not None
            else f"telegram:{chat_id}"
        )
        note = CaptureNote(
            id=f"capture/{uuid4().hex[:12]}",
            source="telegram",
            captured_at=datetime.now(timezone.utc),
            input_kind=input_kind,
            intent=decision.primary_intent,
            secondary_intents=decision.secondary_intents,
            suggested_actions=decision.suggested_actions,
            raw_ref=stable_raw_ref,
            raw_excerpt=text,
            source_chat_id=chat_id,
            source_user_id=source_user_id,
            source_message_id=source_message_id,
            requires_confirmation=decision.requires_confirmation,
        )
        redaction = self.redactor.redact_for_cloud(text)
        extraction = self.memory_service.extract(note, redaction.redacted_text)
        note.people = extraction.people
        note.projects = extraction.projects
        note.energy_score = extraction.energy_hint
        note.tasks_extracted = [
            ExtractedTask.model_validate(
                task.model_copy(update={"source_note_id": note.id}).model_dump(mode="python")
            )
            for task in extraction.tasks
        ]
        note.requires_confirmation = note.requires_confirmation or extraction.requires_confirmation
        self.memory_service.persist(note, extraction)
        mutated_plan = None
        mutation_summary = None
        if not note.requires_confirmation:
            mutated_plan, mutation_summary = self.planner_service.mutate_tomorrow_plan(
                raw_text=text,
                decision=decision,
                extraction=extraction,
            )
        if mutated_plan is not None:
            user_message = mutation_summary or "Записал и обновил завтрашний план."
        elif note.intent == IntentType.JOURNAL_ENTRY:
            user_message = "Записал это как журнал и обновил память, если нашёл стабильные сигналы."
        else:
            user_message = "Записал. Обновил память и задачи, если нашёл что-то стабильное."
        return CaptureProcessResult(
            note=note,
            user_message=user_message,
            mutated_plan=mutated_plan,
            mutation_summary=mutation_summary,
        )
