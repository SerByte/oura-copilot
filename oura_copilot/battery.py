from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .db import Store
from .util import parse_iso_datetime


@dataclass(frozen=True)
class BatteryForecast:
    level: int | None
    charging: bool
    days_left: float | None
    hours_left: float | None
    rate_per_day: float | None
    samples: int
    span_hours: float | None
    updated_at: str | None
    status: str  # ok | charging | insufficient | stable

    @property
    def summary(self) -> str:
        if self.level is None:
            return "нет данных"
        if self.charging:
            return f"{self.level}% · заряжается"
        if self.days_left is not None and self.status == "ok":
            days = self.days_left
            if days >= 2:
                label = f"≈{days:.0f} дн"
            elif days >= 1:
                label = f"≈{days:.1f} дн"
            else:
                label = f"≈{max(1, round(self.hours_left or 0))} ч"
            return f"{self.level}% · {label}"
        if self.status == "stable":
            return f"{self.level}% · не разряжается"
        return f"{self.level}%"


def _points(store: Store) -> list[tuple[datetime, float, bool]]:
    result: list[tuple[datetime, float, bool]] = []
    for document in store.documents_for("ring_battery_level"):
        if not isinstance(document, dict):
            continue
        timestamp = parse_iso_datetime(document.get("timestamp"))
        level = document.get("level")
        if timestamp is None or not isinstance(level, (int, float)):
            continue
        charging = bool(document.get("charging") or document.get("in_charger"))
        result.append((timestamp, float(level), charging))
    result.sort(key=lambda point: point[0])
    return result


def battery_forecast(store: Store) -> BatteryForecast:
    points = _points(store)
    if not points:
        return BatteryForecast(None, False, None, None, None, 0, None, None, "insufficient")

    latest_at, latest_level, latest_charging = points[-1]
    updated_at = latest_at.isoformat(timespec="seconds")

    if latest_charging:
        return BatteryForecast(
            int(round(latest_level)),
            True,
            None,
            None,
            None,
            0,
            None,
            updated_at,
            "charging",
        )

    # Only the current discharge segment is representative: after the last
    # moment the ring was on the charger.
    last_charge = max((index for index, point in enumerate(points) if point[2]), default=-1)
    segment = [point for point in points[last_charge + 1 :] if not point[2]]

    # Too few samples since unplugging: fall back to the last 72 hours.
    if len(segment) < 4:
        cutoff = latest_at - timedelta(hours=72)
        segment = [point for point in points if not point[2] and point[0] >= cutoff]

    if len(segment) < 3:
        return BatteryForecast(
            int(round(latest_level)),
            False,
            None,
            None,
            None,
            len(segment),
            None,
            updated_at,
            "insufficient",
        )

    first_at = segment[0][0]
    xs = [(point[0] - first_at).total_seconds() / 3600 for point in segment]
    ys = [point[1] for point in segment]
    span_hours = xs[-1]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator <= 0 or span_hours < 2:
        return BatteryForecast(
            int(round(latest_level)),
            False,
            None,
            None,
            None,
            len(segment),
            span_hours,
            updated_at,
            "insufficient",
        )

    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denominator
    if slope >= -0.02:
        return BatteryForecast(
            int(round(latest_level)),
            False,
            None,
            None,
            None,
            len(segment),
            span_hours,
            updated_at,
            "stable",
        )

    rate_per_hour = -slope
    hours_left = latest_level / rate_per_hour
    return BatteryForecast(
        int(round(latest_level)),
        False,
        round(hours_left / 24, 1),
        round(hours_left, 1),
        round(rate_per_hour * 24, 1),
        len(segment),
        round(span_hours, 1),
        updated_at,
        "ok",
    )


def battery_markdown(store: Store) -> str:
    forecast = battery_forecast(store)
    if forecast.level is None:
        return "Батарея: нет данных"
    line = f"Батарея: {forecast.summary}"
    if forecast.rate_per_day is not None:
        line += f" · {forecast.rate_per_day:.1f}%/день"
    return line
