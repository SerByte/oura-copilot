from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "oura-copilot"
KEYCHAIN_SERVICE = "com.oura-copilot"
KEYCHAIN_ACCOUNT = os.environ.get("USER") or "default"


def config_dir() -> Path:
    override = os.environ.get("OURA_COPILOT_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / APP_NAME
    return Path.home() / ".config" / APP_NAME


def data_dir() -> Path:
    override = os.environ.get("OURA_COPILOT_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg).expanduser() / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def db_path() -> Path:
    override = os.environ.get("OURA_COPILOT_DB")
    if override:
        return Path(override).expanduser()
    return data_dir() / "oura.db"


def credentials_path() -> Path:
    return config_dir() / "credentials.json"


def daemon_state_path() -> Path:
    return data_dir() / "daemon_state.json"


def http_token_path() -> Path:
    return config_dir() / "http_token"


def telegram_token_path() -> Path:
    return config_dir() / "telegram_token"


def telegram_chat_path() -> Path:
    return config_dir() / "telegram_chat_id"


def _obsidian_vaults() -> list[Path]:
    bases = [
        Path.home() / "Library" / "Mobile Documents" / "iCloud~md~obsidian" / "Documents",
        Path.home() / "Documents",
        Path.home() / "Obsidian",
    ]
    vaults: list[Path] = []
    for base in bases:
        if not base.is_dir():
            continue
        try:
            children = sorted(base.iterdir())
        except OSError:
            continue
        for child in children:
            if (child / ".obsidian").is_dir():
                vaults.append(child)
    return vaults


def diary_dir() -> Path:
    """Where daily Markdown entries are written.

    Explicit override wins; otherwise the first Obsidian vault is used, with a
    plain Documents folder as the fallback.
    """
    override = os.environ.get("OURA_DIARY_DIR")
    if override:
        return Path(override).expanduser()
    vaults = _obsidian_vaults()
    if vaults:
        return vaults[0] / "Oura"
    return Path.home() / "Documents" / "Oura Copilot" / "Diary"


def weather_location() -> tuple[float, float, str]:
    latitude = float(os.environ.get("OURA_WEATHER_LAT", "53.3498"))
    longitude = float(os.environ.get("OURA_WEATHER_LON", "-6.2603"))
    city = os.environ.get("OURA_WEATHER_CITY", "Дублин")
    return latitude, longitude, city


def use_keychain() -> bool:
    """Use the macOS Keychain unless explicitly told not to."""
    if os.environ.get("OURA_COPILOT_STORAGE", "").lower() == "file":
        return False
    return sys.platform == "darwin" and shutil.which("security") is not None


def ensure_parent(path: Path) -> Path:
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    return path
