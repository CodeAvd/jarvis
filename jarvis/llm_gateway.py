from __future__ import annotations

import time
from typing import Any, TypeVar

from pydantic import BaseModel

from .config import Settings
from .db_sqlite import SQLiteStore
from .schemas import UsageEvent
from .utils.jsonl import append_jsonl

try:
    import instructor
    from litellm import completion
except ImportError:  # pragma: no cover - exercised in environments without deps
    instructor = None
    completion = None

T = TypeVar("T", bound=BaseModel)


class LLMGateway:
    def __init__(self, settings: Settings, store: SQLiteStore | None = None) -> None:
        self.settings = settings
        self.store = store
        self.client = instructor.from_litellm(completion) if instructor and completion else None

    def is_available(self) -> bool:
        return bool(self.client and self.settings.openrouter_api_key)

    def complete_structured(
        self,
        *,
        messages: list[dict[str, str]],
        response_model: type[T],
        model_alias: str = "default_model",
        metadata: dict[str, Any] | None = None,
        temperature: float | None = None,
        response_format: dict[str, Any] | None = None,
        extra_completion_kwargs: dict[str, Any] | None = None,
    ) -> T:
        if not self.is_available():
            raise RuntimeError("LLM gateway is not configured")

        model_name = self._normalize_model_name(getattr(self.settings, model_alias))
        started = time.monotonic()
        completion_kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "response_model": response_model,
            "api_key": self.settings.openrouter_api_key,
            "base_url": self.settings.openrouter_base_url,
            "max_retries": self.settings.llm_max_retries,
            "timeout": self.settings.llm_timeout_seconds,
        }
        if temperature is not None:
            completion_kwargs["temperature"] = temperature
        if response_format is not None:
            completion_kwargs["response_format"] = response_format
        if extra_completion_kwargs:
            completion_kwargs.update(extra_completion_kwargs)
        try:
            parsed = self.client.chat.completions.create(**completion_kwargs)
        except Exception as exc:
            append_jsonl(
                self.settings.logs_dir / "llm_errors.jsonl",
                {
                    "model": model_name,
                    "model_alias": model_alias,
                    "metadata": metadata or {},
                    "temperature": temperature,
                    "response_format": response_format,
                    "error": str(exc),
                },
            )
            raise
        duration_ms = round((time.monotonic() - started) * 1000, 2)
        append_jsonl(
            self.settings.logs_dir / "llm_requests.jsonl",
            {
                "model": model_name,
                "model_alias": model_alias,
                "duration_ms": duration_ms,
                "metadata": metadata or {},
                "temperature": temperature,
                "response_format": response_format,
                "response_type": response_model.__name__,
            },
        )
        self._save_usage_event(parsed=parsed, model_name=model_name, metadata=metadata or {})
        return parsed

    def _normalize_model_name(self, model_name: str) -> str:
        if "openrouter.ai" in self.settings.openrouter_base_url and not model_name.startswith("openrouter/"):
            return f"openrouter/{model_name}"
        return model_name

    def _save_usage_event(self, *, parsed: T, model_name: str, metadata: dict[str, Any]) -> None:
        if self.store is None:
            return
        raw_response = getattr(parsed, "_raw_response", None)
        usage = getattr(raw_response, "usage", None)
        hidden = getattr(raw_response, "_hidden_params", {}) or {}
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total_tokens = int(getattr(usage, "total_tokens", prompt_tokens + completion_tokens) or 0)
        estimated_cost_usd = float(hidden.get("response_cost") or 0.0)
        service_name = str(metadata.get("service", "unknown"))
        event = UsageEvent(
            service=service_name,
            model=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=estimated_cost_usd,
            metadata=metadata,
        )
        self.store.save_usage_event(event)
