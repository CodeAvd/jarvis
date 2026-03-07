# Experiment Rules and Decisions

## Scope of one experiment

На 1 видео тестируется только 1 крупный фактор:

- `emotion`
- `text_hook`
- `color_contrast`

Одновременно менять 2+ фактора запрещено.

## Winner rule

- Победитель определяется по `watch_time_share`

## Re-test rule

Если нет явного победителя:

- повторяем ту же гипотезу
- увеличиваем дифференциацию (сильнее эмоция/контраст)

## Roll-forward rule

- Победивший паттерн обязателен в следующих 3 релизах как baseline

## Kill rule

- Если стиль дает рост CTR, но нарушает guardrails удержания 2 видео подряд -> `kill/freeze`
