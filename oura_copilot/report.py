from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Iterable

from .battery import battery_forecast
from .db import Store
from .health import day_line as health_day_line
from .i18n import get_language
from .store import auth_summary
from .util import (
    date_range,
    deep_get,
    format_clock,
    format_date_label,
    format_date_long,
    format_duration,
    format_number,
    format_score,
    format_temp,
    local_today,
    mean,
    minutes_from_midnight,
    parse_date,
    parse_iso_datetime,
    pearson,
    sparkline,
    stdev,
)


# ----------------------------------------------------------------------
# Data helpers
# ----------------------------------------------------------------------


def _first(documents: Iterable[dict[str, Any]]) -> dict[str, Any]:
    for document in documents:
        return document
    return {}


def _best_sleep(documents: Iterable[dict[str, Any]]) -> dict[str, Any]:
    documents = [document for document in documents if isinstance(document, dict)]
    if not documents:
        return {}
    return max(documents, key=lambda item: item.get("total_sleep_duration") or 0)


def _sleep_by_day(store: Store, since: str) -> dict[str, dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    for document in store.documents_for("sleep", since):
        day = document.get("day")
        if not day:
            continue
        current = best.get(str(day))
        if current is None or (
            document.get("total_sleep_duration") or 0
        ) > (current.get("total_sleep_duration") or 0):
            best[str(day)] = document
    return best


def _nested_average(document: dict[str, Any], path: str) -> float | None:
    value = deep_get(document, path)
    return float(value) if isinstance(value, (int, float)) else None


def _temperature(document: dict[str, Any]) -> float | None:
    value = document.get("temperature_deviation")
    return float(value) if isinstance(value, (int, float)) else None


def _spo2(document: dict[str, Any]) -> float | None:
    return _nested_average(document, "spo2_percentage.average")


def _sleep_time_window(document: dict[str, Any]) -> str | None:
    window = document.get("optimal_bedtime")
    if not isinstance(window, dict):
        return None
    start = window.get("start_offset")
    end = window.get("end_offset")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        return None
    return f"{format_clock(start)}–{format_clock(end)}"


def _sleep_time_recommendation(value: Any) -> str | None:
    if not value:
        return None
    labels = {
        "improve_efficiency": "улучшить эффективность",
        "earlier_bedtime": "раньше ложиться",
        "later_bedtime": "позже ложиться",
        "earlier_wake_up_time": "раньше вставать",
        "later_wake_up_time": "позже вставать",
        "follow_optimal_bedtime": "ложиться в оптимальное окно",
    }
    return labels.get(str(value), str(value))


def build_daily_rows(store: Store, days: int) -> list[dict[str, Any]]:
    today = local_today()
    since = (today - timedelta(days=max(1, days) - 1)).isoformat()
    sleep_scores = store.series("daily_sleep", since)
    readiness = store.series("daily_readiness", since)
    activity = store.series("daily_activity", since)
    stress = store.series("daily_stress", since)
    spo2 = store.series("daily_spo2", since)
    sleep_periods = _sleep_by_day(store, since)

    rows: list[dict[str, Any]] = []
    for day in date_range(today, days):
        key = day.isoformat()
        sleep_document = sleep_scores.get(key, {})
        readiness_document = readiness.get(key, {})
        activity_document = activity.get(key, {})
        sleep_period = sleep_periods.get(key, {})
        stress_document = stress.get(key, {})
        spo2_document = spo2.get(key, {})
        rows.append(
            {
                "day": key,
                "sleep_score": sleep_document.get("score"),
                "readiness_score": readiness_document.get("score"),
                "activity_score": activity_document.get("score"),
                "temperature_deviation": readiness_document.get("temperature_deviation"),
                "steps": activity_document.get("steps"),
                "active_calories": activity_document.get("active_calories"),
                "sleep_duration": sleep_period.get("total_sleep_duration"),
                "deep_sleep": sleep_period.get("deep_sleep_duration"),
                "rem_sleep": sleep_period.get("rem_sleep_duration"),
                "efficiency": sleep_period.get("efficiency"),
                "latency": sleep_period.get("latency"),
                "hrv": sleep_period.get("average_hrv"),
                "heart_rate": sleep_period.get("average_heart_rate"),
                "lowest_heart_rate": sleep_period.get("lowest_heart_rate"),
                "breath": sleep_period.get("average_breath"),
                "bedtime_start": sleep_period.get("bedtime_start"),
                "bedtime_end": sleep_period.get("bedtime_end"),
                "spo2": _spo2(spo2_document),
                "stress_high": stress_document.get("stress_high"),
                "recovery_high": stress_document.get("recovery_high"),
            }
        )
    return rows


def _row_has_data(row: dict[str, Any]) -> bool:
    return any(
        row.get(key) is not None
        for key in (
            "sleep_score",
            "readiness_score",
            "activity_score",
            "sleep_duration",
            "hrv",
            "steps",
        )
    )


def _avg(rows: Iterable[dict[str, Any]], key: str) -> float | None:
    return mean(row.get(key) for row in rows)


def _delta(current: float | None, previous: float | None) -> str:
    if current is None or previous is None:
        return "—"
    value = current - previous
    return f"{value:+.1f}" if abs(value) < 10 else f"{value:+.0f}"


def _sleep_hours(seconds: float | int | None) -> str:
    if seconds is None:
        return "—"
    return f"{seconds / 3600:.1f} ч"


def _duration_delta(
    current: float | None, previous: float | None
) -> str:
    if current is None or previous is None:
        return "—"
    return f"{(current - previous) / 3600:+.1f} ч"


def _bedtime_stats(rows: Iterable[dict[str, Any]]) -> tuple[float | None, float | None, int]:
    values: list[float] = []
    for row in rows:
        minutes = minutes_from_midnight(row.get("bedtime_start"))
        if minutes is None:
            continue
        if minutes < 12 * 60:
            minutes += 24 * 60
        values.append(minutes)
    if len(values) < 2:
        return (values[0] if values else None), None, len(values)
    return mean(values), stdev(values), len(values)


def _correlation(
    rows: Iterable[dict[str, Any]], x_key: str, y_key: str
) -> tuple[float | None, int]:
    pairs = [
        (row.get(x_key), row.get(y_key))
        for row in rows
        if row.get(x_key) is not None and row.get(y_key) is not None
    ]
    r = pearson([pair[0] for pair in pairs], [pair[1] for pair in pairs])
    return r, len(pairs)


def _correlation_label(value: float | None) -> str:
    if value is None:
        return "мало данных"
    magnitude = abs(value)
    if magnitude >= 0.6:
        return "заметная"
    if magnitude >= 0.3:
        return "умеренная"
    return "слабая"


# ----------------------------------------------------------------------
# Today
# ----------------------------------------------------------------------


def today_summary(store: Store, day: str | None = None) -> str:
    if day is None:
        day = store.latest_day() or local_today().isoformat()
    target = parse_date(day)

    sleep_document = _first(store.latest("daily_sleep", day))
    readiness_document = _first(store.latest("daily_readiness", day))
    activity_document = _first(store.latest("daily_activity", day))
    sleep_period = _best_sleep(store.latest("sleep", day))
    stress_document = _first(store.latest("daily_stress", day))
    spo2_document = _first(store.latest("daily_spo2", day))
    sleep_time_document = _first(store.latest("sleep_time", day)) or _first(
        store.latest("sleep_time")
    )
    battery_document = _first(store.latest("ring_battery_level"))
    health_document = _first(store.latest("health_daily", day))

    if not any(
        [sleep_document, readiness_document, activity_document, sleep_period]
    ):
        if health_document:
            return (
                f"**Apple Health — {format_date_long(target)}**\n\n"
                f"{health_day_line(health_document)}\n\n"
                "_Данные Apple Health. Не медицинская рекомендация._"
            )
        return (
            f"Нет данных за {format_date_long(target)}.\n"
            "Запусти `oura-copilot sync`, чтобы забрать данные из Oura."
        )

    lines: list[str] = [f"**Oura — {format_date_long(target)}**", ""]

    sleep_score = sleep_document.get("score")
    duration = sleep_period.get("total_sleep_duration")
    efficiency = sleep_period.get("efficiency")
    efficiency_text = (
        f"{format_score(efficiency)}%" if efficiency is not None else "—"
    )
    lines.append(
        f"Сон: **{format_score(sleep_score)}** · {format_duration(duration)} · "
        f"efficiency {efficiency_text}"
    )
    deep = sleep_period.get("deep_sleep_duration")
    rem = sleep_period.get("rem_sleep_duration")
    latency = sleep_period.get("latency")
    lines.append(
        f"Фазы: deep {format_duration(deep)} · REM {format_duration(rem)} · "
        f"latency {format_duration(latency)}"
    )
    bedtime_start = minutes_from_midnight(sleep_period.get("bedtime_start"))
    bedtime_end = minutes_from_midnight(sleep_period.get("bedtime_end"))
    if bedtime_start is not None and bedtime_end is not None:
        lines.append(
            f"Окно: {format_clock(bedtime_start * 60)} → {format_clock(bedtime_end * 60)}"
        )

    readiness_score = readiness_document.get("score")
    temperature = _temperature(readiness_document)
    hrv = sleep_period.get("average_hrv")
    pulse = sleep_period.get("lowest_heart_rate") or sleep_period.get("average_heart_rate")
    lines.append(
        f"Readiness: **{format_score(readiness_score)}** · "
        f"temp {format_temp(temperature)} · HRV {format_number(hrv)} мс · "
        f"пульс {format_number(pulse)}"
    )

    lines.append(
        f"Activity: **{format_score(activity_document.get('score'))}** · "
        f"{format_number(activity_document.get('steps'))} шагов · "
        f"{format_number(activity_document.get('active_calories'))} kcal"
    )

    stress_high = stress_document.get("stress_high")
    recovery_high = stress_document.get("recovery_high")
    if stress_high is not None or recovery_high is not None:
        lines.append(
            f"Stress: high {format_duration(stress_high)} · "
            f"recovery {format_duration(recovery_high)}"
        )

    spo2_value = _spo2(spo2_document)
    if spo2_value is not None:
        lines.append(f"SpO2: {spo2_value:.1f}%")

    window = _sleep_time_window(sleep_time_document)
    if window:
        recommendation = _sleep_time_recommendation(
            sleep_time_document.get("recommendation")
        )
        suffix = f" · {recommendation}" if recommendation else ""
        lines.append(f"Оптимальное окно сна: {window}{suffix}")

    if battery_document:
        battery_info = battery_forecast(store)
        lines.append(f"Батарея: {battery_info.summary}")

    if health_document:
        lines.append("")
        lines.append("**Apple Health**")
        lines.append(health_day_line(health_document))

    if day != local_today().isoformat():
        lines.append("")
        lines.append(f"_Последние доступные данные: {format_date_long(target)}._")

    lines.append("")
    lines.append("_Данные Oura. Не медицинская рекомендация._")
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Week
# ----------------------------------------------------------------------


def week_summary(store: Store, days: int = 7) -> str:
    days = max(1, days)
    rows = build_daily_rows(store, days)
    if not any(_row_has_data(row) for row in rows):
        return (
            "Нет данных за этот период.\n"
            "Запусти `oura-copilot sync`, чтобы забрать данные из Oura."
        )

    previous_rows = build_daily_rows(store, days * 2)[:days]
    header = (
        "| Дата | Сон | Readiness | Activity | HRV | Temp | Шаги | Сон, ч |\n"
        "|---|---:|---:|---:|---:|---:|---:|---:|"
    )
    table: list[str] = [header]
    for row in rows:
        day = parse_date(row["day"])
        table.append(
            "| "
            + " | ".join(
                [
                    format_date_label(day),
                    format_score(row.get("sleep_score")),
                    format_score(row.get("readiness_score")),
                    format_score(row.get("activity_score")),
                    format_number(row.get("hrv")),
                    format_temp(row.get("temperature_deviation")),
                    format_number(row.get("steps")),
                    _sleep_hours(row.get("sleep_duration")),
                ]
            )
            + " |"
        )

    sleep_avg = _avg(rows, "sleep_score")
    readiness_avg = _avg(rows, "readiness_score")
    activity_avg = _avg(rows, "activity_score")
    hrv_avg = _avg(rows, "hrv")
    steps_avg = _avg(rows, "steps")
    duration_avg = _avg(rows, "sleep_duration")
    table.append(
        "| **Среднее** | "
        + " | ".join(
            [
                format_score(sleep_avg),
                format_score(readiness_avg),
                format_score(activity_avg),
                format_number(hrv_avg),
                format_temp(_avg(rows, "temperature_deviation")),
                format_number(steps_avg),
                _sleep_hours(duration_avg),
            ]
        )
        + " |"
    )

    previous_sleep = _avg(previous_rows, "sleep_score")
    previous_readiness = _avg(previous_rows, "readiness_score")
    previous_hrv = _avg(previous_rows, "hrv")
    previous_steps = _avg(previous_rows, "steps")

    deltas = []
    if sleep_avg is not None and previous_sleep is not None:
        deltas.append(f"сон {sleep_avg - previous_sleep:+.0f}")
    if readiness_avg is not None and previous_readiness is not None:
        deltas.append(f"readiness {readiness_avg - previous_readiness:+.0f}")
    if hrv_avg is not None and previous_hrv is not None:
        deltas.append(f"HRV {hrv_avg - previous_hrv:+.1f} мс")
    if steps_avg is not None and previous_steps is not None:
        deltas.append(f"шаги {steps_avg - previous_steps:+.0f}")

    data_days = sum(1 for row in rows if _row_has_data(row))
    lines = [f"**Oura — последние {days} дней**", "", *table]
    if deltas:
        lines += ["", "Δ к предыдущему периоду: " + " · ".join(deltas)]
    if data_days < days:
        lines += ["", f"_Данных: {data_days} из {days} дней._"]
    lines += ["", "_Данные Oura. Не медицинская рекомендация._"]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------


def _workout_stats(store: Store, since: str) -> tuple[int, float, float, list[tuple[str, int]]]:
    documents = store.documents_for("workout", since)
    total_seconds = 0.0
    total_calories = 0.0
    activities: Counter[str] = Counter()
    for document in documents:
        start = parse_iso_datetime(document.get("start_datetime"))
        end = parse_iso_datetime(document.get("end_datetime"))
        if start and end:
            total_seconds += max(0.0, (end - start).total_seconds())
        calories = document.get("calories")
        if isinstance(calories, (int, float)):
            total_calories += float(calories)
        activity = document.get("activity")
        if activity:
            activities[str(activity)] += 1
    return len(documents), total_seconds, total_calories, activities.most_common(5)


def _tag_stats(store: Store, since: str) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    for document in store.documents_for("tag", since):
        tags = document.get("tags")
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str):
                    counts[tag] += 1
                elif isinstance(tag, dict):
                    name = tag.get("name") or tag.get("text")
                    if name:
                        counts[str(name)] += 1
    for document in store.documents_for("enhanced_tag", since):
        name = document.get("custom_name") or document.get("tag_type_code")
        if name:
            counts[str(name)] += 1
    return counts.most_common(10)


def _latest_document(store: Store, endpoint: str) -> dict[str, Any]:
    return _first(store.latest(endpoint))


def report_markdown(store: Store, days: int = 30) -> str:
    days = max(1, days)
    rows = build_daily_rows(store, days)
    if not any(_row_has_data(row) for row in rows):
        return (
            "Нет данных для отчёта.\n"
            "Запусти `oura-copilot sync --days 90`, чтобы забрать историю из Oura."
        )

    previous_rows = build_daily_rows(store, days * 2)[:days]
    today = local_today()
    start = today - timedelta(days=days - 1)
    since = start.isoformat()

    sleep_avg = _avg(rows, "sleep_score")
    readiness_avg = _avg(rows, "readiness_score")
    activity_avg = _avg(rows, "activity_score")
    hrv_avg = _avg(rows, "hrv")
    temp_avg = _avg(rows, "temperature_deviation")
    steps_avg = _avg(rows, "steps")
    duration_avg = _avg(rows, "sleep_duration")

    previous_sleep = _avg(previous_rows, "sleep_score")
    previous_readiness = _avg(previous_rows, "readiness_score")
    previous_hrv = _avg(previous_rows, "hrv")
    previous_steps = _avg(previous_rows, "steps")
    previous_duration = _avg(previous_rows, "sleep_duration")

    def range_text(key: str, formatter) -> str:
        values = [row.get(key) for row in rows if row.get(key) is not None]
        if not values:
            return "—"
        return f"{formatter(min(values))} … {formatter(max(values))}"

    data_days = sum(1 for row in rows if _row_has_data(row))
    enough_data = data_days >= 5

    lines: list[str] = [
        f"# Oura: отчёт за {days} дней",
        "",
        f"Период: {format_date_long(start)} — {format_date_long(today)}",
        "",
    ]
    if not enough_data:
        lines += [
            f"> Пока мало данных: {data_days} дн. Средние и корреляции станут "
            "полезнее после 5–7 дней ношения кольца.",
            "",
        ]
    lines += [
        "## Средние показатели",
        "",
        "| Метрика | Среднее | Мин … Макс | Пред. период | Δ |",
        "|---|---:|---:|---:|---:|",
        f"| Сон | {format_score(sleep_avg)} | {range_text('sleep_score', format_score)} | "
        f"{format_score(previous_sleep)} | {_delta(sleep_avg, previous_sleep)} |",
        f"| Readiness | {format_score(readiness_avg)} | {range_text('readiness_score', format_score)} | "
        f"{format_score(previous_readiness)} | {_delta(readiness_avg, previous_readiness)} |",
        f"| Activity | {format_score(activity_avg)} | {range_text('activity_score', format_score)} | "
        f"— | — |",
        f"| HRV | {format_number(hrv_avg)} мс | {range_text('hrv', format_number)} | "
        f"{format_number(previous_hrv)} мс | {_delta(hrv_avg, previous_hrv)} |",
        f"| Темп. отклонение | {format_temp(temp_avg)} | {range_text('temperature_deviation', format_temp)} | "
        f"— | — |",
        f"| Шаги | {format_number(steps_avg)} | {range_text('steps', format_number)} | "
        f"{format_number(previous_steps)} | {_delta(steps_avg, previous_steps)} |",
        f"| Сон, часов | {_sleep_hours(duration_avg)} | {range_text('sleep_duration', _sleep_hours)} | "
        f"{_sleep_hours(previous_duration)} | "
        f"{_duration_delta(duration_avg, previous_duration)} |",
        "",
        "## Сон",
        "",
    ]

    deep_avg = _avg(rows, "deep_sleep")
    rem_avg = _avg(rows, "rem_sleep")
    efficiency_avg = _avg(rows, "efficiency")
    latency_avg = _avg(rows, "latency")
    bedtime_avg, bedtime_sd, bedtime_n = _bedtime_stats(rows)
    lines += [
        f"- Средняя длительность: **{format_duration(duration_avg)}**",
        f"- Deep: {format_duration(deep_avg)} · REM: {format_duration(rem_avg)} · "
        f"Efficiency: {format_score(efficiency_avg)}% · Latency: {format_duration(latency_avg)}",
    ]
    if bedtime_avg is not None:
        lines.append(
            f"- Отход ко сну: в среднем **{format_clock((bedtime_avg % 1440) * 60)}**, "
            f"разброс ±{format_number(bedtime_sd)} мин (n={bedtime_n})"
        )
    lines.append("")

    readiness_documents = store.series("daily_readiness", since)
    contributor_paths = [
        ("HRV balance", "contributors.hrv_balance"),
        ("Resting HR", "contributors.resting_heart_rate"),
        ("Sleep balance", "contributors.sleep_balance"),
        ("Sleep regularity", "contributors.sleep_regularity"),
        ("Previous night", "contributors.previous_night"),
        ("Previous day activity", "contributors.previous_day_activity"),
        ("Activity balance", "contributors.activity_balance"),
        ("Body temperature", "contributors.body_temperature"),
        ("Recovery index", "contributors.recovery_index"),
    ]
    lines += ["## Readiness", ""]
    lines.append(f"- Средний readiness: **{format_score(readiness_avg)}**")
    temp_values = [row["temperature_deviation"] for row in rows if row.get("temperature_deviation") is not None]
    if temp_values:
        lines.append(
            f"- Температура: {format_temp(mean(temp_values))} "
            f"(макс {format_temp(max(temp_values))})"
        )
    contributor_values: list[str] = []
    for label, path in contributor_paths:
        values = [
            _nested_average(document, path)
            for document in readiness_documents.values()
            if _nested_average(document, path) is not None
        ]
        if values:
            contributor_values.append(f"{label} {mean(values):.0f}")
    if contributor_values:
        lines.append("- Contributors: " + " · ".join(contributor_values))
    lines.append("")

    workout_count, workout_seconds, workout_calories, top_activities = _workout_stats(store, since)
    lines += ["## Активность", ""]
    lines.append(
        f"- Шаги: **{format_number(steps_avg)}/день** · "
        f"активные калории: {format_number(_avg(rows, 'active_calories'))}/день"
    )
    if workout_count:
        lines.append(
            f"- Тренировки: **{workout_count}** · {format_duration(workout_seconds)} · "
            f"{format_number(workout_calories)} kcal"
        )
        if top_activities:
            lines.append(
                "- Топ: " + ", ".join(f"{name} ({count})" for name, count in top_activities)
            )
    else:
        lines.append("- Тренировки: нет данных")
    lines.append("")

    stress_documents = store.series("daily_stress", since)
    spo2_documents = store.series("daily_spo2", since)
    stress_high = mean(
        document.get("stress_high") for document in stress_documents.values()
    )
    recovery_high = mean(
        document.get("recovery_high") for document in stress_documents.values()
    )
    spo2_values = [
        _spo2(document) for document in spo2_documents.values() if _spo2(document) is not None
    ]
    bdi_values = [
        document.get("breathing_disturbance_index")
        for document in spo2_documents.values()
        if document.get("breathing_disturbance_index") is not None
    ]
    cardiovascular = _latest_document(store, "daily_cardiovascular_age")
    vo2 = _latest_document(store, "vo2_max")
    sleep_time = _latest_document(store, "sleep_time")
    window = _sleep_time_window(sleep_time)

    lines += ["## Восстановление", ""]
    if stress_high is not None or recovery_high is not None:
        lines.append(
            f"- Stress high: {format_duration(stress_high)}/день · "
            f"recovery: {format_duration(recovery_high)}/день"
        )
    if spo2_values:
        lines.append(f"- SpO2: {mean(spo2_values):.1f}%")
    if bdi_values:
        lines.append(f"- Breathing disturbance index: {mean(bdi_values):.1f}")
    if cardiovascular:
        age = cardiovascular.get("vascular_age")
        pwv = cardiovascular.get("pulse_wave_velocity")
        if age is not None or pwv is not None:
            parts = []
            if age is not None:
                parts.append(f"vascular age {age}")
            if pwv is not None:
                parts.append(f"PWV {pwv:.1f}")
            lines.append("- " + " · ".join(parts))
    if vo2:
        value = vo2.get("vo2_max")
        if value is not None:
            lines.append(f"- VO2 max: {value}")
    if window:
        recommendation = _sleep_time_recommendation(sleep_time.get("recommendation"))
        suffix = f" ({recommendation})" if recommendation else ""
        lines.append(f"- Оптимальное окно сна: **{window}**{suffix}")
    lines.append("")

    lines += ["## Корреляции", ""]
    correlations = [
        ("Сон ↔ Readiness", "sleep_score", "readiness_score"),
        ("Длительность сна ↔ Readiness", "sleep_duration", "readiness_score"),
        ("Шаги ↔ Readiness", "steps", "readiness_score"),
        ("HRV ↔ Readiness", "hrv", "readiness_score"),
        ("Темп. отклонение ↔ Readiness", "temperature_deviation", "readiness_score"),
        ("Activity ↔ Сон", "activity_score", "sleep_score"),
    ]
    lines += ["| Связь | r | n | Характер |", "|---|---:|---:|---|"]
    for label, x_key, y_key in correlations:
        value, count = _correlation(rows, x_key, y_key)
        r_text = f"{value:+.2f}" if value is not None else "—"
        lines.append(
            f"| {label} | {r_text} | {count} | {_correlation_label(value)} |"
        )
    lines += [
        "",
        "_Корреляция не доказывает причинность; это подсказка, что стоит проверить в эксперименте._",
        "",
    ]

    tags = _tag_stats(store, since)
    if tags:
        lines += ["## Теги", ""]
        lines += [f"- {name} — {count}" for name, count in tags]
        lines.append("")

    lines += ["## Наблюдения", ""]
    observations: list[str] = []
    if not enough_data:
        observations.append(
            f"Данных пока мало ({data_days} дн.) — выводы о трендах появятся "
            "после 5–7 дней ношения кольца."
        )
    if enough_data and sleep_avg is not None and previous_sleep is not None:
        difference = sleep_avg - previous_sleep
        if difference <= -5:
            observations.append(f"Сон просел на {abs(difference):.0f} пункта к предыдущему периоду.")
        elif difference >= 5:
            observations.append(f"Сон улучшился на {difference:.0f} пунктов к предыдущему периоду.")
    if readiness_avg is not None and readiness_avg < 70:
        observations.append("Средний readiness ниже 70 — стоит проверить нагрузку и восстановление.")
    if temp_values and max(temp_values) > 0.5:
        observations.append(
            f"Есть повышение температуры до {format_temp(max(temp_values))} — следи за самочувствием."
        )
    if enough_data and bedtime_sd is not None and bedtime_n >= 3 and bedtime_sd > 60:
        observations.append(
            f"Большой разброс отхода ко сну (±{format_number(bedtime_sd)} мин) — "
            "регулярность может влиять на сон."
        )
    if enough_data and steps_avg is not None and steps_avg < 5000:
        observations.append("В среднем меньше 5 000 шагов в день.")
    if enough_data and hrv_avg is not None and previous_hrv is not None and previous_hrv:
        change = (hrv_avg - previous_hrv) / previous_hrv
        if change <= -0.1:
            observations.append(f"HRV снизился на {abs(change) * 100:.0f}% к предыдущему периоду.")
    if enough_data and sleep_avg is not None and readiness_avg is not None:
        if sleep_avg >= 80 and readiness_avg >= 80:
            observations.append("Сон и readiness в хорошей форме — можно держать текущий режим.")
    if not observations:
        observations.append("Явных отклонений не видно.")
    lines += [f"- {observation}" for observation in observations]
    lines += [
        "",
        "---",
        "",
        "_Oura — wellness-устройство, а не медицинский прибор. Отчёт не заменяет консультацию врача._",
    ]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Trend, status, SQL
# ----------------------------------------------------------------------

METRICS: dict[str, tuple[str, str]] = {
    "sleep": ("Сон", "sleep_score"),
    "readiness": ("Readiness", "readiness_score"),
    "activity": ("Activity", "activity_score"),
    "hrv": ("HRV", "hrv"),
    "temp": ("Темп. отклонение", "temperature_deviation"),
    "steps": ("Шаги", "steps"),
    "duration": ("Длительность сна", "sleep_duration"),
}


def _metric_text(metric: str, value: float | None) -> str:
    if value is None:
        return "—"
    if metric == "temp":
        return format_temp(value)
    if metric == "duration":
        return _sleep_hours(value)
    if metric in {"steps"}:
        return format_number(value)
    if metric == "hrv":
        return f"{format_number(value)} мс"
    return format_score(value)


def trend(store: Store, metric: str, days: int = 30) -> str:
    if metric not in METRICS:
        raise ValueError(f"Неизвестная метрика: {metric}. Доступно: {', '.join(METRICS)}")
    label, key = METRICS[metric]
    rows = build_daily_rows(store, days)
    values = [row.get(key) for row in rows]
    present = [value for value in values if value is not None]
    if not present:
        return f"Нет данных по метрике «{label}» за {days} дней."
    chart = sparkline(present, width=60)
    average = mean(present)
    last = present[-1]
    first = present[0]
    change = last - first
    lines = [
        f"**{label} — {days} дней**",
        "",
        chart,
        "",
        f"Мин {_metric_text(metric, min(present))} · "
        f"Среднее {_metric_text(metric, average)} · "
        f"Макс {_metric_text(metric, max(present))} · "
        f"Последнее {_metric_text(metric, last)}",
    ]
    if metric == "duration":
        lines.append(f"Δ первое → последнее: {change / 3600:+.1f} ч")
    elif metric == "temp":
        lines.append(f"Δ первое → последнее: {change:+.2f} °C")
    else:
        lines.append(f"Δ первое → последнее: {change:+.1f}")
    return "\n".join(lines)


def status(store: Store) -> str:
    summary = auth_summary()
    stats = store.stats()
    lines = ["**Oura Copilot**", ""]
    if summary["present"]:
        expires_at = summary.get("expires_at")
        if expires_at:
            date_format = (
                "%Y-%m-%d %H:%M" if get_language() == "en" else "%d.%m.%Y %H:%M"
            )
            expiry = (
                datetime.fromtimestamp(expires_at)
                .astimezone()
                .strftime(date_format)
            )
        else:
            expiry = "неизвестно"
        state = (
            "истёк — запусти `oura-copilot auth`"
            if summary["expired"]
            else f"действует до {expiry}"
        )
        lines.append(f"Токен: есть ({state})")
        lines.append(f"Хранилище: {summary['storage']}")
    else:
        lines.append("Токен: нет — запусти `oura-copilot auth`")
    lines.append(f"База: `{stats['path']}`")
    lines.append(f"Документов: {stats['documents']}")
    if stats["first_day"] or stats["last_day"]:
        lines.append(f"Период данных: {stats['first_day']} — {stats['last_day']}")
    if stats["last_sync"]:
        lines.append(f"Последняя синхронизация: {stats['last_sync']}")
    if stats["counts"]:
        lines.append("")
        lines.append("По endpoint'ам:")
        for endpoint, count in stats["counts"].items():
            lines.append(f"  {endpoint:<28} {count}")
    else:
        lines.append("")
        lines.append("База пуста. Запусти `oura-copilot sync`.")
    sync_states = store.sync_states()
    if sync_states:
        lines.append("")
        lines.append("Состояние sync:")
        for state in sync_states[:12]:
            lines.append(
                f"  {state['endpoint']:<28} {state['last_synced_at']} "
                f"({state['documents']} док.)"
            )
    return "\n".join(lines)


def sql_table(store: Store, query: str, limit: int = 50) -> str:
    columns, rows = store.query(query, limit=limit)
    if not rows:
        return "Нет строк."
    display_rows: list[list[str]] = []
    for row in rows:
        values: list[str] = []
        for value in row:
            if value is None:
                text = "—"
            else:
                text = str(value).replace("\n", " ")
            if len(text) > 60:
                text = text[:57] + "…"
            values.append(text)
        display_rows.append(values)
    widths = [
        min(40, max(len(column), *(len(row[index]) for row in display_rows)))
        for index, column in enumerate(columns)
    ]
    header = " | ".join(
        column.ljust(widths[index]) for index, column in enumerate(columns)
    )
    separator = "-+-".join("-" * width for width in widths)
    body = [
        " | ".join(
            value.ljust(widths[index]) for index, value in enumerate(row)
        )
        for row in display_rows
    ]
    return "\n".join([header, separator, *body])
