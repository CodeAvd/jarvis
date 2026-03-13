from __future__ import annotations

import pytest

from jarvis.rebench.judge_service import JudgeService
from jarvis.rebench.schemas import (
    ContextDependency,
    EvalTaskSpec,
    InterfaceContract,
    JudgeDecision,
    JudgeVerdict,
    SandboxRunResult,
    SandboxStatus,
)


class JsonModeFallbackGateway:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def is_available(self) -> bool:
        return True

    def complete_structured(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("response_format"):
            raise TypeError("response_format not supported")
        return JudgeVerdict(
            judge_name="wrong_name",
            decision=JudgeDecision.PASS,
            confidence=0.8,
            reasons=["fallback path worked"],
            recommended_next_action="Proceed.",
        )


class RateLimitGateway:
    def __init__(self) -> None:
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def complete_structured(self, **kwargs):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("429 rate limit")
        judge_name = kwargs["metadata"]["judge_name"]
        return JudgeVerdict(
            judge_name=judge_name,
            decision=JudgeDecision.PASS,
            confidence=0.9,
            reasons=["transient failure recovered"],
            recommended_next_action="Proceed.",
        )


def _task() -> EvalTaskSpec:
    return EvalTaskSpec(
        task_id="judge-task",
        title="Judge task",
        problem_statement="Validate judge behavior",
        workspace_source="tests/fixtures/rebench/sample_workspace",
        agent_command="python -c \"print('ok')\"",
        target_test_commands=["python -m unittest tests.test_target"],
        regression_test_commands=["python -m unittest tests.test_regression"],
        interface_contract=InterfaceContract(entrypoints=["app/math_ops.py:add"]),
        context_dependencies=[ContextDependency(path="app/math_ops.py", module="app.math_ops", reason="target")],
    )


def test_preflight_blocks_missing_context_dependencies(settings) -> None:
    task = _task().model_copy(update={"context_dependencies": []})
    service = JudgeService(settings=settings)

    evaluation = service.evaluate_preflight(task)

    assert evaluation.aggregate.final_decision == JudgeDecision.FAIL
    assert any(verdict.blocking for verdict in evaluation.aggregate.verdicts)


def test_live_judge_falls_back_when_json_mode_is_unsupported(settings) -> None:
    gateway = JsonModeFallbackGateway()
    service = JudgeService(settings=settings, gateway=gateway)

    evaluation = service.evaluate_preflight(_task())

    assert evaluation.aggregate.final_decision == JudgeDecision.PASS
    assert len(gateway.calls) == 6
    assert gateway.calls[0]["response_format"] == {"type": "json_object"}
    assert evaluation.aggregate.verdicts[0].judge_name == "spec_adherence"


def test_post_run_regression_failure_retries_before_budget_is_exhausted(settings, tmp_path) -> None:
    service = JudgeService(settings=settings)
    result = SandboxRunResult(
        run_id="run",
        task_id="judge-task",
        status=SandboxStatus.FAILED,
        artifacts_dir=tmp_path,
        stdout_path=tmp_path / "stdout.log",
        stderr_path=tmp_path / "stderr.log",
        patch_path=tmp_path / "workspace_diff.patch",
        attempt_index=1,
        duration_ms=1.0,
        executed_commands=["pytest -q"],
        target_tests_passed=True,
        regression_tests_passed=False,
        failure_summary="regression_tests_failed",
    )
    result.stdout_path.write_text("", encoding="utf-8")
    result.stderr_path.write_text("AssertionError", encoding="utf-8")
    result.patch_path.write_text("--- app/math_ops.py\n+++ app/math_ops.py\n", encoding="utf-8")

    evaluation = service.evaluate_post_run(_task(), result, max_attempts=3)

    assert evaluation.aggregate.final_decision == JudgeDecision.RETRY
    regression_verdict = next(verdict for verdict in evaluation.aggregate.verdicts if verdict.judge_name == "regression_risk")
    assert regression_verdict.decision == JudgeDecision.RETRY


def test_live_judge_retries_on_transient_gateway_errors(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = RateLimitGateway()
    sleeps: list[float] = []
    monkeypatch.setattr("jarvis.rebench.judge_service.time.sleep", lambda seconds: sleeps.append(seconds))
    service = JudgeService(settings=settings, gateway=gateway)

    evaluation = service.evaluate_preflight(_task())

    assert evaluation.aggregate.final_decision == JudgeDecision.PASS
    assert sleeps == [settings.judge_backoff_base_seconds]
