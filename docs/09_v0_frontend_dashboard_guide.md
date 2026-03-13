# v0 Guide: Beautiful Frontend and Dashboards Without Generic SaaS Output

Этот материал не про магию промптов. Он про более жёсткую дисциплину: `v0` ускоряет уже выбранный арт-дирекшн, но плохо заменяет его. Если попросить "сделай красивый dashboard", на выходе обычно будет аккуратный, но безликий SaaS-макет. Если задать систему, ограничения и ритм интерфейса, `v0` становится полезным production-speed инструментом.

Красивый frontend в прикладном смысле выглядит так:

- ясная иерархия;
- один визуальный вектор;
- контролируемая плотность;
- хорошие состояния;
- правдоподобный контент.

Если хотя бы одного слоя нет, интерфейс может быть "модным", но не будет выглядеть собранным.

## 1. Why "Beautiful" Fails Without a System

Самая частая ошибка в `v0` не визуальная, а постановочная. Запрос слишком абстрактный, поэтому модель достраивает интерфейс из усреднённых паттернов. Это и даёт generic output: светлый фон, безопасная сетка, стандартные карточки, декоративные графики, одинаковые заголовки.

Чтобы этого не происходило, перед генерацией нужно зафиксировать пять вещей:

1. Что это за продукт и кто на него смотрит каждый день.
2. Какой один основной сценарий экран должен ускорять.
3. Какой у интерфейса визуальный характер, а не просто цветовая тема.
4. Какая плотность информации нужна: sparse, balanced или dense.
5. Что категорически нельзя генерировать.

Практическое правило: не просите "современный" интерфейс. Просите интерфейс с конкретным рабочим поведением и конкретной визуальной дисциплиной.

Вместо этого:

- не `modern SaaS dashboard with analytics`
- а `dense B2B operations dashboard for daily decision-making, muted palette, compact cards, table-first layout, premium editorial typography, no marketing hero, no oversized empty whitespace`

## 2. How to Brief v0 Properly

Хороший промпт для `v0` почти всегда состоит из семи блоков:

1. Продукт и аудитория.
2. Главный сценарий.
3. Визуальный референс-вайб.
4. Layout-правила.
5. Ограничения по цвету и типографике.
6. Список обязательных секций.
7. Запреты на generic UI.

Ниже базовый каркас, который можно адаптировать под сайт или приложение:

```text
Design a [site/dashboard/app screen] for [product] used by [audience].

Primary user goal: [main scenario].

Visual direction: [editorial / brutalist / refined enterprise / industrial / luxurious minimal / etc.].
It should feel [3-5 adjectives].

Layout rules:
- [grid / asymmetry / compact density / strong left rail / full-width table / etc.]
- [content priority]
- [desktop and mobile behavior]

Typography:
- use [display style] for headings
- use [body style] for dense reading
- avoid generic startup typography

Color:
- [base palette]
- one accent color for interaction and emphasis
- avoid rainbow metric colors unless semantically required

Required sections:
- [section 1]
- [section 2]
- [section 3]

Avoid:
- generic SaaS cards
- oversized hero sections
- fake charts with no labels
- empty whitespace that reduces scan speed
- decorative UI that doesn't support the workflow
```

### Anti-patterns for v0

- Не просить `modern SaaS dashboard` без ограничений.
- Не генерировать интерфейс без реальных метрик, длин заголовков и realistic labels.
- Не смешивать marketing-site эстетику и heavy-data dashboard на одном экране.
- Не принимать первый результат. Нужны минимум 2-3 итерации на плотность, контраст, иерархию и states.
- Не оставлять `v0` свободу в критичных частях типа table density, filters, status colors и empty states.

### What to iterate after the first result

Первый проход нужен не для финала, а для диагностики. После него обычно надо уточнять:

- увеличить или уменьшить информационную плотность;
- усилить главный KPI-слой;
- убрать декоративные карточки, которые не помогают сценарию;
- сделать таблицу главным центром экрана;
- сократить hero-like пространство над fold;
- привести типографику к одному характеру;
- ослабить палитру и оставить один сильный accent.

## 3. How to Build a Beautiful Dashboard

Красивый дашборд не означает "много стекла, графиков и градиентов". Он должен быстро отвечать на вопросы, ради которых его открывают. Для этого у него есть пять обязательных блоков.

### 1. Main KPI Layer

Верхний слой должен отвечать на вопрос "что происходит сейчас". Обычно это 3-6 ключевых метрик:

- текущий объём;
- изменение к прошлому периоду;
- статус цели;
- один предупреждающий сигнал.

Карточки должны быть компактными. Если KPI-блок занимает пол-экрана, это почти всегда признак декоративной, а не рабочей композиции.

### 2. Comparative Dynamics

После "что происходит" нужен слой "по сравнению с чем". Это может быть:

- week-over-week;
- month-over-month;
- сегмент против сегмента;
- текущий период против target.

Графики должны быть подписаны. Линии без семантики и легенд делают интерфейс фальшивым. Если сравнение можно считать быстрее в микро-таблице, чем в чарте, выбирайте микро-таблицу.

### 3. Primary Working Table or Listing

У большинства сильных B2B-интерфейсов ядро не в карточках, а в списке, таблице или очереди. Именно здесь происходит работа: сортировка, сканирование, принятие решений, переход в детали.

Поэтому:

- таблица должна быть видна рано;
- колонок должно быть достаточно для решения, а не только для красоты;
- статусы должны быть информативными, не декоративными;
- строка должна иметь чёткий hover/selection pattern;
- фильтры должны менять рабочую поверхность, а не быть украшением сверху.

### 4. Filters and Segmentation

Фильтры нужны, чтобы превращать дашборд из "обзора" в рабочий инструмент. Хорошая практика:

- выносить самые частые фильтры в верхнюю панель;
- менее частые убирать в drawer или popover;
- показывать активные сегменты явно;
- держать date range и scope рядом с основными KPI.

Если фильтры разнесены хаотично, экран ощущается дорогим визуально, но дешёвым в использовании.

### 5. Empty, Loading and Error States

Именно эти состояния отличают production-looking UI от макета. На дашборде должны быть предусмотрены:

- loading skeletons с сохранением layout rhythm;
- empty states с объяснением, почему данных нет;
- partial-error states, когда часть данных загрузилась, а часть нет;
- понятные retry actions.

Если `v0` не попросить явно показать эти состояния, он почти всегда ограничится happy path.

### Dashboard Prompt Template for v0

```text
Design a premium B2B operations dashboard for a team that monitors weekly performance and makes daily decisions.

Audience: operators, team leads, and founders who scan the screen fast and need dense, trustworthy information.

Primary goal: quickly assess current performance, compare it with the previous period, filter problem segments, and review the main working table.

Visual direction: refined enterprise with editorial restraint. It should feel precise, calm, high-signal, and expensive without looking like a startup template.

Layout rules:
- compact top KPI row with 4-5 cards
- comparison section directly below with one main chart and one compact comparison module
- large table-first lower section with sticky header and dense readable rows
- filter bar near the top with date range, segment, owner, and status
- clear desktop grid, clean mobile stacking

Typography:
- characterful, sharp display style for headings
- highly readable body type for dense labels and table content
- avoid generic startup typography

Color:
- muted neutral base palette
- one controlled accent color
- restrained semantic colors for positive, warning, and critical states

Required sections:
- KPI layer
- comparative dynamics
- working table
- filter controls
- empty/loading/error states examples

Avoid:
- editorial hero section
- oversized cards
- fake unlabeled charts
- excessive rounded-corner SaaS look
- decorative gradients that reduce readability
- startup landing page aesthetics
```

## 4. How to Iterate from Good-Looking to Production-Looking

После первой генерации интерфейс надо не "полировать", а ревьюить по наблюдаемым свойствам.

### Review checklist

- `иерархия`: за 3 секунды видно, где главное, вторичное и операционное.
- `ритм`: отступы и размеры повторяются как система, а не случайный набор блоков.
- `контраст`: акцент используется для приоритета, а не размазан по всему экрану.
- `плотность`: экран не пустой и не забитый, данные занимают оправданный объём.
- `states`: loading, empty и error выглядят частью продукта, а не заглушками.
- `content realism`: числа, лейблы, длины заголовков и таблицы похожи на реальную систему.
- `visual consistency`: один характер шрифтов, одна логика скруглений, одна логика теней и подсветок.

### Fast iteration prompts

Когда первый результат уже есть, лучше давать `v0` узкие команды:

- `Make the dashboard denser and reduce decorative spacing above the fold.`
- `Turn the lower half into a table-first workspace and make the chart secondary.`
- `Reduce visual noise, keep only one accent color, and make KPI hierarchy clearer.`
- `Replace generic SaaS cards with tighter enterprise modules and more realistic labels.`
- `Add explicit loading, empty, and partial-error states while preserving the same layout rhythm.`

### Site Prompt Template for v0

Для сайта промпт должен быть другим: меньше операционной плотности, больше narrative control. Но принцип тот же: не просить абстрактную "красоту", а задавать характер, структуру и запреты.

```text
Design a marketing site for [product] aimed at [audience].

Primary goal: explain the product fast, establish taste and credibility, and drive one clear call to action.

Visual direction: editorial, memorable, sharp, and premium.

Layout rules:
- strong above-the-fold statement
- one visual hook people remember
- alternating rhythm between dense text sections and clean visual breaks
- clear CTA hierarchy
- responsive behavior for desktop and mobile

Typography:
- distinctive headline style with personality
- refined body font for long-form readability
- avoid generic startup landing page typography

Color:
- restrained palette with one memorable accent
- background should have atmosphere, not a flat default fill

Required sections:
- hero
- proof or social trust
- product explanation
- feature or capability sections
- CTA footer

Avoid:
- cookie-cutter startup sections
- giant illustration with no product meaning
- too many accent colors
- generic gradient-on-white SaaS style
```

## Bottom Line

`v0` полезен не тогда, когда вы просите "сделать красиво", а когда вы умеете задать визуальную дисциплину и рабочую логику экрана. Для сайта это означает narrative, ритм и характер. Для дашборда это означает иерархию, плотность, states и правдоподобную рабочую поверхность. Красивый интерфейс в этом контексте не украшение, а высокая степень управляемости.
