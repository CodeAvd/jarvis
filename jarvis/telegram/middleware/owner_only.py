from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict

from ...config import Settings
from ...utils.jsonl import append_jsonl

try:
    from aiogram import BaseMiddleware
    from aiogram.types import TelegramObject
except ImportError:  # pragma: no cover
    BaseMiddleware = object  # type: ignore[assignment]
    TelegramObject = object  # type: ignore[assignment]


class OwnerOnlyMiddleware(BaseMiddleware):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        expected_user_id = self.settings.telegram_owner_user_id
        user = getattr(event, "from_user", None) or data.get("event_from_user")
        chat = getattr(event, "chat", None) or data.get("event_chat")
        incoming_user_id = getattr(user, "id", None)
        if expected_user_id is None or incoming_user_id != expected_user_id:
            append_jsonl(
                self.settings.logs_dir / "telegram_auth_rejections.jsonl",
                {
                    "received_at": datetime.now(timezone.utc).isoformat(),
                    "expected_user_id": expected_user_id,
                    "user_id": incoming_user_id,
                    "chat_id": getattr(chat, "id", None),
                    "event_type": type(event).__name__,
                },
            )
            return None
        return await handler(event, data)
