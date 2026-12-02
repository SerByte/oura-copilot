from __future__ import annotations

import json
import re
import shutil
import ssl
import subprocess
import urllib.error
import urllib.request
from typing import Any

from .config import weather_location
from .breakdown import build_breakdown
from .db import Store
from .insights import project, radar
from .report import build_daily_rows
from .util import (
    format_duration,
    format_number,
    format_score,
    format_temp,
    local_now,
)


WEATHER_CODES = {
    0: "ясно",
    1: "почти ясно",
    2: "переменная облачность",
    3: "пасмурно",
    45: "туман",
    48: "изморозь",
    51: "лёгкая морось",
    53: "морось",
    55: "сильная морось",
    61: "небольшой дождь",
    63: "дождь",
    65: "сильный дождь",
    71: "небольшой снег",
    73: "снег",
    75: "сильный снег",
    80: "ливни",
    81: "ливни",
    82: "сильные ливни",
    95: "гроза",
    96: "гроза с градом",
    99: "сильная гроза с градом",
}


def fetch_weather(
    latitude: float | None = None,
    longitude: float | None = None,
    timeout: int = 8,
) -> dict[str, Any] | None:
    if latitude is None or longitude is None:
        latitude, longitude, _ = weather_location()
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={latitude:.4f}&longitude={longitude:.4f}"
        "&current=temperature_2m,apparent_temperature,precipitation,weather_code,"
        "relative_humidity_2m,surface_pressure,wind_speed_10m"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
        "weather_code&timezone=auto&forecast_days=2"
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "oura-copilot/0.8 (local personal use)"}
    )
    payload: dict[str, Any] | None = None
    try:
        context = ssl.create_default_context()
        try:
            import certifi

            context = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        payload = None
    if payload is None and shutil.which("curl"):
        try:
            result = subprocess.run(
                ["curl", "-sS", "--max-time", str(timeout), url],
                capture_output=True,
                text=True,
                timeout=timeout + 2,
            )
            if result.returncode == 0:
                payload = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            payload = None
    if not isinstance(payload, dict):
        return None
    current = payload.get("current") or {}
    daily = payload.get("daily") or {}
    if not current:
        return None
    return {
        "temperature": current.get("temperature_2m"),
        "feels_like": current.get("apparent_temperature"),
        "precipitation": current.get("precipitation"),
        "code": current.get("weather_code"),
        "max": (daily.get("temperature_2m_max") or [None])[0],
        "min": (daily.get("temperature_2m_min") or [None])[0],
        "precip_probability": (daily.get("precipitation_probability_max") or [None])[0],
        "tomorrow_max": (daily.get("temperature_2m_max") or [None, None])[1],
        "tomorrow_min": (daily.get("temperature_2m_min") or [None, None])[1],
        "tomorrow_code": (daily.get("weather_code") or [None, None])[1],
        "tomorrow_precip_probability": (
            daily.get("precipitation_probability_max") or [None, None]
        )[1],
        "humidity": current.get("relative_humidity_2m"),
        "pressure": current.get("surface_pressure"),
        "wind": current.get("wind_speed_10m"),
    }


def weather_line(weather: dict[str, Any], city: str | None = None) -> str:
    temperature = weather.get("temperature")
    feels = weather.get("feels_like")
    high = weather.get("max")
    low = weather.get("min")
    code = weather.get("code")
    probability = weather.get("precip_probability")
    description = WEATHER_CODES.get(code, "без описания") if code is not None else ""
    prefix = f"Погода — {city}: " if city else "Погода: "
    parts: list[str] = []
    if temperature is not None:
        parts.append(f"сейчас {temperature:+.0f} °C")
    if feels is not None and temperature is not None and abs(feels - temperature) >= 2:
        parts.append(f"ощущается {feels:+.0f}")
    if high is not None and low is not None:
        parts.append(f"днём {low:+.0f}…{high:+.0f}")
    if description:
        parts.append(description)
    if probability is not None and probability >= 30:
        parts.append(f"осадки {probability:.0f}%")
    return prefix + ", ".join(parts) + "." if parts else ""


def tomorrow_weather_line(weather: dict[str, Any], city: str | None = None) -> str:
    high = weather.get("tomorrow_max")
    low = weather.get("tomorrow_min")
    code = weather.get("tomorrow_code")
    probability = weather.get("tomorrow_precip_probability")
    if high is None and low is None:
        return ""
    description = WEATHER_CODES.get(code, "") if code is not None else ""
    parts: list[str] = []
    if high is not None and low is not None:
        parts.append(f"{low:+.0f}…{high:+.0f} °C")
    elif high is not None:
        parts.append(f"до {high:+.0f} °C")
    if description:
        parts.append(description)
    if probability is not None and probability >= 30:
        parts.append(f"осадки {probability:.0f}%")
    if not parts:
        return ""
    prefix = f"Завтра — {city}: " if city else "Завтра: "
    return prefix + ", ".join(parts) + "."


def calendar_events(day: str | None = None, timeout: int = 15) -> tuple[list[dict[str, Any]], str | None]:
    """Read today's events from Calendar.app via AppleScript.

    Returns (events, error). Permission prompts are handled by macOS; if access
    is denied the caller simply gets an empty list and an error string.
    """
    script = """
set output to ""
set dayStart to current date
set time of dayStart to 0
set dayEnd to dayStart + (1 * days)
tell application "Calendar"
    repeat with cal in calendars
        try
            set evs to (every event of cal whose start date is greater than or equal to dayStart and start date is less than dayEnd)
            repeat with ev in evs
                set output to output & (hours of (start date of ev)) & "|" & (minutes of (start date of ev)) & "|" & (summary of ev) & "|" & (allday event of ev) & linefeed
            end repeat
        end try
    end repeat
end tell
return output
"""
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], str(exc)
    if result.returncode != 0:
        return [], (result.stderr or "Calendar недоступен").strip()
    events: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        parts = line.split("|")
        if len(parts) < 4:
            continue
        try:
            hour = int(parts[0])
            minute = int(parts[1])
        except ValueError:
            continue
        title = "|".join(parts[2:-1]).strip()
        if not title:
            continue
        events.append(
            {
                "time": f"{hour:02d}:{minute:02d}",
                "title": title,
                "all_day": parts[-1].strip().lower() == "true",
            }
        )
    events.sort(key=lambda event: event["time"])
    return events[:10], None


def calendar_counts(
    days: int = 60, timeout: int = 30
) -> tuple[dict[str, int], str | None]:
    """Count Calendar.app events per day for the last N days.

    Returns (counts, error). The AppleScript runs one range query instead of
    one query per day, so it stays fast enough for the detective.
    """
    days = max(1, days)
    script = f"""
set output to ""
set dayStart to current date
set time of dayStart to 0
set rangeStart to dayStart - ({days - 1} * days)
set rangeEnd to dayStart + (1 * days)
tell application "Calendar"
    repeat with cal in calendars
        try
            set evs to (every event of cal whose start date is greater than or equal to rangeStart and start date is less than rangeEnd)
            repeat with ev in evs
                set d to start date of ev
                set y to (year of d) as integer
                set m to (month of d) as integer
                set dd to (day of d) as integer
                set ms to text -2 thru -1 of ("0" & (m as string))
                set ds to text -2 thru -1 of ("0" & (dd as string))
                set output to output & (y as string) & "-" & ms & "-" & ds & linefeed
            end repeat
        end try
    end repeat
end tell
return output
"""
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {}, str(exc)
    if result.returncode != 0:
        return {}, (result.stderr or "Calendar недоступен").strip()
    counts: dict[str, int] = {}
    for line in result.stdout.splitlines():
        key = line.strip()
        if len(key) == 10 and key[4] == "-" and key[7] == "-":
            counts[key] = counts.get(key, 0) + 1
    return counts, None


def _greeting() -> str:
    hour = local_now().hour
    if hour < 5:
        return "Доброй ночи"
    if hour < 12:
        return "Доброе утро"
    if hour < 18:
        return "Добрый день"
    return "Добрый вечер"


def _advice(readiness: float | None) -> str:
    if readiness is None:
        return "Данных для плана пока мало."
    if readiness >= 85:
        return "Зелёный свет: можно тренироваться."
    if readiness >= 70:
        return "Умеренная нагрузка, без подвигов."
    if readiness >= 60:
        return "Лучше восстановление: прогулка, растяжка, ранний отбой."
    return "День восстановления: тяжёлое не планируй."


def briefing_text(
    store: Store,
    day: str | None = None,
    weather: dict[str, Any] | None = None,
    events: list[dict[str, Any]] | None = None,
    city: str | None = None,
    include_weather: bool = True,
    include_calendar: bool = True,
) -> str:
    rows = build_daily_rows(store, 3)
    if day:
        rows = [row for row in rows if str(row.get("day")) <= day]
    current = next(
        (
            row
            for row in reversed(rows)
            if any(
                row.get(key) is not None
                for key in ("sleep_score", "readiness_score", "activity_score", "sleep_duration")
            )
        ),
        None,
    )
    if current is None:
        return "Нет данных Oura. Запусти `oura-copilot sync`, чтобы забрать сон и readiness."

    lines: list[str] = [_greeting() + "."]
    sleep_score = current.get("sleep_score")
    duration = current.get("sleep_duration")
    readiness = current.get("readiness_score")
    hrv = current.get("hrv")
    parts = []
    if sleep_score is not None:
        parts.append(f"сон {format_score(sleep_score)}")
    if duration is not None:
        parts.append(format_duration(duration))
    if readiness is not None:
        parts.append(f"readiness {format_score(readiness)}")
    if hrv is not None:
        parts.append(f"HRV {format_number(hrv)} мс")
    if parts:
        lines.append("Ночь: " + ", ".join(parts) + ".")
    lines.append(_advice(readiness))

    breakdown = build_breakdown(store, str(current.get("day")))
    if breakdown:
        readiness_items = (breakdown.get("readiness") or {}).get("items") or []
        if readiness_items:
            weakest = min(readiness_items, key=lambda item: item["value"])
            if weakest["value"] < 60:
                label = weakest["label"][:1].lower() + weakest["label"][1:]
                lines.append(
                    f"Слабое звено readiness — {label} {weakest['value']}."
                )

    temperature = current.get("temperature_deviation")
    if temperature is not None and float(temperature) >= 0.3:
        lines.append(f"Температура {format_temp(temperature)} — присмотрись к самочувствию.")

    radar_result = radar(store, days=21)
    if radar_result.status in {"watch", "alert"}:
        lines.append(f"Радар: {radar_result.summary}")
    elif radar_result.status == "insufficient":
        lines.append(
            f"Радар: база {radar_result.baseline_days} дн., для выводов нужно 4–5 дней."
        )

    forecast = project(store)
    lines.append(
        f"Если лечь в {forecast.bedtime} и встать в {forecast.wake}, "
        f"прогноз сна {forecast.sleep_score}, readiness {forecast.readiness_score}."
    )

    if include_weather and weather:
        line = weather_line(weather, city=city)
        if line:
            lines.append(line)

    if include_calendar and events is not None:
        if events:
            formatted = []
            for event in events[:6]:
                prefix = "весь день" if event.get("all_day") else event.get("time", "")
                formatted.append(f"{prefix} — {event.get('title', '')}".strip())
            lines.append("В календаре: " + "; ".join(formatted) + ".")
        else:
            lines.append("В календаре на сегодня пусто.")

    battery = store.latest_document("ring_battery_level")
    if battery and isinstance(battery.get("level"), (int, float)):
        level = float(battery["level"])
        if level <= 25 and not battery.get("charging"):
            lines.append(f"Батарея кольца {level:.0f}% — стоит зарядить.")

    lines.append("Хорошего дня.")
    return "\n".join(lines)


def strip_markdown(text: str) -> str:
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", text)
    return text


def speak_text(text: str, voice: str = "Milena", rate: int = 190) -> bool:
    clean = strip_markdown(text)
    try:
        result = subprocess.run(
            ["say", "-v", voice, "-r", str(rate), clean],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if result.returncode == 0:
        return True
    try:
        fallback = subprocess.run(
            ["say", "-r", str(rate), clean],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return fallback.returncode == 0
