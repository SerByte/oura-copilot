from __future__ import annotations

import json
import os
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from . import __version__

API_BASE = "https://api.ouraring.com"
AUTHORIZE_URL = "https://cloud.ouraring.com/oauth/authorize"
TOKEN_URL = "https://api.ouraring.com/oauth/token"
SCOPES = os.environ.get(
    "OURA_SCOPES",
    "email personal daily heartrate workout tag session spo2 "
    "ring_configuration stress heart_health",
)
USER_AGENT = f"oura-copilot/{__version__} (local-first; personal use)"


class OuraAPIError(RuntimeError):
    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        payload: Any = None,
        endpoint: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload
        self.endpoint = endpoint


class OuraAuthError(OuraAPIError):
    pass


def _json_or_text(raw: bytes) -> Any:
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _curl_json(
    method: str,
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    timeout: int = 30,
) -> Any:
    """Fallback for Python installations with a broken CA bundle."""
    command = ["curl", "-sS", "--max-time", str(timeout), "-X", method, url]
    for key, value in headers.items():
        command += ["-H", f"{key}: {value}"]
    if method.upper() == "GET" and params:
        command += ["--get"]
        for key, value in params.items():
            if value is not None:
                command += ["--data-urlencode", f"{key}={value}"]
    elif data:
        for key, value in data.items():
            command += ["--data-urlencode", f"{key}={value}"]
    command += ["-w", "\n%{http_code}"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise OuraAPIError(
            f"curl failed: {result.stderr.strip() or result.returncode}"
        )
    body, _, status_text = result.stdout.rpartition("\n")
    try:
        status = int(status_text.strip())
    except ValueError:
        raise OuraAPIError(f"Не удалось разобрать ответ curl: {result.stdout[:300]}")
    payload = _json_or_text(body.encode("utf-8"))
    if status >= 400:
        message = payload.get("detail") if isinstance(payload, dict) else str(payload)
        raise OuraAPIError(
            f"Oura API HTTP {status}: {message}",
            status_code=status,
            payload=payload,
        )
    return payload


def http_json(
    method: str,
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    timeout: int = 30,
) -> Any:
    if params:
        query = urllib.parse.urlencode(
            {key: value for key, value in params.items() if value is not None},
            doseq=True,
        )
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}{query}"

    body = None
    request_headers = dict(headers)
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    request = urllib.request.Request(
        url, data=body, headers=request_headers, method=method.upper()
    )
    try:
        with urllib.request.urlopen(
            request, timeout=timeout, context=_ssl_context()
        ) as response:
            raw = response.read()
            return _json_or_text(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        payload = _json_or_text(raw)
        message = payload.get("detail") if isinstance(payload, dict) else str(payload)
        raise OuraAPIError(
            f"Oura API HTTP {exc.code}: {message}",
            status_code=exc.code,
            payload=payload,
        ) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if "CERTIFICATE_VERIFY_FAILED" in str(reason).upper() and shutil.which("curl"):
            return _curl_json(method, url, headers, params=None, data=data, timeout=timeout)
        raise OuraAPIError(f"Сетевая ошибка: {reason}") from exc
    except TimeoutError as exc:
        if shutil.which("curl"):
            return _curl_json(method, url, headers, params=None, data=data, timeout=timeout)
        raise OuraAPIError("Таймаут запроса к Oura API") from exc


class OuraClient:
    def __init__(
        self,
        access_token: str | None = None,
        refresh_token: str | None = None,
        expires_at: float | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        on_tokens: Callable[[dict[str, Any]], None] | None = None,
        sandbox: bool = False,
    ):
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.expires_at = expires_at
        self.client_id = client_id
        self.client_secret = client_secret
        self.on_tokens = on_tokens
        self.sandbox = sandbox

    # ------------------------------------------------------------------
    # Tokens
    # ------------------------------------------------------------------

    @property
    def token_valid(self) -> bool:
        return bool(self.access_token) and (
            self.expires_at is None or self.expires_at > time.time() + 60
        )

    def _save_tokens(self, payload: dict[str, Any]) -> None:
        access_token = payload.get("access_token")
        if not access_token:
            raise OuraAuthError("Oura не вернула access_token")
        expires_in = payload.get("expires_in")
        self.access_token = access_token
        self.refresh_token = payload.get("refresh_token") or self.refresh_token
        try:
            self.expires_at = time.time() + float(expires_in) - 60
        except (TypeError, ValueError):
            self.expires_at = None
        if self.on_tokens:
            self.on_tokens(
                {
                    "access_token": self.access_token,
                    "refresh_token": self.refresh_token,
                    "expires_at": self.expires_at,
                    "scope": payload.get("scope"),
                    "token_type": payload.get("token_type", "bearer"),
                }
            )

    def refresh(self) -> None:
        if not self.refresh_token:
            raise OuraAuthError(
                "Нет refresh_token. Запусти `oura-copilot auth`, чтобы войти заново."
            )
        if not self.client_id or not self.client_secret:
            raise OuraAuthError(
                "Нет client_id/client_secret приложения Oura. Запусти `oura-copilot auth`."
            )
        try:
            payload = http_json(
                "POST",
                TOKEN_URL,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self.refresh_token,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
            )
        except OuraAPIError as exc:
            raise OuraAuthError(
                f"Не удалось обновить токен Oura: {exc}. "
                "Запусти `oura-copilot auth`, чтобы войти заново."
            ) from exc
        if not isinstance(payload, dict):
            raise OuraAuthError("Неожиданный ответ Oura при обновлении токена")
        self._save_tokens(payload)

    def ensure_token(self) -> None:
        if self.token_valid:
            return
        self.refresh()

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        if not self.access_token:
            raise OuraAuthError(
                "Нет access_token. Запусти `oura-copilot auth`, чтобы подключить Oura."
            )
        return {
            "Authorization": f"Bearer {self.access_token}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }

    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        retry_auth: bool = True,
    ) -> Any:
        self.ensure_token()
        url = f"{API_BASE}{path}"
        refreshed = False
        last_error: OuraAPIError | None = None
        for attempt in range(4):
            try:
                return http_json(
                    method,
                    url,
                    headers=self._headers(),
                    params=params,
                    data=data,
                )
            except OuraAPIError as exc:
                last_error = exc
                if exc.status_code == 401 and retry_auth and not refreshed:
                    refreshed = True
                    self.refresh()
                    continue
                if exc.status_code == 429 or (
                    exc.status_code is not None and 500 <= exc.status_code < 600
                ):
                    time.sleep(min(2**attempt, 8))
                    continue
                raise
        if last_error:
            raise last_error
        raise OuraAPIError("Запрос к Oura API не удался")

    def _collection_path(self, endpoint: str) -> str:
        prefix = "/v2/sandbox/usercollection" if self.sandbox else "/v2/usercollection"
        # Most endpoint names are lowercase, but Oura's VO2 max route has a capital O.
        api_endpoint = {"vo2_max": "vO2_max"}.get(endpoint, endpoint)
        return f"{prefix}/{api_endpoint}"

    def get_collection(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        base_params = {
            key: value for key, value in (params or {}).items() if value is not None
        }
        documents: list[dict[str, Any]] = []
        next_token: str | None = None
        seen_tokens: set[str] = set()
        for _ in range(max_pages):
            page_params = dict(base_params)
            if next_token:
                page_params["next_token"] = next_token
            payload = self.request(
                "GET", self._collection_path(endpoint), params=page_params
            )
            if isinstance(payload, list):
                documents.extend(item for item in payload if isinstance(item, dict))
                break
            if not isinstance(payload, dict):
                break
            data = payload.get("data")
            if isinstance(data, dict):
                documents.append(data)
            elif isinstance(data, list):
                documents.extend(item for item in data if isinstance(item, dict))
            next_token = payload.get("next_token")
            if not next_token or next_token in seen_tokens:
                break
            seen_tokens.add(next_token)
        return documents

    def get_single(self, endpoint: str) -> dict[str, Any]:
        payload = self.request("GET", self._collection_path(endpoint))
        if isinstance(payload, dict):
            return payload
        raise OuraAPIError(f"Неожиданный ответ для {endpoint}")
