from __future__ import annotations

from pathlib import Path

import pytest

from jarvis.rebench.agent_service import AgentPatchApplyError, AgentService
from jarvis.rebench.examples import load_live_tasks
from jarvis.rebench.schemas import PatchProposal


class JsonModeFallbackAgentGateway:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def is_available(self) -> bool:
        return True

    def complete_structured(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("response_format"):
            raise TypeError("response_format not supported")
        return PatchProposal(
            summary="Normalize UTC handling.",
            patch="--- a/app/iso8601_parser.py\n+++ b/app/iso8601_parser.py\n@@ -7,4 +7,4 @@\n-    if normalized.endswith(\"Z\"):\n-        normalized = normalized[:-1] + \"+03:00\"\n+    if normalized.endswith(\"Z\"):\n+        normalized = normalized[:-1] + \"+00:00\"\n",
            touched_files=["app/iso8601_parser.py"],
        )


class RateLimitAgentGateway:
    def __init__(self) -> None:
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def complete_structured(self, **kwargs):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("429 rate limit")
        return PatchProposal(
            summary="Retry succeeded.",
            patch="--- a/app/iso8601_parser.py\n+++ b/app/iso8601_parser.py\n",
            touched_files=["app/iso8601_parser.py"],
        )


def test_generate_patch_falls_back_when_json_mode_is_unsupported(settings) -> None:
    service = AgentService(settings=settings, gateway=JsonModeFallbackAgentGateway())
    task = load_live_tasks()[0]

    result = service.generate_patch(
        task=task,
        attempt_index=1,
        max_attempts=task.max_attempts,
        failing_test_output="AssertionError: expected UTC output",
    )

    assert result.prompt_payload["candidate_paths"] == ["app/iso8601_parser.py"]
    assert result.proposal.touched_files == ["app/iso8601_parser.py"]


def test_generate_patch_retries_on_transient_errors(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("jarvis.rebench.agent_service.time.sleep", lambda seconds: sleeps.append(seconds))
    service = AgentService(settings=settings, gateway=RateLimitAgentGateway())
    task = load_live_tasks()[0]

    result = service.generate_patch(
        task=task,
        attempt_index=1,
        max_attempts=task.max_attempts,
        failing_test_output="429 should trigger backoff once",
    )

    assert result.proposal.summary == "Retry succeeded."
    assert sleeps == [settings.judge_backoff_base_seconds]


def test_apply_patch_updates_workspace(settings, tmp_path: Path) -> None:
    service = AgentService(settings=settings, gateway=JsonModeFallbackAgentGateway())
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    target = workspace_dir / "demo.txt"
    target.write_text("before\n", encoding="utf-8")
    proposal = PatchProposal(
        summary="Flip the content.",
        patch="--- a/demo.txt\n+++ b/demo.txt\n@@ -1 +1 @@\n-before\n+after\n",
        touched_files=["demo.txt"],
    )

    service.apply_patch(workspace_dir=workspace_dir, proposal=proposal)

    assert target.read_text(encoding="utf-8") == "after\n"


def test_apply_patch_rejects_empty_diff(settings) -> None:
    service = AgentService(settings=settings, gateway=JsonModeFallbackAgentGateway())

    with pytest.raises(AgentPatchApplyError):
        service.apply_patch(
            workspace_dir=Path.cwd(),
            proposal=PatchProposal(summary="No-op", patch="", touched_files=[]),
        )
