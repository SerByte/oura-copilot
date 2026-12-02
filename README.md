<p align="center">
  <img src="docs/banner.svg" alt="Oura Copilot — local-first sleep and recovery copilot" width="100%">
</p>

# Oura Copilot

**English** · [Русский](README.ru.md)

A local-first layer over Oura Ring: OAuth2, SQLite, analytics, briefing, diary, daemon, and MCP server. Biometrics stay on your machine.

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
      ├──────► serve ──► PWA on iPhone/iPad + /api/brief for Siri
      │
      ├──────► telegram ──► long polling, commands and alerts
      │
      └──────► MCP server ──► OpenCode / Claude / other MCP clients
```

## Language

English is the default. Russian is available everywhere: CLI, PWA, Telegram bot, daemon notifications, and MCP responses.

```sh
oura-copilot lang ru     # switch to Russian
oura-copilot lang en     # switch back to English
oura-copilot lang        # show the current language
```

The choice is stored in `~/.config/oura-copilot/language`. For a one-off run, set `OURA_LANG=ru` or `OURA_LANG=en`. In the PWA, use the **EN/RU** button in the top bar.

## Features

- Fetches sleep, readiness, activity, stress, SpO2, HRV, workouts, sessions, tags, rest mode, battery, and (optionally) raw heart rate.
- Stores everything locally in SQLite and updates documents idempotently.
- Shows daily and weekly summaries, trends, and a Markdown report with correlations.
- **Deviation radar**: compares HRV, sleep heart rate, temperature, SpO2, respiration, readiness, and sleep against your personal baseline.
- **Digital twin**: forecasts sleep and readiness for different bedtime/wake-up scenarios.
- **Daily coach**: status, workout, sleep window, and an `.ics` file for your calendar.
- **Oura Wrapped**: a polished period recap in Markdown and a Telegram widget.
- **Hypnogram**: night phases from 30-second data, awakenings, and long deep-sleep blocks.
- **Heart rate**: raw ring HR, nighttime resting rate, min/max, and a chart.
- **What matters**: deterministic personal highlights on readiness, HRV, sleep, and temperature.
- **Score breakdown**: each Oura factor's contribution to readiness and sleep, plus the day's weak link.
- **Circadian clock**: sleep window, caffeine cutoff, light window, and social jetlag on a single dial.
- **Morning briefing**: voice summary with weather, calendar, and the weak link in readiness.
- **Weather**: temperature, feels-like, humidity, pressure, and wind in the context of your day.
- **Diary**: a Markdown entry of the day in Obsidian, optionally with an LLM narrative.
- **Apple Health**: imports steps, distance, calories, workouts, heart rate, and sleep from `export.zip`.
- **Detective**: lagged correlations with weather, calendar, and local tags, with multiple-comparison correction.
- **Personal lab**: n-of-1 experiments with adherence, effect size, and permutation test.
- **Cockpit**: local HTTP server, PWA dashboard for iPhone/iPad, and an API for Siri.
- **Telegram bot**: long polling, rich messages, a live HTML widget, and private replies.
- **Daemon**: checks rules every 5 minutes and sends macOS notifications.
- Provides read-only SQL over the local database and MCP tools for an AI agent.
- Can update on a schedule via launchd.

## Requirements

- macOS or Linux, Python 3.10+.
- An active Oura subscription (the API returns no data without one).
- Your own Oura OAuth client. Personal Access Tokens have been disabled since December 2025.

No dependencies. If Python's root certificates are broken, it falls back to `certifi` and then `curl`.

## Quick install

For regular users there is a wizard: it checks Python, copies the app to
`~/Applications/Oura Copilot`, walks you through OAuth, downloads your history, sets up Telegram,
and installs launchd jobs with OuraBar.

1. Download `OuraCopilot-0.9.5.zip` from the Releases page of this repository and unzip it.
2. Double-click **`Install Oura Copilot.command`**.
3. If macOS says "cannot be opened because the developer cannot be verified":
   right-click the file → **Open** → **Open** again. This is standard Gatekeeper
   behavior for unsigned scripts; the wizard itself downloads nothing from the internet.
4. The wizard opens Oura's OAuth applications page and asks for a Client ID/Secret.
   Redirect URI: `http://localhost:8765/callback`, scopes: all read scopes.
5. Then choose "Everything at once", and a dashboard link appears within a couple of minutes.

The wizard deletes nothing: the database in `~/Library/Application Support/oura-copilot`,
tokens in `~/.config/oura-copilot`, and the Keychain survive reinstallation and upgrades.

Flags for automation and repeat installs:

```sh
./scripts/install.sh --help
./scripts/install.sh --yes --skip-auth --skip-sync --skip-services --skip-menubar
./scripts/install.sh --prefix "$HOME/Applications/Oura Copilot" --days 90 --with-telegram
```

| Flag | Description |
|---|---|
| `--prefix DIR` | Where to install (default `~/Applications/Oura Copilot`) |
| `--yes`, `-y` | No prompts, sensible defaults |
| `--dry-run` | Show the plan without changing anything |
| `--skip-auth` | Don't reconnect Oura |
| `--skip-sync` | Don't download history |
| `--skip-services` | Don't install launchd jobs |
| `--skip-menubar` | Don't build OuraBar |
| `--with-telegram` | Set up Telegram without asking |
| `--days N` | How many days of history to fetch (default 90) |

Install log: `~/Library/Logs/oura-copilot-install.log`. If the wizard is interrupted,
run it again — your data and tokens are safe. The built zip already ships OuraBar as a
universal binary (`arm64` + `x86_64`), so Xcode Command Line Tools are only needed
to rebuild from source.

Building the distribution:

```sh
./scripts/package.sh
# dist/OuraCopilot-0.9.5.zip
```

## 1. Create an Oura OAuth app

1. Open <https://developer.ouraring.com/applications> (old portal: <https://cloud.ouraring.com/oauth/applications>).
2. Create an application.
3. Redirect URI — exactly:

   ```text
   http://localhost:8765/callback
   ```

   Note: Oura's new portal allows `http` only for `localhost`, not `127.0.0.1`.

4. Enable all read scopes:

   ```text
   email personal daily heartrate workout tag session spo2 ring_configuration stress heart_health
   ```

5. Fill in the required Website / Privacy Policy / Terms of Service. For a personal app, any valid URLs will do; if you don't have your own site, you can use `https://example.com`, `https://example.com/privacy`, `https://example.com/terms` (if the portal demands real pages, host them on GitHub Pages).

6. Copy the **Client ID** and **Client Secret**.

## 2. Connect your account

```sh
cd ~/oura-copilot
./oura-copilot auth
```

The script asks for the Client ID and Client Secret, opens your browser, and after confirmation saves the tokens to the macOS Keychain (or to `~/.config/oura-copilot/credentials.json` with `600` permissions if the Keychain is unavailable).

```sh
./oura-copilot sync --days 90
./oura-copilot today
./oura-copilot week --days 7
./oura-copilot report --days 30 --out reports/30d.md
```

## Commands

| Command | Description |
|---|---|
| `auth` | OAuth2 sign-in, saves tokens |
| `logout` | Revokes the token and deletes the local store |
| `sync --days 90` | Fetches history into SQLite |
| `sync --include-heart-rate` | Adds raw heart rate (many documents) |
| `sync --endpoint daily_sleep` | Syncs a single endpoint only |
| `today` | Summary for the latest available day |
| `week --days 7` | Table and averages for the period |
| `report --days 30` | Markdown report: trends, correlations, tags, observations |
| `trend sleep --days 30` | Sparkline for a metric: `sleep`, `readiness`, `activity`, `hrv`, `temp`, `steps`, `duration` |
| `radar --days 21` | Deviation radar against your personal baseline |
| `forecast --bedtime 23:00 --wake 07:00` | Sleep and readiness forecast + scenarios |
| `coach` | Daily plan: workout, sleep window, reasons; `--ics` to Downloads, `--sick` |
| `wrapped --days 30` | Oura Wrapped: averages, superlatives, tags |
| `sleep` | Hypnogram: phases, awakenings, deep sleep |
| `breakdown` | What shaped readiness and sleep: factor contributions, weak link |
| `pulse --hours 36` | Raw heart rate: sparkline, average, minimum, nighttime resting rate |
| `ask "how did I sleep?"` | Question about your own data via a local LLM |
| `weekly --days 7 --llm` | Weekly review; `--send` to Telegram |
| `brief --speak` | Morning briefing; `--no-weather`, `--no-calendar` |
| `diary --llm` | Daily entry in Obsidian; `--stdout`, `--out` |
| `health-import export.zip` | Apple Health import; `--replace` overwrites older days |
| `health --days 7` | Apple Health summary: steps, sleep, heart rate, workouts |
| `detective --days 60` | Lagged correlations: what affects readiness, sleep, HRV, heart rate |
| `detective --day 2026-11-09` | Breakdown of a specific day: what was unusual |
| `tag caffeine --note "2 cups"` | Local tag for the day; `untag`, `tags --days 14` |
| `experiment start "no coffee" --metric hrv --days 21` | Start an n-of-1 experiment |
| `experiment log "no coffee" yes` | Log a day; `no` for a skip |
| `experiment report "no coffee"` | Adherence, effect, permutation test |
| `experiment list` / `experiment stop` | List and stop |
| `serve --host 0.0.0.0 --port 8787` | PWA cockpit and HTTP API |
| `telegram setup <token> <chat_id>` | Save the bot token and chat |
| `telegram run` | Long polling; `--once` for a single pass |
| `telegram send "text"` | Send a message to Telegram |
| `/widget` in Telegram | Live HTML widget with buttons and in-place refresh |
| `/report` in Telegram | Rich message with the full report |
| `morning --speak --llm --telegram` | Briefing + diary + send to Telegram |
| `evening --telegram` | Evening digest and plan for tomorrow |
| `daemon tick` | One rules pass; `--notify` sends and records state |
| `daemon run --interval 300` | Continuous daemon loop |
| `daemon status` | Daemon state |
| `status` | Token, database, last sync |
| `backup --keep 8` | SQLite backup with rotation of old copies |
| `export --out ~/Downloads/oura --format csv` | Export documents to CSV or JSONL |
| `sql "SELECT ..."` | Read-only SQL over the local database |
| `mcp` | MCP server over stdio |

`sync` can be run repeatedly: fresh documents are updated, old ones are not duplicated. By default, the last 3 days are re-fetched to pick up late-arriving data.

## SQL and views

Raw documents live in `documents(endpoint, id, day, data JSON, fetched_at)`. Analytics views:

- `v_daily` — day + sleep/readiness/activity/HRV/temperature/steps/SpO2.
- `v_sleep` — sleep periods and phases.
- `v_daily_sleep`, `v_daily_readiness`, `v_daily_activity` — individual daily metrics.

Examples:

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

Queries run in `mode=ro` + `PRAGMA query_only=ON`. Only `SELECT` / `WITH` / `EXPLAIN` are allowed.

## MCP in OpenCode

The server can be added with a single command:

```sh
opencode mcp add oura --global -- ~/oura-copilot/oura-copilot mcp
opencode mcp list
```

Or manually in `~/.config/opencode/opencode.json`:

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

Once connected, OpenCode exposes the tools `oura_today`, `oura_week`, `oura_trend`, `oura_report`, `oura_radar`, `oura_forecast`, `oura_sleep`, `oura_breakdown`, `oura_pulse`, `oura_coach`, `oura_health`, `oura_detective`, `oura_experiments`, `oura_experiment_report`, `oura_query`, `oura_status`, `oura_sync`.

Example questions for the agent:

- "How did I sleep last week? Where are the dips?"
- "Compare readiness over the last 30 days with the previous 30."
- "Is there a link between steps and readiness?"
- "Are there any deviations from my norm?"
- "What happens to readiness if I go to bed at 23:30?"
- "How much did I walk and sleep according to Apple Health last week?"
- "Refresh Oura data and show today's summary."

## Auto-sync on macOS

```sh
./scripts/install-launchd.sh
```

Installs `~/Library/LaunchAgents/com.oura-copilot.sync.plist`: every day at 09:00 it runs `sync --days 7 --include-heart-rate`. Log: `~/Library/Logs/oura-copilot.log`.

To remove:

```sh
./scripts/uninstall-launchd.sh
```

If launchd cannot access the Keychain, use file storage:

```sh
OURA_COPILOT_STORAGE=file ./oura-copilot auth
```

## Smart layer

### Deviation radar

```sh
./oura-copilot radar --days 21
```

Computes a personal baseline for HRV, sleep heart rate, temperature, SpO2,
breathing rate, readiness, sleep and stress. The comparison uses the median and
MAD, not the "internet average". Until there are at least 4–5 days of data, the
radar honestly says "not enough data".

### Digital twin

```sh
./oura-copilot forecast --bedtime 23:00 --wake 07:00
./oura-copilot forecast --bedtime 00:30
```

Shows a sleep and readiness forecast, sleep debt and a table of scenarios. It is
transparent heuristics built on your own data, not an ML model; accuracy improves
after 7–14 days. Every forecast is saved to `forecast_snapshot`, and the
dashboard and `/forecast` show the accumulated error `±N` for completed nights.

### Day coach

```sh
./oura-copilot coach
./oura-copilot coach --ics
./oura-copilot coach --json
```

Combines readiness, 14-day sleep debt, HRV relative to your personal baseline and
load (steps/activity over 7 days versus the previous 21). Outputs a 🟢/🟡/🔴
status, a concrete workout, a sleep window and the reasons. `--ics` writes
`~/Downloads/oura-plan-YYYY-MM-DD.ics` with the workout and the sleep ritual —
ready to import into Calendar. This is heuristics, not medical advice.

### Ask your own data

```sh
./oura-copilot ask "should I train today?"
./oura-copilot ask "why did my readiness drop?"
```

Gathers today, the week, the radar, the plan, the forecast, Apple Health,
experiments and tags, then answers through a local `opencode run`. If the model is
unavailable, it returns a deterministic summary. In Telegram: `/ask <question>`.

### Hypnogram and heart rate

```sh
./oura-copilot sleep
./oura-copilot pulse --hours 36
```

`sleep` parses `sleep_phase_30_sec` (or `sleep_phase_5_min`), merges phases into
segments and renders a Unicode hypnogram: awakenings, the longest deep block and
minutes per phase. Phase codes are cross-checked against the durations in the same
document, so they don't break when Oura changes its encoding.

`pulse` takes raw `heartrate`, builds a sparkline, and computes the average,
minimum, maximum and nocturnal resting rate (10th percentile). In Telegram:
`/sleep`, `/breakdown` and `/pulse`.

### What matters

The dashboard and `/today` show up to four personal highlights: readiness
relative to the week, sleep debt, HRV against the median, a shifting bedtime,
temperature, too little movement, a streak of green days, a radar alert and an
active experiment. The rules are deterministic and transparent — no ML.

### Score breakdown

The dashboard shows Oura's `contributors` for readiness and sleep: "previous
night", recovery, resting heart rate, temperature, duration, REM, deep, timing
and the remaining factors. The weakest link is highlighted separately, and the
**Readiness / Sleep** toggle switches the set of bars. At the bottom of the card
is the 30-day average per factor, so you can see what drags you down consistently
rather than just today. This is not a recalculation of Oura's weights but a
transparent explanation of the score Oura already produced.

If Oura has not yet computed phases for the last night, the "Sleep structure" card
shows the last complete night, clearly labels its date and explains why. The
hypnogram uses the same night, so the numbers don't diverge.

### Weekly review

```sh
./oura-copilot weekly --days 7
./oura-copilot weekly --llm --send
```

Compares the current week with the previous one: readiness, sleep, HRV, steps,
sleep debt, best/worst day, focus for the next week. `--llm` adds a short
narrative, `--send` sends a rich message to Telegram. The launchd job
`install-weekly.sh` does this every Sunday at 18:00.

### Morning briefing

```sh
./oura-copilot brief --speak
./oura-copilot brief --no-calendar --no-weather
```

Gathers sleep, readiness, load advice, the radar, the forecast, weather
(Open-Meteo) and Calendar.app events. `--speak` reads it aloud through macOS `say`
(Milena voice), `--telegram` sends the same briefing as a rich message to
Telegram. The first run with the calendar may ask for Automation permission in
macOS.

### Evening digest

```sh
./oura-copilot evening --telegram
```

A short summary of the day: readiness, sleep, steps, sleep debt and HRV, plus the
plan for tomorrow — workout, sleep window, caffeine cutoff and the weather in
Dublin (Open-Meteo, `--no-weather` disables it). The launchd job
`install-evening.sh` delivers it every day at 21:00.

### Obsidian diary

```sh
./oura-copilot diary
./oura-copilot diary --llm --stdout
```

Writes `Oura/YYYY-MM-DD.md` into the first Obsidian vault it finds. If there is no
vault, it writes to `~/Documents/Oura Copilot/Diary`. The `## My notes` section
is preserved on regeneration. `--llm` adds a narrative via `opencode run`; if
OpenCode or the model is unavailable, the deterministic entry remains.

The path can be set explicitly:

```sh
OURA_DIARY_DIR="$HOME/Documents/Oura" ./oura-copilot diary
```

### Apple Health

```sh
./oura-copilot health-import ~/Downloads/export.zip
./oura-copilot health --days 14
```

On iPhone: **Health → avatar → Export All Health Data → Save to Files**, then
AirDrop `export.zip` to the Mac. The file is processed locally and never leaves
the machine.

Imports steps, distance, flights climbed, active and basal calories, exercise
minutes, heart rate, resting heart rate, HRV (SDNN), SpO2, breathing rate, VO2
max, sleep and workouts. `today` shows an Apple Health block if there is data for
the day.

If several sources report data (iPhone and Watch), for steps, distance, calories
and sleep the **source with the highest value for the day** is used rather than
the sum — otherwise the same day would be counted twice. Oura heart rate is
excluded to avoid duplicating the ring. `--replace` deletes previously imported
days before loading.

#### Without export.zip: Shortcut → `/api/health/ingest`

Manual export can be skipped. Build a Shortcut on iPhone:

1. **Get Health Sample** for Steps, Distance, Exercise Minutes, Sleep, HRV, Resting HR.
2. **Dictionary** with the fields `day`, `steps`, `distance_km`, `exercise_min`,
   `sleep_hours`, `hrv_sdnn`, `resting_hr`, `spo2`.
3. **Get Contents of URL**:
   - URL: `http://<IP-Mac>:8787/api/health/ingest`
   - Method: `POST`
   - Headers: `X-Oura-Token: <token>`
   - Request Body: JSON from the Dictionary.
4. Automation: every day at 10:00.

The server validates ranges and **merges** a partial day with what was already
imported, so a Shortcut carrying only steps won't overwrite sleep and heart rate.
The response is JSON with the resulting document. The same data is visible in
`health`, `today` and the PWA.

Token: `~/.config/oura-copilot/http_token`. If the server listens only on
`127.0.0.1`, a Shortcut on the iPhone won't see it — run `serve --host 0.0.0.0`
or put HTTPS in front via Tailscale.

### Detective

```sh
./oura-copilot detective --days 60
./oura-copilot detective --day 2026-11-09
./oura-copilot detective --no-weather --no-calendar
```

Looks for links between factors and outcomes with a lag of 0–3 days. Factors:
sleep, HRV, sleep heart rate, bedtime, steps, activity, stress, recovery,
temperature, SpO2, breathing rate, workouts, weather (temperature, humidity,
pressure, precipitation), calendar load and local tags. Outcomes: readiness,
sleep, HRV, sleep heart rate.

It computes Pearson correlation, significance via a permutation test with 1000
permutations, then a Benjamini–Hochberg correction for multiple comparisons. The
report includes a `q`-value: `q < 0.05` is reliable, `q < 0.10` is a weak signal,
everything else is noise. Weather is cached in the `weather_daily` endpoint, and
the calendar is read in a single request to Calendar.app. At least 14 days with
readiness are required, 28–60 is better.

Correlation is not causation. A discovered link can be tested as an experiment:
the detective itself suggests the `experiment start` command.

### Personal lab

```sh
./oura-copilot experiment start "no coffee after 14:00" --metric hrv --days 21
./oura-copilot experiment log "no coffee after 14:00" yes
./oura-copilot experiment log "no coffee after 14:00" no --note "had an espresso"
./oura-copilot experiment report "no coffee after 14:00"
./oura-copilot experiment list
./oura-copilot experiment stop "no coffee after 14:00"
```

Metrics: `readiness`, `sleep`, `hrv`, `sleep_hours`, `steps`, `activity`, `rhr`,
`temp`. The report shows adherence, means on intervention and control days,
Cohen's d and a permutation p-value. This is n-of-1: the conclusion applies to
you, not to a population. Experiments are stored in `documents` (`experiment`,
`experiment_log`); there are no separate tables.

### Cockpit and PWA

```sh
./oura-copilot serve --host 0.0.0.0 --port 8787
```

A stdlib server with no dependencies. It prints a link with the token:

```text
http://192.168.1.10:8787/?token=...
```

The dashboard: an SVG readiness gauge, "What matters", a radial z-score radar,
the score breakdown by Oura factor, sleep/HRV/heart rate cards with 7-day
sparklines and a comparison against your personal norm, a hypnogram from
30-second phases with awakening and longest-deep-block stats, a raw heart rate
chart, a circadian clock with the sleep window and caffeine cutoff, Apple Health
rings, one-tap quick tags, n-of-1 experiment progress, a trend chart with a
readiness/sleep/HRV/hours/steps toggle and a 7/30-day range, an Oura sync button
and a bottom glass dock. The forecast for the night shows the coach's
recommendation and an explanation for the workout. The battery card estimates the
remaining charge from real usage: "40% · ≈4 d · 9.3%/day". The last summary is
cached in `localStorage`: if the Mac is unreachable, the PWA shows it with an
`OFFLINE` badge instead of an error. Everything is responsive for iPhone/iPad,
with safe-area support, an animated aurora background and a dark theme.

Open it on iPhone/iPad in Safari → **Share → Add to Home Screen**. After that the
app opens full screen, and the token stays in an HttpOnly cookie. If the cookie is
lost, open the link with the token again. The token is stored in
`~/.config/oura-copilot/http_token` with `600` permissions; it can be overridden
with `OURA_HTTP_TOKEN`.

On iOS, the service worker and full offline mode require HTTPS. Over the LAN via
`http://` the dashboard still installs to the home screen and works, but without
an offline cache. If you want a true PWA, put HTTPS in front via Tailscale:

```sh
tailscale serve https / http://127.0.0.1:8787
```


API:

| Endpoint | What it returns |
|---|---|
| `/api/summary` | JSON: readiness, sleep and phases, hypnogram, HRV, raw heart rate, battery, radar, forecast with accuracy, coach plan, score breakdown, circadian clock, "what matters", Apple Health, tags, experiments, weather, `week` and `month` with `rhr`/`duration`/`steps` for charts |
| `/api/brief` | Briefing text for Siri; `?weather=0&calendar=0&short=1` |
| `/api/ask?q=...` | Answer to a question about your data via a local LLM; `fast=1` — an instant deterministic summary |
| `POST /api/health/ingest` | Accept steps/sleep/heart rate from an iOS Shortcut; JSON up to 64 KB |
| `POST /api/tag` | Set a local tag from Shortcut/Siri |
| `POST /api/sync` | Sync Oura from the button in the PWA; `{days: 7, include_heart_rate: true}` |
| `/api/status` | Health check and document count |
| `/healthz` | `{"ok": true}` without authorization |

In `sleep`, the `hours` field refers to the current day, while `sleep.structure`
refers to the last complete night with phases; `structure.fallback = true` means
Oura has not yet computed sleep for the current date. `structure` also includes
`awakenings` and `longest_deep_min` for the sleep card.

Authorization: `X-Oura-Token`, `Authorization: Bearer`, `?token=` or a cookie.
`--no-auth` disables the check — only for a trusted machine.

Running permanently:

```sh
./scripts/install-server.sh     # launchd, KeepAlive, port 8787
./scripts/uninstall-launchd.sh  # remove all launchd jobs
```

The server listens on `0.0.0.0`, so the Mac must be reachable over the LAN. To get
access from outside the home, use Tailscale and open `http://mac.tailnet:8787`.

### Menu bar: OuraBar

```sh
./scripts/install-menubar.sh
```

A native Swift agent with no dependencies. The menu bar shows a colored dot and
`R90 S86` (readiness and sleep); the dot is green at ≥85, yellow at ≥70, and red
below that. Clicking it opens a menu:

- date, battery, and remaining-time estimate (`40% · ≈4 days`);
- readiness, sleep, efficiency, HRV, pulse, steps, activity;
- overnight forecast and coach plan;
- "Sync Oura" (7 days + raw heart rate);
- "Refresh", "Open dashboard" with the token, "Quit".

The summary refreshes every 5 minutes. The app lives in
`~/Applications/OuraBar.app`, the launchd job is `com.oura-copilot.menubar`
with autostart and restart after a crash. The token is read from
`~/.config/oura-copilot/http_token`, the address from `OURA_HTTP_URL`
(default `http://127.0.0.1:8787`). To check it without the GUI:

```sh
OURABAR_DUMP=1 ~/Applications/OuraBar.app/Contents/MacOS/OuraBar
```

#### Scriptable widget

In Scriptable, create a new script, paste `scripts/oura-widget.js`, and fill in
`OURA_URL` and `OURA_TOKEN` at the top of the file. The widget shows readiness, sleep, HRV,
pulse, battery, and radar status. It works as long as the Mac is on and the server is running.

#### Siri Shortcut

1. Shortcuts → new shortcut → **Get Contents of URL**.
2. URL: `http://mac.local:8787/api/brief?token=TOKEN&weather=0&calendar=0&short=1`.
3. Action **Speak Text** (or **Show Result**).
4. Name the shortcut "Oura briefing" and say: "Hey Siri, Oura briefing".

To ask a question about your data: **Dictate Text** → **URL Encode** → **Get Contents of
URL** `http://mac.local:8787/api/ask?token=TOKEN&q=<text>` → **Speak Text**.
Name it "Ask Oura" and say: "Hey Siri, ask Oura why I'm feeling wrecked".
Add `&fast=1` if you want an answer without waiting for the local LLM.

For the widget and Siri, the Mac must be reachable by its `.local` name or IP. If
your router does not resolve `mac.local`, use the IP from the `serve` output.

### Telegram

1. Create a bot via [@BotFather](https://t.me/BotFather) and get the token.
2. Send `/start` to the bot.
3. Find the chat ID:

   ```sh
   ./oura-copilot telegram id --token "123:ABC"
   ```

4. Save the token and ID:

   ```sh
   ./oura-copilot telegram setup "123:ABC" "123456789"
   ./oura-copilot telegram run
   ```

Long polling, no webhook or public IP. The bot responds only to the saved
chat ID. Commands: `/today`, `/evening`, `/widget`, `/week`, `/radar`, `/forecast`, `/health`,
`/brief`, `/report`, `/coach`, `/ask`, `/weekly`, `/wrapped`, `/sleep`, `/sync`,
`/breakdown`, `/pulse`, `/sick`, `/detective`, `/tag`, `/tags`, `/done`, `/skip`, `/experiments`,
`/experiment`, `/start_experiment`, `/help`.

#### Live widget (Bot API 10.4)

```text
/widget
```

Sends an HTML widget right into the message: readiness, sleep, HRV, pulse, battery,
caffeine cutoff, light window, and **Sleep / Radar / Forecast / Week** buttons.
The "Sleep" tab draws a compact hypnogram, deep sleep, and awakenings.
The widget updates in place — without new messages — via
`editMessageWidgetData`. When opened, it makes its own background
`refresh` request, and the buttons send `view:*`. The bot replies via `answerWidgetQuery` and
updates `chat_data`.

In production Telegram, widgets currently work only in a private chat with the bot.
Older clients will show a caption instead of the widget. The HTML compresses to about 3.3 KB;
Telegram's limit is 4 KB after zlib; widget state is up to 1 KB.

#### Rich messages and private replies

Summaries, tables, radar, forecast, and detective go out via `sendRichMessage`
(rich Markdown: headings, tables, details, buttons). `/detective` and `/report`
first stream `sendRichMessageDraft` with `<tg-thinking>`, then send the
final message. The rich message carries inline **Today / Radar /
Forecast / Cockpit** buttons; they arrive as `callback_query`.

In a group where the bot is added, buttons respond via **ephemeral messages**
(`ephemeral_message_parameters.callback_query_id`) — only the person who
clicked sees the reply. The bot reacts only to the owner's messages (the saved chat ID),
even when it is added to a group. In DMs, clicking a button edits the original
rich message in place via `editMessageText` + `rich_message`, without spamming
new messages.

To run it permanently:

```sh
./scripts/install-telegram.sh
```

Log: `~/Library/Logs/oura-copilot-telegram.log`.

### Oura Wrapped

```sh
./oura-copilot wrapped --days 30
/wrapped 30
```

Markdown summary: average readiness, sleep, HRV, steps, sleep debt, best/worst day,
latest bedtime, tags, and active experiments. In Telegram, `/wrapped`
sends a separate **HTML widget poster** with 14-day readiness bars and
superlatives — no PNGs or external images.

### Daemon

```sh
./oura-copilot daemon tick --dry-run   # show events without changing anything
./oura-copilot daemon tick --notify    # send notifications and write state
./oura-copilot daemon run --interval 300 --notify
./oura-copilot daemon status
```

Rules: low battery (including the "less than a day" forecast), readiness < 60,
pulse above your personal norm, high stress, radar in `alert` state, sleep debt ≥ 5 h,
stale data, an expiring OAuth token, and a "sleep window soon" reminder
45 minutes before the recommended bedtime. If Telegram is configured,
every triggered rule is mirrored to the chat with the bot; you can disable this with
`OURA_DAEMON_TELEGRAM=0`. Antispam state is stored in
`~/Library/Application Support/oura-copilot/daemon_state.json`.

Notifications go to the macOS Notification Center via `osascript`. For external actions
you can attach a hook:

```sh
OURA_DAEMON_HOOK='~/bin/oura-alert.sh' ./oura-copilot daemon run --notify
```

The hook receives `OURA_ALERT_KEY`, `OURA_ALERT_TITLE`, `OURA_ALERT_MESSAGE`,
`OURA_ALERT_SEVERITY` and can send a message to Telegram, Home Assistant, etc.

### Schedule

```sh
./scripts/install-launchd.sh     # sync at 09:00
./scripts/install-morning.sh     # briefing + journal at 09:05
./scripts/install-evening.sh     # evening digest at 21:00
./scripts/install-daemon.sh      # daemon every 5 minutes
./scripts/install-server.sh      # cockpit on 0.0.0.0:8787
./scripts/install-telegram.sh    # Telegram long polling
./scripts/install-weekly.sh      # weekly review, Sun 18:00
./scripts/install-backup.sh      # SQLite backup, Sun 17:30
./scripts/install-menubar.sh     # OuraBar in the menu bar
```

Logs:

- `~/Library/Logs/oura-copilot.log` — sync.
- `~/Library/Logs/oura-copilot-morning.log` — briefing and journal.
- `~/Library/Logs/oura-copilot-evening.log` — evening digest.
- `~/Library/Logs/oura-copilot-daemon.log` — daemon.
- `~/Library/Logs/oura-copilot-server.log` — cockpit.
- `~/Library/Logs/oura-copilot-telegram.log` — Telegram.
- `~/Library/Logs/oura-copilot-weekly.log` — weekly review.
- `~/Library/Logs/oura-copilot-backup.log` — backups.
- `~/Library/Logs/oura-copilot-menubar.log` — OuraBar.

Remove all jobs:

```sh
./scripts/uninstall-launchd.sh
```

## Privacy

- Tokens live in the macOS Keychain (or a `600` file).
- Database — `~/Library/Application Support/oura-copilot/oura.db` on macOS, `~/.local/share/oura-copilot/oura.db` on Linux.
- Oura data goes only to `api.ouraring.com`.
- Weather is requested from Open-Meteo and sends only coordinates, no biometrics.
- The calendar is read locally through Calendar.app.
- `health-import` parses Apple Health `export.zip` locally; imported data lives in the same SQLite database.
- `diary --llm` sends a metrics summary to the selected model via OpenCode; without `--llm` the entry stays fully local.
- `serve` listens on `127.0.0.1` by default; with `--host 0.0.0.0` it is reachable on the LAN, but only with a token. The token and cookie are never sent to the internet.
- `telegram` sends text summaries through Telegram servers. Biometrics pass through the Telegram cloud — if that is unacceptable, do not run the bot.
- No telemetry. You can revoke access in your Oura account or with `./oura-copilot logout`.

Environment variables:

| Variable | Value |
|---|---|
| `OURA_COPILOT_DB` | Path to SQLite |
| `OURA_COPILOT_DATA_DIR` | Data directory |
| `OURA_COPILOT_CONFIG_DIR` | Config directory |
| `OURA_COPILOT_STORAGE=file` | Do not use the Keychain |
| `OURA_CLIENT_ID`, `OURA_CLIENT_SECRET` | Pass credentials without a prompt |
| `OURA_SCOPES` | Override the scope list if Oura complains about `invalid_scope` |
| `OURA_DIARY_DIR` | Where to write the diary (default — Obsidian vault / `Oura`) |
| `OURA_DIARY_MODEL` | Model for `diary --llm` (default: `opencode/deepseek-v4.1-flash-free`) |
| `OURA_WEATHER_LAT`, `OURA_WEATHER_LON` | Weather coordinates (default: Dublin) |
| `OURA_WEATHER_CITY` | City label in the briefing |
| `OURA_LANG` | `en` or `ru` for a one-off language override |
| `OURA_DAEMON_HOOK` | Hook command on every daemon notification |
| `OURA_DAEMON_TELEGRAM=0` | Do not mirror daemon notifications to Telegram |
| `OURA_HTTP_TOKEN` | Cockpit token instead of the `http_token` file |
| `OURA_TELEGRAM_TOKEN`, `OURA_TELEGRAM_CHAT_ID` | Telegram bot access without config files |

## Limitations

- The Oura API is **read-only** for data: you cannot add a tag, start a workout, or control the ring.
- No real-time BLE: sleep appears after syncing in the Oura app, heart rate arrives periodically. A "smart alarm" is not possible via the API.
- The daemon checks rules every 5 minutes and sees heart rate with a delay; this is not a medical monitor.
- The forecast is a heuristic, not a trained model. After 7–14 days of data it is worth revisiting.
- Weather defaults to Dublin; change `OURA_WEATHER_LAT/LON/CITY` if your city is different.
- Apple Health is imported manually from `export.zip`; there is no automatic sync with iPhone.
- The detective needs 14+ days, ideally 28–60. Correlations do not prove causation; q-value reduces false findings but does not eliminate them entirely.
- Experiments require manual `/done` and `/skip` marks. Without discipline, adherence will be low.
- The cockpit and Scriptable widget work while the Mac is on and reachable over LAN/Tailscale. This is not real-time BLE.
- A full PWA with a service worker requires HTTPS; over LAN it works as a home-screen web app.
- The Telegram bot sends summary text through the Telegram cloud; the bot responds only to the saved chat ID.
- Bot API 10.4 HTML widgets work in production only in a private chat; in groups and inline they are still on the test server. Rich messages and ephemeral replies require a recent Telegram client.
- API limit — 5000 requests / 5 minutes. A paginated sync fits comfortably within it.
- Oura is a wellness device, not a medical device. Reports do not replace a doctor's consultation.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `401`, `invalid_grant` | Re-run `./oura-copilot auth` |
| `invalid_scope` | `OURA_SCOPES="email personal daily heartrate workout tag session spo2" ./oura-copilot auth` |
| `403` on some endpoints | Check your active subscription and all scopes; re-authorize the app |
| `CERTIFICATE_VERIFY_FAILED` | `python3 -m pip install certifi` or check `curl` |
| Port 8765 is in use | `./oura-copilot auth --port 8766`, but then update the redirect URI in the Oura app |
| No data for today | Open the Oura app, sync the ring, then `./oura-copilot sync --days 7` |
| Empty days in the report | The ring was not synced or not worn; this is normal at the start |
| Weather is not coming in | Check the network and `curl`; coordinates are set via `OURA_WEATHER_LAT/LON` |
| Calendar is empty | Allow Automation for Terminal/launchd in System Settings → Privacy & Security |
| No daemon notifications | Check Notification Center permissions for `osascript`/Terminal |
| `diary --llm` stays silent | Test `opencode run` manually; without an LLM the regular entry is still written |
| `health-import`: no `export.xml` | Point to the `export.xml` from the unpacked archive or rebuild `export.zip` |
| Apple Health import is slow | `export.xml` can be several GB; parsing is streaming, so wait |
| Cockpit returns `401` | Open the link with `?token=` from the `serve` output; the token is also stored in `~/.config/oura-copilot/http_token` |
| iPhone cannot open the cockpit | Make sure the Mac and iPhone are on the same network, the server listens on `0.0.0.0`, and the firewall is not blocking port 8787 |
| PWA does not cache offline | HTTPS is required; over LAN it is a home-screen web app without a service worker |
| Telegram `401 Unauthorized` | Check the token with @BotFather and run `telegram setup` again |
| Telegram stays silent | Send `/start` to the bot, check the chat ID with `telegram id`, then `telegram run --once` |
| Telegram `certificate verify failed` | The code automatically falls back to `curl`; check that `curl https://api.telegram.org` works |
| Widget did not appear | A recent Telegram client is required; in production widgets work only in a private chat with the bot |
| Widget buttons do not respond | The bot is not running or the widget was sent without `allow_queries`; restart `telegram run` |
| Rich message looks like plain text | Update the Telegram client; older versions do not support rich messages |

## What else is on GitHub

A brief look at interesting Oura projects is in
[`docs/GITHUB-FINDS.md`](docs/GITHUB-FINDS.md). The highlight: `Th0rgal/open_oura`
does BLE for Ring 5, live HR and raw events without the cloud; it is a potential
next step, but requires a Rust binary, pairing and an auth key.

## Development

```sh
python3 -m pytest -q
ruff check oura_copilot tests
```

Structure:

- `oura_copilot/api.py` — HTTP, OAuth tokens, pagination.
- `oura_copilot/auth.py` — OAuth2 + PKCE + local callback.
- `oura_copilot/db.py` — SQLite, views, read-only SQL.
- `oura_copilot/syncer.py` — endpoints and incremental sync.
- `oura_copilot/report.py` — summaries, reports, trends.
- `oura_copilot/insights.py` — baseline, radar, sleep debt, forecast.
- `oura_copilot/coach.py` — day plan, sick day and `.ics`.
- `oura_copilot/ask.py` — questions about your data via a local LLM.
- `oura_copilot/weekly.py` — weekly review.
- `oura_copilot/circadian.py` — coffee cutoff, light, regularity.
- `oura_copilot/hypnogram.py` — sleep stages, segments, awakenings.
- `oura_copilot/pulse.py` — raw heart rate, sparkline and night resting rate.
- `oura_copilot/highlights.py` — personal highlights of the day.
- `oura_copilot/wrapped.py` — period recap and widget poster.
- `oura_copilot/briefing.py` — weather, calendar, voice briefing.
- `oura_copilot/diary.py` — Markdown diary and LLM narrative.
- `oura_copilot/health.py` — Apple Health `export.zip` import.
- `oura_copilot/detective.py` — lagged correlations, weather and calendar.
- `oura_copilot/experiments.py` — n-of-1 experiments and permutation test.
- `oura_copilot/tags.py` — local per-day tags.
- `oura_copilot/server.py` — HTTP API, PWA dashboard, ingest and icons.
- `oura_copilot/telegram.py` — Telegram long polling and commands.
- `oura_copilot/daemon.py` — rules, anti-spam, notifications.
- `oura_copilot/mcp.py` — MCP stdio server.
- `scripts/oura-widget.js` — Scriptable widget for iPhone.
- `tests/` — unit tests without network.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md)
for setup, language rules, and privacy requirements. Security reports should
follow [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).
