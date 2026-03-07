# Test Cases and Acceptance

## Technical

- Resolution: `1280x720`
- Size: `<2MB`
- Format: png/jpg/jpeg

## Creative and truthfulness

- Текст читается на ~10% масштаба
- Обложка не конфликтует с заголовком
- Нет ложных обещаний

## Process

- Для каждого видео есть 3 варианта до публикации
- Для каждого видео запущен A/B тест
- Лог заполнен полями:
  - winner
  - watch_time_share
  - ctr_48h
  - retention_30s

## Outcome acceptance (60 days)

- Достигнут uplift `CTR_48h` в диапазоне +1.0..+2.0 p.p.
- Guardrails не нарушены системно
