from __future__ import annotations

import argparse

from ..config import Settings, get_settings
from ..llm_gateway import LLMGateway
from ..rebench.agent_service import AgentService
from ..rebench.artifacts import write_json
from ..rebench.backbone import BackboneEvaluator
from ..rebench.examples import load_live_tasks, load_sample_tasks, load_task_by_id
from ..rebench.judge_service import JudgeService
from ..rebench.sandbox_runner import SandboxRunner


def _build_settings(base: Settings, *, agent_model: str | None) -> Settings:
    if not agent_model:
        return base
    return base.model_copy(update={"live_agent_model": agent_model})


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Jarvis backbone evaluation.")
    parser.add_argument("--live", action="store_true", help="Enable OpenRouter live judges and live patch agent.")
    parser.add_argument("--backend", choices=["stub", "docker"], default="stub")
    parser.add_argument("--task-id", default=None, help="Run a single task by id.")
    parser.add_argument("--rebuild-image", action="store_true", help="Force a Docker sandbox image rebuild before running.")
    parser.add_argument("--agent-model", default=None, help="Override LIVE_AGENT_MODEL for this run.")
    args = parser.parse_args()

    settings = _build_settings(get_settings(), agent_model=args.agent_model)
    gateway = LLMGateway(settings)
    sandbox_runner = SandboxRunner(settings=settings, backend=args.backend)
    judge_service = JudgeService(settings=settings, gateway=gateway if args.live else None)
    agent_service = AgentService(settings=settings, gateway=gateway) if args.live else None

    if args.backend == "docker":
        sandbox_runner.ensure_runtime_ready(rebuild_image=args.rebuild_image)

    if args.task_id:
        task = load_task_by_id(args.task_id, include_live=True)
        tasks = [task]
    elif args.live:
        tasks = load_live_tasks()
    else:
        tasks = load_sample_tasks()

    evaluator = BackboneEvaluator(
        settings=settings,
        sandbox_runner=sandbox_runner,
        judge_service=judge_service,
        agent_service=agent_service,
    )
    result = evaluator.evaluate_tasks(tasks)

    output_dir = settings.rebench_artifacts_dir / "backbone_eval"
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "backbone_summary.json"
    write_json(summary_path, result.model_dump(mode="json"))

    print(f"Saved backbone summary: {summary_path}")
    print(f"tasks={result.total_tasks}")
    print(f"passed_tasks={result.passed_tasks}")
    print(f"failed_tasks={result.failed_tasks}")
    print(f"judge_pass_rate={result.judge_pass_rate}")


if __name__ == "__main__":
    main()
