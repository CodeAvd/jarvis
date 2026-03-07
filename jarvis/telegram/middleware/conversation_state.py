from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict

from ...db_sqlite import SQLiteStore

try:
    from aiogram import BaseMiddleware
    from aiogram.types import TelegramObject
except ImportError:  # pragma: no cover
    BaseMiddleware = object  # type: ignore[assignment]
    TelegramObject = object  # type: ignore[assignment]


class ConversationStateMiddleware(BaseMiddleware):
    def __init__(self, store: SQLiteStore) -> None:
        super().__init__()
        self.store = store

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        chat = getattr(event, "chat", None) or data.get("event_chat")
        user = getattr(event, "from_user", None) or data.get("event_from_user")
        chat_id = str(chat.id) if chat else str(user.id) if user else None
        data["conversation_state"] = self.store.get_conversation_state(chat_id) if chat_id else None
        return await handler(event, data)
