from __future__ import annotations

from ..config import get_settings


def main() -> None:
    settings = get_settings()
    checks = {
        "bot_token_present": bool(settings.telegram_bot_token),
        "bot_owner_present": settings.telegram_owner_user_id is not None,
        "openrouter_present": bool(settings.openrouter_api_key),
        "vault_exists": settings.obsidian_vault_path.exists(),
        "sqlite_parent_exists": settings.sqlite_path.parent.exists(),
        "chroma_path_exists": settings.chroma_path.exists(),
        "timezone": settings.timezone,
        "vault_path": str(settings.obsidian_vault_path),
    }
    for key, value in checks.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
