from __future__ import annotations

import asyncio

from ..config import get_settings
from ..db_sqlite import SQLiteStore
from ..llm_gateway import LLMGateway
from ..llm_router import LLMRouter
from ..memory_vector import MemoryVectorStore
from ..obsidian_sync import ObsidianSync
from ..orchestrator import JarvisOrchestrator
from ..safety_service import SafetyService
from ..services.capture_service import CaptureService
from ..services.help_service import HelpService
from ..services.memory_service import MemoryService
from ..services.planner_service import PlannerService
from ..services.review_service import ReviewService
from ..services.status_service import StatusService
from ..services.voice_service import VoiceTranscriptionService
from ..telegram.handlers.commands import build_router
from ..telegram.middleware.conversation_state import ConversationStateMiddleware
from ..telegram.middleware.owner_only import OwnerOnlyMiddleware
from ..utils.redaction import Redactor

try:
    from aiogram import Bot, Dispatcher
except ImportError:  # pragma: no cover
    Bot = None
    Dispatcher = None


def build_orchestrator() -> JarvisOrchestrator:
    settings = get_settings()
    store = SQLiteStore(settings.sqlite_path)
    gateway = LLMGateway(settings, store)
    sync = ObsidianSync(settings, store)
    vector = MemoryVectorStore(settings)
    redactor = Redactor(settings)
    planner_service = PlannerService(settings=settings, gateway=gateway, store=store)
    memory_service = MemoryService(
        settings=settings,
        gateway=gateway,
        store=store,
        sync=sync,
        vector_store=vector,
    )
    capture_service = CaptureService(
        router=LLMRouter(gateway, redactor),
        redactor=redactor,
        memory_service=memory_service,
        planner_service=planner_service,
    )
    review_service = ReviewService(settings, gateway)
    voice_service = VoiceTranscriptionService(settings)
    return JarvisOrchestrator(
        store=store,
        sync=sync,
        safety=SafetyService(),
        capture_service=capture_service,
        planner_service=planner_service,
        review_service=review_service,
        status_service=StatusService(settings=settings, store=store, vector_store=vector),
        help_service=HelpService(settings),
        voice_service=voice_service,
    )


def _validate_runtime_settings() -> None:
    settings = get_settings()
    if not Bot or not Dispatcher:
        raise RuntimeError("aiogram is not installed")
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    if settings.telegram_owner_user_id is None:
        raise RuntimeError("TELEGRAM_OWNER_USER_ID is not configured")


async def _run_bot() -> None:
    _validate_runtime_settings()
    settings = get_settings()

    orchestrator = build_orchestrator()
    bot = Bot(token=settings.telegram_bot_token)
    try:
        dispatcher = Dispatcher()
        dispatcher.update.middleware(OwnerOnlyMiddleware(settings))
        dispatcher.update.middleware(ConversationStateMiddleware(orchestrator.store))
        dispatcher.include_router(build_router(orchestrator))
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


def main() -> None:
    asyncio.run(_run_bot())


if __name__ == "__main__":
    main()
