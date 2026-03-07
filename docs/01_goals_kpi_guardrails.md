# Goals, KPI, Guardrails

## KPI

- `CTR_48h = clicks / impressions`
- Цель на 60 дней: `+1.0 .. +2.0 p.p.` к среднему `CTR_48h`

## Guardrails

- `Avg View Duration_48h` >= `baseline * 0.97`
- `Retention_30s` >= `baseline * 0.95`

## Operating KPIs

- 100% релизов имеют 3 готовых варианта thumbnail до публикации
- 100% релизов проходят A/B процесс
- 100% завершенных тестов занесены в лог с решением `winner/iterate/kill`

## Decision rules

- Если CTR растет, но любой guardrail нарушен 2 видео подряд -> стиль замораживается (`kill`)
- Winner по `watch_time_share` (YouTube Test & Compare)
