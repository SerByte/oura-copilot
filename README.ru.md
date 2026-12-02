<p align="center">
  <img src="docs/banner.svg" alt="Oura Copilot — локальный слой над Oura Ring" width="100%">
</p>

# Oura Copilot

[English](README.md) · **Русский**

Локальный слой над Oura Ring: OAuth2, SQLite, аналитика, брифинг, дневник, daemon и MCP-сервер. Биометрия хранится локально.

```
Oura Cloud API
      │ OAuth2
      ▼
  sync (CLI / launchd)
      │
      ▼
   SQLite ──► today / week / report / trend / sql
      │        radar / forecast / brief / diary / health
      │        detective / experiment / tag
      │
      ├──────► daemon ──► macOS Notification Center / hook
      │
      ├──────► serve ──► PWA на iPhone/iPad + /api/brief для Siri
      │
      ├──────► telegram ──► long polling, команды и алерты
      │
      └──────► MCP-сервер ──► OpenCode / Claude / другие MCP-клиенты
```

## Язык

По умолчанию интерфейс английский. Русский доступен везде: в CLI, PWA, Telegram-боте, уведомлениях daemon и ответах MCP.

```sh
oura-copilot lang ru     # переключить на русский
oura-copilot lang en     # вернуть английский
oura-copilot lang        # показать текущий язык
```

Выбор хранится в `~/.config/oura-copilot/language`. Для разового запуска задай `OURA_LANG=ru` или `OURA_LANG=en`. В PWA переключатель **EN/RU** находится в верхней панели.

## Что умеет

- Забирает сон, readiness, активность, стресс, SpO2, HRV, тренировки, сессии, теги, rest mode, батарею и (опционально) сырой пульс.
- Хранит всё локально в SQLite, обновляет документы идемпотентно.
- Показывает сводку за день, неделю, тренды и Markdown-отчёт с корреляциями.
- **Радар отклонений**: сравнивает HRV, пульс сна, температуру, SpO2, дыхание, readiness и сон с личной базовой линией.
- **Цифровой двойник**: прогнозирует сон и readiness для сценариев отбоя/подъёма.
- **Тренер дня**: статус, тренировка, окно сна и `.ics` для календаря.
- **Oura Wrapped**: красивый итог периода в Markdown и Telegram-виджете.
- **Гипнограмма**: фазы ночи по 30-секундным данным, пробуждения и длинные deep-блоки.
- **Пульс**: сырой HR кольца, ночной покой, минимум/максимум и график.
- **Что важно**: детерминированные персональные акценты по readiness, HRV, сну и температуре.
- **Разбор оценки**: вклад каждого фактора Oura в readiness и сон, слабое звено дня.
- **Циркадные часы**: окно сна, кофе-катофф, световое окно и social jetlag на одном циферблате.
- **Утренний брифинг**: голосовая сводка с погодой, календарём и слабым звеном readiness.
- **Погода**: температура, ощущается, влажность, давление и ветер в контексте дня.
- **Дневник**: Markdown-запись дня в Obsidian, опционально с LLM-нарративом.
- **Apple Health**: импорт шагов, дистанции, калорий, тренировок, пульса и сна из `export.zip`.
- **Детектив**: лаговые корреляции с погодой, календарём и локальными тегами, поправка на множественные сравнения.
- **Личная лаборатория**: n-of-1 эксперименты с adherence, effect size и permutation test.
- **Кокпит**: локальный HTTP-сервер, PWA-дашборд для iPhone/iPad и API для Siri.
- **Telegram-бот**: long polling, rich messages, живой HTML-виджет и приватные ответы.
- **Daemon**: каждые 5 минут проверяет правила и присылает уведомления macOS.
- Даёт read-only SQL к локальной базе и MCP-инструменты для AI-агента.
- Умеет обновляться по расписанию через launchd.

## Требования

- macOS или Linux, Python 3.10+.
- Активная подписка Oura (API без неё не отдаёт данные).
- Свой OAuth-клиент Oura. Personal Access Tokens отключены с декабря 2025.

Зависимостей нет. Если в Python сломаны корневые сертификаты, используется `certifi`, а затем `curl`.

## Быстрая установка

Для обычного пользователя есть визард: он сам проверит Python, скопирует приложение в
`~/Applications/Oura Copilot`, проведёт через OAuth, загрузит историю, настроит Telegram
и поставит launchd-задания с OuraBar.

1. Скачай `OuraCopilot-0.9.5.zip` со страницы Releases этого репозитория и распакуй.
2. Двойной клик по **`Install Oura Copilot.command`**.
3. Если macOS пишет «не удаётся открыть, так как разработчик не может быть проверен»:
   правый клик по файлу → **Открыть** → **Открыть** ещё раз. Это стандартный Gatekeeper
   для неподписанных скриптов; сам визард ничего не скачивает из интернета.
4. Визард откроет страницу OAuth-приложений Oura и попросит Client ID/Secret.
   Redirect URI: `http://localhost:8765/callback`, scopes — все read-scopes.
5. Дальше — «Всё сразу», и через пару минут появится ссылка на дашборд.

Визард ничего не удаляет: база в `~/Library/Application Support/oura-copilot`,
токены в `~/.config/oura-copilot` и Keychain переживают переустановку и обновление.

Флаги для автоматизации и повторной установки:

```sh
./scripts/install.sh --help
./scripts/install.sh --yes --skip-auth --skip-sync --skip-services --skip-menubar
./scripts/install.sh --prefix "$HOME/Applications/Oura Copilot" --days 90 --with-telegram
```

| Флаг | Что делает |
|---|---|
| `--prefix DIR` | Куда установить (по умолчанию `~/Applications/Oura Copilot`) |
| `--yes`, `-y` | Без вопросов, разумные значения по умолчанию |
| `--dry-run` | Показать план, ничего не менять |
| `--skip-auth` | Не подключать Oura заново |
| `--skip-sync` | Не загружать историю |
| `--skip-services` | Не ставить launchd-задания |
| `--skip-menubar` | Не собирать OuraBar |
| `--with-telegram` | Настроить Telegram без вопроса |
| `--days N` | Сколько дней истории тянуть (по умолчанию 90) |

Лог установки: `~/Library/Logs/oura-copilot-install.log`. Если визард прервался,
запусти его снова — данные и токены не пострадают. OuraBar в собранном zip уже лежит
универсальным бинарником (`arm64` + `x86_64`), поэтому Xcode Command Line Tools нужны
только для пересборки из исходника.

Сборка дистрибутива:

```sh
./scripts/package.sh
# dist/OuraCopilot-0.9.5.zip
```

## 1. Создать OAuth-приложение Oura

1. Открой <https://developer.ouraring.com/applications> (старый портал: <https://cloud.ouraring.com/oauth/applications>).
2. Создай приложение.
3. Redirect URI — ровно:

   ```text
   http://localhost:8765/callback
   ```

   Важно: новый портал Oura разрешает `http` только для `localhost`, не для `127.0.0.1`.

4. Включи все read-scopes:

   ```text
   email personal daily heartrate workout tag session spo2 ring_configuration stress heart_health
   ```

5. Заполни обязательные Website / Privacy Policy / Terms of Service. Для личного приложения подойдут любые валидные URL; если своего сайта нет — можно использовать `https://example.com`, `https://example.com/privacy`, `https://example.com/terms` (если портал потребует реальные страницы, положи их на GitHub Pages).

6. Скопируй **Client ID** и **Client Secret**.

## 2. Подключить аккаунт

```sh
cd ~/oura-copilot
./oura-copilot auth
```

Скрипт спросит Client ID и Client Secret, откроет браузер и после подтверждения сохранит токены в macOS Keychain (или в файл `~/.config/oura-copilot/credentials.json` с правами `600`, если Keychain недоступен).

```sh
./oura-copilot sync --days 90
./oura-copilot today
./oura-copilot week --days 7
./oura-copilot report --days 30 --out reports/30d.md
```

## Команды

| Команда | Что делает |
|---|---|
| `auth` | OAuth2-вход, сохранение токенов |
| `logout` | Отзывает токен и удаляет локальное хранилище |
| `sync --days 90` | Забирает историю в SQLite |
| `sync --include-heart-rate` | Добавляет сырой пульс (много документов) |
| `sync --endpoint daily_sleep` | Синхронизирует только один endpoint |
| `today` | Сводка за последний доступный день |
| `week --days 7` | Таблица и средние за период |
| `report --days 30` | Markdown-отчёт: тренды, корреляции, теги, наблюдения |
| `trend sleep --days 30` | Sparkline по метрике: `sleep`, `readiness`, `activity`, `hrv`, `temp`, `steps`, `duration` |
| `radar --days 21` | Радар отклонений от личной базовой линии |
| `forecast --bedtime 23:00 --wake 07:00` | Прогноз сна и readiness + сценарии |
| `coach` | План дня: тренировка, окно сна, причины; `--ics` в Downloads, `--sick` |
| `wrapped --days 30` | Oura Wrapped: средние, суперлативы, теги |
| `sleep` | Гипнограмма: фазы, пробуждения, глубокий сон |
| `breakdown` | Из чего сложились readiness и сон: вклады факторов, слабое звено |
| `pulse --hours 36` | Сырой пульс: sparkline, средний, минимум, ночной покой |
| `ask "как я спал?"` | Вопрос по своим данным через локальную LLM |
| `weekly --days 7 --llm` | Недельный разбор; `--send` в Telegram |
| `brief --speak` | Утренний брифинг; `--no-weather`, `--no-calendar` |
| `diary --llm` | Запись дня в Obsidian; `--stdout`, `--out` |
| `health-import export.zip` | Импорт Apple Health; `--replace` перезаписать старые дни |
| `health --days 7` | Сводка Apple Health: шаги, сон, пульс, тренировки |
| `detective --days 60` | Лаговые корреляции: что влияет на readiness, сон, HRV, пульс |
| `detective --day 2026-11-09` | Разбор конкретного дня: что было необычно |
| `tag кофеин --note "2 чашки"` | Локальный тег на день; `untag`, `tags --days 14` |
| `experiment start "без кофе" --metric hrv --days 21` | Запустить n-of-1 эксперимент |
| `experiment log "без кофе" yes` | Отметить день; `no` — пропуск |
| `experiment report "без кофе"` | Adherence, эффект, permutation test |
| `experiment list` / `experiment stop` | Список и остановка |
| `serve --host 0.0.0.0 --port 8787` | PWA-кокпит и HTTP API |
| `telegram setup <token> <chat_id>` | Сохранить токен бота и чат |
| `telegram run` | Long polling; `--once` — один проход |
| `telegram send "текст"` | Отправить сообщение в Telegram |
| `/widget` в Telegram | Живой HTML-виджет с кнопками и обновлением на месте |
| `/report` в Telegram | Rich-сообщение с полным отчётом |
| `morning --speak --llm --telegram` | Брифинг + дневник + отправка в Telegram |
| `evening --telegram` | Вечерний дайджест и план на завтра |
| `daemon tick` | Один проход правил; `--notify` отправить и записать state |
| `daemon run --interval 300` | Постоянный цикл daemon |
| `daemon status` | Состояние daemon |
| `status` | Токен, база, последняя синхронизация |
| `backup --keep 8` | Бэкап SQLite с ротацией старых копий |
| `export --out ~/Downloads/oura --format csv` | Экспорт документов в CSV или JSONL |
| `sql "SELECT ..."` | Read-only SQL по локальной базе |
| `mcp` | MCP-сервер по stdio |

`sync` можно запускать повторно: свежие документы обновляются, старые не дублируются. По умолчанию последние 3 дня перезабираются, чтобы подхватить поздно пришедшие данные.

## SQL и views

Сырые документы лежат в `documents(endpoint, id, day, data JSON, fetched_at)`. Для аналитики есть views:

- `v_daily` — день + сон/readiness/activity/HRV/температура/шаги/SpO2.
- `v_sleep` — периоды сна и фазы.
- `v_daily_sleep`, `v_daily_readiness`, `v_daily_activity` — отдельные дневные метрики.

Примеры:

```sh
./oura-copilot sql "SELECT day, sleep_score, readiness_score, hrv FROM v_daily ORDER BY day DESC LIMIT 14"

./oura-copilot sql "
  SELECT day,
         json_extract(data, '$.score') AS score,
         json_extract(data, '$.contributors.deep_sleep') AS deep
  FROM documents
  WHERE endpoint = 'daily_sleep'
  ORDER BY day DESC
  LIMIT 10
"
```

Запросы выполняются в режиме `mode=ro` + `PRAGMA query_only=ON`. Разрешены только `SELECT` / `WITH` / `EXPLAIN`.

## MCP в OpenCode

Сервер уже можно добавить одной командой:

```sh
opencode mcp add oura --global -- ~/oura-copilot/oura-copilot mcp
opencode mcp list
```

Или вручную в `~/.config/opencode/opencode.json`:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "oura": {
        "type": "local",
        "command": ["~/oura-copilot/oura-copilot", "mcp"]
      }
    }
  }
}
```

После подключения в OpenCode появятся инструменты `oura_today`, `oura_week`, `oura_trend`, `oura_report`, `oura_radar`, `oura_forecast`, `oura_sleep`, `oura_breakdown`, `oura_pulse`, `oura_coach`, `oura_health`, `oura_detective`, `oura_experiments`, `oura_experiment_report`, `oura_query`, `oura_status`, `oura_sync`.

Примеры вопросов агенту:

- «Как я спал последнюю неделю? Где просадки?»
- «Сравни readiness за последние 30 дней с предыдущими 30.»
- «Есть ли связь между шагами и readiness?»
- «Есть ли отклонения от моей нормы?»
- «Что будет с readiness, если лечь в 23:30?»
- «Сколько я прошёл и проспал по Apple Health за неделю?»
- «Обнови данные Oura и покажи сегодняшнюю сводку.»

## Автосинхронизация на macOS

```sh
./scripts/install-launchd.sh
```

Ставит `~/Library/LaunchAgents/com.oura-copilot.sync.plist`: каждый день в 09:00 выполняется `sync --days 7 --include-heart-rate`. Лог: `~/Library/Logs/oura-copilot.log`.

Удалить:

```sh
./scripts/uninstall-launchd.sh
```

Если launchd не может достучаться до Keychain, используй файловое хранилище:

```sh
OURA_COPILOT_STORAGE=file ./oura-copilot auth
```

## Умный слой

### Радар отклонений

```sh
./oura-copilot radar --days 21
```

Считает личную базовую линию по HRV, пульсу сна, температуре, SpO2, дыханию,
readiness, сну и стрессу. Сравнение идёт по медиане и MAD, а не по «среднему по
интернету». Пока данных меньше 4–5 дней, радар честно пишет «мало данных».

### Цифровой двойник

```sh
./oura-copilot forecast --bedtime 23:00 --wake 07:00
./oura-copilot forecast --bedtime 00:30
```

Показывает прогноз сна и readiness, сон-долг и таблицу сценариев. Это прозрачная
эвристика на твоих данных, а не ML-модель; после 7–14 дней точность растёт.
Каждый прогноз сохраняется в `forecast_snapshot`, а дашборд и `/forecast`
показывают накопленную ошибку `±N` за завершённые ночи.

### Тренер дня

```sh
./oura-copilot coach
./oura-copilot coach --ics
./oura-copilot coach --json
```

Собирает readiness, сон-долг за 14 дней, HRV относительно личной базы и
нагрузку (шаги/activity за 7 дней против предыдущих 21). Выдаёт статус
🟢/🟡/🔴, конкретную тренировку, окно сна и причины. `--ics` пишет
`~/Downloads/oura-plan-YYYY-MM-DD.ics` с тренировкой и ритуалом сна — можно
импортировать в Calendar. Это эвристика, не медицинская рекомендация.

### Спросить свои данные

```sh
./oura-copilot ask "стоит ли сегодня тренироваться?"
./oura-copilot ask "почему readiness просел?"
```

Собирает сегодня, неделю, радар, план, прогноз, Apple Health, эксперименты и
теги, затем отвечает через локальную `opencode run`. Если модель недоступна —
отдаёт детерминированную выжимку. В Telegram: `/ask <вопрос>`.

### Гипнограмма и пульс

```sh
./oura-copilot sleep
./oura-copilot pulse --hours 36
```

`sleep` разбирает `sleep_phase_30_sec` (или `sleep_phase_5_min`), склеивает
фазы в сегменты и показывает Unicode-гипнограмму: пробуждения, самый длинный
deep-блок и минуты по фазам. Коды фаз сверяются с длительностями из того же
документа, поэтому не ломаются при смене кодировки Oura.

`pulse` берёт сырой `heartrate`, строит sparkline, считает средний, минимум,
максимум и ночной покой (10-й перцентиль). В Telegram: `/sleep`,
`/breakdown` и `/pulse`.

### Что важно

Дашборд и `/today` показывают до четырёх персональных акцентов: readiness
относительно недели, сон-долг, HRV к медиане, плавающий отбой, температура,
мало движения, серия зелёных дней, тревога радара и активный эксперимент.
Правила детерминированные и прозрачные — без ML.

### Разбор оценки

Дашборд показывает `contributors` из Oura для readiness и сна: «прошлая
ночь», восстановление, пульс покоя, температуру, длительность, REM, deep,
тайминг и остальные факторы. Слабое звено подсвечивается отдельно, а
переключатель **Readiness / Сон** меняет набор баров. Внизу карточки —
среднее по факторам за 30 дней: видно, что тянет вниз постоянно, а не только
сегодня. Это не пересчёт весов Oura, а прозрачное объяснение уже выставленной
оценки.

Если за последнюю ночь Oura ещё не рассчитала фазы, карточка «Структура сна»
показывает последнюю полную ночь, явно подписывает её дату и объясняет
причину. Гипнограмма использует ту же ночь, поэтому цифры не расходятся.

### Недельный разбор

```sh
./oura-copilot weekly --days 7
./oura-copilot weekly --llm --send
```

Сравнивает текущую неделю с предыдущей: readiness, сон, HRV, шаги, сон-долг,
лучший/худший день, фокус на следующую неделю. `--llm` добавляет короткий
нарратив, `--send` отправляет rich-сообщение в Telegram. Launchd-задание
`install-weekly.sh` делает это каждое воскресенье в 18:00.

### Утренний брифинг

```sh
./oura-copilot brief --speak
./oura-copilot brief --no-calendar --no-weather
```

Собирает сон, readiness, совет по нагрузке, радар, прогноз, погоду (Open-Meteo)
и события Calendar.app. `--speak` озвучивает через macOS `say` (голос Milena),
`--telegram` отправляет тот же брифинг rich-сообщением в Telegram.
Первый запуск с календарём может попросить разрешение Automation в macOS.

### Вечерний дайджест

```sh
./oura-copilot evening --telegram
```

Короткий итог дня: readiness, сон, шаги, сон-долг и HRV, а также план на
завтра — тренировка, окно сна, кофе-катофф и погода в Дублин (Open-Meteo,
`--no-weather` отключает). Launchd-задание `install-evening.sh` присылает его
каждый день в 21:00.

### Дневник в Obsidian

```sh
./oura-copilot diary
./oura-copilot diary --llm --stdout
```

Пишет `Oura/YYYY-MM-DD.md` в первый найденный Obsidian-vault. Если vault нет —
в `~/Documents/Oura Copilot/Diary`. Секция `## Мои заметки` сохраняется при
повторной генерации. `--llm` добавляет нарратив через `opencode run`; если
OpenCode или модель недоступны, остаётся детерминированная запись.

Путь можно задать явно:

```sh
OURA_DIARY_DIR="$HOME/Documents/Oura" ./oura-copilot diary
```

### Apple Health

```sh
./oura-copilot health-import ~/Downloads/export.zip
./oura-copilot health --days 14
```

На iPhone: **Health → аватар → Export All Health Data → Save to Files**, затем
AirDrop `export.zip` на Mac. Файл обрабатывается локально и никуда не уходит.

Импортируются шаги, дистанция, этажи, активные и базовые калории, exercise
minutes, пульс, пульс покоя, HRV (SDNN), SpO2, дыхание, VO2 max, сон и
тренировки. `today` показывает блок Apple Health, если за день есть данные.

Если пишут несколько источников (iPhone и Watch), для шагов, дистанции, калорий
и сна берётся **источник с максимальным значением за день**, а не сумма — иначе
один и тот же день посчитается дважды. Пульс Oura исключается, чтобы не
дублировать кольцо. `--replace` удаляет ранее импортированные дни перед
загрузкой.

#### Без export.zip: Shortcut → `/api/health/ingest`

Ручной экспорт можно убрать. На iPhone собери Shortcut:

1. **Get Health Sample** для Steps, Distance, Exercise Minutes, Sleep, HRV, Resting HR.
2. **Dictionary** с полями `day`, `steps`, `distance_km`, `exercise_min`,
   `sleep_hours`, `hrv_sdnn`, `resting_hr`, `spo2`.
3. **Get Contents of URL**:
   - URL: `http://<IP-Mac>:8787/api/health/ingest`
   - Method: `POST`
   - Headers: `X-Oura-Token: <токен>`
   - Request Body: JSON из Dictionary.
4. Automation: каждый день в 10:00.

Сервер валидирует диапазоны и **мержит** частичный день с уже импортированным,
поэтому Shortcut с одними шагами не затрёт сон и пульс. Ответ — JSON с итоговым
документом. Те же данные видны в `health`, `today` и PWA.

Токен: `~/.config/oura-copilot/http_token`. Если сервер слушает только
`127.0.0.1`, Shortcut с iPhone его не увидит — запусти `serve --host 0.0.0.0`
или повесь HTTPS через Tailscale.

### Детектив

```sh
./oura-copilot detective --days 60
./oura-copilot detective --day 2026-11-09
./oura-copilot detective --no-weather --no-calendar
```

Ищет связи между факторами и исходами с лагом 0–3 дня. Факторы: сон, HRV,
пульс сна, отбой, шаги, активность, стресс, recovery, температура, SpO2,
дыхание, упражнения, погода (температура, влажность, давление, осадки),
загрузка календаря и локальные теги. Исходы: readiness, сон, HRV, пульс сна.

Считается Pearson correlation, значимость — permutation test на 1000 перестановок,
затем поправка Benjamini–Hochberg на множественные сравнения. В отчёте есть
`q`-значение: `q < 0.05` — надёжно, `q < 0.10` — слабый сигнал, остальное — шум.
Погода кэшируется в endpoint `weather_daily`, календарь читается одним запросом
к Calendar.app. Нужно минимум 14 дней с readiness, лучше 28–60.

Корреляция — не причинность. Найденную связь можно проверить как эксперимент:
детектив сам предлагает команду `experiment start`.

### Личная лаборатория

```sh
./oura-copilot experiment start "без кофе после 14:00" --metric hrv --days 21
./oura-copilot experiment log "без кофе после 14:00" yes
./oura-copilot experiment log "без кофе после 14:00" no --note "выпил эспрессо"
./oura-copilot experiment report "без кофе после 14:00"
./oura-copilot experiment list
./oura-copilot experiment stop "без кофе после 14:00"
```

Метрики: `readiness`, `sleep`, `hrv`, `sleep_hours`, `steps`, `activity`, `rhr`,
`temp`. Отчёт показывает adherence, средние в дни вмешательства и контроля,
Cohen's d и permutation p-value. Это n-of-1: вывод относится к тебе, а не к
популяции. Эксперименты хранятся в `documents` (`experiment`, `experiment_log`),
отдельных таблиц нет.

### Кокпит и PWA

```sh
./oura-copilot serve --host 0.0.0.0 --port 8787
```

Сервер на stdlib, без зависимостей. Печатает ссылку с токеном:

```text
http://192.168.1.10:8787/?token=...
```

Дашборд: SVG-гейдж readiness, «Что важно», радиальный радар по z-score,
разбор оценки по факторам Oura, карточки сна/HRV/пульса с 7-дневными
sparkline и сравнением с личной нормой, гипнограмма по 30-секундным фазам со статистикой пробуждений и
самого длинного deep-блока, график сырого пульса, циркадные часы с окном сна
и кофе-катоффом, кольца Apple Health, быстрые теги одним тапом, прогресс
n-of-1 экспериментов, график динамики с переключателем readiness/сон/HRV/часы/шаги
и диапазоном 7/30 дней, кнопка синка Oura и нижний glass-dock. Прогноз на ночь
показывает рекомендацию коуча и пояснение к тренировке. Карточка батареи
оценивает остаток по реальному расходу: «40% · ≈4 дн · 9.3%/день». Последняя
сводка кэшируется в `localStorage`: если Mac недоступен, PWA показывает её с
бейджем `OFFLINE` вместо ошибки. Всё адаптивно под iPhone/iPad, с safe-area,
анимированным aurora-фоном и тёмной темой.

Открой её на iPhone/iPad в Safari → **Поделиться → На экран «Домой»**. Дальше
приложение открывается полноэкранно, токен остаётся в HttpOnly-cookie. Если
cookie потерялась — открой ссылку с токеном заново. Токен хранится в
`~/.config/oura-copilot/http_token` с правами `600`; переопределяется
`OURA_HTTP_TOKEN`.

На iOS service worker и полноценный offline-режим требуют HTTPS. По LAN по
`http://` дашборд всё равно ставится на домашний экран и работает, но без
офлайн-кэша. Если нужен настоящий PWA, подними HTTPS через Tailscale:

```sh
tailscale serve https / http://127.0.0.1:8787
```


API:

| Endpoint | Что отдаёт |
|---|---|
| `/api/summary` | JSON: readiness, сон и фазы, гипнограмма, HRV, сырой пульс, батарея, радар, прогноз с точностью, план коуча, разбор оценки, циркадные часы, «что важно», Apple Health, теги, эксперименты, погода, `week` и `month` с `rhr`/`duration`/`steps` для графиков |
| `/api/brief` | Текст брифинга для Siri; `?weather=0&calendar=0&short=1` |
| `/api/ask?q=...` | Ответ на вопрос по данным через локальную LLM; `fast=1` — мгновенная детерминированная выжимка |
| `POST /api/health/ingest` | Принять шаги/сон/пульс из iOS Shortcut; JSON до 64 КБ |
| `POST /api/tag` | Поставить локальный тег из Shortcut/Siri |
| `POST /api/sync` | Синхронизировать Oura по кнопке в PWA; `{days: 7, include_heart_rate: true}` |
| `/api/status` | Health-check и количество документов |
| `/healthz` | `{"ok": true}` без авторизации |

В `sleep` поле `hours` относится к текущему дню, а `sleep.structure` — к
последней полной ночи с фазами; `structure.fallback = true` означает, что
Oura ещё не рассчитала сон за текущую дату. В `structure` также приходят
`awakenings` и `longest_deep_min` для карточки сна.

Авторизация: `X-Oura-Token`, `Authorization: Bearer`, `?token=` или cookie.
`--no-auth` отключает проверку — только для доверенной машины.

Постоянный запуск:

```sh
./scripts/install-server.sh     # launchd, KeepAlive, порт 8787
./scripts/uninstall-launchd.sh  # удалить все launchd-задания
```

Сервер слушает `0.0.0.0`, поэтому Mac должен быть доступен по LAN. Для выхода
из дома используй Tailscale и открывай `http://mac.tailnet:8787`.

### Menu bar: OuraBar

```sh
./scripts/install-menubar.sh
```

Нативный Swift-агент без зависимостей. В строке меню — цветная точка и
`R90 S86` (readiness и сон), цвет точки: зелёный ≥85, жёлтый ≥70, красный
ниже. Клик открывает меню:

- дата, батарея и прогноз остатка (`40% · ≈4 дн`);
- readiness, сон, эффективность, HRV, пульс, шаги, активность;
- прогноз на ночь и план коуча;
- «Синхронизировать Oura» (7 дней + сырой пульс);
- «Обновить», «Открыть дашборд» с токеном, «Выйти».

Сводка обновляется каждые 5 минут. Приложение живёт в
`~/Applications/OuraBar.app`, launchd-задание — `com.oura-copilot.menubar`
с автозапуском и перезапуском после падения. Токен читается из
`~/.config/oura-copilot/http_token`, адрес — из `OURA_HTTP_URL`
(по умолчанию `http://127.0.0.1:8787`). Проверить без GUI:

```sh
OURABAR_DUMP=1 ~/Applications/OuraBar.app/Contents/MacOS/OuraBar
```

#### Виджет Scriptable

В Scriptable создай новый скрипт, вставь `scripts/oura-widget.js` и заполни
`OURA_URL` и `OURA_TOKEN` в начале файла. Виджет показывает readiness, сон, HRV,
пульс, батарею и статус радара. Работает, пока Mac включён и сервер запущен.

#### Siri Shortcut

1. Shortcuts → новый shortcut → **Get Contents of URL**.
2. URL: `http://mac.local:8787/api/brief?token=ТОКЕН&weather=0&calendar=0&short=1`.
3. Action **Speak Text** (или **Show Result**).
4. Назови shortcut «Oura briefing» и скажи: «Hey Siri, Oura briefing».

Для вопроса по данным: **Dictate Text** → **URL Encode** → **Get Contents of
URL** `http://mac.local:8787/api/ask?token=ТОКЕН&q=<текст>` → **Speak Text**.
Назови «Ask Oura» и скажи: «Hey Siri, спроси Oura, почему я разбитый».
Добавь `&fast=1`, если нужен ответ без ожидания локальной LLM.

Для виджета и Siri Mac должен быть доступен по имени `.local` или IP. Если
роутер не резолвит `mac.local`, используй IP из вывода `serve`.

### Telegram

1. Создай бота у [@BotFather](https://t.me/BotFather), получи токен.
2. Напиши боту `/start`.
3. Узнай chat ID:

   ```sh
   ./oura-copilot telegram id --token "123:ABC"
   ```

4. Сохрани токен и ID:

   ```sh
   ./oura-copilot telegram setup "123:ABC" "123456789"
   ./oura-copilot telegram run
   ```

Long polling, без webhook и публичного IP. Бот отвечает только на сохранённый
chat ID. Команды: `/today`, `/evening`, `/widget`, `/week`, `/radar`, `/forecast`, `/health`,
`/brief`, `/report`, `/coach`, `/ask`, `/weekly`, `/wrapped`, `/sleep`, `/sync`,
`/breakdown`, `/pulse`, `/sick`, `/detective`, `/tag`, `/tags`, `/done`, `/skip`, `/experiments`,
`/experiment`, `/start_experiment`, `/help`.

#### Живой виджет (Bot API 10.4)

```text
/widget
```

Отправляет HTML-виджет прямо в сообщение: readiness, сон, HRV, пульс, батарея,
кофе-катофф, световое окно и кнопки **Сон / Радар / Прогноз / Неделя**.
Вкладка «Сон» рисует компактную гипнограмму, глубокий сон и пробуждения.
Виджет обновляется на месте — без новых сообщений, через
`editMessageWidgetData`. При открытии он сам делает background-запрос
`refresh`, а кнопки шлют `view:*`. Бот отвечает через `answerWidgetQuery` и
меняет `chat_data`.

В production Telegram виджеты пока работают только в личном чате с ботом.
Старые клиенты покажут вместо виджета caption. HTML сжимается примерно в 3,3 КБ,
лимит Telegram — 4 КБ после zlib; состояние виджета — до 1 КБ.

#### Rich messages и приватные ответы

Сводки, таблицы, радар, прогноз и детектив уходят через `sendRichMessage`
(rich Markdown: заголовки, таблицы, details, кнопки). `/detective` и `/report`
сначала стримят `sendRichMessageDraft` с `<tg-thinking>`, потом присылают
финальное сообщение. Под rich-сообщением есть inline-кнопки «Сегодня / Радар /
Прогноз / Кокпит»; они приходят как `callback_query`.

В группе, куда добавлен бот, кнопки отвечают через **ephemeral messages**
(`ephemeral_message_parameters.callback_query_id`) — ответ видит только тот,
кто нажал. Бот реагирует только на сообщения владельца (сохранённый chat ID),
даже если добавлен в группу. В личке нажатие кнопки редактирует исходное
rich-сообщение на месте через `editMessageText` + `rich_message`, без спама
новыми сообщениями.

Постоянный запуск:

```sh
./scripts/install-telegram.sh
```

Лог: `~/Library/Logs/oura-copilot-telegram.log`.

### Oura Wrapped

```sh
./oura-copilot wrapped --days 30
/wrapped 30
```

Markdown-итог: средний readiness, сон, HRV, шаги, сон-долг, лучший/худший день,
самый поздний отбой, теги и активные эксперименты. В Telegram `/wrapped`
присылает отдельный **HTML-виджет-постер** с барами readiness за 14 дней и
суперлативами — без PNG и внешних картинок.

### Daemon

```sh
./oura-copilot daemon tick --dry-run   # показать события, ничего не менять
./oura-copilot daemon tick --notify    # отправить уведомления и записать state
./oura-copilot daemon run --interval 300 --notify
./oura-copilot daemon status
```

Правила: низкая батарея (включая прогноз «меньше суток»), readiness < 60,
пульс выше личной нормы, много стресса, радар в состоянии `alert`, сон-долг ≥ 5 ч,
устаревшие данные, истекающий OAuth-токен и напоминание «скоро окно сна» за
45 минут до рекомендованного отбоя. Если настроен Telegram,
каждое сработавшее правило дублируется в чат с ботом; отключить можно
`OURA_DAEMON_TELEGRAM=0`. Антиспам хранится в
`~/Library/Application Support/oura-copilot/daemon_state.json`.

Уведомления — macOS Notification Center через `osascript`. Для внешних действий
можно повесить хук:

```sh
OURA_DAEMON_HOOK='~/bin/oura-alert.sh' ./oura-copilot daemon run --notify
```

Хук получает `OURA_ALERT_KEY`, `OURA_ALERT_TITLE`, `OURA_ALERT_MESSAGE`,
`OURA_ALERT_SEVERITY` и может отправить сообщение в Telegram, Home Assistant и т.д.

### Расписание

```sh
./scripts/install-launchd.sh     # sync в 09:00
./scripts/install-morning.sh     # брифинг + дневник в 09:05
./scripts/install-evening.sh     # вечерний дайджест в 21:00
./scripts/install-daemon.sh      # daemon каждые 5 минут
./scripts/install-server.sh      # кокпит на 0.0.0.0:8787
./scripts/install-telegram.sh    # Telegram long polling
./scripts/install-weekly.sh      # недельный разбор, вс 18:00
./scripts/install-backup.sh      # бэкап SQLite, вс 17:30
./scripts/install-menubar.sh     # OuraBar в строке меню
```

Логи:

- `~/Library/Logs/oura-copilot.log` — sync.
- `~/Library/Logs/oura-copilot-morning.log` — брифинг и дневник.
- `~/Library/Logs/oura-copilot-evening.log` — вечерний дайджест.
- `~/Library/Logs/oura-copilot-daemon.log` — daemon.
- `~/Library/Logs/oura-copilot-server.log` — кокпит.
- `~/Library/Logs/oura-copilot-telegram.log` — Telegram.
- `~/Library/Logs/oura-copilot-weekly.log` — недельный разбор.
- `~/Library/Logs/oura-copilot-backup.log` — бэкапы.
- `~/Library/Logs/oura-copilot-menubar.log` — OuraBar.

Удалить все задания:

```sh
./scripts/uninstall-launchd.sh
```

## Приватность

- Токены — в macOS Keychain (или файл `600`).
- База — `~/Library/Application Support/oura-copilot/oura.db` на macOS, `~/.local/share/oura-copilot/oura.db` на Linux.
- Данные Oura уходят только в `api.ouraring.com`.
- Погода запрашивается у Open-Meteo и передаёт только координаты, без биометрии.
- Календарь читается локально через Calendar.app.
- `health-import` разбирает Apple Health `export.zip` локально; импортированные данные лежат в той же SQLite.
- `diary --llm` отправляет сводку метрик в выбранную модель через OpenCode; без `--llm` запись полностью локальная.
- `serve` по умолчанию слушает `127.0.0.1`; при `--host 0.0.0.0` доступен в LAN, но только с токеном. Токен и cookie не уходят в интернет.
- `telegram` отправляет текстовые сводки через серверы Telegram. Биометрия при этом проходит через Telegram cloud — если это неприемлемо, не запускай бота.
- Никакой телеметрии. Отозвать доступ можно в аккаунте Oura или командой `./oura-copilot logout`.

Переменные окружения:

| Переменная | Значение |
|---|---|
| `OURA_COPILOT_DB` | Путь к SQLite |
| `OURA_COPILOT_DATA_DIR` | Каталог данных |
| `OURA_COPILOT_CONFIG_DIR` | Каталог конфига |
| `OURA_COPILOT_STORAGE=file` | Не использовать Keychain |
| `OURA_CLIENT_ID`, `OURA_CLIENT_SECRET` | Передать credentials без prompt |
| `OURA_SCOPES` | Переопределить список scopes, если Oura ругается на `invalid_scope` |
| `OURA_DIARY_DIR` | Куда писать дневник (по умолчанию — Obsidian vault / `Oura`) |
| `OURA_DIARY_MODEL` | Модель для `diary --llm` (default: `opencode/deepseek-v4.1-flash-free`) |
| `OURA_WEATHER_LAT`, `OURA_WEATHER_LON` | Координаты для погоды (default: Дублин) |
| `OURA_WEATHER_CITY` | Подпись города в брифинге |
| `OURA_LANG` | `en` или `ru` для разового переключения языка |
| `OURA_DAEMON_HOOK` | Команда-хук на каждое уведомление daemon |
| `OURA_DAEMON_TELEGRAM=0` | Не дублировать уведомления daemon в Telegram |
| `OURA_HTTP_TOKEN` | Токен кокпита вместо файла `http_token` |
| `OURA_TELEGRAM_TOKEN`, `OURA_TELEGRAM_CHAT_ID` | Доступ к Telegram-боту без файлов конфига |

## Ограничения

- API Oura — **read-only** для данных: нельзя добавить тег, запустить тренировку или управлять кольцом.
- Нет real-time BLE: сон появляется после синка в приложении Oura, пульс — периодически. «Умный будильник» через API не сделать.
- Daemon проверяет правила раз в 5 минут и видит пульс с задержкой; это не медицинский монитор.
- Прогноз — эвристика, а не обученная модель. После 7–14 дней данных его стоит пересмотреть.
- Погода по умолчанию — Дублин; поменяй `OURA_WEATHER_LAT/LON/CITY`, если город другой.
- Apple Health импортируется вручную из `export.zip`; автоматической синхронизации с iPhone нет.
- Детективу нужно 14+ дней, лучше 28–60. Корреляции не доказывают причинность; q-value снижает ложные находки, но не убирает их полностью.
- Эксперименты требуют ручных отметок `/done` и `/skip`. Без дисциплины adherence будет низким.
- Кокпит и Scriptable-виджет работают, пока Mac включён и доступен по LAN/Tailscale. Это не real-time BLE.
- Полноценный PWA с service worker требует HTTPS; по LAN работает как home-screen web app.
- Telegram-бот передаёт текст сводок через Telegram cloud; бот отвечает только на сохранённый chat ID.
- HTML-виджеты Bot API 10.4 в production работают только в личном чате; в группах и inline — пока test server. Rich messages и ephemeral replies требуют свежий клиент Telegram.
- Лимит API — 5000 запросов / 5 минут. Синк с пагинацией укладывается с запасом.
- Oura — wellness-устройство, а не медицинский прибор. Отчёты не заменяют консультацию врача.

## Troubleshooting

| Симптом | Что делать |
|---|---|
| `401`, `invalid_grant` | `./oura-copilot auth` заново |
| `invalid_scope` | `OURA_SCOPES="email personal daily heartrate workout tag session spo2" ./oura-copilot auth` |
| `403` на части endpoint'ов | Проверь активную подписку и все scopes; переавторизуй приложение |
| `CERTIFICATE_VERIFY_FAILED` | `python3 -m pip install certifi` или проверь `curl` |
| Порт 8765 занят | `./oura-copilot auth --port 8766`, но тогда обнови redirect URI в приложении Oura |
| Нет данных за сегодня | Открой приложение Oura, синхронизируй кольцо, затем `./oura-copilot sync --days 7` |
| Пустые дни в отчёте | Кольцо не синкалось или не носилось; это нормально для начала |
| Погода не приходит | Проверь сеть и `curl`; координаты задаются `OURA_WEATHER_LAT/LON` |
| Календарь пуст | Разреши Automation для Terminal/launchd в System Settings → Privacy & Security |
| Нет уведомлений daemon | Проверь разрешения Notification Center для `osascript`/Terminal |
| `diary --llm` молчит | Проверь `opencode run` вручную; без LLM останется обычная запись |
| `health-import`: нет `export.xml` | Укажи сам `export.xml` из распакованного архива или пересобери `export.zip` |
| Импорт Apple Health долгий | `export.xml` может быть несколько ГБ; парсинг потоковый, подожди |
| Кокпит отвечает `401` | Открой ссылку с `?token=` из вывода `serve`; токен также лежит в `~/.config/oura-copilot/http_token` |
| iPhone не открывает кокпит | Проверь, что Mac и iPhone в одной сети, сервер слушает `0.0.0.0`, порт 8787 не блокирует firewall |
| PWA не кэширует офлайн | Нужен HTTPS; по LAN это home-screen web app без service worker |
| Telegram `401 Unauthorized` | Проверь токен у @BotFather и заново `telegram setup` |
| Telegram молчит | Напиши боту `/start`, проверь chat ID через `telegram id`, затем `telegram run --once` |
| Telegram `certificate verify failed` | Код автоматически падает в `curl`; проверь, что `curl https://api.telegram.org` работает |
| Виджет не появился | Нужен свежий клиент Telegram; в production виджеты работают только в личке с ботом |
| Кнопки виджета молчат | Бот не запущен или виджет отправлен без `allow_queries`; перезапусти `telegram run` |
| Rich-сообщение выглядит как текст | Обнови клиент Telegram; старые версии не умеют rich messages |

## Что ещё есть на GitHub

Краткий разбор интересных Oura-проектов — в
[`docs/GITHUB-FINDS.md`](docs/GITHUB-FINDS.md). Главное: `Th0rgal/open_oura`
умеет BLE для Ring 5, live HR и сырые события без облака; это потенциальный
следующий шаг, но требует Rust-бинаря, pairing и auth key.

## Разработка

```sh
python3 -m pytest -q
ruff check oura_copilot tests
```

Структура:

- `oura_copilot/api.py` — HTTP, OAuth-токены, пагинация.
- `oura_copilot/auth.py` — OAuth2 + PKCE + локальный callback.
- `oura_copilot/db.py` — SQLite, views, read-only SQL.
- `oura_copilot/syncer.py` — endpoint'ы и инкрементальный sync.
- `oura_copilot/report.py` — сводки, отчёты, тренды.
- `oura_copilot/insights.py` — базовая линия, радар, сон-долг, прогноз.
- `oura_copilot/coach.py` — план дня, sick day и `.ics`.
- `oura_copilot/ask.py` — вопросы по данным через локальную LLM.
- `oura_copilot/weekly.py` — недельный разбор.
- `oura_copilot/circadian.py` — кофе-катофф, свет, регулярность.
- `oura_copilot/hypnogram.py` — фазы сна, сегменты, пробуждения.
- `oura_copilot/pulse.py` — сырой пульс, sparkline и ночной покой.
- `oura_copilot/highlights.py` — персональные акценты дня.
- `oura_copilot/wrapped.py` — итоги периода и виджет-постер.
- `oura_copilot/briefing.py` — погода, календарь, голосовой брифинг.
- `oura_copilot/diary.py` — Markdown-дневник и LLM-нарратив.
- `oura_copilot/health.py` — импорт Apple Health `export.zip`.
- `oura_copilot/detective.py` — лаговые корреляции, погода и календарь.
- `oura_copilot/experiments.py` — n-of-1 эксперименты и permutation test.
- `oura_copilot/tags.py` — локальные теги по дням.
- `oura_copilot/server.py` — HTTP API, PWA-дашборд, ingest и иконки.
- `oura_copilot/telegram.py` — Telegram long polling и команды.
- `oura_copilot/daemon.py` — правила, антиспам, уведомления.
- `oura_copilot/mcp.py` — MCP stdio-сервер.
- `scripts/oura-widget.js` — виджет Scriptable для iPhone.
- `tests/` — unit-тесты без сети.

## Участие

Issues и pull requests приветствуются. Как запускать тесты, добавлять строки
перевода и не публиковать личные данные — в [CONTRIBUTING.md](CONTRIBUTING.md).
О проблемах безопасности — [SECURITY.md](SECURITY.md).

## Лицензия

MIT — см. [LICENSE](LICENSE).
