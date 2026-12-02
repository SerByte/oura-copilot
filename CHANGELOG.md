# Changelog

## 0.9.5 — 2026-11-16

- Added English as the default interface language with a runtime Russian switch.
- Added `oura-copilot lang en|ru`, `OURA_LANG`, and a persisted language file.
- Added English and Russian PWA templates with an EN/RU toggle.
- Localized CLI output, HTTP responses, Telegram messages, daemon notifications,
  MCP responses, and the menu bar app.
- Added a bilingual installer flow and English documentation.
- Moved the default weather location to Dublin.
- Removed personal paths, chat IDs, and other identifying values from the
  public repository.
- Added CI, issue templates, security policy, contribution guide, license, and
  packaging checks.

## 0.9.0 — 2026-11-14

- Added the interactive installer and clean zip packaging.
- Added end-to-end package tests.
- Added OuraBar menu bar app and launchd helpers.

## Earlier

Initial local-first Oura Ring pipeline: OAuth2, SQLite storage, summaries,
radar, forecast, coach, briefing, diary, Apple Health import, detective,
experiments, cockpit, Telegram bot, daemon, and MCP server.
