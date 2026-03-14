# Jarvis v1

Telegram-first personal assistant with:

- Obsidian as the canonical markdown memory
- SQLite for operational state and FSM
- Chroma for local retrieval
- LiteLLM + Instructor for typed LLM outputs
- aiogram bot with `/log`, `/plan`, `/checkin`, `/review`, `/weekly`, `/health`

## Quick Start

1. Create `.env` from `.env.example`.
   Keep `UV_NO_EDITABLE=1` in the root `.env` so `uv run` keeps console scripts stable.
   Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_OWNER_USER_ID` for private Telegram access.
   The sample paths are repo-relative, so the same `.env` works from macOS, Linux, and Windows shells when you run commands from the repo root.
2. Install dependencies:

```bash
uv sync --extra dev
```

3. Check config:

```bash
uv run python -m jarvis.scripts.config_check
```

4. Run planner smoke before any real seed import:

```bash
uv run python -m jarvis.scripts.planner_smoke
```

5. Dry-run the seed importer:

```bash
uv run python -m jarvis.scripts.seed_importer --dry-run
```

6. Run tests:

```bash
uv run pytest -q
```

7. Start the API or bot:

```bash
uv run python -m jarvis.main
uv run python -m jarvis.telegram.bot
```

8. Stop the bot with `Ctrl+C`.

## Project Layout

- `jarvis/schemas.py`: Pydantic contracts and enums
- `jarvis/db_sqlite.py`: SQLite migrations and typed CRUD
- `jarvis/obsidian_sync.py`: markdown frontmatter sync with locking and retry queue
- `jarvis/llm_gateway.py`: LiteLLM + Instructor gateway
- `jarvis/rebench/`: isolated SWE-rebench evaluation package with judges, sandbox runner, and backbone metrics
- `jarvis/services/`: capture, memory, planner, review, ingestion
- `jarvis/telegram/`: aiogram bot, handlers, FSM middleware
- `jarvis/scripts/seed_importer.py`: seed import from local profile and study docs
- `jarvis/scripts/config_check.py`: config/env health check
- `jarvis/scripts/planner_smoke.py`: strict live planner smoke gate
- `docs/09_v0_frontend_dashboard_guide.md`: practical guide for briefing `v0` on beautiful sites and dashboards
- `tests/`: offline contract and behavior tests
- `docs/context/`: handoff pack and session bootstrap docs

## Current Scope

The implementation currently covers the working local MVP:

- schema versioning in YAML frontmatter
- write-through markdown sync with retry queue
- SQLite-backed conversation state
- deterministic safety gate and intent routing
- proposal-first task modification flow for daily plans
- weekly strategist notes with hypotheses and Obsidian day links
- MarkdownV2 operator dashboard and maintenance actions
- heuristic planner/review fallbacks when OpenRouter is not configured
- staged file scanner and local vector memory
- voice transcription behind a feature flag using the OpenAI transcription API
- single-owner Telegram gating with redacted LLM routing for cloud calls

## Operator Checklist

- Config health: `uv run python -m jarvis.scripts.config_check`
- Live planner gate: `uv run python -m jarvis.scripts.planner_smoke`
- Dry-run import review: `uv run python -m jarvis.scripts.seed_importer --dry-run`
- Real import only after smoke passes: `uv run python -m jarvis.scripts.seed_importer`
- Rebench judge smoke: `uv run python -m jarvis.scripts.llm_judge_example --stub`
- Rebench sandbox smoke: `uv run python -m jarvis.scripts.sandbox_runner_example --backend stub`
- Rebench backbone smoke: `uv run python -m jarvis.scripts.backbone_eval_example --stub-judge`
- Docker live eval is deferred until Docker Desktop or the Linux VPS/OpenHands host is available
- Bot logs and LLM failures: `.data/logs/llm_errors.jsonl`, `.data/logs/planner_failures.jsonl`
- Stop manual local run: `Ctrl+C`
