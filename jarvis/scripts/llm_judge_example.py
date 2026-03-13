from __future__ import annotations

import argparse

from ..config import get_settings
from ..llm_gateway import LLMGateway
from ..rebench.artifacts import write_json
from ..rebench.examples import load_sample_tasks
from ..rebench.judge_service import JudgeService
from ..rebench.sandbox_runner import SandboxRunner
from ..rebench.schemas import SandboxRunRequest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Jarvis SWE-rebench judge example.")
    parser.add_argument("--stub", action="store_true", help="Use heuristic judges instead of live LLM calls.")
    args = parser.parse_args()

    settings = get_settings()
    task = load_sample_tasks()[0]
    runner = SandboxRunner(settings=settings, backend="stub")
    policy = runner.default_policy()
    request = SandboxRunRequest(
        run_id="judge-example",
        task=task,
        artifacts_dir=settings.rebench_artifacts_dir / "judge-example",
        policy=policy,
        attempt_index=1,
        max_attempts=task.max_attempts,
    )
    run_result = runner.run(request)

    gateway = None if args.stub else LLMGateway(settings)
    judge_service = JudgeService(settings=settings, gateway=gateway)
    evaluation = judge_service.evaluate_post_run(task, run_result, max_attempts=task.max_attempts)
    output_path = request.artifacts_dir / "judge_summary.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        output_path,
        {
            "task_id": task.task_id,
            "judge_input": evaluation.judge_input.model_dump(mode="json"),
            "judge_summary": evaluation.aggregate.model_dump(mode="json"),
        },
    )
    print(f"Saved judge summary: {output_path}")
    print(f"final_decision={evaluation.aggregate.final_decision.value}")
    print(f"verdict_count={len(evaluation.aggregate.verdicts)}")


if __name__ == "__main__":
    main()
