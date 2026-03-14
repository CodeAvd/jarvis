# Git Handoff

## Цель

Публичный GitHub репозиторий должен содержать только Jarvis-relevant дерево без секретов и локального runtime-мусора.

Целевой remote:

- `https://github.com/CodeAvd/jarvis.git`

## Allowlist для публикации

- `jarvis/`
- `tests/`
- `docs/`
- `vault_templates/`
- `README.md`
- `README_JARVIS.md`
- `.env.example`
- `.gitignore`
- `.gitattributes`
- `.dockerignore`
- `Dockerfile.sandbox`
- `pyproject.toml`
- `uv.lock`

## Denylist для публикации

- `.env`
- `.data/`
- `.venv/`
- `_archive/`
- `reports/`
- `thumbnails/`
- `dig_dig_die_bug_dashboard_ru.html`
- любые аудио, backup-файлы, JSONL-логи, quarantine-файлы и временные артефакты

## Почему это важно

Этот workspace смешивает код Jarvis и локальный шум. Если коммитить всё дерево целиком без allowlist-подхода, можно утащить нерелевантные или приватные файлы.

## Рекомендуемый publish flow

1. Проверить тесты и config health.
2. Собрать allowlist-снимок.
3. Прогнать secret sanity-check.
4. Коммитить и пушить только allowlist.

Минимальная локальная проверка:

```bash
uv run pytest -q
uv run python -m jarvis.scripts.config_check
git status --short
```

## Текущий нюанс workspace

Локальный `.git` в этом каталоге долгое время находился в состоянии `No commits yet on main`, поэтому безопаснее мыслить публичный GitHub remote как канонический publish target, а не полагаться на сырое состояние локального `.git`.

Если следующий агент решит нормализовать локальный git, это нужно делать отдельно и осознанно, не затрагивая `.env`, `.data` и нерелевантные директории.
