# SWE-rebench V2 Implementation Plan

## Goal

Add an isolated evaluation layer for Jarvis that can judge agent-generated patches, execute them in a sandbox, and report deterministic backbone metrics without touching the production Telegram runtime.

## Phase 1

- Add `jarvis/rebench/` with schemas, judge service, sandbox runner, and backbone evaluator.
- Extend config and outbound redaction for judge-safe prompts.
- Add example CLI scripts and a small committed sample workspace.

## Phase 2

- Use stub sandbox + heuristic judges for deterministic smoke checks.
- Keep Docker and live LLM support optional and off by default.
- Persist artifacts under `.data/rebench/runs/<run_id>/`.

## Phase 3

- Add `Dockerfile.sandbox` and Docker image readiness/build orchestration.
- Add OpenRouter live judges with JSON-mode fast path and exponential backoff.
- Add a live patch agent that returns `PatchProposal` diffs against curated fixture repos.
- Add a curated ISO 8601 fixture and a production `backbone_eval` runner for live E2E attempts.

## Acceptance

- `uv run pytest -q`
- `uv run python -m jarvis.scripts.llm_judge_example --stub`
- `uv run python -m jarvis.scripts.sandbox_runner_example --backend stub`
- `uv run python -m jarvis.scripts.backbone_eval_example --stub-judge`
- `uv run python -m jarvis.scripts.backbone_eval --live --backend docker --task-id live_iso8601_bug`
