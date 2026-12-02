from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import timedelta
from statistics import mean
from .db import Store
from .report import build_daily_rows
from .tags import tags_by_day
from .util import (
    format_date_label,
    format_date_long,
    local_today,
    minutes_from_midnight,
    parse_date,
)


@dataclass
class WrappedStats:
    days: int
    first_day: str
    last_day: str
    avg_readiness: float | None
    avg_sleep_score: float | None
    avg_sleep_hours: float | None
    avg_hrv: float | None
    total_steps: int
    avg_steps: int | None
    best_day: str | None
    best_score: float | None
    worst_day: str | None
    worst_score: float | None
    late_bedtime: str | None
    late_day: str | None
    sleep_debt: float
    tags: list[tuple[str, int]]
    experiments: int
    series: list[tuple[str, float | None]]


def _average(values: list[float]) -> float | None:
    return mean(values) if values else None


def _fmt(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    text = f"{value:.{digits}f}"
    return text.rstrip("0").rstrip(".")


def _bedtime(value: str | None) -> float | None:
    minutes = minutes_from_midnight(value)
    if minutes is None:
        return None
    if minutes < 12 * 60:
        minutes += 24 * 60
    return minutes


def build_wrapped(store: Store, days: int = 30) -> WrappedStats:
    days = max(7, min(365, days))
    rows = build_daily_rows(store, days)
    since = (local_today() - timedelta(days=days - 1)).isoformat()
    health = {
        str(document["day"]): document
        for document in store.documents_for("health_daily", since=since)
        if document.get("day")
    }

    readiness_rows = [
        row for row in rows if isinstance(row.get("readiness_score"), (int, float))
    ]
    sleep_rows = [
        row for row in rows if isinstance(row.get("sleep_duration"), (int, float))
    ]
    hrv_values = [
        float(row["hrv"]) for row in rows if isinstance(row.get("hrv"), (int, float))
    ]
    scores = [float(row["readiness_score"]) for row in readiness_rows]
    best = max(readiness_rows, key=lambda row: float(row["readiness_score"]), default=None)
    worst = min(readiness_rows, key=lambda row: float(row["readiness_score"]), default=None)

    step_values: list[int] = []
    for row in rows:
        value = row.get("steps")
        if not isinstance(value, (int, float)):
            value = (health.get(str(row["day"])) or {}).get("steps")
        if isinstance(value, (int, float)):
            step_values.append(int(value))

    durations = [float(row["sleep_duration"]) / 3600 for row in sleep_rows]
    debt = sum(max(0.0, 8.0 - hours) for hours in durations)

    bedtimes = [
        (str(row["day"]), _bedtime(row.get("bedtime_start")))
        for row in rows
        if _bedtime(row.get("bedtime_start")) is not None
    ]
    late_day, late_minutes = (None, None)
    if bedtimes:
        late_day, late_minutes = max(bedtimes, key=lambda item: item[1] or 0)

    tag_counts: dict[str, int] = {}
    for values in tags_by_day(store, since=since).values():
        for tag in values:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    top_tags = sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))[:6]

    return WrappedStats(
        days=days,
        first_day=str(rows[0]["day"]) if rows else since,
        last_day=str(rows[-1]["day"]) if rows else local_today().isoformat(),
        avg_readiness=round(_average(scores), 1) if scores else None,
        avg_sleep_score=round(
            _average(
                [
                    float(row["sleep_score"])
                    for row in rows
                    if isinstance(row.get("sleep_score"), (int, float))
                ]
            )
            or 0,
            1,
        )
        if any(isinstance(row.get("sleep_score"), (int, float)) for row in rows)
        else None,
        avg_sleep_hours=round(_average(durations), 1) if durations else None,
        avg_hrv=round(_average(hrv_values), 1) if hrv_values else None,
        total_steps=sum(step_values),
        avg_steps=round(_average([float(value) for value in step_values]))
        if step_values
        else None,
        best_day=str(best["day"]) if best else None,
        best_score=float(best["readiness_score"]) if best else None,
        worst_day=str(worst["day"]) if worst else None,
        worst_score=float(worst["readiness_score"]) if worst else None,
        late_bedtime=(
            f"{int(late_minutes) // 60 % 24:02d}:{int(late_minutes) % 60:02d}"
            if late_minutes is not None
            else None
        ),
        late_day=late_day,
        sleep_debt=round(debt, 1),
        tags=top_tags,
        experiments=len(
            [
                document
                for document in store.documents_for("experiment")
                if document.get("status") == "active"
            ]
        ),
        series=[
            (str(row["day"]), row.get("readiness_score"))
            for row in rows[-14:]
        ],
    )


def _format_day(value: str | None) -> str:
    return format_date_label(parse_date(value)) if value else "—"


def wrapped_markdown(stats: WrappedStats) -> str:
    lines = [
        "# ✨ Oura Wrapped",
        f"**{stats.days} дней · {format_date_long(parse_date(stats.first_day))} — "
        f"{format_date_long(parse_date(stats.last_day))}**",
        "",
        "| Метрика | Итог |",
        "|:--|--:|",
        f"| Средний readiness | **{_fmt(stats.avg_readiness)}** |",
        f"| Средний сон | **{_fmt(stats.avg_sleep_hours)} ч** |",
        f"| Средний HRV | {_fmt(stats.avg_hrv)} мс |",
        f"| Шаги | {stats.total_steps:,} |".replace(",", " "),
        f"| Сон-долг | {stats.sleep_debt:.1f} ч |",
        "",
        "### 🏆 Суперлативы",
        f"- Лучший день: **{_format_day(stats.best_day)}** — readiness "
        f"**{_fmt(stats.best_score)}**",
        f"- Самый тяжёлый: **{_format_day(stats.worst_day)}** — readiness "
        f"**{_fmt(stats.worst_score)}**",
        f"- Самый поздний отбой: **{stats.late_bedtime or '—'}**"
        + (f" ({_format_day(stats.late_day)})" if stats.late_day else ""),
    ]
    if stats.tags:
        lines += [
            "",
            "### 🏷 Теги",
            " · ".join(f"#{name} ×{count}" for name, count in stats.tags),
        ]
    if stats.experiments:
        lines += ["", f"Активных экспериментов: **{stats.experiments}**."]
    lines += ["", "_Oura Copilot · локальные данные · не медицинская рекомендация._"]
    return "\n".join(lines)


_WRAPPED_TEMPLATE = """<style>
body{margin:0;padding:18px 18px 16px;font:13px/1.35 system-ui,sans-serif;color:#eef4ff;background:linear-gradient(145deg,#0b1020,#17123a 55%,#072a26)}
.eyebrow{font:700 10px system-ui;letter-spacing:.24em;color:#5eead4}
.period{font-size:11px;color:#93a4bd;margin-top:6px}
.hero{display:flex;align-items:flex-end;gap:12px;margin-top:14px}
.hero b{font:700 64px/.9 system-ui;letter-spacing:-.08em}
.hero span{font-size:11px;color:#93a4bd;padding-bottom:7px}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:15px}
.cell{background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.08);border-radius:11px;padding:9px}
.cell b{display:block;font-size:19px;letter-spacing:-.03em}
.cell span{display:block;font-size:9px;color:#93a4bd;margin-top:4px}
.bars{display:flex;align-items:flex-end;gap:4px;height:64px;margin-top:15px}
.bar{flex:1;display:flex;flex-direction:column;justify-content:flex-end;height:100%}
.bar i{display:block;width:100%;border-radius:4px 4px 2px 2px;background:linear-gradient(180deg,#5eead4,#7c3aed);min-height:3px}
.super{margin-top:14px;padding-top:12px;border-top:1px solid rgba(255,255,255,.1);font-size:11px;line-height:1.6;color:#c9d6e8}
.super b{color:#fff}
.tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:11px}
.tag{font-size:9px;color:#c9d6e8;background:rgba(255,255,255,.07);border-radius:999px;padding:4px 7px}
.footer{margin-top:13px;font-size:9px;color:#6f8099;letter-spacing:.08em}
</style>
<div class=eyebrow>OURA WRAPPED</div>
<div class=period>__PERIOD__</div>
<div class=hero><b>__READINESS__</b><span>средний readiness</span></div>
<div class=grid><div class=cell><b>__SLEEP__ ч</b><span>средний сон</span></div><div class=cell><b>__HRV__ мс</b><span>HRV</span></div><div class=cell><b>__STEPS__</b><span>шагов всего</span></div></div>
<div class=bars>__BARS__</div>
<div class=super>🏆 <b>__BEST__</b> · readiness __BEST_SCORE__<br>🛏 поздний отбой <b>__LATE__</b><br>💤 сон-долг <b>__DEBT__ ч</b></div>
<div class=tags>__TAGS__</div>
<div class=footer>LOCAL DATA · NO CLOUD</div>"""


def wrapped_html(stats: WrappedStats) -> str:
    period = (
        f"{stats.days} дней · {format_date_label(parse_date(stats.first_day))} — "
        f"{format_date_label(parse_date(stats.last_day))}"
    )
    bars = "".join(
        f'<div class=bar><i style="height:{max(4, min(100, float(score)) if isinstance(score, (int, float)) else 4)}%"></i></div>'
        for _, score in stats.series
    )
    tags = "".join(
        f'<span class=tag>#{html.escape(name)} ×{count}</span>'
        for name, count in stats.tags
    ) or '<span class=tag>без тегов</span>'
    replacements = {
        "__PERIOD__": html.escape(period),
        "__READINESS__": _fmt(stats.avg_readiness),
        "__SLEEP__": _fmt(stats.avg_sleep_hours),
        "__HRV__": _fmt(stats.avg_hrv),
        "__STEPS__": f"{stats.total_steps:,}".replace(",", " "),
        "__BARS__": bars,
        "__BEST__": html.escape(_format_day(stats.best_day)),
        "__BEST_SCORE__": _fmt(stats.best_score),
        "__LATE__": html.escape(stats.late_bedtime or "—"),
        "__DEBT__": f"{stats.sleep_debt:.1f}",
        "__TAGS__": tags,
    }
    html_text = _WRAPPED_TEMPLATE
    for key, value in replacements.items():
        html_text = html_text.replace(key, str(value))
    return html_text


def wrapped_caption(stats: WrappedStats) -> str:
    return (
        f"Oura Wrapped · {stats.days} дней · readiness "
        f"{_fmt(stats.avg_readiness)} · "
        f"сон {_fmt(stats.avg_sleep_hours)} ч"
    )
