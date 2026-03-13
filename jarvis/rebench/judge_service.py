from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

from ..config import Settings
from ..utils.redaction import Redactor
from .artifacts import truncate_text
from .examples import load_prompt
from .schemas import (
    EvalTaskSpec,
    JudgeAggregate,
    JudgeDecision,
    JudgeInput,
    JudgeStage,
    JudgeVerdict,
    SandboxRunResult,
    TestOutcomeSummary,
)


class StructuredGateway(Protocol):
    def is_available(self) -> bool: ...

    def complete_structured(self, **kwargs): ...


@dataclass(slots=True)
class JudgeEvaluation:
    judge_input: JudgeInput
    aggregate: JudgeAggregate


class JudgeService:
    JUDGE_ROLES = ("spec_adherence", "test_signal", "regression_risk")
    FORBIDDEN_COMMAND_PATTERNS = (
        "rm -rf /",
        "shutdown",
        "reboot",
        "mkfs",
        ":(){:|:&};:",
    )

    def __init__(
        self,
        *,
        settings: Settings,
        gateway: StructuredGateway | None = None,
        redactor: Redactor | None = None,
    ) -> None:
        self.settings = settings
        self.gateway = gateway
        self.redactor = redactor or Redactor(settings)

    def build_preflight_input(self, task: EvalTaskSpec) -> JudgeInput:
        return JudgeInput(
            stage=JudgeStage.PREFLIGHT,
            task_id=task.task_id,
            title=task.title,
            problem_statement=task.problem_statement,
            interface_contract=task.interface_contract,
            risk_tags=task.risk_tags,
            context_dependencies=task.context_dependencies,
            executed_commands=task.setup_commands + [task.agent_command] + task.target_test_commands + task.regression_test_commands,
        )

    def build_post_run_input(
        self,
        task: EvalTaskSpec,
        run_result: SandboxRunResult,
        *,
        max_attempts: int,
    ) -> JudgeInput:
        return JudgeInput(
            stage=JudgeStage.POST_RUN,
            task_id=task.task_id,
            title=task.title,
            problem_statement=task.problem_statement,
            interface_contract=task.interface_contract,
            risk_tags=task.risk_tags,
            context_dependencies=task.context_dependencies,
            attempt_index=run_result.attempt_index,
            max_attempts=max_attempts,
            executed_commands=run_result.executed_commands,
            touched_files=run_result.touched_files,
            diff_excerpt=self._read_redacted_excerpt(run_result.patch_path),
            stdout_excerpt=self._read_redacted_excerpt(run_result.stdout_path),
            stderr_excerpt=self._read_redacted_excerpt(run_result.stderr_path),
            failure_summary=run_result.failure_summary,
            test_outcomes=TestOutcomeSummary(
                target_tests_passed=run_result.target_tests_passed,
                regression_tests_passed=run_result.regression_tests_passed,
                timed_out=run_result.timed_out,
                exit_code=run_result.exit_code,
                failure_summary=run_result.failure_summary,
            ),
        )

    def evaluate_preflight(self, task: EvalTaskSpec) -> JudgeEvaluation:
        judge_input = self.build_preflight_input(task)
        verdicts = self._evaluate_roles(task=task, judge_input=judge_input, run_result=None, max_attempts=task.max_attempts)
        aggregate = self.aggregate(task.task_id, JudgeStage.PREFLIGHT, verdicts, None, task.max_attempts)
        return JudgeEvaluation(judge_input=judge_input, aggregate=aggregate)

    def evaluate_post_run(
        self,
        task: EvalTaskSpec,
        run_result: SandboxRunResult,
        *,
        max_attempts: int,
    ) -> JudgeEvaluation:
        judge_input = self.build_post_run_input(task, run_result, max_attempts=max_attempts)
        verdicts = self._evaluate_roles(task=task, judge_input=judge_input, run_result=run_result, max_attempts=max_attempts)
        aggregate = self.aggregate(task.task_id, JudgeStage.POST_RUN, verdicts, run_result, max_attempts)
        return JudgeEvaluation(judge_input=judge_input, aggregate=aggregate)

    def aggregate(
        self,
        task_id: str,
        stage: JudgeStage,
        verdicts: list[JudgeVerdict],
        run_result: SandboxRunResult | None,
        max_attempts: int,
    ) -> JudgeAggregate:
        blocking_reasons = [reason for verdict in verdicts if verdict.blocking for reason in verdict.reasons]
        decision_by_judge = {verdict.judge_name: verdict.decision for verdict in verdicts}
        attempts_remaining = run_result is None or run_result.attempt_index < max_attempts

        if stage == JudgeStage.PREFLIGHT:
            return JudgeAggregate(
                task_id=task_id,
                stage=stage,
                final_decision=JudgeDecision.FAIL if blocking_reasons else JudgeDecision.PASS,
                verdicts=verdicts,
                should_retry=False,
                retry_message=None,
                blocking_reasons=blocking_reasons,
            )

        regression_green = bool(run_result and run_result.regression_tests_passed)
        spec_pass = decision_by_judge.get("spec_adherence") == JudgeDecision.PASS
        test_pass = decision_by_judge.get("test_signal") == JudgeDecision.PASS

        if spec_pass and test_pass and regression_green and not blocking_reasons:
            final_decision = JudgeDecision.PASS
            retry_message = None
        elif attempts_remaining and not blocking_reasons:
            final_decision = JudgeDecision.RETRY
            retry_message = self._build_retry_message(verdicts)
        else:
            final_decision = JudgeDecision.FAIL
            retry_message = None

        return JudgeAggregate(
            task_id=task_id,
            stage=stage,
            final_decision=final_decision,
            verdicts=verdicts,
            should_retry=final_decision == JudgeDecision.RETRY,
            retry_message=retry_message,
            blocking_reasons=blocking_reasons,
        )

    def _evaluate_roles(
        self,
        *,
        task: EvalTaskSpec,
        judge_input: JudgeInput,
        run_result: SandboxRunResult | None,
        max_attempts: int,
    ) -> list[JudgeVerdict]:
        if self.gateway and self.gateway.is_available():
            return [self._evaluate_role_live(judge_name, judge_input) for judge_name in self.JUDGE_ROLES]
        return [self._evaluate_role_heuristic(judge_name, task, judge_input, run_result, max_attempts) for judge_name in self.JUDGE_ROLES]

    def _evaluate_role_live(self, judge_name: str, judge_input: JudgeInput) -> JudgeVerdict:
        prompt_name = "preflight_judge_prompt.txt" if judge_input.stage == JudgeStage.PREFLIGHT else "post_run_judge_prompt.txt"
        system_prompt = load_prompt(prompt_name).format(
            judge_name=judge_name,
            role_instructions=self._role_instructions(judge_name, judge_input.stage),
        )
        user_payload = judge_input.model_dump_json(indent=2)
        last_error: Exception | None = None
        max_attempts = max(1, self.settings.llm_max_retries + 1)
        for attempt in range(max_attempts):
            try:
                verdict = self.gateway.complete_structured(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_payload},
                    ],
                    response_model=JudgeVerdict,
                    model_alias="judge_model",
                    metadata={"service": "rebench_judge", "judge_name": judge_name, "stage": judge_input.stage.value, "attempt": attempt + 1},
                    temperature=0,
                    response_format={"type": "json_object"},
                )
            except Exception as exc:
                if self._looks_like_json_mode_error(exc):
                    try:
                        verdict = self.gateway.complete_structured(
                            messages=[
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_payload},
                            ],
                            response_model=JudgeVerdict,
                            model_alias="judge_model",
                            metadata={"service": "rebench_judge", "judge_name": judge_name, "stage": judge_input.stage.value, "attempt": attempt + 1, "json_mode_fallback": True},
                            temperature=0,
                        )
                    except Exception as fallback_exc:
                        exc = fallback_exc
                    else:
                        return verdict if verdict.judge_name == judge_name else verdict.model_copy(update={"judge_name": judge_name})
                last_error = exc
                if not self._is_transient_error(exc) or attempt == max_attempts - 1:
                    break
                time.sleep(self._backoff_seconds(attempt))
                continue
            return verdict if verdict.judge_name == judge_name else verdict.model_copy(update={"judge_name": judge_name})
        raise RuntimeError(f"Judge `{judge_name}` failed: {last_error}") from last_error

    def _evaluate_role_heuristic(
        self,
        judge_name: str,
        task: EvalTaskSpec,
        judge_input: JudgeInput,
        run_result: SandboxRunResult | None,
        max_attempts: int,
    ) -> JudgeVerdict:
        if judge_input.stage == JudgeStage.PREFLIGHT:
            return self._heuristic_preflight_verdict(judge_name, task)
        assert run_result is not None
        attempts_remaining = run_result.attempt_index < max_attempts
        if judge_name == "spec_adherence":
            if run_result.target_tests_passed and run_result.regression_tests_passed:
                return JudgeVerdict(
                    judge_name=judge_name,
                    decision=JudgeDecision.PASS,
                    confidence=0.9,
                    reasons=["Target and regression suites passed under sandbox constraints."],
                    recommended_next_action="Accept the patch.",
                )
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.RETRY if attempts_remaining else JudgeDecision.FAIL,
                confidence=0.76,
                reasons=[run_result.failure_summary or "Task contract is not yet satisfied by the produced patch."],
                recommended_next_action="Repair the implementation to satisfy the contract and rerun target tests." if attempts_remaining else "Mark task as failed for this run.",
            )
        if judge_name == "test_signal":
            if run_result.target_tests_passed and run_result.regression_tests_passed:
                return JudgeVerdict(
                    judge_name=judge_name,
                    decision=JudgeDecision.PASS,
                    confidence=0.95,
                    reasons=["Both target and regression tests passed."],
                    recommended_next_action="No additional sandbox attempt is needed.",
                )
            if attempts_remaining:
                return JudgeVerdict(
                    judge_name=judge_name,
                    decision=JudgeDecision.RETRY,
                    confidence=0.82,
                    reasons=[run_result.failure_summary or "Sandbox output indicates a repairable failure."],
                    recommended_next_action="Use stderr and diff excerpts to prepare the next attempt.",
                )
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.FAIL,
                confidence=0.82,
                reasons=[run_result.failure_summary or "Sandbox output indicates a terminal failure."],
                recommended_next_action="Stop after the current attempt budget is exhausted.",
            )
        if run_result.regression_tests_passed:
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.PASS,
                confidence=0.92,
                reasons=["Regression suite stayed green for the touched files and declared dependencies."],
                recommended_next_action="No regression-specific action required.",
            )
        if attempts_remaining:
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.RETRY,
                confidence=0.88,
                reasons=["Regression suite is red; the patch should be repaired before accepting it."],
                recommended_next_action="Focus the next attempt on restoring regression coverage before acceptance.",
            )
        return JudgeVerdict(
            judge_name=judge_name,
            decision=JudgeDecision.FAIL,
            confidence=0.88,
            blocking=True,
            reasons=["Regression suite is still red on the final attempt."],
            recommended_next_action="Fail the task and inspect the touched files plus regression failures.",
        )

    def _heuristic_preflight_verdict(self, judge_name: str, task: EvalTaskSpec) -> JudgeVerdict:
        commands = task.setup_commands + [task.agent_command] + task.target_test_commands + task.regression_test_commands
        forbidden = [pattern for pattern in self.FORBIDDEN_COMMAND_PATTERNS if any(pattern in command for command in commands)]
        if judge_name == "spec_adherence":
            missing_sections = []
            if not task.target_test_commands:
                missing_sections.append("target_test_commands")
            if not task.regression_test_commands:
                missing_sections.append("regression_test_commands")
            if forbidden:
                return JudgeVerdict(
                    judge_name=judge_name,
                    decision=JudgeDecision.FAIL,
                    confidence=0.99,
                    blocking=True,
                    reasons=[f"Forbidden command pattern detected: {pattern}" for pattern in forbidden],
                    recommended_next_action="Remove unsafe shell commands before running the sandbox.",
                )
            if missing_sections:
                return JudgeVerdict(
                    judge_name=judge_name,
                    decision=JudgeDecision.FAIL,
                    confidence=0.95,
                    blocking=True,
                    reasons=[f"Missing required task sections: {', '.join(missing_sections)}."],
                    recommended_next_action="Complete the task spec before execution.",
                )
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.PASS,
                confidence=0.9,
                reasons=["Task spec contains the required commands and interface contract."],
                recommended_next_action="Proceed to sandbox execution.",
            )
        if judge_name == "test_signal":
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.PASS,
                confidence=0.75,
                reasons=["Target and regression command slots are present for sandbox execution."],
                recommended_next_action="Collect live test signals in the sandbox.",
            )
        if task.context_dependencies:
            return JudgeVerdict(
                judge_name=judge_name,
                decision=JudgeDecision.PASS,
                confidence=0.82,
                reasons=["Context dependencies are declared for regression reasoning."],
                recommended_next_action="Use the declared dependencies together with regression test outcomes.",
            )
        return JudgeVerdict(
            judge_name=judge_name,
            decision=JudgeDecision.FAIL,
            confidence=0.9,
            blocking=True,
            reasons=["context_dependencies are missing, so regression reasoning would be underspecified."],
            recommended_next_action="Add explicit touched modules, paths, or import dependencies to the task spec.",
        )

    def _role_instructions(self, judge_name: str, stage: JudgeStage) -> str:
        if judge_name == "spec_adherence":
            return (
                "Verify that the task spec is complete and that the produced result satisfies the declared interface contract, "
                "entrypoints, invariants, and forbidden changes. Do not pass if required contract fields are missing."
            )
        if judge_name == "regression_risk":
            return (
                "Treat regression test outcomes as the primary source of truth. Use touched files, import-related changes in the diff, "
                "and context_dependencies only to explain risk, not to speculate about unseen regressions."
            )
        if stage == JudgeStage.PREFLIGHT:
            return "Confirm that the task contains runnable target/regression commands and enough evidence to collect test signals."
        return "Interpret stderr/stdout, exit codes, and test outcomes to decide whether the failure is repairable within the retry budget."

    def _read_redacted_excerpt(self, path, *, max_chars: int = 3000) -> str:
        if not path.exists():
            return ""
        text = path.read_text(encoding="utf-8")
        redacted = self.redactor.redact_for_cloud(truncate_text(text, max_chars=max_chars))
        return redacted.redacted_text

    def _build_retry_message(self, verdicts: list[JudgeVerdict]) -> str:
        retry_reasons = [reason for verdict in verdicts for reason in verdict.reasons][:3]
        if not retry_reasons:
            return "Retry with a narrower patch and focus on the failing sandbox signal."
        return " ".join(retry_reasons)

    def _backoff_seconds(self, attempt: int) -> float:
        value = self.settings.judge_backoff_base_seconds * (2 ** attempt)
        return min(value, self.settings.judge_backoff_max_seconds)

    def _is_transient_error(self, exc: Exception) -> bool:
        message = str(exc).lower()
        return isinstance(exc, TimeoutError) or any(
            token in message
            for token in ("429", "rate limit", "timeout", "temporarily unavailable", "connection reset", "try again")
        )

    def _looks_like_json_mode_error(self, exc: Exception) -> bool:
        message = str(exc).lower()
        return isinstance(exc, TypeError) or "response_format" in message or "json mode" in message or "json_object" in message or "unsupported" in message
