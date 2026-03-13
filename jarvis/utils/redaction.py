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
    UNIX_HOME_PATH_RE = re.compile(r"(?:/Users|/home)/[^/\s]+(?:/[^\s:]*)?")
    WINDOWS_HOME_PATH_RE = re.compile(r"[A-Za-z]:\\\\Users\\\\[^\\\\\s]+(?:\\\\[^\s:]+)*")
    ENV_ASSIGNMENT_RE = re.compile(r"(?m)^([A-Z0-9_]{2,})=(.+)$")
    WINDOWS_HOME_PREFIX_RE = re.compile(r"^[A-Za-z]:\\\\Users\\\\", re.IGNORECASE)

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

        total_path_matches = 0
        redacted, count = self.UNIX_HOME_PATH_RE.subn("<LOCAL_PATH>", redacted)
        total_path_matches += count
        redacted, count = self.WINDOWS_HOME_PATH_RE.subn("<LOCAL_PATH>", redacted)
        total_path_matches += count
        if total_path_matches:
            findings.append("local_path")

        def _replace_env(match: re.Match[str]) -> str:
            key = match.group(1)
            value = match.group(2).strip()
            lowered_key = key.lower()
            if any(token in lowered_key for token in ("token", "key", "secret", "password")):
                findings.append("env_secret")
                return f"{key}=<SECRET>"
            if value.startswith("/Users/") or value.startswith("/home/") or self.WINDOWS_HOME_PREFIX_RE.match(value):
                findings.append("env_path")
                return f"{key}=<LOCAL_PATH>"
            return match.group(0)

        redacted = self.ENV_ASSIGNMENT_RE.sub(_replace_env, redacted)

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
