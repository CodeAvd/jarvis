# Runtime Status Snapshot

Дата снимка: `2026-03-07`

## Проверенные команды

```bash
uv run pytest -q
uv run python -m jarvis.scripts.config_check
```

Результат:

- `42 passed`
- `bot_token_present=True`
- `openrouter_present=True`
- `vault_exists=True`
- `sqlite_parent_exists=True`
- `chroma_path_exists=True`
- `timezone=Europe/Moscow`

## Runtime paths

- repo root: `/Users/grisaavdeev/Desktop/digdigdie`
- vault: `/Users/grisaavdeev/Documents/Obsidian Vault`
- SQLite: `.data/jarvis.db`
- Chroma: `.data/chroma`
- logs: `.data/logs`
- audio inbox: `.data/audio`

## Known runtime observations

### 1. Shared Telegram token risk

Уже был пойман `TelegramConflictError`, значит token, скорее всего, использовался больше чем одной инстанцией одновременно.

Практический смысл:

- если в Telegram виден старый ответ `Записал...`, а локальные тесты и код говорят обратное, проблема может быть не в коде;
- сначала надо проверить активный poller, а потом менять router/capture flow.

### 2. Help routing expected behavior

Эти фразы должны возвращать help-card и не писаться в memory:

- `привет`
- `что?`
- `ты тут?`
- `привет, что умеешь?`

Эта фраза должна идти в productive path:

- `привет, давай завтра перенесем Go`

## Полезные команды оператора

```bash
uv run python -m jarvis.telegram.bot
uv run python -m jarvis.main
tail -f .data/logs/llm_errors.jsonl
tail -f .data/logs/planner_failures.jsonl
tail -f .data/logs/non_persistent_interactions.jsonl
```

## Файлы, на которые смотреть первыми

- [jarvis/orchestrator.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/orchestrator.py)
- [jarvis/llm_router.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/llm_router.py)
- [jarvis/services/help_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/help_service.py)
- [jarvis/telegram/handlers/commands.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/telegram/handlers/commands.py)

## Что не подтверждено автоматически

- живая voice transcription against real OpenAI API;
- что именно локальный процесс, а не внешний poller, отвечает на каждое Telegram-сообщение в пользовательском чате.
