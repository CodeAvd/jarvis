from __future__ import annotations

from dataclasses import dataclass

from jarvis.rebench.backbone import BackboneEvaluator
from jarvis.rebench.examples import load_live_tasks, load_sample_tasks
from jarvis.rebench.judge_service import JudgeService
from jarvis.rebench.sandbox_runner import SandboxRunner
from jarvis.rebench.schemas import JudgeDecision, PatchProposal


@dataclass
class _AgentGeneration:
    prompt_payload: dict[str, object]
    proposal: PatchProposal


class FakeAgentService:
    def generate_patch(self, *, task, attempt_index: int, max_attempts: int, failing_test_output: str):
        return _AgentGeneration(
            prompt_payload={
                "task_id": task.task_id,
                "attempt_index": attempt_index,
                "max_attempts": max_attempts,
                "failing_test_output": failing_test_output,
            },
            proposal=PatchProposal(
                summary="Normalize the parser to UTC.",
                patch="--- a/app/iso8601_parser.py\n+++ b/app/iso8601_parser.py\n",
                touched_files=["app/iso8601_parser.py"],
            ),
        )

    def apply_patch(self, *, workspace_dir, proposal: PatchProposal) -> None:
        target = workspace_dir / "app" / "iso8601_parser.py"
        source = target.read_text(encoding="utf-8")
        source = source.replace('normalized = normalized[:-1] + "+03:00"', 'normalized = normalized[:-1] + "+00:00"')
        source = source.replace("        return parsed\n", "        return parsed.replace(tzinfo=timezone.utc)\n")
        target.write_text(source, encoding="utf-8")


def test_backbone_eval_runs_retry_loop_and_writes_artifacts(settings) -> None:
    evaluator = BackboneEvaluator(
        settings=settings,
        sandbox_runner=SandboxRunner(settings=settings, backend="stub"),
        judge_service=JudgeService(settings=settings),
    )

    result = evaluator.evaluate_tasks(load_sample_tasks())

    assert result.total_tasks == 3
    assert result.passed_tasks == 2
    assert result.failed_tasks == 1
    assert result.judge_pass_rate == 0.6667
    assert result.artifact_completeness == 1.0

    retry_task = next(task for task in result.task_results if task.task_id == "sample-retry-pass")
    fail_task = next(task for task in result.task_results if task.task_id == "sample-fail")

    assert retry_task.final_decision == JudgeDecision.PASS
    assert retry_task.attempts_used == 2
    assert fail_task.final_decision == JudgeDecision.FAIL
    assert fail_task.attempts_used == 3
    assert (retry_task.artifacts_dir / "verdict.json").exists()
    assert (retry_task.artifacts_dir / "attempt_1" / "judge_verdicts.json").exists()


def test_backbone_eval_writes_live_agent_artifacts(settings) -> None:
    evaluator = BackboneEvaluator(
        settings=settings,
        sandbox_runner=SandboxRunner(settings=settings, backend="stub"),
        judge_service=JudgeService(settings=settings),
        agent_service=FakeAgentService(),
    )

    result = evaluator.evaluate_tasks([load_live_tasks()[0]])

    task_result = result.task_results[0]
    assert task_result.final_decision == JudgeDecision.PASS
    assert task_result.attempts_used == 1
    assert (task_result.artifacts_dir / "agent_patch.diff").exists()
    assert (task_result.artifacts_dir / "backbone_report.json").exists()
    assert (task_result.artifacts_dir / "attempt_1" / "agent_prompt.json").exists()
    assert (task_result.artifacts_dir / "attempt_1" / "agent_response.json").exists()
