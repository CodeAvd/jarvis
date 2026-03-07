from __future__ import annotations

from pathlib import Path

from jarvis.scripts.seed_importer import import_file


def test_seed_importer_creates_profile_facts(tmp_path, store, sync, vector_store):
    source = tmp_path / "owner_profile.md"
    source.write_text(
        "# Owner\n\n## Identity\n- Name: Grigorii\n\n## Work\n- Role: Lead Support\n",
        encoding="utf-8",
    )

    facts = import_file(source, store=store, sync=sync, vector=vector_store, category="identity")

    assert len(facts) == 2
    assert store.list_profile_facts()
    created = list((sync.settings.obsidian_vault_path / sync.settings.vault_namespace).rglob("*.md"))
    assert created

