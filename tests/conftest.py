from __future__ import annotations

import os
from pathlib import Path

import pytest

from jarvis.config import Settings
from jarvis.db_sqlite import SQLiteStore
from jarvis.llm_gateway import LLMGateway
from jarvis.llm_router import LLMRouter
from jarvis.memory_vector import MemoryVectorStore
from jarvis.obsidian_sync import ObsidianSync
from jarvis.orchestrator import JarvisOrchestrator
from jarvis.safety_service import SafetyService
from jarvis.services.capture_service import CaptureService
from jarvis.services.help_service import HelpService
from jarvis.services.memory_service import MemoryService
from jarvis.services.planner_service import PlannerService
from jarvis.services.review_service import ReviewService
from jarvis.services.status_service import StatusService
from jarvis.services.voice_service import VoiceTranscriptionService
from jarvis.utils.redaction import Redactor


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    os.environ["ANONYMIZED_TELEMETRY"] = "False"
    instance = Settings(
        obsidian_vault_path=tmp_path / "vault",
        data_dir=tmp_path / ".data",
        sqlite_path=tmp_path / ".data" / "jarvis.db",
        chroma_path=tmp_path / ".data" / "chroma",
        logs_dir=tmp_path / ".data" / "logs",
        backups_dir=tmp_path / ".data" / "backups",
        rebench_artifacts_dir=tmp_path / ".data" / "rebench" / "runs",
        retry_queue_path=tmp_path / ".data" / "retry_queue.jsonl",
        planner_smoke_status_path=tmp_path / ".data" / "planner_smoke_status.json",
        owner_name="Grigorii Avdeev",
        telegram_owner_user_id=777000,
        openrouter_api_key="",
        openai_api_key="",
    )
    instance.ensure_directories()
    return instance


@pytest.fixture()
def store(settings: Settings) -> SQLiteStore:
    return SQLiteStore(settings.sqlite_path)


@pytest.fixture()
def sync(settings: Settings, store: SQLiteStore) -> ObsidianSync:
    return ObsidianSync(settings, store)


@pytest.fixture()
def vector_store(settings: Settings) -> MemoryVectorStore:
    return MemoryVectorStore(settings)


@pytest.fixture()
def gateway(settings: Settings, store: SQLiteStore) -> LLMGateway:
    return LLMGateway(settings, store)


@pytest.fixture()
def redactor(settings: Settings) -> Redactor:
    return Redactor(settings)


@pytest.fixture()
def orchestrator(
    settings: Settings,
    store: SQLiteStore,
    sync: ObsidianSync,
    gateway: LLMGateway,
    vector_store: MemoryVectorStore,
    redactor: Redactor,
) -> JarvisOrchestrator:
    planner_service = PlannerService(settings=settings, gateway=gateway, store=store)
    memory_service = MemoryService(
        settings=settings,
        gateway=gateway,
        store=store,
        sync=sync,
        vector_store=vector_store,
    )
    capture_service = CaptureService(
        router=LLMRouter(gateway, redactor),
        redactor=redactor,
        memory_service=memory_service,
        planner_service=planner_service,
    )
    review_service = ReviewService(settings, gateway)
    return JarvisOrchestrator(
        store=store,
        sync=sync,
        safety=SafetyService(),
        capture_service=capture_service,
        planner_service=planner_service,
        review_service=review_service,
        status_service=StatusService(settings=settings, store=store, vector_store=vector_store),
        help_service=HelpService(settings),
        voice_service=VoiceTranscriptionService(settings),
    )
