from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from jarvis.rebench.sandbox_runner import SandboxConfigurationError, SandboxRunner
from jarvis.rebench.schemas import (
    ContextDependency,
    EvalTaskSpec,
    InterfaceContract,
    SandboxRunRequest,
    SandboxStatus,
    SimulatedSandboxError,
)


def _task() -> EvalTaskSpec:
    return EvalTaskSpec(
        task_id="sandbox-task",
        title="Sandbox task",
        problem_statement="Validate stub execution",
        workspace_source="tests/fixtures/rebench/sample_workspace",
        agent_command="python -c \"print('ok')\"",
        target_test_commands=["python -m unittest tests.test_target"],
        regression_test_commands=["python -m unittest tests.test_regression"],
        interface_contract=InterfaceContract(entrypoints=["app/math_ops.py:add"]),
        context_dependencies=[ContextDependency(path="app/math_ops.py", reason="target")],
    )


def test_stub_runner_injects_syntax_error(settings) -> None:
    runner = SandboxRunner(settings=settings, backend="stub")
    request = SandboxRunRequest(
        run_id="stub-run",
        task=_task(),
        artifacts_dir=settings.rebench_artifacts_dir / "stub-run",
        policy=runner.default_policy(),
        attempt_index=1,
        max_attempts=3,
        simulate_error=SimulatedSandboxError.SYNTAX_ERROR,
    )

    result = runner.run(request)

    assert result.status == SandboxStatus.FAILED
    assert result.failure_summary == "syntax_error"
    assert "SyntaxError" in result.stderr_path.read_text(encoding="utf-8")


def test_stub_runner_timeout_marks_timed_out(settings) -> None:
    runner = SandboxRunner(settings=settings, backend="stub")
    request = SandboxRunRequest(
        run_id="timeout-run",
        task=_task(),
        artifacts_dir=settings.rebench_artifacts_dir / "timeout-run",
        policy=runner.default_policy(),
        attempt_index=1,
        max_attempts=3,
        simulate_error=SimulatedSandboxError.TIMEOUT,
    )

    result = runner.run(request)

    assert result.status == SandboxStatus.TIMED_OUT
    assert result.timed_out is True
    assert result.exit_code is None


def test_docker_command_builder_disables_network_and_keeps_env_allowlist(settings) -> None:
    runner = SandboxRunner(settings=settings, backend="docker")
    policy = runner.default_policy()

    command = runner._build_docker_command(
        "python -m unittest tests.test_target",
        settings.rebench_artifacts_dir,
        policy,
        container_name="jarvis-rebench-test",
    )

    assert "--network" in command
    assert "none" in command
    assert "--env" in command
    assert "PYTHONUNBUFFERED=1" in command
    assert any(token.endswith(":/jarvis_src:ro") for token in command)
    assert all(".env" not in token for token in command)


def test_prepare_workspace_creates_pristine_and_mutable_copies(settings, tmp_path: Path) -> None:
    runner = SandboxRunner(settings=settings, backend="stub")
    prepared = runner.prepare_workspace(_task(), tmp_path / "attempt_1")

    mutable_file = prepared.workspace_dir / "app" / "math_ops.py"
    mutable_file.write_text("changed\n", encoding="utf-8")

    assert (prepared.pristine_dir / "app" / "math_ops.py").read_text(encoding="utf-8") != "changed\n"
    assert (prepared.workspace_dir / "tests" / "test_target.py").exists()


def test_ensure_runtime_ready_builds_missing_image(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = SandboxRunner(settings=settings, backend="docker")
    calls: list[list[str]] = []

    def fake_run_cli(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(args, 1, "", "missing")
        return subprocess.CompletedProcess(args, 0, "ok", "")

    monkeypatch.setattr("jarvis.rebench.sandbox_runner.shutil.which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner, "_run_cli", fake_run_cli)

    runner.ensure_runtime_ready()

    assert any(command[:2] == ["docker", "build"] for command in calls)


def test_ensure_runtime_ready_requires_docker_binary(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = SandboxRunner(settings=settings, backend="docker")
    monkeypatch.setattr("jarvis.rebench.sandbox_runner.shutil.which", lambda _: None)

    with pytest.raises(SandboxConfigurationError):
        runner.ensure_runtime_ready()
