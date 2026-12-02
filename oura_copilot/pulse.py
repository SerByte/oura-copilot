from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .db import Store
from .util import local_now

SPARK_BLOCKS = "▁▂▃▄▅▆▇█"


@dataclass
class PulsePoint:
    at: datetime
    bpm: float


@dataclass
class PulseSummary:
    points: list[PulsePoint] = field(default_factory=list)
    samples: int = 0
    average: float | None = None
    minimum: float | None = None
    maximum: float | None = None
    low: float | None = None
    start: str | None = None
    end: str | None = None
    hours: int = 36

    @property
    def empty(self) -> bool:
        return len(self.points) < 2

    def as_dict(self, max_points: int = 90) -> dict[str, Any]:
        if self.empty:
            return {
                "points": [],
                "samples": self.samples,
                "avg": None,
                "min": None,
                "max": None,
                "low": None,
                "start": None,
                "end": None,
            }
        first = self.points[0].at
        last = self.points[-1].at
        span = max(1.0, (last - first).total_seconds() / 60)
        bucket = max(1.0, span / max(2, max_points))
        buckets: dict[int, list[float]] = {}
        for point in self.points:
            offset = (point.at - first).total_seconds() / 60
            index = int(offset // bucket)
            buckets.setdefault(index, []).append(point.bpm)
        points = [
            [round(index * bucket, 1), round(sum(values) / len(values))]
            for index, values in sorted(buckets.items())
        ]
        return {
            "points": points,
            "samples": self.samples,
            "avg": round(self.average) if self.average is not None else None,
            "min": round(self.minimum) if self.minimum is not None else None,
            "max": round(self.maximum) if self.maximum is not None else None,
            "low": round(self.low) if self.low is not None else None,
            "start": self.start,
            "end": self.end,
        }


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment.astimezone()


def _collect(store: Store, since: str) -> list[PulsePoint]:
    points: list[PulsePoint] = []
    seen: set[datetime] = set()
    for document in store.documents_for("heartrate", since=since):
        moment = _parse_timestamp(document.get("timestamp"))
        bpm = document.get("bpm")
        if moment is None or not isinstance(bpm, (int, float)):
            continue
        if moment in seen:
            continue
        seen.add(moment)
        points.append(PulsePoint(moment, float(bpm)))
    points.sort(key=lambda point: point.at)
    return points


def build_pulse(store: Store, hours: int = 36) -> PulseSummary:
    hours = max(2, min(24 * 30, hours))
    now = local_now()
    since = (now - timedelta(hours=hours, days=1)).date().isoformat()
    points = _collect(store, since)
    if not points:
        return PulseSummary(hours=hours)

    cutoff = now - timedelta(hours=hours)
    window = [point for point in points if point.at >= cutoff]
    if len(window) < 3:
        latest = points[-1].at
        window = [point for point in points if point.at >= latest - timedelta(hours=hours)]
    values = [point.bpm for point in window]
    ordered = sorted(values)
    low_count = max(1, len(ordered) // 10)
    low = sum(ordered[:low_count]) / low_count

    return PulseSummary(
        points=window,
        samples=len(window),
        average=sum(values) / len(values),
        minimum=min(values),
        maximum=max(values),
        low=low,
        start=window[0].at.strftime("%H:%M"),
        end=window[-1].at.strftime("%H:%M"),
        hours=hours,
    )


def sparkline(values: list[float], width: int = 60) -> str:
    if not values:
        return ""
    if len(values) > width:
        bucket = len(values) / width
        values = [
            sum(values[int(index * bucket) : int((index + 1) * bucket)])
            / max(1, len(values[int(index * bucket) : int((index + 1) * bucket)]))
            for index in range(width)
        ]
    low, high = min(values), max(values)
    span = high - low or 1.0
    return "".join(
        SPARK_BLOCKS[min(len(SPARK_BLOCKS) - 1, int((value - low) / span * 7))]
        for value in values
    )


def pulse_markdown(store: Store, hours: int = 36) -> str:
    data = build_pulse(store, hours=hours)
    if data.empty:
        return (
            "# 💓 Пульс\n\n"
            "Нет сырых замеров. Запусти:\n\n"
            "```sh\n./oura-copilot sync --include-heart-rate --hr-days 7\n```"
        )
    values = [point.bpm for point in data.points]
    lines = [
        "# 💓 Пульс",
        f"**{data.start} → {data.end}** · {data.samples} замеров",
        "",
        f"`{sparkline(values)}`",
        "",
        f"- Средний: **{data.average:.0f}** уд/мин",
        f"- Минимум: **{data.minimum:.0f}** · максимум: **{data.maximum:.0f}**",
        f"- Ночной покой (10-й перцентиль): **{data.low:.0f}** уд/мин",
        "",
        "_Сырой пульс кольца, локально. Не медицинская рекомендация._",
    ]
    return "\n".join(lines)
