# Jarvis v1

Telegram-first personal assistant with:

- Obsidian as the canonical markdown memory
- SQLite for operational state, FSM, usage accounting, and plan actions
- Chroma for local retrieval
- LiteLLM + Instructor for typed LLM outputs through OpenRouter
- aiogram bot with `/log`, `/plan`, `/checkin`, `/review`, `/weekly`, `/health`

## What It Does

- captures free-text thoughts and writes them into Obsidian + SQLite memory
- builds recovery-first daily plans with strict typed contracts
- tracks action status through Telegram inline callbacks
- generates weekly reflection notes from recent daily reviews
- reports operator health: tokens, cost, vector/db counts, scanner state, latest LLM failures
- prepares repo-level summaries for scanner waves instead of dumping full source trees into cloud prompts

## Quick Start

1. Create `.env` from `.env.example`.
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

7. Start the bot or local API:

```bash
uv run python -m jarvis.telegram.bot
uv run python -m jarvis.main
```

## Core Layout

- `jarvis/` application package
- `tests/` contract and e2e coverage
- `vault_templates/` markdown templates
- `pyproject.toml` packaging and entrypoints
- `.env.example` public config template

## Safety and Publishing

- `.env` and runtime `.data/*` are local-only and must never be committed
- usage and error logs are stored locally in `.data/logs/`
- scanner summaries are local-first and avoid full source uploads
- public GitHub publication should include only Jarvis-relevant files
