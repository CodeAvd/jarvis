from __future__ import annotations

import argparse

from ..config import get_settings
from ..llm_gateway import LLMGateway
from ..rebench.artifacts import write_json
from ..rebench.backbone import BackboneEvaluator
from ..rebench.examples import load_sample_tasks
from ..rebench.judge_service import JudgeService
from ..rebench.sandbox_runner import SandboxRunner


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Jarvis backbone evaluation example.")
    parser.add_argument("--stub-judge", action="store_true", help="Use heuristic judges instead of live LLM calls.")
    parser.add_argument("--backend", choices=["stub", "docker"], default="stub")
    args = parser.parse_args()

    settings = get_settings()
    sandbox_runner = SandboxRunner(settings=settings, backend=args.backend)
    gateway = None if args.stub_judge else LLMGateway(settings)
    judge_service = JudgeService(settings=settings, gateway=gateway)
    evaluator = BackboneEvaluator(
        settings=settings,
        sandbox_runner=sandbox_runner,
        judge_service=judge_service,
    )
    result = evaluator.evaluate_tasks(load_sample_tasks())
    summary_path = settings.rebench_artifacts_dir / "backbone_example" / "backbone_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(summary_path, result.model_dump(mode="json"))
    print(f"Saved backbone summary: {summary_path}")
    print(f"passed_tasks={result.passed_tasks}")
    print(f"failed_tasks={result.failed_tasks}")
    print(f"judge_pass_rate={result.judge_pass_rate}")


if __name__ == "__main__":
    main()
