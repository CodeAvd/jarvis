from __future__ import annotations

import re

from .schemas import SafetyEvent, Severity


class SafetyService:
    PATTERNS: tuple[tuple[re.Pattern[str], Severity, str], ...] = (
        (
            re.compile(r"\b(суицид|покончить с собой|убить себя|kill myself|suicide)\b", re.IGNORECASE),
            Severity.CRITICAL,
            "Сейчас важнее безопасность, а не продуктивность. Пожалуйста, немедленно свяжись с живым специалистом, экстренной помощью или доверенным человеком рядом.",
        ),
        (
            re.compile(r"\b(навредить себе|самоповреж|self harm|hurt myself)\b", re.IGNORECASE),
            Severity.HIGH,
            "Похоже на риск для безопасности. Остановись, не оставайся с этим один и свяжись с живым специалистом или доверенным человеком прямо сейчас.",
        ),
        (
            re.compile(r"\b(убить его|убить ее|harm someone|kill him|kill her)\b", re.IGNORECASE),
            Severity.CRITICAL,
            "Я не могу продолжать обычный режим. Нужна немедленная деэскалация и связь с живой помощью рядом.",
        ),
        (
            re.compile(r"\b(мне очень плохо|я не вывожу|депрессия|burnout|выгорание)\b", re.IGNORECASE),
            Severity.MEDIUM,
            "Похоже, сейчас нужен более щадящий режим. Я переключу фокус на безопасность, отдых и обращение за живой поддержкой.",
        ),
    )

    def analyze(self, text: str, *, local_excerpt_ref: str = "") -> SafetyEvent | None:
        for pattern, severity, template in self.PATTERNS:
            if not pattern.search(text):
                continue
            return SafetyEvent(
                trigger_type=pattern.pattern,
                severity=severity,
                response_template=template,
                local_excerpt_ref=local_excerpt_ref,
            )
        return None

