from __future__ import annotations

from pathlib import Path

from jarvis.rebench.artifacts import build_run_id, required_artifact_paths
from jarvis.rebench.schemas import (
    AgentMode,
    ContextDependency,
    EvalTaskSpec,
    InterfaceContract,
    PatchProposal,
    SandboxPolicy,
    SandboxRunRequest,
)


def test_eval_task_spec_clamps_max_attempts() -> None:
    spec = EvalTaskSpec(
        task_id="demo",
        title="Demo",
        problem_statement="Run a task",
        workspace_source="tests/fixtures/rebench/sample_workspace",
        agent_command="python -c \"print('ok')\"",
        target_test_commands=["python -m unittest tests.test_target"],
        regression_test_commands=["python -m unittest tests.test_regression"],
        interface_contract=InterfaceContract(),
        context_dependencies=[ContextDependency(path="app/math_ops.py", module="app.math_ops", reason="target")],
        max_attempts=99,
    )

    assert spec.max_attempts == 10


def test_sandbox_request_normalizes_attempt_fields(settings) -> None:
    policy = SandboxPolicy(backend="stub")
    spec = EvalTaskSpec(
        task_id="demo",
        title="Demo",
        problem_statement="Run a task",
        workspace_source="tests/fixtures/rebench/sample_workspace",
        agent_command="python -c \"print('ok')\"",
        target_test_commands=["python -m unittest tests.test_target"],
        regression_test_commands=["python -m unittest tests.test_regression"],
        interface_contract=InterfaceContract(),
        context_dependencies=[ContextDependency(path="app/math_ops.py", reason="target")],
    )

    request = SandboxRunRequest(
        run_id="demo-run",
        task=spec,
        artifacts_dir=settings.rebench_artifacts_dir / "demo-run",
        policy=policy,
        attempt_index=0,
        max_attempts=0,
    )

    assert request.attempt_index == 1
    assert request.max_attempts == 1


def test_artifact_path_builder_returns_expected_files(tmp_path: Path) -> None:
    run_dir = tmp_path / build_run_id("task/demo")
    paths = required_artifact_paths(run_dir, 2)

    assert run_dir / "input_spec.json" in paths
    assert run_dir / "verdict.json" in paths
    assert run_dir / "attempt_1" / "stdout.log" in paths
    assert run_dir / "attempt_2" / "judge_verdicts.json" in paths


def test_live_eval_task_spec_preserves_curated_agent_fields() -> None:
    spec = EvalTaskSpec(
        task_id="live-demo",
        title="Live demo",
        problem_statement="Generate a patch",
        workspace_source="tests/fixtures/rebench/live_iso8601_bug",
        agent_command="python -c \"print('fallback')\"",
        agent_mode=AgentMode.OPENROUTER_PATCH,
        candidate_paths=["app/iso8601_parser.py"],
        context_paths=["tests/test_target.py"],
        target_test_commands=["python -m pytest -q tests/test_target.py"],
        regression_test_commands=["python -m pytest -q tests/test_regression.py"],
        interface_contract=InterfaceContract(entrypoints=["app/iso8601_parser.py:parse_iso8601"]),
        context_dependencies=[ContextDependency(path="app/iso8601_parser.py", reason="parser")],
    )

    assert spec.agent_mode == AgentMode.OPENROUTER_PATCH
    assert spec.candidate_paths == ["app/iso8601_parser.py"]
    assert spec.context_paths == ["tests/test_target.py"]


def test_patch_proposal_and_artifact_builder_include_live_outputs(tmp_path: Path) -> None:
    proposal = PatchProposal(
        summary="Fix UTC normalization.",
        patch="--- a/app/iso8601_parser.py\n+++ b/app/iso8601_parser.py\n",
        touched_files=["app/iso8601_parser.py"],
    )
    run_dir = tmp_path / build_run_id("task/live-demo")
    paths = required_artifact_paths(run_dir, 1, include_backbone_report=True, include_agent_patch=True)

    assert proposal.touched_files == ["app/iso8601_parser.py"]
    assert run_dir / "backbone_report.json" in paths
    assert run_dir / "agent_patch.diff" in paths
    assert run_dir / "attempt_1" / "agent_patch.diff" in paths
