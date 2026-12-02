# Security

Oura Copilot stores health data locally. Please help keep it that way.

## Reporting a vulnerability

Do not open a public issue for a security problem. Use GitHub's private
vulnerability reporting on the repository's **Security** tab, or contact the
maintainers through the same channel.

Include:

- a short description of the issue;
- affected version and platform;
- reproduction steps;
- impact (data exposure, token leak, remote access, etc.).

Never include real Oura tokens, Telegram bot tokens, chat IDs, database files,
or health exports in a report. Redact secrets and replace personal values with
placeholders.

## Scope

In scope:

- the local HTTP server and its token/cookie handling;
- OAuth token storage and refresh;
- Telegram bot authorization and private-chat checks;
- path traversal, command injection, or unsafe file handling;
- accidental publication of personal data.

Out of scope:

- vulnerabilities in Oura, Telegram, Open-Meteo, or Apple Health;
- physical access to an unlocked Mac;
- misconfiguration such as `serve --no-auth` on an untrusted network.

## Good practices

- Keep `~/.config/oura-copilot` and the database readable only by your user.
- Do not run the cockpit with `--no-auth` outside a trusted machine.
- Rotate Oura and Telegram credentials if a token may have leaked.
- Use a private network or Tailscale instead of exposing the server to the internet.
