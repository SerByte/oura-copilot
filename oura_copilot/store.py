from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import Any

from .config import (
    KEYCHAIN_ACCOUNT,
    KEYCHAIN_SERVICE,
    credentials_path,
    ensure_parent,
    use_keychain,
)


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _keychain_load() -> dict[str, Any] | None:
    command = [
        "security",
        "find-generic-password",
        "-s",
        KEYCHAIN_SERVICE,
        "-a",
        KEYCHAIN_ACCOUNT,
        "-w",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError:
        return None
    if result.returncode != 0:
        return None
    payload = result.stdout.strip()
    if not payload:
        return None
    try:
        value = json.loads(payload)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _keychain_save(credentials: dict[str, Any]) -> bool:
    payload = json.dumps(credentials, ensure_ascii=False, separators=(",", ":"))
    command = [
        "security",
        "add-generic-password",
        "-U",
        "-s",
        KEYCHAIN_SERVICE,
        "-a",
        KEYCHAIN_ACCOUNT,
        "-w",
        payload,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError:
        return False
    return result.returncode == 0


def _file_load() -> dict[str, Any] | None:
    path = credentials_path()
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _file_save(credentials: dict[str, Any]) -> None:
    path = ensure_parent(credentials_path())
    path.write_text(
        json.dumps(credentials, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.chmod(path, 0o600)


def load_credentials() -> dict[str, Any]:
    if use_keychain():
        value = _keychain_load()
        if value is not None:
            return value
    value = _file_load()
    return value or {}


def save_credentials(credentials: dict[str, Any]) -> None:
    if use_keychain() and _keychain_save(credentials):
        return
    if use_keychain():
        _warn("macOS Keychain недоступен, сохраняю токены в файл с правами 600")
    _file_save(credentials)


def update_credentials(**changes: Any) -> dict[str, Any]:
    credentials = load_credentials()
    credentials.update(changes)
    save_credentials(credentials)
    return credentials


def delete_credentials() -> None:
    if use_keychain():
        subprocess.run(
            [
                "security",
                "delete-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                KEYCHAIN_ACCOUNT,
            ],
            capture_output=True,
            check=False,
        )
    path = credentials_path()
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def storage_label() -> str:
    if use_keychain() and _keychain_load() is not None:
        return "macOS Keychain"
    return str(credentials_path())


def auth_summary() -> dict[str, Any]:
    credentials = load_credentials()
    expires_at = credentials.get("expires_at")
    try:
        expires_at_value = float(expires_at) if expires_at is not None else None
    except (TypeError, ValueError):
        expires_at_value = None
    expired = expires_at_value is not None and expires_at_value <= time.time()
    return {
        "present": bool(credentials.get("access_token")),
        "has_refresh_token": bool(credentials.get("refresh_token")),
        "expires_at": expires_at_value,
        "expired": expired,
        "scope": credentials.get("scope"),
        "storage": storage_label(),
    }
