from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import uuid4

from ..config import get_settings
from ..db_sqlite import SQLiteStore
from ..memory_vector import MemoryVectorStore
from ..obsidian_sync import ObsidianSync
from ..schemas import NoteSource, ProfileFact


def parse_sections(path: Path) -> dict[str, str]:
    content = path.read_text(encoding="utf-8", errors="ignore")
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in content.splitlines():
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            current = line.removeprefix("## ").strip()
            sections.setdefault(current, [])
            continue
        if current is None:
            continue
        sections[current].append(line)
    return {key: "\n".join(value).strip() for key, value in sections.items() if any(item.strip() for item in value)}


def import_file(path: Path, *, store: SQLiteStore, sync: ObsidianSync, vector: MemoryVectorStore, category: str) -> list[ProfileFact]:
    facts: list[ProfileFact] = []
    for section, body in parse_sections(path).items():
        fact = ProfileFact(
            id=f"profile/{uuid4().hex[:12]}",
            source=NoteSource.FILE_SCAN,
            category=category,
            field_name=section.lower().replace(" ", "_"),
            field_value=body[:4000],
            evidence_source=str(path),
        )
        facts.append(fact)
        store.save_profile_fact(fact)
        sync.upsert_note(fact)
        vector.add(
            item_id=fact.id,
            document=f"{section}\n{body[:4000]}",
            metadata={"type": fact.type.value, "category": fact.category, "source": str(path)},
        )
    return facts


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Jarvis with owner and hard constraint documents.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    _assert_planner_smoke_gate(settings, dry_run=args.dry_run)
    store = SQLiteStore(settings.sqlite_path)
    sync = ObsidianSync(settings, store)
    vector = MemoryVectorStore(settings)

    sources = _discover_sources(settings)
    imported = 0
    for path, category in sources:
        if not path.exists():
            continue
        if args.dry_run:
            print(f"[dry-run] would import {path}")
            continue
        imported += len(import_file(path, store=store, sync=sync, vector=vector, category=category))
    if not args.dry_run:
        print(f"Imported {imported} profile facts")


def _assert_planner_smoke_gate(settings, *, dry_run: bool) -> None:
    if dry_run:
        return
    path = settings.planner_smoke_status_path
    if not path.exists():
        raise SystemExit(
            "Planner smoke gate missing. Run `uv run python -m jarvis.scripts.planner_smoke` and get 5/5 live successes before real import."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not payload.get("passed"):
        raise SystemExit(
            "Planner smoke gate failed. Real seed import is blocked until live planner reaches the required success bar."
        )


def _discover_sources(settings) -> list[tuple[Path, str]]:
    specs = [
        ("owner_profile.md", "identity"),
        ("PLAN.md", "hard_constraint"),
        ("RULES.md", "hard_constraint"),
        ("DAILY_QUEUE.md", "hard_constraint"),
    ]
    roots = [settings.repo_root, settings.seed_source_dir]
    sources: list[tuple[Path, str]] = []

    for filename, category in specs:
        for root in roots:
            candidate = root / filename
            if candidate.exists():
                sources.append((candidate, category))
                break

    return sources


if __name__ == "__main__":
    main()
