from __future__ import annotations

from datetime import datetime, timezone

from ..config import Settings
from ..utils.jsonl import append_jsonl


class HelpService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def render_help_text(self) -> str:
        voice_status = (
            "voice memos: включены"
            if self.settings.voice_feature_enabled and self.settings.openai_api_key
            else "voice memos: подготовлены, но сейчас выключены"
        )
        return (
            "<b>Jarvis</b>\n"
            "Я здесь и уже умею работать как личный помощник, а не только как логгер.\n\n"
            "<b>Что могу прямо сейчас</b>\n"
            "• <code>/plan</code> — собрать план дня\n"
            "• <code>/checkin</code> — спросить энергию и собрать план\n"
            "• <code>/review</code> — вечерний разбор дня\n"
            "• <code>/weekly</code> — weekly review с hypotheses\n"
            "• <code>/health</code> — статус системы, памяти и токенов\n"
            "• <b>Modify</b> — править задачи через кнопки под планом\n"
            f"• {voice_status}\n\n"
            "Быстрый тест: нажми кнопку ниже или отправь <code>/plan</code>."
        )

    def log_non_persistent_interaction(
        self,
        *,
        chat_id: str,
        text: str,
        reason: str,
    ) -> None:
        append_jsonl(
            self.settings.logs_dir / "non_persistent_interactions.jsonl",
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "chat_id": chat_id,
                "reason": reason,
                "text": text,
            },
        )
