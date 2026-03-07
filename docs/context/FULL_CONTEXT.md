# Full Context: Jarvis v1

## 1. Что это за проект

Jarvis v1 это `Telegram-first` личный ассистент для ежедневного использования на MacBook владельца.

Ключевая идея:

- пользователь пишет в Telegram,
- Jarvis превращает это в структурированную память,
- хранит канон в Obsidian,
- держит операционное состояние в SQLite,
- использует локальный retrieval через Chroma,
- вызывает модели через OpenRouter только точечно и с redaction перед outbound.

## 2. Архитектурный срез

### 2.1 Data planes

- `Obsidian Vault`: источник истины для заметок и долгой памяти.
- `SQLite`: daily plans, review notes, conversation state, usage events, sync state, manifests.
- `Chroma`: локальный vector index для retrieval.
- `.data/logs/*.jsonl`: локальные технические логи и диагностические события.

### 2.2 Основные модули

- [jarvis/schemas.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/schemas.py): Pydantic-контракты и enum-ы.
- [jarvis/config.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/config.py): настройки через root `.env`.
- [jarvis/db_sqlite.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/db_sqlite.py): миграции и typed CRUD.
- [jarvis/obsidian_sync.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/obsidian_sync.py): YAML frontmatter sync, locking, retry queue.
- [jarvis/llm_gateway.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/llm_gateway.py): LiteLLM + Instructor + usage accounting.
- [jarvis/llm_router.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/llm_router.py): deterministic routing + LLM fallback.
- [jarvis/orchestrator.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/orchestrator.py): главный runtime orchestration слой.
- [jarvis/services/planner_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/planner_service.py): strict planner, modify proposals, persistence.
- [jarvis/services/review_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/review_service.py): daily/weekly reflections.
- [jarvis/services/status_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/status_service.py): `/health` dashboard и maintenance.
- [jarvis/services/help_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/help_service.py): conversational help-card и non-persistent help logging.
- [jarvis/services/voice_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/voice_service.py): transcription path behind feature flag.
- [jarvis/scanner/fs_scanner.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/scanner/fs_scanner.py): staged scanner и repo summary mode.
- [jarvis/telegram/bot.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/telegram/bot.py): aiogram startup.
- [jarvis/telegram/handlers/commands.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/telegram/handlers/commands.py): Telegram handlers и reply markup.

## 3. Что уже реализовано

### 3.1 Core platform

- жёсткие Pydantic contracts для note types, planner/review outputs и router decisions;
- YAML frontmatter `version: 1`;
- Obsidian write-through sync с lock/retry;
- SQLite-backed conversation state вместо отдельного aiogram FSM storage;
- Chroma persistent vector store;
- LiteLLM + Instructor gateway с usage events;
- planner smoke gate перед seed import.

### 3.2 Telegram UX

- `/plan`
- `/checkin`
- `/review`
- `/weekly`
- `/health`
- inline actions для плана;
- proposal-first `Modify` flow;
- help-card с quick actions;
- `GENERAL_QUERY` больше не считается capture по умолчанию.

### 3.3 Reflection and intelligence

- recovery-first planner;
- weekly strategist с gaps, `3` hypotheses и non-negotiables;
- multi-signal router;
- мягкая мутация завтрашнего плана для low-risk free-text событий;
- safety pre-pass выше planner/review flows.

### 3.4 Voice

- voice path уже встроен в код;
- production использование зависит от `VOICE_FEATURE_ENABLED=true` и наличия `OPENAI_API_KEY`;
- flag-off path и controlled fallback уже покрыты тестами.

## 4. Последний важный UX фикс

Проблема:

- help-like сообщения вроде `Ты тут?` или `привет, что умеешь?` раньше шли в `CaptureService` и отвечали шаблоном `Записал...`.

Что исправлено:

- help-like запросы теперь детерминированно идут в `IntentType.GENERAL_QUERY`;
- `GENERAL_QUERY` теперь non-persistent по умолчанию;
- бот возвращает help-card и быстрые кнопки;
- productive сигналы вроде `привет, давай завтра перенесем Go` всё ещё идут в schedule/mutation path.

Связанные файлы:

- [jarvis/llm_router.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/llm_router.py)
- [jarvis/orchestrator.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/orchestrator.py)
- [jarvis/services/help_service.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/help_service.py)
- [jarvis/utils/formatters.py](/Users/grisaavdeev/Desktop/digdigdie/jarvis/utils/formatters.py)

## 5. Текущее проверенное состояние

На последней локальной валидации:

- `uv run pytest -q` -> `42 passed`
- `uv run python -m jarvis.scripts.config_check` -> healthy

Текущие канонические команды:

```bash
uv sync --extra dev
uv run python -m jarvis.scripts.config_check
uv run pytest -q
uv run python -m jarvis.telegram.bot
uv run python -m jarvis.main
```

## 6. Важные runtime-факты

### 6.1 Telegram token conflict

С этим token уже наблюдался:

```text
TelegramConflictError: terminated by other getUpdates request
```

Это означает, что где-то может быть ещё одна инстанция того же бота. Если пользователь в Telegram видит старый ответ, которого нет в текущем коде, первым делом проверять именно это.

### 6.2 Bot identity

На момент последней проверки token резолвился в бота:

- `first_name = My_routine`
- `username = mypersonallooksmaxxing_bot`

### 6.3 Где смотреть логи

- planner failures: `.data/logs/planner_failures.jsonl`
- llm failures: `.data/logs/llm_errors.jsonl`
- non-persistent help/general interactions: `.data/logs/non_persistent_interactions.jsonl`

## 7. Папки и границы данных

### 7.1 Коммитить можно

- `jarvis/`
- `tests/`
- `docs/`
- `vault_templates/`
- `README.md`
- `README_JARVIS.md`
- `.env.example`
- `.gitignore`
- `pyproject.toml`
- `uv.lock`

### 7.2 Коммитить нельзя

- `.env`
- `.data/`
- `.venv/`
- `_archive/`
- `reports/`
- `thumbnails/`
- `dig_dig_die_bug_dashboard_ru.html`
- любые ключи, кэши, временные артефакты и локальные аудио/логи

## 8. Что важно новому агенту

- Не обещать пользователю features, которых нет в коде или которые скрыты за feature flag.
- Не использовать `GENERAL_QUERY` как capture по умолчанию.
- Не пушить runtime data и секреты.
- Если нужно дебажить Telegram UX, сначала убедиться, что отвечает именно текущая инстанция бота, а не внешний poller.
- При правках markdown notes уважать правило `Obsidian wins` и не затирать пользовательский prose.

## 9. Приоритетные дальнейшие направления

Если новая сессия стартует с нуля, разумный порядок такой:

1. Проверить, что текущий token обслуживает именно этот локальный процесс.
2. Если пользователь жалуется на Telegram UX, воспроизвести на живом боте и сверить с локальными логами.
3. Если UX совпадает с кодом, двигаться дальше в продуктовые улучшения.
4. Если UX не совпадает, сначала закрывать конфликт нескольких инстанций, а не переписывать сервисы вслепую.
