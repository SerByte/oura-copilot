from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from statistics import mean
from typing import Any, Callable

from .coach import build_plan
from .db import Store
from .diary import run_llm
from .insights import radar, sleep_debt
from .report import build_daily_rows
from .tags import tags_by_day
from .util import format_date_label, local_today, parse_date


@dataclass
class WeeklyStats:
    days: int
    current_start: str
    current_end: str
    previous_start: str
    previous_end: str
    current: dict[str, float | None]
    previous: dict[str, float | None]
    delta: dict[str, float | None]
    sleep_debt: float
    best_day: str | None
    best_score: float | None
    worst_day: str | None
    worst_score: float | None
    tags: list[tuple[str, int]]
    experiments: int


def _avg(rows: list[dict[str, Any]], key: str, transform: float = 1.0) -> float | None:
    values = [
        float(row[key]) * transform
        for row in rows
        if isinstance(row.get(key), (int, float))
    ]
    return mean(values) if values else None


def _delta(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None:
        return None
    return current - previous


def build_weekly(store: Store, days: int = 7) -> WeeklyStats:
    days = max(3, min(90, days))
    rows = build_daily_rows(store, days * 2)
    current = rows[-days:]
    previous = rows[-days * 2 : -days]
    today = local_today()
    current_end = today
    current_start = today - timedelta(days=days - 1)
    previous_end = current_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=days - 1)

    keys = {
        "readiness": ("readiness_score", 1.0),
        "sleep_score": ("sleep_score", 1.0),
        "sleep_hours": ("sleep_duration", 1 / 3600),
        "hrv": ("hrv", 1.0),
        "steps": ("steps", 1.0),
    }
    current_values = {
        name: _avg(current, key, transform) for name, (key, transform) in keys.items()
    }
    previous_values = {
        name: _avg(previous, key, transform) for name, (key, transform) in keys.items()
    }
    delta = {
        name: _delta(current_values[name], previous_values[name]) for name in keys
    }

    readiness_rows = [
        row for row in current if isinstance(row.get("readiness_score"), (int, float))
    ]
    best = max(readiness_rows, key=lambda row: float(row["readiness_score"]), default=None)
    worst = min(readiness_rows, key=lambda row: float(row["readiness_score"]), default=None)
    debt, _, _ = sleep_debt(rows, days=days)

    tag_counts: dict[str, int] = {}
    since = current_start.isoformat()
    for values in tags_by_day(store, since=since).values():
        for tag in values:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    top_tags = sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))[:5]
    experiments = len(
        [
            document
            for document in store.documents_for("experiment")
            if document.get("status") == "active"
        ]
    )

    return WeeklyStats(
        days=days,
        current_start=current_start.isoformat(),
        current_end=current_end.isoformat(),
        previous_start=previous_start.isoformat(),
        previous_end=previous_end.isoformat(),
        current=current_values,
        previous=previous_values,
        delta=delta,
        sleep_debt=round(debt, 1),
        best_day=str(best["day"]) if best else None,
        best_score=float(best["readiness_score"]) if best else None,
        worst_day=str(worst["day"]) if worst else None,
        worst_score=float(worst["readiness_score"]) if worst else None,
        tags=top_tags,
        experiments=experiments,
    )


def _num(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return text


def _delta_text(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "—"
    sign = "+" if value > 0 else ""
    return f"{sign}{_num(value, 1)}{suffix}"


def _format_day(value: str | None) -> str:
    return format_date_label(parse_date(value)) if value else "—"


def weekly_prompt(stats: WeeklyStats, radar_summary: str, plan: str) -> str:
    data = {
        "дней": stats.days,
        "сейчас": stats.current,
        "раньше": stats.previous,
        "разница": stats.delta,
        "сон-долг": stats.sleep_debt,
        "радар": radar_summary,
        "план": plan,
    }
    return (
        "Ты — Oura Copilot. Напиши недельный обзор по-русски, 150–220 слов. "
        "Опирайся только на данные ниже, не выдумывай события и не ставь диагнозы. "
        "Скажи, что улучшилось, что просело, и один конкретный фокус на следующую "
        "неделю. Без заголовков и списков, только связный текст.\n\n"
        f"Данные:\n{json.dumps(data, ensure_ascii=False, indent=2)}\n"
    )


def weekly_markdown(
    store: Store,
    days: int = 7,
    use_llm: bool = False,
    llm_runner: Callable[[str], str | None] | None = None,
) -> str:
    stats = build_weekly(store, days=days)
    radar_result = radar(store, days=21)
    plan = build_plan(store)
    current = stats.current
    previous = stats.previous
    delta = stats.delta

    lines = [
        f"# 📊 Неделя · {stats.days} дней",
        f"**{format_date_label(parse_date(stats.current_start))} — "
        f"{format_date_label(parse_date(stats.current_end))}**",
        "",
        "| Метрика | Сейчас | Было | Δ |",
        "|:--|--:|--:|--:|",
        f"| Readiness | **{_num(current['readiness'], 0)}** | "
        f"{_num(previous['readiness'], 0)} | {_delta_text(delta['readiness'])} |",
        f"| Сон-балл | **{_num(current['sleep_score'], 0)}** | "
        f"{_num(previous['sleep_score'], 0)} | {_delta_text(delta['sleep_score'])} |",
        f"| Сон, ч | **{_num(current['sleep_hours'])}** | "
        f"{_num(previous['sleep_hours'])} | {_delta_text(delta['sleep_hours'], ' ч')} |",
        f"| HRV | {_num(current['hrv'], 0)} мс | {_num(previous['hrv'], 0)} мс | "
        f"{_delta_text(delta['hrv'], ' мс')} |",
        f"| Шаги | {_num(current['steps'], 0)} | {_num(previous['steps'], 0)} | "
        f"{_delta_text(delta['steps'], '')} |",
        "",
        "### 🏆 Дни",
        f"- Лучший: **{_format_day(stats.best_day)}** — "
        f"readiness **{_num(stats.best_score, 0)}**",
        f"- Слабый: **{_format_day(stats.worst_day)}** — "
        f"readiness **{_num(stats.worst_score, 0)}**",
        f"- Сон-долг: **{stats.sleep_debt:.1f} ч**",
        "",
        "### 🧭 Фокус на следующую неделю",
        f"- **{plan.training}** · отбой **{plan.bedtime}** · подъём **{plan.wake}**",
        f"- {plan.workout}",
        "",
        "### 📡 Радар",
        f"**{radar_result.summary}**",
    ]
    if stats.tags:
        lines += [
            "",
            "### 🏷 Теги",
            " · ".join(f"#{name} ×{count}" for name, count in stats.tags),
        ]
    if stats.experiments:
        lines += ["", f"Активных экспериментов: **{stats.experiments}**."]

    if use_llm:
        runner = llm_runner or (
            lambda value: run_llm(value, timeout=120, title="Oura weekly")
        )
        try:
            narrative = runner(weekly_prompt(stats, radar_result.summary, plan.workout))
        except Exception:
            narrative = None
        if narrative:
            lines += ["", "### 🧠 Разбор", narrative.strip()]

    lines += ["", "_Oura Copilot · локальные данные · не медицинская рекомендация._"]
    return "\n".join(lines)
