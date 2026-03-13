from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JudgeStage(str, Enum):
    PREFLIGHT = "preflight"
    POST_RUN = "post_run"


class JudgeDecision(str, Enum):
    PASS = "pass"
    RETRY = "retry"
    FAIL = "fail"


class SandboxStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    TOOL_ERROR = "tool_error"
    CONFIG_ERROR = "config_error"


class SimulatedSandboxError(str, Enum):
    SYNTAX_ERROR = "syntax_error"
    TEST_FAILURE = "test_failure"
    TIMEOUT = "timeout"
    TOOL_CRASH = "tool_crash"


class AgentMode(str, Enum):
    SHELL = "shell"
    OPENROUTER_PATCH = "openrouter_patch"


class ContextDependency(BaseModel):
    path: str
    module: str | None = None
    reason: str = ""


class InterfaceContract(BaseModel):
    entrypoints: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    invariants: list[str] = Field(default_factory=list)
    forbidden_changes: list[str] = Field(default_factory=list)


class EvalTaskSpec(BaseModel):
    task_id: str
    title: str
    problem_statement: str
    workspace_source: str
    agent_command: str
    agent_mode: AgentMode = AgentMode.SHELL
    candidate_paths: list[str] = Field(default_factory=list)
    context_paths: list[str] = Field(default_factory=list)
    setup_commands: list[str] = Field(default_factory=list)
    target_test_commands: list[str] = Field(default_factory=list)
    regression_test_commands: list[str] = Field(default_factory=list)
    interface_contract: InterfaceContract
    risk_tags: list[str] = Field(default_factory=list)
    context_dependencies: list[ContextDependency] = Field(default_factory=list)
    max_attempts: int = 3
    stub_simulations: list[SimulatedSandboxError | None] = Field(default_factory=list)

    @field_validator("max_attempts")
    @classmethod
    def validate_max_attempts(cls, value: int) -> int:
        return max(1, min(10, value))

    def resolve_workspace_source(self, repo_root: Path) -> Path:
        path = Path(self.workspace_source)
        if not path.is_absolute():
            path = repo_root / path
        return path.resolve()


class SandboxPolicy(BaseModel):
    backend: str = "stub"
    image: str = "python:3.12-slim"
    timeout_seconds: int = 120
    memory_mb: int = 512
    cpu_count: float = 1.0
    network_enabled: bool = False
    env_allowlist: list[str] = Field(
        default_factory=lambda: [
            "PYTHONUNBUFFERED=1",
            "PYTHONDONTWRITEBYTECODE=1",
            "PIP_DISABLE_PIP_VERSION_CHECK=1",
        ]
    )

    @field_validator("timeout_seconds")
    @classmethod
    def validate_timeout(cls, value: int) -> int:
        return max(1, value)

    @field_validator("memory_mb")
    @classmethod
    def validate_memory(cls, value: int) -> int:
        return max(128, value)

    @field_validator("cpu_count")
    @classmethod
    def validate_cpu_count(cls, value: float) -> float:
        return max(0.25, value)


class SandboxRunRequest(BaseModel):
    run_id: str
    task: EvalTaskSpec
    artifacts_dir: Path
    policy: SandboxPolicy
    attempt_index: int = 1
    max_attempts: int = 3
    simulate_error: SimulatedSandboxError | None = None

    @field_validator("attempt_index", "max_attempts")
    @classmethod
    def validate_attempt_fields(cls, value: int) -> int:
        return max(1, value)


class SandboxRunResult(BaseModel):
    run_id: str
    task_id: str
    status: SandboxStatus
    artifacts_dir: Path
    stdout_path: Path
    stderr_path: Path
    patch_path: Path
    attempt_index: int
    duration_ms: float
    executed_commands: list[str] = Field(default_factory=list)
    target_tests_passed: bool = False
    regression_tests_passed: bool = False
    timed_out: bool = False
    exit_code: int | None = None
    touched_files: list[str] = Field(default_factory=list)
    failure_summary: str | None = None


class TestOutcomeSummary(BaseModel):
    target_tests_passed: bool = False
    regression_tests_passed: bool = False
    timed_out: bool = False
    exit_code: int | None = None
    failure_summary: str | None = None


class PatchProposal(BaseModel):
    summary: str
    patch: str
    touched_files: list[str] = Field(default_factory=list)


class JudgeInput(BaseModel):
    stage: JudgeStage
    task_id: str
    title: str
    problem_statement: str
    interface_contract: InterfaceContract
    risk_tags: list[str] = Field(default_factory=list)
    context_dependencies: list[ContextDependency] = Field(default_factory=list)
    attempt_index: int | None = None
    max_attempts: int | None = None
    executed_commands: list[str] = Field(default_factory=list)
    touched_files: list[str] = Field(default_factory=list)
    diff_excerpt: str = ""
    stdout_excerpt: str = ""
    stderr_excerpt: str = ""
    failure_summary: str | None = None
    test_outcomes: TestOutcomeSummary | None = None


class JudgeVerdict(BaseModel):
    judge_name: str
    decision: JudgeDecision
    confidence: float = 1.0
    blocking: bool = False
    reasons: list[str] = Field(default_factory=list)
    recommended_next_action: str = ""

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float) -> float:
        return max(0.0, min(1.0, value))


class JudgeAggregate(BaseModel):
    task_id: str
    stage: JudgeStage
    final_decision: JudgeDecision
    verdicts: list[JudgeVerdict] = Field(default_factory=list)
    should_retry: bool = False
    retry_message: str | None = None
    blocking_reasons: list[str] = Field(default_factory=list)


class BackboneAttemptResult(BaseModel):
    attempt_index: int
    run_result: SandboxRunResult
    judge_aggregate: JudgeAggregate


class BackboneTaskResult(BaseModel):
    task_id: str
    title: str
    run_id: str
    artifacts_dir: Path
    agent_mode: AgentMode = AgentMode.SHELL
    preflight: JudgeAggregate
    attempts: list[BackboneAttemptResult] = Field(default_factory=list)
    final_decision: JudgeDecision
    attempts_used: int = 0
    failure_summary: str | None = None


class BackboneEvalResult(BaseModel):
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime = Field(default_factory=utc_now)
    total_tasks: int
    passed_tasks: int
    failed_tasks: int
    target_test_pass_rate: float
    regression_pass_rate: float
    judge_pass_rate: float
    timeout_rate: float
    artifact_completeness: float
    task_results: list[BackboneTaskResult] = Field(default_factory=list)
