from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .agent_service import AgentPatchApplyError, AgentService
from .artifacts import ensure_attempt_dir, ensure_run_dir, required_artifact_paths, write_json, write_text
from .judge_service import JudgeService
from .sandbox_runner import PreparedWorkspace, SandboxRunner
from .schemas import (
    AgentMode,
    BackboneAttemptResult,
    BackboneEvalResult,
    BackboneTaskResult,
    EvalTaskSpec,
    JudgeDecision,
    SandboxRunRequest,
    SandboxRunResult,
    SandboxStatus,
)


class BackboneEvaluator:
    def __init__(
        self,
        *,
        settings,
        sandbox_runner: SandboxRunner,
        judge_service: JudgeService,
        agent_service: AgentService | None = None,
    ) -> None:
        self.settings = settings
        self.sandbox_runner = sandbox_runner
        self.judge_service = judge_service
        self.agent_service = agent_service

    def evaluate_tasks(self, tasks: list[EvalTaskSpec]) -> BackboneEvalResult:
        started_at = datetime.now(timezone.utc)
        task_results = [self.evaluate_task(task) for task in tasks]
        total_tasks = len(task_results)
        passed_tasks = sum(1 for result in task_results if result.final_decision == JudgeDecision.PASS)
        failed_tasks = total_tasks - passed_tasks
        final_attempts = [result.attempts[-1] for result in task_results if result.attempts]

        return BackboneEvalResult(
            started_at=started_at,
            completed_at=datetime.now(timezone.utc),
            total_tasks=total_tasks,
            passed_tasks=passed_tasks,
            failed_tasks=failed_tasks,
            target_test_pass_rate=self._rate(sum(1 for attempt in final_attempts if attempt.run_result.target_tests_passed), total_tasks),
            regression_pass_rate=self._rate(sum(1 for attempt in final_attempts if attempt.run_result.regression_tests_passed), total_tasks),
            judge_pass_rate=self._rate(passed_tasks, total_tasks),
            timeout_rate=self._rate(sum(1 for attempt in final_attempts if attempt.run_result.timed_out), total_tasks),
            artifact_completeness=self._rate(sum(self._task_artifact_score(result) for result in task_results), total_tasks),
            task_results=task_results,
        )

    def evaluate_task(self, task: EvalTaskSpec) -> BackboneTaskResult:
        run_id = self._build_run_id(task.task_id)
        run_dir = ensure_run_dir(self.settings.rebench_artifacts_dir, run_id)
        write_json(run_dir / "input_spec.json", task.model_dump(mode="json"))

        preflight = self.judge_service.evaluate_preflight(task).aggregate
        attempts: list[BackboneAttemptResult] = []
        final_decision = preflight.final_decision
        failure_summary = "; ".join(preflight.blocking_reasons) if preflight.blocking_reasons else None

        if preflight.final_decision != JudgeDecision.FAIL:
            max_attempts = task.max_attempts or self.settings.sandbox_max_attempts
            for attempt_index in range(1, max_attempts + 1):
                if task.agent_mode == AgentMode.OPENROUTER_PATCH:
                    run_result = self._run_live_agent_attempt(
                        task=task,
                        run_dir=run_dir,
                        run_id=run_id,
                        attempt_index=attempt_index,
                        max_attempts=max_attempts,
                    )
                else:
                    simulate_error = None
                    if task.stub_simulations and attempt_index - 1 < len(task.stub_simulations):
                        simulate_error = task.stub_simulations[attempt_index - 1]
                    request = SandboxRunRequest(
                        run_id=run_id,
                        task=task,
                        artifacts_dir=run_dir,
                        policy=self.sandbox_runner.default_policy(),
                        attempt_index=attempt_index,
                        max_attempts=max_attempts,
                        simulate_error=simulate_error,
                    )
                    run_result = self.sandbox_runner.run(request)

                evaluation = self.judge_service.evaluate_post_run(task, run_result, max_attempts=max_attempts)
                write_json(run_result.artifacts_dir / "judge_input.json", evaluation.judge_input.model_dump(mode="json"))
                write_json(run_result.artifacts_dir / "judge_verdicts.json", evaluation.aggregate.model_dump(mode="json"))
                attempts.append(
                    BackboneAttemptResult(
                        attempt_index=attempt_index,
                        run_result=run_result,
                        judge_aggregate=evaluation.aggregate,
                    )
                )
                final_decision = evaluation.aggregate.final_decision
                failure_summary = run_result.failure_summary
                if final_decision != JudgeDecision.RETRY:
                    break

        task_result = BackboneTaskResult(
            task_id=task.task_id,
            title=task.title,
            run_id=run_id,
            artifacts_dir=run_dir,
            agent_mode=task.agent_mode,
            preflight=preflight,
            attempts=attempts,
            final_decision=JudgeDecision.FAIL if final_decision == JudgeDecision.RETRY else final_decision,
            attempts_used=len(attempts),
            failure_summary=failure_summary,
        )
        self._write_task_reports(task_result)
        return task_result

    def _run_live_agent_attempt(
        self,
        *,
        task: EvalTaskSpec,
        run_dir: Path,
        run_id: str,
        attempt_index: int,
        max_attempts: int,
    ) -> SandboxRunResult:
        if self.agent_service is None:
            return self._agent_failure_result(
                task=task,
                run_dir=run_dir,
                run_id=run_id,
                attempt_index=attempt_index,
                failure_summary="agent_service_missing",
                error_message="Live agent mode requires AgentService but none was provided.",
            )

        attempt_dir = ensure_attempt_dir(run_dir, attempt_index)
        request = SandboxRunRequest(
            run_id=run_id,
            task=task,
            artifacts_dir=run_dir,
            policy=self.sandbox_runner.default_policy(),
            attempt_index=attempt_index,
            max_attempts=max_attempts,
        )
        try:
            prepared_workspace = self.sandbox_runner.prepare_workspace(task, attempt_dir)
            failing_test_output = self.sandbox_runner.collect_failure_context(
                request=request,
                prepared_workspace=prepared_workspace,
            )
            generation = self.agent_service.generate_patch(
                task=task,
                attempt_index=attempt_index,
                max_attempts=max_attempts,
                failing_test_output=failing_test_output,
            )
            write_json(attempt_dir / "agent_prompt.json", generation.prompt_payload)
            write_json(attempt_dir / "agent_response.json", generation.proposal.model_dump(mode="json"))
            write_text(attempt_dir / "agent_patch.diff", generation.proposal.patch)
            write_text(run_dir / "agent_patch.diff", generation.proposal.patch)
            self.agent_service.apply_patch(
                workspace_dir=prepared_workspace.workspace_dir,
                proposal=generation.proposal,
            )
            return self.sandbox_runner.run_prepared_workspace(
                request=request,
                prepared_workspace=prepared_workspace,
                include_setup=False,
                include_agent_command=False,
            )
        except Exception as exc:
            return self._agent_failure_result(
                task=task,
                run_dir=run_dir,
                run_id=run_id,
                attempt_index=attempt_index,
                failure_summary="agent_generation_failed" if not isinstance(exc, AgentPatchApplyError) else "agent_patch_apply_failed",
                error_message=str(exc),
            )

    def _agent_failure_result(
        self,
        *,
        task: EvalTaskSpec,
        run_dir: Path,
        run_id: str,
        attempt_index: int,
        failure_summary: str,
        error_message: str,
    ) -> SandboxRunResult:
        attempt_dir = ensure_attempt_dir(run_dir, attempt_index)
        stdout_path = attempt_dir / "stdout.log"
        stderr_path = attempt_dir / "stderr.log"
        patch_path = attempt_dir / "workspace_diff.patch"
        write_text(stdout_path, "")
        write_text(stderr_path, f"{error_message}\n")
        write_text(patch_path, "")
        return SandboxRunResult(
            run_id=run_id,
            task_id=task.task_id,
            status=SandboxStatus.TOOL_ERROR,
            artifacts_dir=attempt_dir,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            patch_path=patch_path,
            attempt_index=attempt_index,
            duration_ms=0.0,
            executed_commands=[],
            target_tests_passed=False,
            regression_tests_passed=False,
            timed_out=False,
            exit_code=2,
            touched_files=[],
            failure_summary=failure_summary,
        )

    def _write_task_reports(self, task_result: BackboneTaskResult) -> None:
        write_json(task_result.artifacts_dir / "verdict.json", task_result.model_dump(mode="json"))
        final_attempt = task_result.attempts[-1] if task_result.attempts else None
        backbone_report = BackboneEvalResult(
            total_tasks=1,
            passed_tasks=1 if task_result.final_decision == JudgeDecision.PASS else 0,
            failed_tasks=0 if task_result.final_decision == JudgeDecision.PASS else 1,
            target_test_pass_rate=1.0 if final_attempt and final_attempt.run_result.target_tests_passed else 0.0,
            regression_pass_rate=1.0 if final_attempt and final_attempt.run_result.regression_tests_passed else 0.0,
            judge_pass_rate=1.0 if task_result.final_decision == JudgeDecision.PASS else 0.0,
            timeout_rate=1.0 if final_attempt and final_attempt.run_result.timed_out else 0.0,
            artifact_completeness=self._task_artifact_score(task_result),
            task_results=[task_result],
        )
        write_json(task_result.artifacts_dir / "backbone_report.json", backbone_report.model_dump(mode="json"))

    def _task_artifact_score(self, task_result: BackboneTaskResult) -> float:
        required = required_artifact_paths(
            task_result.artifacts_dir,
            task_result.attempts_used,
            include_backbone_report=True,
            include_agent_patch=task_result.agent_mode == AgentMode.OPENROUTER_PATCH,
        )
        if not required:
            return 1.0
        present = sum(1 for path in required if path.exists())
        return present / len(required)

    def _build_run_id(self, task_id: str) -> str:
        from .artifacts import build_run_id

        return build_run_id(task_id)

    def _rate(self, numerator: float, denominator: int) -> float:
        if denominator == 0:
            return 0.0
        return round(numerator / denominator, 4)
