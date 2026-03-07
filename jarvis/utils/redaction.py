from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import Settings


@dataclass(slots=True)
class RedactionResult:
    original_text: str
    redacted_text: str
    findings: list[str]


class Redactor:
    EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+", re.IGNORECASE)
    PHONE_RE = re.compile(r"(?:\+?\d[\d\-\s()]{8,}\d)")
    TOKEN_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|[A-Za-z0-9_\-]{30,}\.[A-Za-z0-9_\-]{10,})")

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def redact_for_cloud(self, text: str) -> RedactionResult:
        redacted = text
        findings: list[str] = []

        redacted, count = self.EMAIL_RE.subn("<EMAIL>", redacted)
        if count:
            findings.append("email")

        redacted, count = self.PHONE_RE.subn("<PHONE>", redacted)
        if count:
            findings.append("phone")

        redacted, count = self.TOKEN_RE.subn("<SECRET>", redacted)
        if count:
            findings.append("secret")

        owner_aliases = [self.settings.owner_name, self.settings.owner_email, self.settings.owner_phone]
        for alias in filter(None, owner_aliases):
            escaped = re.escape(alias)
            redacted, count = re.subn(escaped, "<OWNER_PII>", redacted, flags=re.IGNORECASE)
            if count:
                findings.append("owner_pii")

        return RedactionResult(
            original_text=text,
            redacted_text=redacted,
            findings=sorted(set(findings)),
        )

