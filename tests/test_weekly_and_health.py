from __future__ import annotations

from datetime import date, timedelta

from jarvis.schemas import ReviewNote, UsageEvent


def test_weekly_creates_note(orchestrator, store):
    start = date.today() - timedelta(days=6)
    for offset in range(7):
        note_date = start + timedelta(days=offset)
        store.save_review_note(
            ReviewNote(
                id=f"review/test-{offset}",
                source="telegram",
                review_date=note_date.isoformat(),
                wins=["делал зарядку"],
                blockers=["устал после ремонта"],
                carry_over=["Go task"],
                tomorrow_adjustment="Сделать день легче",
            )
        )

    response = orchestrator.handle_text("weekly-1", "/weekly")

    assert response.kind == "weekly"
    weekly_notes = store.list_weekly_review_notes()
    assert weekly_notes
    note_path = orchestrator.sync.settings.obsidian_vault_path / orchestrator.sync.relative_path_for_note(weekly_notes[0])
    assert note_path.exists()

def test_health_reports_usage_snapshot(orchestrator, store):
    store.save_usage_event(
        UsageEvent(
            service="planner",
            model="openrouter/google/gemini-3.1-flash-lite-preview",
            prompt_tokens=100,
            completion_tokens=25,
            total_tokens=125,
            estimated_cost_usd=0.00125,
        )
    )

    response = orchestrator.handle_text("health-1", "/health")

    assert response.kind == "health"
    assert "Prompt tokens: 100" in response.text
    assert "Estimated cost USD: 0.00125" in response.text
