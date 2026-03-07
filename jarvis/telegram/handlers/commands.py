from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ...orchestrator import JarvisOrchestrator
from ...utils.formatters import build_plan_keyboard


def build_router(orchestrator: JarvisOrchestrator) -> Router:
    router = Router()

    @router.message(Command("plan"))
    async def handle_plan(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/plan")
        await message.answer(
            response.text,
            parse_mode="HTML",
            reply_markup=build_plan_keyboard(response.plan) if response.kind == "plan" and response.plan else None,
        )

    @router.message(Command("checkin"))
    async def handle_checkin(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/checkin")
        await message.answer(response.text, parse_mode="HTML")

    @router.message(Command("review"))
    async def handle_review(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), message.text or "/review")
        await message.answer(response.text, parse_mode="HTML")

    @router.message(Command("log"))
    async def handle_log(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), (message.text or "").replace("/log", "", 1).strip())
        await message.answer(response.text, parse_mode="HTML")

    @router.message(Command("profile"))
    async def handle_profile(message: Message) -> None:
        await message.answer("Профиль и seed facts хранятся локально в Obsidian/SQLite.")

    @router.message(Command("weekly"))
    async def handle_weekly(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/weekly")
        await message.answer(response.text, parse_mode="HTML")

    @router.message(Command("focus"))
    async def handle_focus(message: Message) -> None:
        await message.answer("Текущий режим: recovery-first с hard constraints от interview sprint.")

    @router.message(Command("health"))
    async def handle_health(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), "/health")
        await message.answer(response.text, parse_mode="HTML")

    @router.callback_query()
    async def handle_buttons(callback: CallbackQuery) -> None:
        chat_id = str(callback.message.chat.id) if callback.message else "unknown"
        response = orchestrator.handle_callback(chat_id, callback.data or "")
        if callback.message:
            await callback.message.answer(
                response.text,
                parse_mode="HTML",
                reply_markup=build_plan_keyboard(response.plan) if response.kind == "plan" and response.plan else None,
            )
        await callback.answer()

    @router.message()
    async def handle_free_text(message: Message) -> None:
        response = orchestrator.handle_text(str(message.chat.id), message.text or "")
        await message.answer(
            response.text,
            parse_mode="HTML",
            reply_markup=build_plan_keyboard(response.plan) if response.kind == "plan" and response.plan else None,
        )

    return router
