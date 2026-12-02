from __future__ import annotations

from datetime import timedelta
from typing import Any

from .briefing import fetch_weather, tomorrow_weather_line
from .coach import build_plan
from .config import weather_location
from .db import Store
from .insights import sleep_debt
from .report import build_daily_rows
from .util import (
    format_clock,
    format_date_long,
    format_duration,
    format_score,
    local_today,
    minutes_from_midnight,
    parse_date,
)


def _latest_row(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    for row in reversed(rows):
        if any(
            row.get(key) is not None
            for key in (
                "readiness_score",
                "sleep_score",
                "activity_score",
                "sleep_duration",
            )
        ):
            return row
    return None


def evening_markdown(
    store: Store,
    day: str | None = None,
    include_weather: bool = False,
) -> str:
    """Short evening recap: what happened today and what to do tomorrow."""
    rows = build_daily_rows(store, 14)
    current = _latest_row(rows)
    if current is None:
        return (
            "**🌙 Итоги дня**\n\nНет данных. Запусти `oura-copilot sync` "
            "и проверь кольцо."
        )

    target = day or str(current.get("day") or local_today().isoformat())
    target_date = parse_date(target)
    tomorrow = (target_date + timedelta(days=1)).isoformat()
    plan = build_plan(store, day=tomorrow)
    debt, _, _ = sleep_debt(rows, need_hours=8.0, days=14)

    metrics: list[str] = []
    if current.get("readiness_score") is not None:
        metrics.append(f"readiness **{format_score(current['readiness_score'])}**")
    if current.get("sleep_score") is not None:
        metrics.append(f"сон **{format_score(current['sleep_score'])}**")
    if current.get("steps") is not None:
        metrics.append(f"шаги **{int(current['steps']):,}**".replace(",", " "))
    if current.get("activity_score") is not None:
        metrics.append(f"активность **{format_score(current['activity_score'])}**")

    lines = [f"**🌙 Итоги дня — {format_date_long(target_date)}**", ""]
    if metrics:
        lines.append(" · ".join(metrics))

    sleep_bits: list[str] = []
    if current.get("sleep_duration") is not None:
        sleep_bits.append(f"сон **{format_duration(current['sleep_duration'])}**")
    if current.get("efficiency") is not None:
        sleep_bits.append(f"эффективность **{format_score(current['efficiency'])}%**")
    if current.get("bedtime_start") and current.get("bedtime_end"):
        start = minutes_from_midnight(current["bedtime_start"])
        end = minutes_from_midnight(current["bedtime_end"])
        if start is not None and end is not None:
            sleep_bits.append(f"окно **{format_clock(start * 60)} → {format_clock(end * 60)}**")
    if sleep_bits:
        lines.append(" · ".join(sleep_bits))

    vitals: list[str] = [f"сон-долг **{debt:.1f} ч**"]
    if current.get("hrv") is not None:
        vitals.append(f"HRV **{format_score(current['hrv'])} мс**")
    lines.append(" · ".join(vitals))

    lines += [
        "",
        f"**Завтра: {plan.training}**",
        plan.workout,
        f"Окно сна **{plan.bedtime} → {plan.wake}**"
        + (f" · кофе до **{plan.caffeine_cutoff}**" if plan.caffeine_cutoff else ""),
    ]
    if include_weather:
        weather = fetch_weather()
        if weather:
            city = weather_location()[2]
            line = tomorrow_weather_line(weather, city)
            if line:
                lines.append(line)
    lines += [
        "",
        "_Прозрачная эвристика, не медицинская рекомендация._",
    ]
    return "\n".join(lines)
