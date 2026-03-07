from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel

from ..config import Settings
from ..db_sqlite import SQLiteStore
from ..llm_gateway import LLMGateway
from ..memory_vector import MemoryVectorStore
from ..obsidian_sync import ObsidianSync
from ..schemas import (
    CaptureNote,
    MemoryExtraction,
    ProfileFact,
    StoredTask,
    TaskStatus,
)


class _ExtractionResponse(BaseModel):
    facts: list[dict[str, str]] = []
    tasks: list[dict[str, str]] = []
    people: list[str] = []
    projects: list[str] = []
    energy_hint: int | None = None
    mood: str | None = None
    requires_confirmation: bool = False


class MemoryService:
    ENERGY_RE = re.compile(r"\b([0-9]|10)/10\b")
    TASK_RE = re.compile(r"(?:need to|нужно|надо|сделать|do)\s+(.+)", re.IGNORECASE)
    PERSON_RE = re.compile(r"@([A-Za-z0-9_]+)")
    PROJECT_RE = re.compile(r"#([A-Za-z0-9_-]+)")
    GO_RE = re.compile(r"\b(go|гошк\w*|golang)\b", re.IGNORECASE)

    def __init__(
        self,
        *,
        settings: Settings,
        gateway: LLMGateway,
        store: SQLiteStore,
        sync: ObsidianSync,
        vector_store: MemoryVectorStore,
    ) -> None:
        self.settings = settings
        self.gateway = gateway
        self.store = store
        self.sync = sync
        self.vector_store = vector_store

    def extract(self, note: CaptureNote, redacted_text: str) -> MemoryExtraction:
        if self.gateway.is_available():
            try:
                return self._extract_llm(note, redacted_text)
            except Exception:
                return self._extract_heuristic(note)
        return self._extract_heuristic(note)

    def persist(self, note: CaptureNote, extraction: MemoryExtraction) -> None:
        self.store.save_capture_note(note)
        self.sync.upsert_note(
            note,
            body=note.raw_excerpt or note.raw_ref,
            assistant_sections={
                "Extracted Tasks": "\n".join(f"- {task.title}" for task in extraction.tasks) or "- None",
                "AI Links": "\n".join(f"- person:{person}" for person in extraction.people)
                or "- none",
            },
        )
        self.vector_store.add(
            item_id=note.id,
            document=note.raw_excerpt or note.raw_ref,
            metadata={"type": note.type.value, "intent": note.intent.value},
        )
        for fact in extraction.profile_facts:
            self.store.save_profile_fact(fact)
            self.sync.upsert_note(fact)
            self.vector_store.add(
                item_id=fact.id,
                document=f"{fact.field_name}: {fact.field_value}",
                metadata={"type": fact.type.value, "category": fact.category},
            )
        for task in extraction.tasks:
            self.store.save_task(task)

    def _extract_heuristic(self, note: CaptureNote) -> MemoryExtraction:
        text = note.raw_excerpt or note.raw_ref
        people = self.PERSON_RE.findall(text)
        projects = self.PROJECT_RE.findall(text)
        energy_match = self.ENERGY_RE.search(text)
        energy_hint = int(energy_match.group(1)) if energy_match else note.energy_score
        tasks: list[StoredTask] = []
        for line in text.splitlines():
            match = self.TASK_RE.search(line)
            if not match:
                continue
            title = match.group(1).strip(" .")
            tasks.append(
                StoredTask(
                    id=f"task/{uuid4().hex[:12]}",
                    title=title,
                    status=TaskStatus.OPEN,
                    source_note_id=note.id,
                )
            )
        if self.GO_RE.search(text) and not any("go" in task.title.lower() for task in tasks):
            tasks.append(
                StoredTask(
                    id=f"task/{uuid4().hex[:12]}",
                    title="Вернуться к Go задаче",
                    status=TaskStatus.OPEN,
                    source_note_id=note.id,
                    project="go",
                )
            )
        profile_facts: list[ProfileFact] = []
        if "работаю" in text.lower():
            profile_facts.append(
                ProfileFact(
                    id=f"profile/{uuid4().hex[:12]}",
                    source=note.source,
                    category="work",
                    field_name="work_context",
                    field_value=text.strip()[:500],
                    evidence_source=note.id,
                    last_confirmed_at=datetime.now(timezone.utc),
                )
            )
        return MemoryExtraction(
            profile_facts=profile_facts,
            tasks=tasks,
            people=people,
            projects=projects,
            energy_hint=energy_hint,
            mood=note.mood,
            requires_confirmation=False,
        )

    def _extract_llm(self, note: CaptureNote, redacted_text: str) -> MemoryExtraction:
        response = self.gateway.complete_structured(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Extract stable personal facts, actionable tasks, people, projects, mood and energy hints. "
                        "Use requires_confirmation=true if the fact may be unstable."
                    ),
                },
                {"role": "user", "content": redacted_text},
            ],
            response_model=_ExtractionResponse,
            metadata={"service": "memory_extractor"},
        )
        profile_facts = [
            ProfileFact(
                id=f"profile/{uuid4().hex[:12]}",
                source=note.source,
                category=item.get("category", "general"),
                field_name=item.get("field_name", "fact"),
                field_value=item.get("field_value", ""),
                evidence_source=note.id,
            )
            for item in response.facts
        ]
        tasks = [
            StoredTask(
                id=f"task/{uuid4().hex[:12]}",
                title=item.get("title", ""),
                status=TaskStatus.OPEN,
                due_date=item.get("due_date"),
                source_note_id=note.id,
                project=item.get("project"),
            )
            for item in response.tasks
            if item.get("title")
        ]
        return MemoryExtraction(
            profile_facts=profile_facts,
            tasks=tasks,
            people=response.people,
            projects=response.projects,
            energy_hint=response.energy_hint,
            mood=response.mood,
            requires_confirmation=response.requires_confirmation,
        )
