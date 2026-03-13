from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from jarvis.telegram import bot as bot_module
from jarvis.telegram.middleware.owner_only import OwnerOnlyMiddleware
from jarvis.schemas import CaptureNote


def _event(*, user_id: int | None, chat_id: int | None, kind: str = "Message"):
    user = SimpleNamespace(id=user_id) if user_id is not None else None
    chat = SimpleNamespace(id=chat_id) if chat_id is not None else None
    return type(kind, (), {"from_user": user, "chat": chat})()


def test_owner_only_middleware_allows_authorized_user(settings, store) -> None:
    middleware = OwnerOnlyMiddleware(settings)
    event = _event(user_id=settings.telegram_owner_user_id, chat_id=101)

    async def handler(event, data):
        store.save_capture_note(
            CaptureNote(
                id="capture/authorized",
                source="telegram",
                raw_ref="telegram:chat:101:message:1",
                raw_excerpt="ok",
            )
        )
        return "allowed"

    result = asyncio.run(middleware(handler, event, {}))

    assert result == "allowed"
    assert len(store.list_capture_notes()) == 1


@pytest.mark.parametrize("kind", ["Message", "CallbackQuery", "VoiceMessage"])
def test_owner_only_middleware_drops_unauthorized_updates(settings, store, kind: str) -> None:
    middleware = OwnerOnlyMiddleware(settings)
    event = _event(user_id=999999, chat_id=404, kind=kind)

    async def handler(event, data):
        store.save_capture_note(
            CaptureNote(
                id="capture/unauthorized",
                source="telegram",
                raw_ref="telegram:chat:404:message:2",
                raw_excerpt="blocked",
            )
        )
        return "should-not-run"

    result = asyncio.run(middleware(handler, event, {}))

    assert result is None
    assert store.list_capture_notes() == []
    log_path = settings.logs_dir / "telegram_auth_rejections.jsonl"
    assert log_path.exists()
    assert "999999" in log_path.read_text(encoding="utf-8")


def test_validate_runtime_settings_requires_owner_id(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    broken_settings = settings.model_copy(update={"telegram_owner_user_id": None, "telegram_bot_token": "token"})
    monkeypatch.setattr(bot_module, "get_settings", lambda: broken_settings)

    with pytest.raises(RuntimeError, match="TELEGRAM_OWNER_USER_ID"):
        bot_module._validate_runtime_settings()


def test_run_bot_closes_session_on_polling_error(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime_settings = settings.model_copy(update={"telegram_bot_token": "token"})
    closed = {"value": False}

    class FakeSession:
        async def close(self) -> None:
            closed["value"] = True

    class FakeBot:
        def __init__(self, token: str) -> None:
            self.token = token
            self.session = FakeSession()

    class FakeUpdateRegistry:
        def middleware(self, _middleware) -> None:
            return None

    class FakeDispatcher:
        def __init__(self) -> None:
            self.update = FakeUpdateRegistry()

        def include_router(self, _router) -> None:
            return None

        async def start_polling(self, _bot) -> None:
            raise RuntimeError("polling stopped")

    monkeypatch.setattr(bot_module, "get_settings", lambda: runtime_settings)
    monkeypatch.setattr(bot_module, "build_orchestrator", lambda: SimpleNamespace(store=object()))
    monkeypatch.setattr(bot_module, "build_router", lambda orchestrator: object())
    monkeypatch.setattr(bot_module, "Bot", FakeBot)
    monkeypatch.setattr(bot_module, "Dispatcher", FakeDispatcher)

    with pytest.raises(RuntimeError, match="polling stopped"):
        asyncio.run(bot_module._run_bot())

    assert closed["value"] is True
