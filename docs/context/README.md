# Jarvis Context Pack

Этот каталог нужен для быстрого handoff в новую сессию или другому агенту без перечитывания всего чата.

## Читать в таком порядке

1. [FULL_CONTEXT.md](/Users/grisaavdeev/Desktop/digdigdie/docs/context/FULL_CONTEXT.md)
2. [RUNTIME_STATUS.md](/Users/grisaavdeev/Desktop/digdigdie/docs/context/RUNTIME_STATUS.md)
3. [GIT_HANDOFF.md](/Users/grisaavdeev/Desktop/digdigdie/docs/context/GIT_HANDOFF.md)
4. [NEW_AGENT_SESSION_PROMPT.md](/Users/grisaavdeev/Desktop/digdigdie/docs/context/NEW_AGENT_SESSION_PROMPT.md)

## Что внутри

- `FULL_CONTEXT.md`: продуктовый и инженерный срез, что уже реализовано, где лежат данные, какие есть ограничения.
- `RUNTIME_STATUS.md`: проверенные команды, текущее состояние окружения, известные runtime-наблюдения.
- `GIT_HANDOFF.md`: как публиковать только Jarvis-relevant дерево без секретов и runtime-мусора.
- `NEW_AGENT_SESSION_PROMPT.md`: готовый стартовый промт для нового агента.

## Быстрые факты

- Проект: Telegram-first личный ассистент с Obsidian-памятью.
- Канон данных: markdown в Obsidian vault.
- Операционное состояние: SQLite.
- Retrieval: локальный Chroma.
- LLM stack: LiteLLM + Instructor + OpenRouter.
- Бот: aiogram.
- На последней локальной проверке: `uv run pytest -q` -> `42 passed`.
- Конфиг healthy: vault, SQLite и Chroma доступны локально.

## Важное ограничение

С этим Telegram token уже был зафиксирован `TelegramConflictError`, то есть где-то может жить другая инстанция бота. Если в Telegram видны старые ответы, сначала нужно проверить, какой процесс реально отвечает на token.
