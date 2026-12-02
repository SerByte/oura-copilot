from __future__ import annotations

import json
import random
import ssl
import subprocess
import urllib.error
import urllib.request
import zlib
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from shutil import which
from statistics import mean, stdev
from typing import Any

from .briefing import calendar_counts
from .config import weather_location
from .db import Store
from .report import build_daily_rows
from .tags import tags_by_day
from .util import (
    format_date_long,
    local_today,
    minutes_from_midnight,
    parse_date,
    pearson,
)


WEATHER_ENDPOINT = "weather_daily"

DRIVERS: dict[str, tuple[str, str, int]] = {
    "sleep_hours": ("Сон, ч", "sleep_hours", 1),
    "sleep_score": ("Сон-балл", "sleep_score", 1),
    "hrv": ("HRV", "hrv", 1),
    "rhr": ("Пульс сна", "heart_rate", -1),
    "bedtime": ("Отбой", "bedtime_min", -1),
    "steps": ("Шаги", "steps", 1),
    "activity": ("Activity", "activity_score", 1),
    "stress_high": ("Стресс, мин", "stress_high", -1),
    "recovery_high": ("Recovery, мин", "recovery_high", 1),
    "temp": ("Темп. отклонение", "temp", -1),
    "spo2": ("SpO2", "spo2", 1),
    "breath": ("Дыхание", "breath", -1),
    "exercise_min": ("Упражнения, мин", "exercise_min", 1),
    "weather_temp": ("Температура воздуха", "weather_temp", 1),
    "weather_humidity": ("Влажность", "weather_humidity", -1),
    "weather_pressure": ("Давление", "weather_pressure", 1),
    "weather_precip": ("Осадки", "weather_precip", -1),
    "calendar_events": ("События в календаре", "calendar_events", -1),
}

OUTCOMES: dict[str, tuple[str, str, int]] = {
    "readiness": ("Readiness", "readiness_score", 1),
    "sleep": ("Сон-балл", "sleep_score", 1),
    "hrv": ("HRV", "hrv", 1),
    "rhr": ("Пульс сна", "heart_rate", -1),
}

LAG_LABELS = {
    0: "в тот же день",
    1: "на следующий день",
    2: "через 2 дня",
    3: "через 3 дня",
}


@dataclass
class Finding:
    driver: str
    outcome: str
    lag: int
    r: float
    n: int
    p: float
    q: float

    @property
    def driver_label(self) -> str:
        return DRIVERS[self.driver][0]

    @property
    def outcome_label(self) -> str:
        return OUTCOMES[self.outcome][0]

    @property
    def confidence(self) -> str:
        if self.q < 0.05:
            return "надёжно"
        if self.q < 0.10:
            return "слабо"
        return "шум"


@dataclass
class DetectiveResult:
    rows: list[dict[str, Any]]
    findings: list[Finding]
    days_with_readiness: int
    tag_names: list[str]
    weather_error: str | None = None
    calendar_error: str | None = None


def _http_json(url: str, timeout: int) -> dict[str, Any] | None:
    request = urllib.request.Request(
        url, headers={"User-Agent": "oura-copilot/0.8 (local personal use)"}
    )
    try:
        context = ssl.create_default_context()
        try:
            import certifi

            context = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return payload if isinstance(payload, dict) else None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass
    if not which("curl"):
        return None
    try:
        result = subprocess.run(
            ["curl", "-sS", "--max-time", str(timeout), url],
            capture_output=True,
            text=True,
            timeout=timeout + 2,
        )
        if result.returncode == 0:
            payload = json.loads(result.stdout)
            return payload if isinstance(payload, dict) else None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None
    return None


def fetch_weather_history(
    days: int = 60,
    latitude: float | None = None,
    longitude: float | None = None,
    timeout: int = 12,
) -> dict[str, dict[str, float | None]]:
    if latitude is None or longitude is None:
        latitude, longitude, _ = weather_location()
    past = max(1, min(days, 92))
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={latitude:.4f}&longitude={longitude:.4f}"
        f"&past_days={past}&forecast_days=1&timezone=auto"
        "&daily=temperature_2m_mean,relative_humidity_2m_mean,"
        "surface_pressure_mean,precipitation_sum"
    )
    payload = _http_json(url, timeout)
    if not payload:
        return {}
    daily = payload.get("daily") or {}
    dates = daily.get("time") or []
    result: dict[str, dict[str, float | None]] = {}
    for index, day in enumerate(dates):
        result[str(day)] = {
            "temp_mean": _at(daily.get("temperature_2m_mean"), index),
            "humidity": _at(daily.get("relative_humidity_2m_mean"), index),
            "pressure": _at(daily.get("surface_pressure_mean"), index),
            "precipitation": _at(daily.get("precipitation_sum"), index),
        }
    return result


def _at(values: Any, index: int) -> float | None:
    if not isinstance(values, list) or index >= len(values):
        return None
    value = values[index]
    return float(value) if isinstance(value, (int, float)) else None


def cached_weather(store: Store, days: int) -> dict[str, dict[str, Any]]:
    since = (local_today() - timedelta(days=max(1, days) - 1)).isoformat()
    return {
        str(document["day"]): document
        for document in store.documents_for(WEATHER_ENDPOINT, since=since)
        if document.get("day")
    }


def update_weather_cache(
    store: Store, weather: dict[str, dict[str, float | None]]
) -> None:
    documents = []
    for day, values in weather.items():
        if not values:
            continue
        documents.append({"id": day, "day": day, **values})
    if documents:
        store.upsert_documents(WEATHER_ENDPOINT, documents)


def _bedtime_minutes(value: str | None) -> float | None:
    minutes = minutes_from_midnight(value)
    if minutes is None:
        return None
    if minutes < 12 * 60:
        minutes += 24 * 60
    return minutes


def _health_by_day(store: Store, since: str) -> dict[str, dict[str, Any]]:
    return {
        str(document["day"]): document
        for document in store.documents_for("health_daily", since=since)
        if document.get("day")
    }


def _tag_features(store: Store, since: str) -> tuple[dict[str, list[str]], list[str]]:
    by_day = tags_by_day(store, since)
    counts: Counter[str] = Counter()
    for values in by_day.values():
        counts.update(values)
    names = [name for name, count in counts.most_common(8) if count >= 3]
    return by_day, names


def build_dataset(
    store: Store,
    days: int = 60,
    include_weather: bool = True,
    include_calendar: bool = True,
    weather: dict[str, dict[str, Any]] | None = None,
    calendar: dict[str, int] | None = None,
) -> DetectiveResult:
    days = max(14, days)
    since = (local_today() - timedelta(days=days - 1)).isoformat()
    rows = build_daily_rows(store, days)
    health = _health_by_day(store, since)
    tags, tag_names = _tag_features(store, since)

    weather_error: str | None = None
    calendar_error: str | None = None

    if weather is None and include_weather:
        weather = fetch_weather_history(days)
        if weather:
            update_weather_cache(store, weather)
        else:
            weather = cached_weather(store, days)
            weather_error = "нет свежих данных Open-Meteo"
    weather = weather or {}

    if calendar is None and include_calendar:
        calendar, calendar_error = calendar_counts(days)
    calendar = calendar or {}

    for row in rows:
        day = str(row["day"])
        health_document = health.get(day, {})
        weather_document = weather.get(day, {})
        row["sleep_hours"] = (
            float(row["sleep_duration"]) / 3600
            if row.get("sleep_duration") is not None
            else None
        )
        row["bedtime_min"] = _bedtime_minutes(row.get("bedtime_start"))
        row["exercise_min"] = health_document.get("exercise_min")
        row["distance_km"] = health_document.get("distance_km")
        row["weather_temp"] = weather_document.get("temp_mean")
        row["weather_humidity"] = weather_document.get("humidity")
        row["weather_pressure"] = weather_document.get("pressure")
        row["weather_precip"] = weather_document.get("precipitation")
        row["calendar_events"] = calendar.get(day)
        for name in tag_names:
            row[f"tag:{name}"] = 1.0 if name in tags.get(day, []) else 0.0

    rows_by_day = {str(row["day"]): row for row in rows}
    findings = _find_correlations(rows, tag_names)
    days_with_readiness = sum(
        1 for row in rows_by_day.values() if row.get("readiness_score") is not None
    )
    return DetectiveResult(
        rows=rows,
        findings=findings,
        days_with_readiness=days_with_readiness,
        tag_names=tag_names,
        weather_error=weather_error,
        calendar_error=calendar_error,
    )


def _paired_at_lag(
    rows: list[dict[str, Any]], driver: str, outcome: str, lag: int
) -> tuple[list[float], list[float]]:
    xs: list[float] = []
    ys: list[float] = []
    for index in range(lag, len(rows)):
        x = rows[index - lag].get(driver)
        y = rows[index].get(outcome)
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            xs.append(float(x))
            ys.append(float(y))
    return xs, ys


def _permutation_p(xs: list[float], ys: list[float], seed: int) -> float | None:
    observed = pearson(xs, ys)
    if observed is None:
        return None
    observed_abs = abs(observed)
    combined = xs + ys
    split = len(xs)
    rng = random.Random(seed)
    hits = 0
    iterations = 1000
    for _ in range(iterations):
        rng.shuffle(combined)
        r = pearson(combined[:split], combined[split:])
        if r is not None and abs(r) >= observed_abs:
            hits += 1
    return (hits + 1) / (iterations + 1)


def _bh(p_values: list[float]) -> list[float]:
    count = len(p_values)
    if not count:
        return []
    order = sorted(range(count), key=lambda index: p_values[index])
    q_values = [1.0] * count
    previous = 1.0
    for rank in range(count, 0, -1):
        index = order[rank - 1]
        value = min(previous, p_values[index] * count / rank)
        q_values[index] = value
        previous = value
    return q_values


def _find_correlations(
    rows: list[dict[str, Any]], tag_names: list[str], min_n: int = 14
) -> list[Finding]:
    driver_keys = list(DRIVERS) + [f"tag:{name}" for name in tag_names]
    candidates: list[Finding] = []
    for driver in driver_keys:
        for outcome in OUTCOMES:
            outcome_key = OUTCOMES[outcome][1]
            if driver == outcome or DRIVERS.get(driver, ("", ""))[1] == outcome_key:
                continue
            for lag in range(4):
                xs, ys = _paired_at_lag(rows, driver, outcome_key, lag)
                if len(xs) < min_n:
                    continue
                r = pearson(xs, ys)
                if r is None or abs(r) < 0.25:
                    continue
                p = _permutation_p(
                    xs,
                    ys,
                    seed=zlib.crc32(f"{driver}|{outcome}|{lag}".encode("utf-8")),
                )
                if p is None:
                    continue
                candidates.append(
                    Finding(
                        driver=driver,
                        outcome=outcome,
                        lag=lag,
                        r=r,
                        n=len(xs),
                        p=p,
                        q=1.0,
                    )
                )

    q_values = _bh([finding.p for finding in candidates])
    for finding, q in zip(candidates, q_values):
        finding.q = q
    candidates.sort(key=lambda finding: (finding.q, -abs(finding.r)))
    return candidates


def _driver_label(driver: str) -> str:
    if driver.startswith("tag:"):
        return f"Тег «{driver[4:]}»"
    return DRIVERS.get(driver, (driver, "", 1))[0]


def _lag_label(lag: int) -> str:
    return LAG_LABELS.get(lag, f"через {lag} дн.")


def _direction_text(finding: Finding) -> str:
    if finding.r > 0:
        return "рост фактора связан с ростом показателя"
    return "рост фактора связан со снижением показателя"


def _finding_line(finding: Finding) -> str:
    return (
        f"{_driver_label(finding.driver)} → {finding.outcome_label} "
        f"({_lag_label(finding.lag)}): r = {finding.r:+.2f}, "
        f"q = {finding.q:.3f}, n = {finding.n}"
    )


def _unusual_values(
    rows: list[dict[str, Any]], target: dict[str, Any], drivers: list[str]
) -> list[tuple[str, float, float, float]]:
    result: list[tuple[str, float, float, float]] = []
    for driver in drivers:
        key = DRIVERS.get(driver, ("", driver, 1))[1]
        value = target.get(key)
        if not isinstance(value, (int, float)):
            continue
        history = [
            float(row[key])
            for row in rows
            if row.get("day") != target.get("day")
            and isinstance(row.get(key), (int, float))
        ]
        if len(history) < 10:
            continue
        avg = mean(history)
        deviation = stdev(history)
        if deviation == 0:
            continue
        z = (float(value) - avg) / deviation
        if abs(z) >= 1.5:
            result.append((driver, float(value), avg, z))
    result.sort(key=lambda item: -abs(item[3]))
    return result[:6]


def _day_analysis(
    result: DetectiveResult, day: str
) -> list[str]:
    target = next((row for row in result.rows if str(row["day"]) == day), None)
    if target is None:
        return [f"Нет данных за {day}."]
    target_date = parse_date(day)
    lines = [f"**Почему {format_date_long(target_date)}**", ""]
    readiness = target.get("readiness_score")
    history = [
        float(row["readiness_score"])
        for row in result.rows
        if row.get("day") != day and isinstance(row.get("readiness_score"), (int, float))
    ]
    if isinstance(readiness, (int, float)) and len(history) >= 5:
        avg = mean(history)
        deviation = stdev(history) if len(history) >= 2 else None
        suffix = f" ± {deviation:.0f}" if deviation else ""
        lines.append(
            f"Readiness {readiness:.0f} при личной норме {avg:.0f}{suffix}."
        )
    else:
        lines.append("Readiness за этот день нет.")

    unusual = _unusual_values(result.rows, target, list(DRIVERS))
    if unusual:
        lines += ["", "Что было необычно:"]
        for driver, value, avg, z in unusual:
            label = _driver_label(driver)
            if driver == "bedtime":
                value_text = f"{int(value) // 60 % 24:02d}:{int(value) % 60:02d}"
                avg_text = f"{int(avg) // 60 % 24:02d}:{int(avg) % 60:02d}"
            elif driver.startswith("weather_"):
                value_text = f"{value:.1f}"
                avg_text = f"{avg:.1f}"
            else:
                value_text = f"{value:.1f}"
                avg_text = f"{avg:.1f}"
            direction = "выше" if z > 0 else "ниже"
            lines.append(
                f"- {label}: {value_text} против обычных {avg_text} "
                f"({abs(z):.1f}σ {direction})"
            )

    related = [
        finding
        for finding in result.findings
        if finding.driver in {item[0] for item in unusual} and finding.q < 0.15
    ][:4]
    if related:
        lines += ["", "Связанные находки:"]
        lines += [f"- {_finding_line(finding)}" for finding in related]
    elif unusual:
        lines += [
            "",
            "Связей для этих факторов пока не набралось — нужно больше дней.",
        ]
    lines += ["", "_Это корреляции, не доказательства причинности._"]
    return lines


def detective_markdown(
    store: Store,
    days: int = 60,
    day: str | None = None,
    include_weather: bool = True,
    include_calendar: bool = True,
) -> str:
    result = build_dataset(
        store,
        days=days,
        include_weather=include_weather,
        include_calendar=include_calendar,
    )
    lines = [f"**Детектив — {min(days, len(result.rows))} дн.**", ""]

    if result.days_with_readiness < 14:
        lines += [
            f"Данных пока мало: {result.days_with_readiness} дн. с readiness. "
            "Для корреляций нужно минимум 14, лучше 28–60.",
            "",
            "Продолжай синхронизировать кольцо — детектив сам начнёт находить связи.",
        ]
        if day:
            lines += [""] + _day_analysis(result, day)
        return "\n".join(lines)

    strong = [finding for finding in result.findings if finding.q < 0.10]
    lines.append(
        f"Дней с readiness: {result.days_with_readiness} · "
        f"факторов: {len(DRIVERS) + len(result.tag_names)} · "
        f"связей после поправки: {len(strong)}"
    )
    if result.weather_error:
        lines.append(f"Погода: {result.weather_error}.")
    if result.calendar_error:
        lines.append("Календарь: нет доступа, фактор пропущен.")

    if not strong:
        lines += [
            "",
            "Надёжных связей пока нет. Это нормально: при 20–30 днях сигнал "
            "часто тонет в шуме. Смотри топ по величине эффекта ниже и не "
            "принимай его за истину.",
        ]
        top = result.findings[:5]
        if top:
            lines += ["", "| Связь | r | q | Дней |", "|---|---:|---:|---:|"]
            for finding in top:
                lines.append(
                    f"| {_driver_label(finding.driver)} → "
                    f"{finding.outcome_label} ({_lag_label(finding.lag)}) | "
                    f"{finding.r:+.2f} | {finding.q:.3f} | {finding.n} |"
                )
    else:
        lines += ["", "| Связь | r | q | Дней |", "|---|---:|---:|---:|"]
        for finding in strong[:10]:
            lines.append(
                f"| {_driver_label(finding.driver)} → "
                f"{finding.outcome_label} ({_lag_label(finding.lag)}) | "
                f"{finding.r:+.2f} | {finding.q:.3f} | {finding.n} |"
            )
        lines += ["", "**Что это значит**"]
        for finding in strong[:4]:
            lines.append(
                f"- {_finding_line(finding)}. "
                f"То есть {_direction_text(finding)}."
            )

    if result.tag_names:
        lines += ["", f"Учтённые теги: {', '.join(result.tag_names)}."]

    if day:
        lines += [""] + _day_analysis(result, day)

    top = strong[0] if strong else (result.findings[0] if result.findings else None)
    if top:
        metric = top.outcome
        lines += [
            "",
            "**Проверить на себе**",
            f"`oura-copilot experiment start \"проверка: {_driver_label(top.driver).lower()}\" "
            f"--metric {metric} --days 21`",
        ]

    lines += ["", "_Детектив ищет корреляции в твоих данных, не причинность._"]
    return "\n".join(lines)
