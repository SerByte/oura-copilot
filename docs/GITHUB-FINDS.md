# Interesting Oura projects on GitHub

Snapshot from November 10, 2026. Stars and activity change fast, but the links are useful.

## 1. open_oura — the most important project

<https://github.com/Th0rgal/open_oura> · 684 ★ · Rust · MIT

An independent, cloud-free BLE client for the ring. It claims support for Ring 3/4/5, including Ring 5. It can:

- `scan`, `pair`, `info`, `battery`;
- `sync` — dumps the event history to SQLite;
- `live-hr` — live heart rate (IBI → BPM);
- `latest` — latest HR/SpO2;
- `features --enable-hr --enable-spo2`;
- `sleep-analyze`, `events`, `redecode`;
- decoders for raw PPG/IBI/temperature/motion/SpO2, HRV and sleep stages.

What matters:

- You need the ring's 16-byte auth key. For your own ring after a factory reset, the key
  is created during pairing; for a ring that is already set up, the key lives in the Oura
  app's Realm database (extractable from a rooted Android).
- The ring does not expose the official 0–100 Readiness/Sleep/Activity scores; the project
  reconstructs some of the algorithms, but this does not guarantee a full match with the app.
- The ring does not provide a ready-made hypnogram on Ring 5: sleep/stages have to be
  computed locally from the raw streams.
- There is an iOS app and a web dashboard: <https://github.com/Th0rgal/open_health>.

Why it is interesting for us: it is the only path we found to **live HR, IBI, SpO2 and
raw events without Oura Cloud**. If we want, we could build `oura-copilot ble-import`,
which reads `open_oura`'s SQLite or calls its CLI, and feeds live heart rate into our
daemon/radar. That is a separate project: a Rust binary, pairing and keys are not a
"one button" affair.

## 2. OuraAppleHealth — Apple Health automation

<https://github.com/James-2879/OuraAppleHealth> · 156 ★

A set of Apple Shortcuts that writes HRV, resting HR, temperature and SpO2 from Oura
into Apple Health. It can replace the manual `export.zip` for some metrics. Important:
the README still mentions a Personal Access Token, but Oura has disabled PATs for new
apps; the shortcuts will have to be adapted for OAuth or for our `/api` bridge.

## 3. Obsidian plugin

<https://github.com/kinabalu/obsidian-oura-plugin> · 52 ★ · MIT

The plugin inserts sleep/readiness/activity into an Obsidian note. We already have
`diary.py`, which writes Markdown into the vault, so the plugin is more of an alternative
than a necessity. It is useful to see how they handle OAuth and field templates.
Downside: tokens are stored in `.obsidian/plugins/.../data.json` unencrypted.

## 4. Oura Data Visualiser + Grafana

<https://github.com/sam-roberts/oura-data-visualiser> · 113 ★ · GPL-3.0

A Python collector for the Oura API → local DB → Grafana. A good example if we ever want
heavy dashboards and SQL charts. Our PWA is lighter and does not require Grafana.

## 5. MCP servers

<https://github.com/YuzeHao2023/MCP-oura> · 116 ★ · MIT

Another MCP server for the Oura API. We already have 13 tools and more context
(radar, detective, experiments, Apple Health), so this is mainly useful for comparing
tool schemas.

## 6. Home Assistant

<https://github.com/nitobuendia/oura-custom-component> · 153 ★
<https://github.com/louispires/Oura-Home-Assistant-Integration> · 68 ★

Home Assistant integrations: sleep, readiness and HRV sensors. Useful if we return to
the idea of "lighting and climate driven by biometrics". Our daemon can already emit
events via `OURA_DAEMON_HOOK`, so HA can be connected without a separate integration.

## 7. Reverse engineering

<https://github.com/ringverse/protocol> · 58 ★

Notes on smart ring protocols, including Oura. Useful as a reference if we dig deeper
into BLE.

## What I would take on

1. **open_oura** — as a separate BLE bridge, not as a core dependency.
2. **OuraAppleHealth** — as a set of ideas for Apple Health automation.
3. **Home Assistant** — only if hardware and lighting/climate scenarios appear.

Everything else either duplicates what we already have or requires the cloud/Grafana.
