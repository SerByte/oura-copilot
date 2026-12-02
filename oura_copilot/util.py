from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Sequence


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat(timespec="seconds")


def local_now() -> datetime:
    return datetime.now().astimezone()


def local_today() -> date:
    return local_now().date()


def parse_date(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


def date_range(end: date, days: int) -> list[date]:
    if days <= 0:
        return []
    return [end - timedelta(days=offset) for offset in range(days - 1, -1, -1)]


def mean(values: Iterable[float | int | None]) -> float | None:
    vals = [float(value) for value in values if value is not None]
    return sum(vals) / len(vals) if vals else None


def stdev(values: Iterable[float | int | None]) -> float | None:
    vals = [float(value) for value in values if value is not None]
    if len(vals) < 2:
        return None
    avg = sum(vals) / len(vals)
    return math.sqrt(sum((value - avg) ** 2 for value in vals) / (len(vals) - 1))


def pearson(
    xs: Sequence[float | int | None], ys: Sequence[float | int | None]
) -> float | None:
    pairs = [
        (float(x), float(y))
        for x, y in zip(xs, ys)
        if x is not None and y is not None
    ]
    n = len(pairs)
    if n < 3:
        return None
    mean_x = sum(x for x, _ in pairs) / n
    mean_y = sum(y for _, y in pairs) / n
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    denom_x = math.sqrt(sum((x - mean_x) ** 2 for x, _ in pairs))
    denom_y = math.sqrt(sum((y - mean_y) ** 2 for _, y in pairs))
    if denom_x == 0 or denom_y == 0:
        return None
    return numerator / (denom_x * denom_y)


def format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return "—"
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours:
        return f"{hours} ч {minutes:02d} мин"
    return f"{minutes} мин"


def format_clock(seconds: float | int | None) -> str:
    """Format an offset from midnight (may wrap past 24h) as HH:MM."""
    if seconds is None:
        return "—"
    total = int(round(seconds)) % 86400
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours:02d}:{minutes:02d}"


def format_temp(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{value:+.1f} °C"


def format_number(value: float | int | None, digits: int = 0) -> str:
    if value is None:
        return "—"
    if digits:
        return f"{value:,.{digits}f}".replace(",", " ")
    return f"{value:,.0f}".replace(",", " ")


def format_score(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{value:.0f}"


RU_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
RU_MONTHS = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]


def format_date_short(value: date) -> str:
    return value.strftime("%d.%m")


def format_date_label(value: date) -> str:
    return f"{value.strftime('%d.%m')} ({RU_WEEKDAYS[value.weekday()]})"


def format_date_long(value: date) -> str:
    return f"{value.day} {RU_MONTHS[value.month - 1]} {value.year}"


def sparkline(values: Sequence[float | int | None], width: int | None = None) -> str:
    vals = [float(value) for value in values if value is not None]
    if not vals:
        return ""
    if width and len(vals) > width:
        buckets: list[float] = []
        for index in range(width):
            start = round(index * len(vals) / width)
            end = round((index + 1) * len(vals) / width)
            chunk = vals[start:end] or [vals[start]]
            buckets.append(sum(chunk) / len(chunk))
        vals = buckets
    low, high = min(vals), max(vals)
    chars = "▁▂▃▄▅▆▇█"
    if high == low:
        return chars[3] * len(vals)
    result = []
    for value in vals:
        position = int((value - low) / (high - low) * (len(chars) - 1))
        result.append(chars[max(0, min(len(chars) - 1, position))])
    return "".join(result)


def deep_get(data: dict, path: str, default=None):
    current = data
    for part in path.split("."):
        if not isinstance(current, dict):
            return default
        current = current.get(part)
        if current is None:
            return default
    return current


def parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def minutes_from_midnight(value: str | None) -> float | None:
    parsed = parse_iso_datetime(value)
    if parsed is None:
        return None
    return parsed.hour * 60 + parsed.minute + parsed.second / 60
