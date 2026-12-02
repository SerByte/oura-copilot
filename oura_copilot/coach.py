from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

from .circadian import build_circadian
from .db import Store
from .insights import project, radar, sleep_debt
from .report import build_daily_rows
from .util import format_date_long, local_today, parse_date


STATUS_LABELS = {
    "green": "🟢 зелёный",
    "amber": "🟡 умеренный",
    "red": "🔴 восстановление",
    "unknown": "⚪ мало данных",
}

TRAINING = {
    "green": ("Силовая или интервалы", "30–45 мин, можно работать с весом или темпом."),
    "amber": ("Зона 2", "30–40 мин ровного кардио, без рекордов и тяжёлых подходов."),
    "red": ("Восстановление", "Прогулка 20–30 мин, растяжка, дыхание. Тяжёлое — мимо."),
    "unknown": ("Наблюдение", "Лёгкая прогулка 20–30 мин, пока не набралось данных."),
}


@dataclass
class CoachPlan:
    day: str
    status: str
    readiness: float | None
    sleep_score: float | None
    sleep_hours: float | None
    sleep_debt: float
    hrv: float | None
    hrv_z: float | None
    load_ratio: float | None
    load_source: str
    training: str
    workout: str
    bedtime: str
    wake: str
    focus: str
    reasons: list[str] = field(default_factory=list)
    caffeine_cutoff: str | None = None
    light_window: str | None = None
    midpoint: str | None = None
    regularity_min: float | None = None
    social_jetlag_min: float | None = None
    sick: bool = False


def _avg(values: list[float]) -> float | None:
    return mean(values) if values else None


def _load_ratio(rows: list[dict[str, Any]]) -> tuple[float | None, str]:
    for key, label in (("steps", "шаги"), ("activity_score", "activity")):
        recent = [
            float(row[key])
            for row in rows[-7:]
            if isinstance(row.get(key), (int, float))
        ]
        baseline = [
            float(row[key])
            for row in rows[-28:-7]
            if isinstance(row.get(key), (int, float))
        ]
        if len(recent) >= 3 and len(baseline) >= 7:
            base = mean(baseline)
            if base > 0:
                return mean(recent) / base, label
    return None, "—"


def _adjust_time(value: str, minutes: int) -> str:
    try:
        hour_text, minute_text = value.split(":", 1)
        total = int(hour_text) * 60 + int(minute_text) + minutes
    except (AttributeError, ValueError):
        return value
    total %= 24 * 60
    return f"{total // 60:02d}:{total % 60:02d}"


def _hrv_signal(store: Store) -> tuple[float | None, float | None]:
    result = radar(store, days=21)
    for signal in result.signals:
        if signal.key == "hrv":
            return signal.value, signal.z
    return None, None


def build_plan(store: Store, day: str | None = None, sick: bool = False) -> CoachPlan:
    rows = build_daily_rows(store, 28)
    if day:
        rows = [row for row in rows if str(row.get("day")) <= day]
    current = next(
        (
            row
            for row in reversed(rows)
            if row.get("readiness_score") is not None
            or row.get("sleep_duration") is not None
        ),
        None,
    )
    target = day or str((current or {}).get("day") or local_today().isoformat())
    if current is None:
        fallback = project(store)
        circadian = build_circadian(store, rows=rows, bedtime=fallback.bedtime, wake=fallback.wake)
        return CoachPlan(
            day=target,
            status="unknown",
            readiness=None,
            sleep_score=None,
            sleep_hours=None,
            sleep_debt=0.0,
            hrv=None,
            hrv_z=None,
            load_ratio=None,
            load_source="—",
            training=TRAINING["unknown"][0],
            workout=TRAINING["unknown"][1],
            bedtime=fallback.bedtime,
            wake=fallback.wake,
            focus="набрать данные",
            reasons=["Нет дневных данных Oura. Запусти sync и проверь кольцо."],
            caffeine_cutoff=circadian.caffeine_cutoff,
            light_window=circadian.light_window,
            midpoint=circadian.midpoint,
            regularity_min=circadian.regularity_min,
            social_jetlag_min=circadian.social_jetlag_min,
            sick=sick,
        )

    readiness = current.get("readiness_score")
    sleep_score = current.get("sleep_score")
    duration = current.get("sleep_duration")
    sleep_hours = float(duration) / 3600 if isinstance(duration, (int, float)) else None
    debt, debt_days, _ = sleep_debt(rows, days=14)
    hrv, hrv_z = _hrv_signal(store)
    load_ratio, load_source = _load_ratio(rows)

    status = "green"
    reasons: list[str] = []
    if isinstance(readiness, (int, float)) and readiness < 60:
        status = "red"
        reasons.append(f"Readiness {readiness:.0f} — ниже 60.")
    elif isinstance(readiness, (int, float)) and readiness < 75:
        status = "amber"
        reasons.append(f"Readiness {readiness:.0f} — средний, без рекордов.")
    if debt >= 5:
        status = "red"
        reasons.append(f"Сон-долг {debt:.1f} ч за {debt_days} дн. — критично.")
    elif debt >= 2.5:
        status = "amber" if status != "red" else status
        reasons.append(f"Сон-долг {debt:.1f} ч — стоит добрать.")
    if hrv_z is not None and hrv_z <= -1.5:
        status = "red"
        reasons.append(f"HRV на {abs(hrv_z):.1f}σ ниже личной базы.")
    elif hrv_z is not None and hrv_z <= -0.8:
        status = "amber" if status != "red" else status
        reasons.append(f"HRV на {abs(hrv_z):.1f}σ ниже базы — нервная система просит паузу.")
    if load_ratio is not None and load_ratio > 1.45:
        status = "amber" if status != "red" else status
        reasons.append(f"Нагрузка по {load_source} в {load_ratio:.1f}× выше обычной.")
    if not reasons:
        reasons.append("Readiness, сон и HRV в личной норме — можно работать.")

    if sleep_hours is not None and sleep_hours < 6:
        status = "red"
        reasons.append(f"Сон {sleep_hours:.1f} ч — меньше 6 часов.")

    forecast = project(store)
    bedtime = forecast.bedtime
    if debt >= 5:
        bedtime = _adjust_time(bedtime, -60)
    elif debt >= 2:
        bedtime = _adjust_time(bedtime, -30)

    if sick:
        status = "red"
        training = "Полный отдых"
        workout = (
            "Не тренируйся. Вода, еда, сон. При температуре, одышке или "
            "ухудшении — к врачу."
        )
        focus = "выздоровление"
        reasons = [
            "Включён режим sick day: нагрузка отменена.",
            "Приоритет — сон, вода и еда. Тренировки не вернут readiness.",
        ] + [reason for reason in reasons if "в личной норме" not in reason]
        bedtime = _adjust_time(bedtime, -60)
    else:
        training, workout = TRAINING[status]

    circadian = build_circadian(store, rows=rows, bedtime=bedtime, wake=forecast.wake)

    if status == "red" and not sick:
        focus = "восстановление"
    elif debt >= 2.5:
        focus = "закрыть сон-долг"
    elif hrv_z is not None and hrv_z < -0.8:
        focus = "не грузить нервную систему"
    elif load_ratio is not None and load_ratio > 1.45:
        focus = "снять нагрузку"
    else:
        focus = "держать ритм"
    if sick:
        focus = "выздоровление"

    return CoachPlan(
        day=target,
        status=status,
        readiness=readiness,
        sleep_score=sleep_score,
        sleep_hours=round(sleep_hours, 2) if sleep_hours is not None else None,
        sleep_debt=round(debt, 1),
        hrv=hrv,
        hrv_z=round(hrv_z, 2) if hrv_z is not None else None,
        load_ratio=round(load_ratio, 2) if load_ratio is not None else None,
        load_source=load_source,
        training=training,
        workout=workout,
        bedtime=bedtime,
        wake=forecast.wake,
        focus=focus,
        reasons=reasons,
        caffeine_cutoff=circadian.caffeine_cutoff,
        light_window=circadian.light_window,
        midpoint=circadian.midpoint,
        regularity_min=circadian.regularity_min,
        social_jetlag_min=circadian.social_jetlag_min,
        sick=sick,
    )


def coach_markdown(plan: CoachPlan) -> str:
    lines = [
        f"# 🧭 План на {format_date_long(parse_date(plan.day))}",
        f"**{STATUS_LABELS.get(plan.status, plan.status)}** · фокус: **{plan.focus}**",
        "",
        "| Метрика | Сейчас |",
        "|:--|--:|",
        f"| Readiness | **{plan.readiness if plan.readiness is not None else '—'}** |",
        f"| Сон | {plan.sleep_hours:.1f} ч |" if plan.sleep_hours is not None else "| Сон | — |",
        f"| HRV | {plan.hrv if plan.hrv is not None else '—'} мс |",
        f"| Сон-долг | {plan.sleep_debt:.1f} ч |",
        f"| Нагрузка | {plan.load_ratio:.2f}× |" if plan.load_ratio is not None else "| Нагрузка | — |",
        "",
        f"### 🏃 {plan.training}",
        plan.workout,
        "",
        "### 🛏 Сон",
        f"Отбой **{plan.bedtime}** · подъём **{plan.wake}**",
    ]
    circadian = []
    if plan.caffeine_cutoff:
        circadian.append(f"Кофе — до **{plan.caffeine_cutoff}**")
    if plan.light_window:
        circadian.append(f"Свет — **{plan.light_window}**")
    if plan.regularity_min is not None:
        circadian.append(f"Регулярность — ±{plan.regularity_min:.0f} мин")
    if plan.social_jetlag_min is not None:
        circadian.append(f"Social jetlag — {plan.social_jetlag_min:.0f} мин")
    if circadian:
        lines += ["", "### ☀️ Циркадный ритм"] + [f"- {item}" for item in circadian]
    lines += ["", "### Почему"]
    lines += [f"- {reason}" for reason in plan.reasons]
    lines += ["", "_Прозрачная эвристика, не медицинская рекомендация._"]
    return "\n".join(lines)


def _ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _ics_time(day: str, clock: str, minutes: int = 0) -> str:
    date = parse_date(day)
    hour, minute = (int(part) for part in clock.split(":", 1))
    moment = datetime.combine(date, time(hour, minute)) + timedelta(minutes=minutes)
    return moment.strftime("%Y%m%dT%H%M%S")


def coach_ics(plan: CoachPlan) -> str:
    start = _ics_time(plan.day, "18:00")
    end = _ics_time(plan.day, "18:00", 45 if plan.status != "red" else 30)
    bedtime_start = _ics_time(plan.day, plan.bedtime)
    bedtime_end = _ics_time(plan.day, plan.bedtime, 20)
    summary = f"Oura: {plan.training}"
    events = []
    if not plan.sick:
        events.append(
            "\r\n".join(
                [
                    "BEGIN:VEVENT",
                    f"UID:oura-training-{plan.day}@oura-copilot",
                    f"DTSTAMP:{datetime.now().strftime('%Y%m%dT%H%M%S')}",
                    f"DTSTART:{start}",
                    f"DTEND:{end}",
                    f"SUMMARY:{_ics_escape(summary)}",
                    f"DESCRIPTION:{_ics_escape(plan.workout)}",
                    "END:VEVENT",
                ]
            )
        )
    events.append(
        "\r\n".join(
            [
                "BEGIN:VEVENT",
                f"UID:oura-bedtime-{plan.day}@oura-copilot",
                f"DTSTAMP:{datetime.now().strftime('%Y%m%dT%H%M%S')}",
                f"DTSTART:{bedtime_start}",
                f"DTEND:{bedtime_end}",
                "SUMMARY:Oura: ритуал сна",
                f"DESCRIPTION:{_ics_escape('Отбой в ' + plan.bedtime + '. Телефон в сторону, свет тёплый.')}",
                "END:VEVENT",
            ]
        )
    )
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Oura Copilot//RU",
            "CALSCALE:GREGORIAN",
            *events,
            "END:VCALENDAR",
            "",
        ]
    )


def save_ics(plan: CoachPlan, path: str | Path | None = None) -> Path:
    target = (
        Path(path).expanduser()
        if path
        else Path.home() / "Downloads" / f"oura-plan-{plan.day}.ics"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(coach_ics(plan), encoding="utf-8")
    return target


def plan_json(plan: CoachPlan) -> str:
    return json.dumps(asdict(plan), ensure_ascii=False, indent=2)
