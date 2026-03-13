from __future__ import annotations

from jarvis.utils.redaction import Redactor


def test_redaction_masks_local_paths_and_env_secrets(settings) -> None:
    redactor = Redactor(settings)

    result = redactor.redact_for_cloud(
        "OPENROUTER_API_KEY=sk-super-secret\n"
        "OBSIDIAN_VAULT_PATH=/Users/grisaavdeev/Documents/Obsidian Vault\n"
        "See /Users/grisaavdeev/Desktop/digdigdie/.env for details.\n"
    )

    assert "<SECRET>" in result.redacted_text
    assert "<LOCAL_PATH>" in result.redacted_text
    assert "env_secret" in result.findings
    assert "local_path" in result.findings


def test_redaction_masks_windows_style_paths(settings) -> None:
    redactor = Redactor(settings)

    result = redactor.redact_for_cloud(
        "VAULT_PATH=C:\\\\Users\\\\grisa\\\\Documents\\\\Vault\n"
        "Open C:\\\\Users\\\\grisa\\\\Desktop\\\\jarvis\\\\.env next.\n"
    )

    assert "<LOCAL_PATH>" in result.redacted_text
    assert "C:\\\\Users\\\\grisa" not in result.redacted_text
