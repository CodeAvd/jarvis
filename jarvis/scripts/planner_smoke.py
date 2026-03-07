from __future__ import annotations

import argparse
import json
from datetime import date

from ..config import get_settings
from ..db_sqlite import SQLiteStore
from ..llm_gateway import LLMGateway
from ..services.planner_service import PlannerService


def main() -> None:
    parser = argparse.ArgumentParser(description="Run live planner smoke checks.")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--energy", type=int, default=6)
    args = parser.parse_args()

    settings = get_settings()
    store = SQLiteStore(settings.sqlite_path)
    planner = PlannerService(
        settings=settings,
        gateway=LLMGateway(settings),
        store=store,
    )

    successes = 0
    failures: list[str] = []
    for index in range(args.runs):
        result = planner.generate_plan_result(
            target_date=date.today(),
            energy_score=args.energy,
        )
        if result.ok and result.source == "live" and result.plan:
            successes += 1
            print(f"run_{index + 1}=ok live_plan_id={result.plan.id}")
            continue
        failures.append(result.failure_reason or result.user_message or "unknown failure")
        print(f"run_{index + 1}=failed reason={failures[-1]}")
        break

    status = {
        "required_runs": args.runs,
        "successful_runs": successes,
        "passed": successes == args.runs,
        "energy_score": args.energy,
        "planner_model": settings.planner_model,
        "failures": failures,
    }
    settings.planner_smoke_status_path.write_text(
        json.dumps(status, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if not status["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
