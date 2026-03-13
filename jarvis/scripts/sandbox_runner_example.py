from __future__ import annotations

import argparse

from ..config import get_settings
from ..rebench.artifacts import write_json
from ..rebench.examples import load_sample_tasks
from ..rebench.sandbox_runner import SandboxRunner
from ..rebench.schemas import SandboxRunRequest, SimulatedSandboxError


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Jarvis sandbox example.")
    parser.add_argument("--backend", choices=["stub", "docker"], default="stub")
    parser.add_argument(
        "--simulate-error",
        choices=[error.value for error in SimulatedSandboxError],
        default=None,
        help="Inject a stub failure mode for local smoke tests.",
    )
    args = parser.parse_args()

    settings = get_settings()
    task = load_sample_tasks()[0]
    runner = SandboxRunner(settings=settings, backend=args.backend)
    policy = runner.default_policy()
    request = SandboxRunRequest(
        run_id="sandbox-example",
        task=task,
        artifacts_dir=settings.rebench_artifacts_dir / "sandbox-example",
        policy=policy,
        attempt_index=1,
        max_attempts=task.max_attempts,
        simulate_error=SimulatedSandboxError(args.simulate_error) if args.simulate_error else None,
    )
    result = runner.run(request)
    summary_path = request.artifacts_dir / "summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(summary_path, result.model_dump(mode="json"))
    print(f"Saved sandbox summary: {summary_path}")
    print(f"status={result.status.value}")
    print(f"target_tests_passed={result.target_tests_passed}")
    print(f"regression_tests_passed={result.regression_tests_passed}")


if __name__ == "__main__":
    main()
