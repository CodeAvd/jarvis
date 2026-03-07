from __future__ import annotations

from datetime import date

from jarvis.orchestrator import JarvisOrchestrator
from jarvis.safety_service import SafetyService
from jarvis.services.planner_service import PlannerService, _PlannerResponseRaw


class StubGateway:
    def __init__(self, payload: _PlannerResponseRaw) -> None:
        self.payload = payload

    def is_available(self) -> bool:
        return True

    def complete_structured(self, **kwargs):
        return self.payload


def test_planner_normalizes_string_time_blocks(settings, store):
    payload = _PlannerResponseRaw(
        energy_score="6",
        recovery_mode=False,
        hard_constraints=["Interview Sprint"],
        top_3=["Complete Go task", "Stretch", "Review"],
        time_blocks=[
            '{"label":"Warmup","start":"08:00","end":"08:20","category":"movement"}',
            "10:30 - 11:00: Movement - Stretching session",
            "11:00 - 11:30: Admin - Daily review",
        ],
        movement="20-minute light stretch",
        admin_tasks=["Check notifications"],
        reflection_prompt="What helped focus?",
        why_this_plan="Keep the day constrained and recovery-friendly.",
    )
    planner = PlannerService(settings=settings, gateway=StubGateway(payload), store=store)

    result = planner.generate_plan_result(target_date=date.today(), energy_score=6)

    assert result.ok is True
    assert result.source == "live"
    assert result.plan is not None
    assert result.plan.time_blocks[0].start == "08:00"
    assert result.plan.time_blocks[0].category == "movement"


def test_planner_locally_repairs_missing_time_blocks(settings, store):
    payload = _PlannerResponseRaw(
        energy_score=6,
        recovery_mode=False,
        hard_constraints=[],
        top_3=["Complete Go task", "Morning mobility", "Admin review"],
        time_blocks=[],
        movement="15-minute mobility routine",
        admin_tasks=["Clear critical messages"],
        reflection_prompt="What helped focus?",
        why_this_plan="Keep the day constrained and balanced.",
    )
    planner = PlannerService(settings=settings, gateway=StubGateway(payload), store=store)

    result = planner.generate_plan_result(target_date=date.today(), energy_score=6)

    assert result.ok is True
    assert result.source == "live"
    assert result.plan is not None
    assert len(result.plan.time_blocks) >= 3
    assert any(block.category == "deep_work" for block in result.plan.time_blocks)
    assert any(block.category == "movement" for block in result.plan.time_blocks)
    assert any(block.category == "recovery" for block in result.plan.time_blocks)


def test_planner_parses_time_blocks_with_inline_category_label(settings, store):
    payload = _PlannerResponseRaw(
        energy_score=6,
        recovery_mode=False,
        hard_constraints=[],
        top_3=["Complete Go task", "Stretch", "Review"],
        time_blocks=[
            "09:00 - 10:30 Deep Work: Go task implementation",
            "10:30 - 10:50 Movement: Stretching session",
            "11:30 - End of day: Dedicated recovery mode",
        ],
        movement="20-minute stretch",
        admin_tasks=["Review inbox"],
        reflection_prompt="What helped focus?",
        why_this_plan="Keep the day constrained and recovery-friendly.",
    )
    planner = PlannerService(settings=settings, gateway=StubGateway(payload), store=store)

    result = planner.generate_plan_result(target_date=date.today(), energy_score=6)

    assert result.ok is True
    assert result.plan is not None
    assert result.plan.time_blocks[0].category == "deep_work"
    assert result.plan.time_blocks[1].category == "movement"
    assert result.plan.time_blocks[2].category == "recovery"


def test_orchestrator_does_not_persist_failed_live_plan(settings, store, sync, orchestrator):
    bad_payload = _PlannerResponseRaw(
        energy_score=6,
        recovery_mode=False,
        hard_constraints=[],
        top_3=[],
        time_blocks=["completely unparseable block"],
        movement="",
        admin_tasks=[],
        reflection_prompt="",
        why_this_plan="",
    )
    orchestrator.planner_service = PlannerService(
        settings=settings,
        gateway=StubGateway(bad_payload),
        store=store,
    )

    response = orchestrator.handle_text("99", "/plan")

    assert response.kind == "planner_error"
    assert store.get_daily_plan(f"daily/{date.today().isoformat()}") is None
    daily_path = settings.obsidian_vault_path / settings.vault_namespace / "Daily" / f"{date.today().isoformat()}.md"
    assert not daily_path.exists()
