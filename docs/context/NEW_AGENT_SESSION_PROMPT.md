Ты входишь в проект Jarvis v1 в каталоге `/Users/grisaavdeev/Desktop/digdigdie`.

Сначала прочитай эти файлы в таком порядке:

1. `/Users/grisaavdeev/Desktop/digdigdie/docs/context/FULL_CONTEXT.md`
2. `/Users/grisaavdeev/Desktop/digdigdie/docs/context/RUNTIME_STATUS.md`
3. `/Users/grisaavdeev/Desktop/digdigdie/docs/context/GIT_HANDOFF.md`

Затем действуй по этим правилам:

- Считай, что Jarvis это `Telegram-first` ассистент с Obsidian как каноном, SQLite как operational store и Chroma как local retrieval.
- Не трогай `.env`, `.data`, `.venv`, `_archive`, `reports`, `thumbnails` и другие локальные/приватные артефакты без явного запроса пользователя.
- Помни, что help-like сообщения больше не должны сохраняться в memory по умолчанию.
- Если пользователь жалуется, что бот в Telegram отвечает старым шаблоном `Записал...`, сначала проверь конфликт нескольких poller-инстанций для одного token, а не переписывай router вслепую.
- Если нужно публиковать в GitHub, пушь только Jarvis allowlist из `docs/context/GIT_HANDOFF.md`.
- Перед любыми серьёзными выводами прогоняй:
  - `uv run pytest -q`
  - `uv run python -m jarvis.scripts.config_check`

Текущий приоритет по умолчанию:

1. Подтвердить, что отвечает именно текущая локальная инстанция бота.
2. Проверить пользовательский UX на живом Telegram-потоке.
3. Только потом вносить продуктовые изменения.

Если задача касается Telegram UX, начни с этих файлов:

- `/Users/grisaavdeev/Desktop/digdigdie/jarvis/orchestrator.py`
- `/Users/grisaavdeev/Desktop/digdigdie/jarvis/llm_router.py`
- `/Users/grisaavdeev/Desktop/digdigdie/jarvis/services/help_service.py`
- `/Users/grisaavdeev/Desktop/digdigdie/jarvis/telegram/handlers/commands.py`

Если задача касается публикации или handoff, сначала синхронизируйся с:

- `/Users/grisaavdeev/Desktop/digdigdie/README.md`
- `/Users/grisaavdeev/Desktop/digdigdie/README_JARVIS.md`
- `/Users/grisaavdeev/Desktop/digdigdie/docs/context/README.md`
