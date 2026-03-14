from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from jarvis.scripts.seed_importer import _discover_sources, import_file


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


def test_seed_importer_prefers_repo_root_sources(tmp_path):
    repo_root = tmp_path / "repo"
    seed_root = tmp_path / "seed"
    repo_root.mkdir()
    seed_root.mkdir()

    (repo_root / "PLAN.md").write_text("# Repo plan", encoding="utf-8")
    (seed_root / "PLAN.md").write_text("# Seed plan", encoding="utf-8")
    (seed_root / "RULES.md").write_text("# Rules", encoding="utf-8")

    settings = SimpleNamespace(repo_root=repo_root, seed_source_dir=seed_root)

    sources = dict(_discover_sources(settings))

    assert sources[repo_root / "PLAN.md"] == "hard_constraint"
    assert seed_root / "PLAN.md" not in sources
    assert sources[seed_root / "RULES.md"] == "hard_constraint"
