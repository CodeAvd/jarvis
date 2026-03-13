from __future__ import annotations

import difflib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build_run_id(task_id: str) -> str:
    safe_task_id = task_id.replace("/", "_").replace(" ", "_")
    return f"{safe_task_id}-{utc_stamp()}-{uuid4().hex[:8]}"


def ensure_run_dir(base_dir: Path, run_id: str) -> Path:
    run_dir = base_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def ensure_attempt_dir(run_dir: Path, attempt_index: int) -> Path:
    attempt_dir = run_dir / f"attempt_{attempt_index}"
    attempt_dir.mkdir(parents=True, exist_ok=True)
    return attempt_dir


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def append_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def truncate_text(text: str, *, max_chars: int = 4000) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[: max_chars - 15]}\n...[truncated]"


def _read_text_if_possible(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def build_workspace_patch(original_dir: Path, updated_dir: Path) -> tuple[str, list[str]]:
    original_files = {path.relative_to(original_dir) for path in original_dir.rglob("*") if path.is_file()}
    updated_files = {path.relative_to(updated_dir) for path in updated_dir.rglob("*") if path.is_file()}
    all_files = sorted(original_files | updated_files)
    touched_files: list[str] = []
    patch_chunks: list[str] = []

    for relative_path in all_files:
        before_path = original_dir / relative_path
        after_path = updated_dir / relative_path
        before_text = _read_text_if_possible(before_path)
        after_text = _read_text_if_possible(after_path)
        if before_text == after_text:
            continue
        touched_files.append(str(relative_path))
        if before_text is None or after_text is None:
            patch_chunks.append(f"Binary or non-utf8 change detected: {relative_path}\n")
            continue
        diff = difflib.unified_diff(
            before_text.splitlines(),
            after_text.splitlines(),
            fromfile=str(relative_path),
            tofile=str(relative_path),
            lineterm="",
        )
        patch_chunks.append("\n".join(diff) + "\n")
    return "".join(patch_chunks), touched_files


def required_artifact_paths(
    run_dir: Path,
    attempt_count: int,
    *,
    include_backbone_report: bool = False,
    include_agent_patch: bool = False,
) -> list[Path]:
    required = [
        run_dir / "input_spec.json",
        run_dir / "verdict.json",
    ]
    if include_backbone_report:
        required.append(run_dir / "backbone_report.json")
    if include_agent_patch:
        required.append(run_dir / "agent_patch.diff")
    for attempt_index in range(1, attempt_count + 1):
        attempt_dir = run_dir / f"attempt_{attempt_index}"
        required.extend(
            [
                attempt_dir / "stdout.log",
                attempt_dir / "stderr.log",
                attempt_dir / "workspace_diff.patch",
                attempt_dir / "judge_input.json",
                attempt_dir / "judge_verdicts.json",
            ]
        )
        if include_agent_patch:
            required.append(attempt_dir / "agent_patch.diff")
    return required
