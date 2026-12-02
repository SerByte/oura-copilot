from __future__ import annotations

from dataclasses import dataclass
from statistics import mean, stdev
from typing import Any

from .db import Store
from .report import build_daily_rows
from .util import minutes_from_midnight, parse_date


@dataclass
class CircadianPlan:
    caffeine_cutoff: str | None
    light_window: str | None
    midpoint: str | None
    regularity_min: float | None
    social_jetlag_min: float | None


def _clock_minutes(value: str | None) -> float | None:
    if not value:
        return None
    if ":" in value and "T" not in value and len(value) <= 5:
        try:
            hour, minute = (int(part) for part in value.split(":", 1))
        except ValueError:
            return None
        return hour * 60 + minute
    return minutes_from_midnight(value)


def _bedtime_minutes(value: str | None) -> float | None:
    if not value:
        return None
    if ":" in value and "T" not in value and len(value) <= 5:
        try:
            hour, minute = (int(part) for part in value.split(":", 1))
        except ValueError:
            return None
        minutes = hour * 60 + minute
    else:
        minutes = minutes_from_midnight(value)
        if minutes is None:
            return None
    return minutes + 24 * 60 if minutes < 12 * 60 else minutes


def _midpoint(row: dict[str, Any]) -> float | None:
    start = _bedtime_minutes(row.get("bedtime_start"))
    duration = row.get("sleep_duration")
    if start is None or not isinstance(duration, (int, float)):
        return None
    value = (start + float(duration) / 120) % (24 * 60)
    if value < 12 * 60:
        value += 24 * 60
    return value


def _clock(minutes: float | None) -> str | None:
    if minutes is None:
        return None
    total = int(round(minutes)) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def build_circadian(
    store: Store,
    rows: list[dict[str, Any]] | None = None,
    bedtime: str | None = None,
    wake: str | None = None,
) -> CircadianPlan:
    rows = rows or build_daily_rows(store, 21)
    midpoints = [
        (str(row["day"]), value)
        for row in rows
        if (value := _midpoint(row)) is not None
    ]
    weekday = [value for day, value in midpoints if parse_date(day).weekday() < 5]
    weekend = [value for day, value in midpoints if parse_date(day).weekday() >= 5]

    regularity = stdev([value for _, value in midpoints]) if len(midpoints) >= 3 else None
    jetlag = (
        abs(mean(weekend) - mean(weekday))
        if len(weekend) >= 2 and len(weekday) >= 2
        else None
    )
    midpoint = mean([value for _, value in midpoints]) if midpoints else None

    cutoff_minutes = None
    if bedtime:
        parsed = _bedtime_minutes(bedtime)
        if parsed is not None:
            cutoff_minutes = parsed - 8 * 60
            latency = [
                float(row["latency"])
                for row in rows
                if isinstance(row.get("latency"), (int, float))
            ]
            scores = [
                float(row["sleep_score"])
                for row in rows[-7:]
                if isinstance(row.get("sleep_score"), (int, float))
            ]
            if (latency and mean(latency) / 60 > 20) or (scores and mean(scores) < 75):
                cutoff_minutes -= 30

    light_window = None
    if wake:
        wake_minutes = _clock_minutes(wake)
        if wake_minutes is not None:
            light_window = (
                f"{_clock(wake_minutes + 60)}–{_clock(wake_minutes + 180)}"
            )

    return CircadianPlan(
        caffeine_cutoff=_clock(cutoff_minutes),
        light_window=light_window,
        midpoint=_clock(midpoint),
        regularity_min=round(regularity) if regularity is not None else None,
        social_jetlag_min=round(jetlag) if jetlag is not None else None,
    )
