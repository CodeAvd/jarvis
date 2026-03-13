from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_obsidian_vault_path() -> Path:
    return Path.home() / "Documents" / "Obsidian Vault"


def _default_seed_source_dir() -> Path:
    return Path.home() / "study"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Jarvis v1"
    environment: str = "development"
    timezone: str = "Europe/Moscow"
    telegram_bot_token: str = ""
    telegram_owner_user_id: int | None = None
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    default_model: str = "google/gemini-3.1-flash-lite-preview"
    router_model: str = "meta-llama/llama-3.1-8b-instruct"
    planner_model: str = "google/gemini-3.1-flash-lite-preview"
    review_model: str = "google/gemini-3.1-flash-lite-preview"
    weekly_model: str = "anthropic/claude-4.6-sonnet"
    fallback_model: str = "google/gemini-3.1-flash-lite-preview"
    judge_model: str = "google/gemini-3.1-flash-lite-preview"
    live_agent_model: str = "anthropic/claude-haiku-4.5"
    embed_model: str = "local://hash-embedding"
    voice_feature_enabled: bool = False
    openai_api_key: str = ""
    transcription_model: str = "gpt-4o-mini-transcribe"
    obsidian_vault_path: Path = Field(default_factory=_default_obsidian_vault_path)
    seed_source_dir: Path = Field(default_factory=_default_seed_source_dir)
    vault_namespace: str = "Jarvis"
    data_dir: Path = Field(default_factory=lambda: _repo_root() / ".data")
    sqlite_path: Path = Field(default_factory=lambda: _repo_root() / ".data" / "jarvis.db")
    chroma_path: Path = Field(default_factory=lambda: _repo_root() / ".data" / "chroma")
    logs_dir: Path = Field(default_factory=lambda: _repo_root() / ".data" / "logs")
    backups_dir: Path = Field(default_factory=lambda: _repo_root() / ".data" / "backups")
    audio_dir: Path = Field(default_factory=lambda: _repo_root() / ".data" / "audio")
    rebench_artifacts_dir: Path = Field(default_factory=lambda: _repo_root() / ".data" / "rebench" / "runs")
    sandbox_dockerfile_path: Path = Field(default_factory=lambda: _repo_root() / "Dockerfile.sandbox")
    retry_queue_path: Path = Field(
        default_factory=lambda: _repo_root() / ".data" / "retry_queue.jsonl"
    )
    planner_smoke_status_path: Path = Field(
        default_factory=lambda: _repo_root() / ".data" / "planner_smoke_status.json"
    )
    sync_interval_seconds: int = 60
    note_lock_timeout_seconds: float = 2.0
    owner_name: str = "Grigorii Avdeev"
    owner_email: str = ""
    owner_phone: str = ""
    llm_timeout_seconds: int = 45
    llm_max_retries: int = 2
    sandbox_backend: str = "stub"
    sandbox_image: str = "python:3.12-slim"
    sandbox_image_tag: str = "jarvis/rebench-sandbox:latest"
    sandbox_build_if_missing: bool = True
    sandbox_timeout_seconds: int = 120
    sandbox_memory_mb: int = 512
    sandbox_cpu_count: float = 1.0
    sandbox_network_enabled: bool = False
    sandbox_max_attempts: int = 3
    judge_backoff_base_seconds: float = 1.0
    judge_backoff_max_seconds: float = 8.0

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_path.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.rebench_artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.obsidian_namespace_path.mkdir(parents=True, exist_ok=True)

    @property
    def repo_root(self) -> Path:
        return _repo_root()

    @property
    def obsidian_namespace_path(self) -> Path:
        return self.obsidian_vault_path / self.vault_namespace


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
