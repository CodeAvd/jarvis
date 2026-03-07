from __future__ import annotations


def test_low_energy_creates_recovery_plan(store, gateway, settings):
    from jarvis.services.planner_service import PlannerService

    planner = PlannerService(settings=settings, gateway=gateway, store=store)
    plan = planner.generate_plan(energy_score=3)

    assert plan.recovery_mode is True
    assert len(plan.top_3) <= 3
    assert any(block.category == "recovery" for block in plan.time_blocks)

