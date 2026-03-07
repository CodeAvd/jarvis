from __future__ import annotations


def test_review_creates_db_and_markdown(orchestrator, store):
    response = orchestrator.handle_text("55", "/review сделал зарядку\nне успел закрыть все задачи")

    assert response.kind == "review"
    review = store.list_review_notes()[0]
    note_path = orchestrator.sync.settings.obsidian_vault_path / orchestrator.sync.relative_path_for_note(review)
    assert note_path.exists()
    assert "Review" in note_path.read_text(encoding="utf-8")
