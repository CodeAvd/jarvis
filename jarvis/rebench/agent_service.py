from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..config import Settings
from ..utils.redaction import Redactor
from .artifacts import truncate_text
from .examples import load_prompt
from .schemas import EvalTaskSpec, PatchProposal


class StructuredGateway(Protocol):
    def is_available(self) -> bool: ...

    def complete_structured(self, **kwargs): ...


class AgentPatchApplyError(RuntimeError):
    """Raised when a generated patch cannot be applied to the staged workspace."""


@dataclass(slots=True)
class AgentGenerationResult:
    prompt_payload: dict[str, object]
    proposal: PatchProposal


class AgentService:
    def __init__(
        self,
        *,
        settings: Settings,
        gateway: StructuredGateway,
        redactor: Redactor | None = None,
    ) -> None:
        self.settings = settings
        self.gateway = gateway
        self.redactor = redactor or Redactor(settings)

    def generate_patch(
        self,
        *,
        task: EvalTaskSpec,
        attempt_index: int,
        max_attempts: int,
        failing_test_output: str,
    ) -> AgentGenerationResult:
        if not self.gateway.is_available():
            raise RuntimeError("Live agent requires a configured OpenRouter gateway.")

        prompt_payload = self._build_prompt_payload(
            task=task,
            attempt_index=attempt_index,
            max_attempts=max_attempts,
            failing_test_output=failing_test_output,
        )
        proposal = self._call_live_agent(prompt_payload)
        return AgentGenerationResult(prompt_payload=prompt_payload, proposal=proposal)

    def apply_patch(self, *, workspace_dir: Path, proposal: PatchProposal) -> None:
        if not proposal.patch.strip():
            raise AgentPatchApplyError("Live agent returned an empty patch.")
        if shutil.which("git") is None:
            raise AgentPatchApplyError("`git` is required to apply live agent patches on the host.")

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".diff", delete=False) as handle:
            handle.write(proposal.patch)
            patch_file = Path(handle.name)
        try:
            completed = subprocess.run(
                ["git", "apply", "--unsafe-paths", "--whitespace=nowarn", str(patch_file)],
                cwd=workspace_dir,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            patch_file.unlink(missing_ok=True)
        if completed.returncode != 0:
            raise AgentPatchApplyError((completed.stderr or completed.stdout or "git apply failed").strip())

    def _build_prompt_payload(
        self,
        *,
        task: EvalTaskSpec,
        attempt_index: int,
        max_attempts: int,
        failing_test_output: str,
    ) -> dict[str, object]:
        workspace_root = task.resolve_workspace_source(self.settings.repo_root)
        failing_output = self.redactor.redact_for_cloud(truncate_text(failing_test_output, max_chars=3000)).redacted_text
        candidate_contents = self._load_curated_files(workspace_root, task.candidate_paths, max_chars=2200)
        context_contents = self._load_curated_files(workspace_root, task.context_paths, max_chars=1800)
        return {
            "task_id": task.task_id,
            "title": task.title,
            "problem_statement": task.problem_statement,
            "attempt_index": attempt_index,
            "max_attempts": max_attempts,
            "candidate_paths": task.candidate_paths,
            "context_paths": task.context_paths,
            "context_dependencies": [dependency.model_dump(mode="json") for dependency in task.context_dependencies],
            "interface_contract": task.interface_contract.model_dump(mode="json"),
            "failing_test_output": failing_output,
            "candidate_file_contents": candidate_contents,
            "context_file_contents": context_contents,
        }

    def _load_curated_files(self, workspace_root: Path, paths: list[str], *, max_chars: int) -> dict[str, str]:
        file_map: dict[str, str] = {}
        for relative_path in paths:
            path = (workspace_root / relative_path).resolve()
            if not path.exists() or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            file_map[relative_path] = truncate_text(text, max_chars=max_chars)
        return file_map

    def _call_live_agent(self, prompt_payload: dict[str, object]) -> PatchProposal:
        system_prompt = load_prompt("agent_patch_prompt.txt")
        user_payload = json.dumps(prompt_payload, ensure_ascii=False, indent=2)
        last_error: Exception | None = None
        max_attempts = max(1, self.settings.llm_max_retries + 1)
        for attempt in range(max_attempts):
            response_format = {"type": "json_object"}
            try:
                return self.gateway.complete_structured(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_payload},
                    ],
                    response_model=PatchProposal,
                    model_alias="live_agent_model",
                    metadata={"service": "rebench_live_agent", "attempt": attempt + 1},
                    temperature=0,
                    response_format=response_format,
                )
            except Exception as exc:
                if self._looks_like_json_mode_error(exc):
                    try:
                        return self.gateway.complete_structured(
                            messages=[
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_payload},
                            ],
                            response_model=PatchProposal,
                            model_alias="live_agent_model",
                            metadata={"service": "rebench_live_agent", "attempt": attempt + 1, "json_mode_fallback": True},
                            temperature=0,
                        )
                    except Exception as fallback_exc:
                        exc = fallback_exc
                last_error = exc
                if not self._is_transient_error(exc) or attempt == max_attempts - 1:
                    break
                time.sleep(self._backoff_seconds(attempt))
        raise RuntimeError(f"Live patch generation failed: {last_error}") from last_error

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
