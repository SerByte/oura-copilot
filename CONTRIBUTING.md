# Contributing

Thanks for taking a look at Oura Copilot. The project is a local-first Python
app with no runtime dependencies, so setup is intentionally small.

## Development setup

```sh
git clone <repository-url>
cd oura-copilot
python3 -m venv .venv
source .venv/bin/activate
python3 -m pytest -q
ruff check oura_copilot tests
```

Run the CLI from the repository root:

```sh
./oura-copilot --help
./oura-copilot today
```

Tests use in-memory SQLite databases and do not call Oura, Telegram, or the
network.

## Language

English is the default UI language; Russian remains available with
`oura-copilot lang ru` or `OURA_LANG=ru`. User-visible strings are written in
Russian in the source and translated at output boundaries by
`oura_copilot/i18n.py`. When adding a new string:

1. Add the Russian text where it is rendered.
2. Add the English translation to the catalog or to the manual overrides.
3. Check both modes:
   `OURA_LANG=en ./oura-copilot <command>` and
   `OURA_LANG=ru ./oura-copilot <command>`.

Do not translate user-authored content such as tags, notes, or experiment names.

## Privacy rules

- Never commit tokens, chat IDs, database files, Apple Health exports, or real
  biometric values.
- Use placeholders in tests and documentation.
- Do not add a default location that identifies a person. The shipped default is
  Dublin; users can override it with `OURA_WEATHER_*`.
- Redact logs in issues and pull requests.

## Pull requests

- Keep changes focused and explain the user-visible effect.
- Add or update tests for behavior changes.
- Run `python3 -m pytest -q` and `ruff check oura_copilot tests`.
- Update `README.md` and `README.ru.md` when commands or defaults change.
- Do not bump the version unless the maintainers ask for it.

## Code style

- Python 3.10+, standard library only.
- Type hints where they improve clarity.
- Keep functions small and deterministic.
- Prefer explicit error messages over silent fallbacks.
- Markdown reports should stay readable in a terminal and in Telegram.
