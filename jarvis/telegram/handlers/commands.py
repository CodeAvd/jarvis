from __future__ import annotations

from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from ...config import get_settings
from ...orchestrator import JarvisOrchestrator, OrchestratorResponse
from ...utils.formatters import (
    build_help_keyboard,
    build_health_keyboard,
    build_modify_choice_keyboard,
    build_modify_confirm_keyboard,
    build_modify_input_keyboard,
    build_plan_keyboard,
)


def build_router(orchestrator: JarvisOrchestrator) -> Router:
    router = Router()
    settings = get_settings()

    def _text_kwargs(message: Message) -> dict[str, str | int]:
        return {
            "source_user_id": str(message.from_user.id) if message.from_user else None,
            "source_message_id": message.message_id,
        }

    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/start", **_text_kwargs(message))
        await message.answer(
            response.text,
            parse_mode=response.parse_mode,
            reply_markup=_reply_markup(response),
        )

    @router.message(Command("help"))
    async def handle_help(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/help", **_text_kwargs(message))
        await message.answer(
            response.text,
            parse_mode=response.parse_mode,
            reply_markup=_reply_markup(response),
        )

    @router.message(Command("plan"))
    async def handle_plan(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/plan", **_text_kwargs(message))
        await message.answer(
            response.text,
            parse_mode=response.parse_mode,
            reply_markup=_reply_markup(response),
        )

    @router.message(Command("checkin"))
    async def handle_checkin(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/checkin", **_text_kwargs(message))
        await message.answer(response.text, parse_mode=response.parse_mode, reply_markup=_reply_markup(response))

    @router.message(Command("review"))
    async def handle_review(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), message.text or "/review", **_text_kwargs(message))
        await message.answer(response.text, parse_mode=response.parse_mode, reply_markup=_reply_markup(response))

    @router.message(Command("log"))
    async def handle_log(message: Message) -> None:
        response = orchestrator.handle_text(
            str(message.chat.id),
            (message.text or "").replace("/log", "", 1).strip(),
            **_text_kwargs(message),
        )
        await message.answer(response.text, parse_mode=response.parse_mode, reply_markup=_reply_markup(response))

    @router.message(Command("profile"))
    async def handle_profile(message: Message) -> None:
        await message.answer("Профиль и seed facts хранятся локально в Obsidian/SQLite.")

    @router.message(Command("weekly"))
    async def handle_weekly(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/weekly", **_text_kwargs(message))
        await message.answer(response.text, parse_mode=response.parse_mode, reply_markup=_reply_markup(response))

    @router.message(Command("focus"))
    async def handle_focus(message: Message) -> None:
        await message.answer("Текущий режим: recovery-first с hard constraints от interview sprint.")

    @router.message(Command("health"))
    async def handle_health(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/health", **_text_kwargs(message))
        await message.answer(response.text, parse_mode=response.parse_mode, reply_markup=_reply_markup(response))

    @router.callback_query()
    async def handle_buttons(callback: CallbackQuery) -> None:
        chat_id = str(callback.message.chat.id) if callback.message else "unknown"
        message_id = callback.message.message_id if callback.message else None
        response = orchestrator.handle_callback(chat_id, callback.data or "", message_id=message_id)
        if callback.message:
            await callback.message.answer(
                response.text,
                parse_mode=response.parse_mode,
                reply_markup=_reply_markup(response),
            )
        await callback.answer()

    @router.message(F.voice)
    async def handle_voice(message: Message) -> None:
        if not message.voice:
            return
        date_prefix = datetime.now().date().isoformat()
        audio_dir = settings.audio_dir / "inbox" / date_prefix / str(message.chat.id)
        audio_dir.mkdir(parents=True, exist_ok=True)
        audio_path = audio_dir / f"{message.voice.file_unique_id}.ogg"
        await message.bot.download(message.voice.file_id, destination=audio_path)
        transcript = None
        error = None
        if orchestrator.voice_service and orchestrator.voice_service.is_enabled():
            try:
                transcript = orchestrator.voice_service.transcribe(audio_path)
            except Exception as exc:  # pragma: no cover - exercised in integration/manual flow
                error = str(exc)
        else:
            error = "voice_feature_disabled"
        response = orchestrator.handle_voice(
            str(message.chat.id),
            transcript=transcript,
            raw_ref=str(audio_path),
            error=error,
            source_user_id=str(message.from_user.id) if message.from_user else None,
            source_message_id=message.message_id,
        )
        await message.answer(
            response.text,
            parse_mode=response.parse_mode,
            reply_markup=_reply_markup(response),
        )

    @router.message()
    async def handle_free_text(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), message.text or "", **_text_kwargs(message))
        await message.answer(
            response.text,
            parse_mode=response.parse_mode,
            reply_markup=_reply_markup(response),
        )

    return router


def _reply_markup(response: OrchestratorResponse):
    if response.kind == "help":
        return build_help_keyboard()
    if response.kind == "plan" and response.plan:
        return build_plan_keyboard(response.plan)
    if response.kind == "modify_choice":
        return build_modify_choice_keyboard()
    if response.kind == "modify_prompt":
        return build_modify_input_keyboard()
    if response.kind == "modify_proposal":
        blocked = bool((response.payload or {}).get("blocked"))
        return build_modify_confirm_keyboard(apply_allowed=not blocked, can_retry=blocked)
    if response.kind == "modify_retry":
        return build_modify_confirm_keyboard(apply_allowed=False, can_retry=True)
    if response.kind == "health":
        return build_health_keyboard()
    if response.kind == "health_maintenance_confirm":
        return build_health_keyboard(confirm_maintenance=True)
    return None
