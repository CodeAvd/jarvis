# Production SOP (<= 60 minutes/video)

## 1. Concept (10 min)

- Сформировать 3 заголовка
- Сгенерировать 5 визуальных концепций (текст на обложке не дублирует заголовок)
- Выбрать primary + backup концепт

## 2. Asset generation (15-20 min)

- Сделать 6-9 исходников (3 эмоции x 2-3 варианта)
- Midjourney параметры:
  - `--ar 16:9`
  - `--cref <character_reference_url>`
  - `--sref <style_reference_url>` (опционально)

## 3. Assembly in Canva (15 min)

- 3 варианта на базе 1 гипотезы
- Текст 3-5 слов
- Высокий контраст, mobile readability check
- Правило 3 элементов: лицо + контекст + text/marker

## 4. QA (5 min)

- Truthfulness: обещание в обложке соответствует ролику
- Readability: читается на мобильном
- No clutter: нет визуального шума
- Technical: 1280x720, <2MB

## 5. Publish + A/B (5 min)

- Запуск YouTube Test & Compare на 3 вариантах
- Лог запуска эксперимента в `ab_experiment_log_v1.csv`

## 6. Retro (10 min after test complete)

- Зафиксировать winner
- Отметить `roll-forward` (использовать паттерн 3 следующих релиза)
- Обновить whitelist/blacklist в playbook
