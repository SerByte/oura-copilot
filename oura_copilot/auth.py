from __future__ import annotations

import base64
import hashlib
import html
import os
import secrets
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from .api import (
    AUTHORIZE_URL,
    SCOPES,
    TOKEN_URL,
    USER_AGENT,
    OuraAPIError,
    OuraAuthError,
    http_json,
)
from .store import load_credentials, save_credentials


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def build_authorize_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scope: str = SCOPES,
) -> str:
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "scope": scope,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def exchange_code(
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict[str, Any]:
    payload = http_json(
        "POST",
        TOKEN_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
            "code_verifier": code_verifier,
        },
    )
    if not isinstance(payload, dict) or not payload.get("access_token"):
        raise OuraAuthError("Oura не вернула access_token")
    return payload


def wait_for_callback(
    port: int,
    expected_state: str,
    timeout: int = 300,
    on_ready: Any = None,
) -> str:
    result: dict[str, str | None] = {"code": None, "error": None}

    class CallbackHandler(BaseHTTPRequestHandler):
        def _respond(self, status: int, message: str) -> None:
            body = (
                "<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
                "<title>Oura Copilot</title></head><body style='font-family: "
                "-apple-system,BlinkMacSystemFont,sans-serif;padding:40px;"
                "max-width:640px;margin:auto'><h1>Oura Copilot</h1>"
                f"<p>{html.escape(message)}</p></body></html>"
            ).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/callback":
                self._respond(404, "Не тот путь. Ожидался /callback.")
                return
            params = urllib.parse.parse_qs(parsed.query)
            state = params.get("state", [None])[0]
            if state != expected_state:
                result["error"] = "Параметр state не совпал. Попробуй auth ещё раз."
                self._respond(400, result["error"])
                return
            if params.get("error"):
                result["error"] = f"Oura вернула ошибку: {params['error'][0]}"
                self._respond(400, result["error"])
                return
            code = params.get("code", [None])[0]
            if not code:
                result["error"] = "В callback нет параметра code."
                self._respond(400, result["error"])
                return
            result["code"] = code
            self._respond(200, "Готово. Можно закрыть эту вкладку и вернуться в терминал.")

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    try:
        server = HTTPServer(("localhost", port), CallbackHandler)
    except OSError as exc:
        raise OuraAuthError(
            f"Не удалось занять порт {port}: {exc}. "
            f"Освободи порт или запусти с --port и обнови redirect URI в приложении Oura."
        ) from exc

    server.timeout = 1
    deadline = time.time() + timeout
    try:
        if on_ready:
            on_ready()
        while time.time() < deadline and result["code"] is None and result["error"] is None:
            server.handle_request()
    finally:
        server.server_close()

    if result["error"]:
        raise OuraAuthError(str(result["error"]))
    if not result["code"]:
        raise OuraAuthError(
            f"Не дождался callback за {timeout} секунд. Проверь redirect URI "
            f"http://localhost:{port}/callback в приложении Oura."
        )
    return str(result["code"])


def authenticate(port: int = 8765, timeout: int = 300) -> dict[str, Any]:
    credentials = load_credentials()
    client_id = os.environ.get("OURA_CLIENT_ID") or credentials.get("client_id")
    client_secret = os.environ.get("OURA_CLIENT_SECRET") or credentials.get("client_secret")

    if not client_id:
        print("Нужен OAuth-клиент Oura. Создай приложение: https://developer.ouraring.com/applications")
        print(f"Redirect URI: http://localhost:{port}/callback")
        client_id = input("Client ID: ").strip()
    if not client_id:
        raise OuraAuthError("Client ID не может быть пустым")

    if not client_secret:
        import getpass

        client_secret = getpass.getpass("Client Secret (не отображается): ").strip()
    if not client_secret:
        raise OuraAuthError("Client Secret не может быть пустым")

    redirect_uri = f"http://localhost:{port}/callback"
    state = secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    url = build_authorize_url(client_id, redirect_uri, state, challenge)

    def open_browser() -> None:
        print()
        print("Открой ссылку и разреши доступ (если браузер не открылся сам):")
        print(url)
        print()
        try:
            webbrowser.open(url)
        except Exception:
            pass

    code = wait_for_callback(port, state, timeout=timeout, on_ready=open_browser)
    payload = exchange_code(client_id, client_secret, code, redirect_uri, verifier)

    expires_in = payload.get("expires_in")
    try:
        expires_at = time.time() + float(expires_in) - 60
    except (TypeError, ValueError):
        expires_at = None

    credentials.update(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "access_token": payload.get("access_token"),
            "refresh_token": payload.get("refresh_token"),
            "expires_at": expires_at,
            "scope": payload.get("scope"),
            "token_type": payload.get("token_type", "bearer"),
        }
    )
    save_credentials(credentials)
    return credentials


def revoke(access_token: str | None) -> None:
    if not access_token:
        return
    url = (
        "https://api.ouraring.com/oauth/revoke?access_token="
        + urllib.parse.quote(access_token)
    )
    try:
        http_json(
            "GET",
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
    except OuraAPIError:
        pass
