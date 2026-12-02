from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Callable, Iterable

from .db import Store
from .report import build_daily_rows
from .util import (
    format_clock,
    format_date_long,
    format_duration,
    format_score,
    format_temp,
    iso_now,
    local_now,
    mean,
    parse_date,
    parse_iso_datetime,
    stdev,
)


# ----------------------------------------------------------------------
# Baseline helpers
# ----------------------------------------------------------------------


def _baseline(values: Iterable[float | int | None]) -> tuple[float | None, float | None, int]:
    vals = [float(value) for value in values if value is not None]
    if not vals:
        return None, None, 0
    center = float(median(vals))
    if len(vals) < 4:
        return center, None, len(vals)
    deviations = [abs(value - center) for value in vals]
    mad = float(median(deviations))
    scale = 1.4826 * mad
    if scale == 0:
        spread = stdev(vals)
        scale = float(spread) if spread else 0.0
    return center, (scale if scale > 0 else None), len(vals)


def _zscore(value: float | None, center: float | None, scale: float | None) -> float | None:
    if value is None or center is None or not scale:
        return None
    return (value - center) / scale


def _latest_row(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    for row in reversed(rows):
        if any(
            row.get(key) is not None
            for key in (
                "sleep_score",
                "readiness_score",
                "activity_score",
                "sleep_duration",
                "hrv",
                "steps",
                "temperature_deviation",
            )
        ):
            return row
    return None


def _day_rows(rows: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    return [row for row in rows if str(row.get("day")) < target]


# ----------------------------------------------------------------------
# Illness radar
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class Signal:
    key: str
    label: str
    value: float | None
    baseline: float | None
    z: float | None
    severity: str  # ok | watch | alert | unknown
    detail: str


@dataclass
class RadarResult:
    day: str
    status: str  # insufficient | ok | watch | alert
    score: int
    baseline_days: int
    signals: list[Signal]
    summary: str


SIGNAL_WEIGHTS = {
    "hrv": 20,
    "rhr": 15,
    "temp": 25,
    "spo2": 20,
    "breath": 10,
    "readiness": 20,
    "sleep": 10,
    "stress": 10,
}


def _severity(
    value: float | None,
    z: float | None,
    *,
    higher_is_worse: bool,
    watch_z: float = 1.0,
    alert_z: float = 2.0,
    absolute_watch: Callable[[float], bool] | None = None,
    absolute_alert: Callable[[float], bool] | None = None,
) -> str:
    if value is None:
        return "unknown"
    if absolute_alert is not None and absolute_alert(value):
        return "alert"
    if absolute_watch is not None and absolute_watch(value):
        return "watch"
    if z is None:
        return "ok"
    if higher_is_worse:
        if z >= alert_z:
            return "alert"
        if z >= watch_z:
            return "watch"
    else:
        if z <= -alert_z:
            return "alert"
        if z <= -watch_z:
            return "watch"
    return "ok"


def _signal(
    key: str,
    label: str,
    value: float | None,
    values: Iterable[float | int | None],
    formatter: Callable[[float], str],
    *,
    higher_is_worse: bool,
    absolute_watch: Callable[[float], bool] | None = None,
    absolute_alert: Callable[[float], bool] | None = None,
) -> Signal:
    center, scale, count = _baseline(values)
    z = _zscore(value, center, scale)
    severity = _severity(
        value,
        z,
        higher_is_worse=higher_is_worse,
        absolute_watch=absolute_watch,
        absolute_alert=absolute_alert,
    )
    parts: list[str] = []
    if value is not None:
        parts.append(f"сейчас {formatter(value)}")
    if center is not None and count >= 2:
        parts.append(f"база {formatter(center)}")
    if z is not None:
        parts.append(f"z {z:+.1f}")
    if count < 4:
        parts.append(f"n={count}")
    return Signal(
        key=key,
        label=label,
        value=value,
        baseline=center,
        z=z,
        severity=severity,
        detail=" · ".join(parts) if parts else "нет данных",
    )


def radar(store: Store, days: int = 21, day: str | None = None) -> RadarResult:
    rows = build_daily_rows(store, max(7, days))
    if day:
        rows = [row for row in rows if str(row.get("day")) <= day]
    current = _latest_row(rows)
    if current is None:
        target = day or local_now().date().isoformat()
        return RadarResult(
            day=target,
            status="insufficient",
            score=0,
            baseline_days=0,
            signals=[],
            summary="Нет данных Oura. Запусти `oura-copilot sync`.",
        )

    target = str(current["day"])
    baseline_rows = _day_rows(rows, target)
    baseline_days = sum(
        1
        for row in baseline_rows
        if any(row.get(key) is not None for key in ("sleep_score", "readiness_score", "hrv"))
    )

    def values(key: str) -> list[float | None]:
        return [row.get(key) for row in baseline_rows if row.get(key) is not None]

    signals = [
        _signal(
            "hrv",
            "HRV",
            current.get("hrv"),
            values("hrv"),
            lambda value: f"{value:.0f} мс",
            higher_is_worse=False,
            absolute_watch=lambda value: value < 30,
            absolute_alert=lambda value: value < 20,
        ),
        _signal(
            "rhr",
            "Пульс сна",
            current.get("heart_rate"),
            values("heart_rate"),
            lambda value: f"{value:.0f} уд/мин",
            higher_is_worse=True,
            absolute_watch=lambda value: value >= 70,
            absolute_alert=lambda value: value >= 80,
        ),
        _signal(
            "temp",
            "Температура",
            current.get("temperature_deviation"),
            values("temperature_deviation"),
            format_temp,
            higher_is_worse=True,
            absolute_watch=lambda value: value >= 0.3,
            absolute_alert=lambda value: value >= 0.5,
        ),
        _signal(
            "spo2",
            "SpO2",
            current.get("spo2"),
            values("spo2"),
            lambda value: f"{value:.1f}%",
            higher_is_worse=False,
            absolute_watch=lambda value: value < 94,
            absolute_alert=lambda value: value < 92,
        ),
        _signal(
            "breath",
            "Дыхание",
            current.get("breath"),
            values("breath"),
            lambda value: f"{value:.1f}/мин",
            higher_is_worse=True,
            absolute_watch=lambda value: value >= 18,
            absolute_alert=lambda value: value >= 20,
        ),
        _signal(
            "readiness",
            "Readiness",
            current.get("readiness_score"),
            values("readiness_score"),
            format_score,
            higher_is_worse=False,
            absolute_watch=lambda value: value < 70,
            absolute_alert=lambda value: value < 60,
        ),
        _signal(
            "sleep",
            "Сон",
            current.get("sleep_score"),
            values("sleep_score"),
            format_score,
            higher_is_worse=False,
            absolute_watch=lambda value: value < 70,
            absolute_alert=lambda value: value < 60,
        ),
        _signal(
            "stress",
            "Стресс",
            current.get("stress_high"),
            values("stress_high"),
            format_duration,
            higher_is_worse=True,
            absolute_watch=lambda value: value >= 4 * 3600,
            absolute_alert=lambda value: value >= 6 * 3600,
        ),
    ]

    score = 0.0
    for signal in signals:
        weight = SIGNAL_WEIGHTS.get(signal.key, 10)
        if signal.severity == "alert":
            score += weight
        elif signal.severity == "watch":
            score += weight / 2
    score_int = min(100, int(round(score)))

    alerts = [signal for signal in signals if signal.severity == "alert"]
    watches = [signal for signal in signals if signal.severity == "watch"]

    if baseline_days < 4:
        severe = any(
            signal.key in {"temp", "spo2"} and signal.severity == "alert"
            for signal in alerts
        )
        if len(alerts) >= 2 or severe:
            status = "alert"
        elif alerts or watches:
            status = "watch"
        else:
            status = "insufficient"
    else:
        if len(alerts) >= 2 or score_int >= 50:
            status = "alert"
        elif alerts or watches or score_int >= 20:
            status = "watch"
        else:
            status = "ok"

    if status == "alert":
        summary = (
            "Несколько сигналов отклонились от твоей нормы. Это не диагноз, "
            "но повод снизить нагрузку и понаблюдать за самочувствием."
        )
    elif status == "watch" and baseline_days < 4:
        summary = (
            f"Есть отклонение от абсолютного порога, но базы пока мало "
            f"({baseline_days} дн.). День лучше провести умеренно."
        )
    elif status == "watch":
        summary = "Есть отклонение от базовой линии. День лучше провести умеренно."
    elif status == "ok":
        summary = "Отклонений от твоей базовой линии не видно."
    else:
        summary = (
            f"Пока мало данных для базовой линии ({baseline_days} дн.). "
            "Радар начнёт ловить отклонения после 4–5 дней ношения."
        )

    return RadarResult(
        day=target,
        status=status,
        score=score_int,
        baseline_days=baseline_days,
        signals=signals,
        summary=summary,
    )


def _status_label(status: str) -> str:
    return {
        "ok": "норма",
        "watch": "внимание",
        "alert": "отклонение",
        "insufficient": "мало данных",
        "unknown": "—",
    }.get(status, status)


def radar_markdown(store: Store, days: int = 21, day: str | None = None) -> str:
    result = radar(store, days=days, day=day)
    lines = [
        f"**Радар — {format_date_long(parse_date(result.day))}**",
        "",
        f"Статус: **{_status_label(result.status)}** · сигналов: {len([s for s in result.signals if s.severity in {'watch', 'alert'}])} · "
        f"база: {result.baseline_days} дн. · score {result.score}/100",
        "",
    ]
    visible = [signal for signal in result.signals if signal.value is not None]
    if visible:
        lines += [
            "| Сигнал | Сейчас | База | z | Статус |",
            "|---|---:|---:|---:|---|",
        ]
        for signal in visible:
            baseline = "—"
            if signal.baseline is not None:
                if signal.key == "temp":
                    baseline = format_temp(signal.baseline)
                elif signal.key in {"readiness", "sleep"}:
                    baseline = format_score(signal.baseline)
                elif signal.key == "stress":
                    baseline = format_duration(signal.baseline)
                elif signal.key == "spo2":
                    baseline = f"{signal.baseline:.1f}%"
                elif signal.key == "hrv":
                    baseline = f"{signal.baseline:.0f} мс"
                elif signal.key == "rhr":
                    baseline = f"{signal.baseline:.0f} уд/мин"
                elif signal.key == "breath":
                    baseline = f"{signal.baseline:.1f}/мин"
            z_text = f"{signal.z:+.1f}" if signal.z is not None else "—"
            lines.append(
                f"| {signal.label} | {signal.detail.split(' · ')[0].removeprefix('сейчас ')} | "
                f"{baseline} | {z_text} | {_status_label(signal.severity)} |"
            )
        lines.append("")
    lines += [
        result.summary,
        "",
        "_Oura — wellness-устройство. Радар не диагностирует болезнь._",
    ]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Sleep debt
# ----------------------------------------------------------------------


def sleep_debt(
    rows: list[dict[str, Any]], need_hours: float = 8.0, days: int = 14
) -> tuple[float, int, float | None]:
    """Net sleep debt in hours over the recent window."""
    selected = [
        row
        for row in rows[-max(1, days) :]
        if row.get("sleep_duration") is not None
    ]
    if not selected:
        return 0.0, 0, None
    net = sum(need_hours - float(row["sleep_duration"]) / 3600 for row in selected)
    durations = [float(row["sleep_duration"]) / 3600 for row in selected]
    return max(0.0, net), len(selected), mean(durations)


# ----------------------------------------------------------------------
# Digital twin: simple, transparent forecast
# ----------------------------------------------------------------------


def _clock_minutes(value: str) -> int:
    try:
        hours_text, minutes_text = value.strip().split(":", 1)
        hours = int(hours_text)
        minutes = int(minutes_text)
    except (AttributeError, ValueError) as exc:
        raise ValueError("Время должно быть в формате HH:MM") from exc
    if not 0 <= hours <= 23 or not 0 <= minutes <= 59:
        raise ValueError("Время должно быть в формате HH:MM")
    return hours * 60 + minutes


def _clock(minutes: float | int) -> str:
    return format_clock((int(round(minutes)) % 1440) * 60)


def _median_minutes(rows: list[dict[str, Any]], key: str) -> float | None:
    values: list[float] = []
    for row in rows:
        parsed = parse_iso_datetime(row.get(key))
        if parsed is None:
            continue
        values.append(parsed.hour * 60 + parsed.minute + parsed.second / 60)
    return float(median(values)) if values else None


def _default_bedtime(rows: list[dict[str, Any]]) -> str:
    values: list[float] = []
    for row in rows:
        parsed = parse_iso_datetime(row.get("bedtime_start"))
        if parsed is None:
            continue
        minutes = parsed.hour * 60 + parsed.minute
        if minutes < 12 * 60:
            minutes += 24 * 60
        values.append(float(minutes))
    if not values:
        return "23:00"
    return _clock(float(median(values)))


def _default_wake(rows: list[dict[str, Any]]) -> str:
    value = _median_minutes(rows, "bedtime_end")
    return _clock(value) if value is not None else "07:00"


@dataclass
class Forecast:
    day: str
    based_on: str
    bedtime: str
    wake: str
    duration_hours: float
    latency_min: float
    sleep_score: int
    readiness_score: int
    current_sleep_score: float | None
    current_readiness_score: float | None
    sleep_debt_hours: float
    confidence: str
    notes: list[str]


def project(
    store: Store,
    bedtime: str | None = None,
    wake: str | None = None,
    need_hours: float = 8.0,
    days: int = 30,
) -> Forecast:
    rows = build_daily_rows(store, max(7, days))
    current = _latest_row(rows) or {}
    target = str(current.get("day") or local_now().date().isoformat())
    bedtime = bedtime or _default_bedtime(rows)
    wake = wake or _default_wake(rows)
    bedtime_minutes = _clock_minutes(bedtime)
    if bedtime_minutes < 12 * 60:
        bedtime_minutes += 24 * 60
    wake_minutes = _clock_minutes(wake)
    duration_minutes = (wake_minutes - bedtime_minutes) % (24 * 60)
    if duration_minutes == 0:
        duration_minutes = 24 * 60

    latency_values = [
        float(row["latency"]) / 60
        for row in rows
        if row.get("latency") is not None
    ]
    latency_min = float(median(latency_values)) if latency_values else 15.0
    latency_min = max(0.0, min(60.0, latency_min))

    efficiency_values = [
        float(row["efficiency"]) for row in rows if row.get("efficiency") is not None
    ]
    efficiency = float(median(efficiency_values)) if efficiency_values else 90.0

    debt, _, _ = sleep_debt(rows, need_hours=need_hours)
    sleep_hours = max(0.0, duration_minutes / 60 - latency_min / 60)

    late_minutes = max(0, bedtime_minutes - (23 * 60 + 30))
    late_penalty = min(12.0, late_minutes / 30.0 * 4.0)

    projected_sleep = 100.0
    if sleep_hours < 7.5:
        projected_sleep -= (7.5 - sleep_hours) * 8.0
    elif sleep_hours > 9.5:
        projected_sleep -= (sleep_hours - 9.5) * 4.0
    projected_sleep -= max(0.0, 90.0 - efficiency) * 1.2
    projected_sleep -= max(0.0, latency_min - 20.0) * 0.5
    projected_sleep -= debt * 2.0
    projected_sleep -= late_penalty
    projected_sleep = max(0.0, min(100.0, projected_sleep))

    current_sleep = current.get("sleep_score")
    current_readiness = current.get("readiness_score")
    current_hrv = current.get("hrv")
    baseline_hrv = mean(
        row.get("hrv") for row in rows if str(row.get("day")) < target
    )
    hrv_delta = (
        float(current_hrv) - float(baseline_hrv)
        if current_hrv is not None and baseline_hrv is not None
        else 0.0
    )
    temperature = current.get("temperature_deviation")
    temperature = float(temperature) if isinstance(temperature, (int, float)) else 0.0

    anchor_readiness = float(current_readiness) if current_readiness is not None else 70.0
    anchor_sleep = float(current_sleep) if current_sleep is not None else 75.0
    projected_readiness = (
        anchor_readiness
        + (projected_sleep - anchor_sleep) * 0.45
        + hrv_delta * 0.25
        - max(0.0, temperature) * 10.0
        - debt * 1.5
        - late_penalty * 1.5
    )
    projected_readiness = max(0.0, min(100.0, projected_readiness))

    data_days = sum(
        1
        for row in rows
        if row.get("sleep_duration") is not None and row.get("readiness_score") is not None
    )
    if data_days < 7:
        confidence = "низкая"
    elif data_days < 14:
        confidence = "средняя"
    else:
        confidence = "выше средней"

    notes: list[str] = []
    if sleep_hours < 7:
        notes.append("Меньше 7 часов сна — readiness, скорее всего, просядет.")
    if late_minutes > 0:
        notes.append("Поздний отбой: даже при достаточной длительности сон может быть хуже.")
    if debt >= 3:
        notes.append(f"Накопленный дефицит сна: {debt:.1f} ч.")
    if data_days < 7:
        notes.append("Модель эвристическая: для точного прогноза нужно 7+ дней данных.")

    forecast_day = (parse_date(target) + timedelta(days=1)).isoformat()
    return Forecast(
        day=forecast_day,
        based_on=target,
        bedtime=bedtime,
        wake=wake,
        duration_hours=sleep_hours,
        latency_min=latency_min,
        sleep_score=int(round(projected_sleep)),
        readiness_score=int(round(projected_readiness)),
        current_sleep_score=float(current_sleep) if current_sleep is not None else None,
        current_readiness_score=(
            float(current_readiness) if current_readiness is not None else None
        ),
        sleep_debt_hours=debt,
        confidence=confidence,
        notes=notes,
    )


FORECAST_ENDPOINT = "forecast_snapshot"


def save_forecast_snapshot(store: Store, forecast: Forecast) -> dict[str, Any]:
    document = {
        "id": forecast.day,
        "day": forecast.day,
        "based_on": forecast.based_on,
        "created_at": iso_now(),
        "sleep_score": forecast.sleep_score,
        "readiness_score": forecast.readiness_score,
        "bedtime": forecast.bedtime,
        "wake": forecast.wake,
        "duration_hours": round(forecast.duration_hours, 2),
        "sleep_debt_hours": round(forecast.sleep_debt_hours, 2),
    }
    store.upsert_documents(FORECAST_ENDPOINT, [document])
    return document


def forecast_accuracy(store: Store, days: int = 30) -> dict[str, Any]:
    since = (local_now().date() - timedelta(days=max(1, days) - 1)).isoformat()
    snapshots = {
        str(document.get("day")): document
        for document in store.documents_for(FORECAST_ENDPOINT, since)
        if document.get("day")
    }
    sleep_scores = store.series("daily_sleep", since)
    readiness_scores = store.series("daily_readiness", since)
    sleep_errors: list[float] = []
    readiness_errors: list[float] = []
    last: dict[str, Any] | None = None
    for day in sorted(snapshots):
        snapshot = snapshots[day]
        actual_sleep = (sleep_scores.get(day) or {}).get("score")
        actual_readiness = (readiness_scores.get(day) or {}).get("score")
        predicted_sleep = snapshot.get("sleep_score")
        predicted_readiness = snapshot.get("readiness_score")
        if isinstance(predicted_sleep, (int, float)) and isinstance(
            actual_sleep, (int, float)
        ):
            sleep_errors.append(float(predicted_sleep) - float(actual_sleep))
        if isinstance(predicted_readiness, (int, float)) and isinstance(
            actual_readiness, (int, float)
        ):
            readiness_errors.append(float(predicted_readiness) - float(actual_readiness))
        if actual_sleep is not None or actual_readiness is not None:
            last = {
                "day": day,
                "predicted_sleep": predicted_sleep,
                "actual_sleep": actual_sleep,
                "delta_sleep": round(float(predicted_sleep) - float(actual_sleep), 1)
                if isinstance(predicted_sleep, (int, float))
                and isinstance(actual_sleep, (int, float))
                else None,
                "predicted_readiness": predicted_readiness,
                "actual_readiness": actual_readiness,
                "delta_readiness": round(
                    float(predicted_readiness) - float(actual_readiness), 1
                )
                if isinstance(predicted_readiness, (int, float))
                and isinstance(actual_readiness, (int, float))
                else None,
            }
    return {
        "samples": len(sleep_errors),
        "sleep_samples": len(sleep_errors),
        "readiness_samples": len(readiness_errors),
        "mae_sleep": round(mean(abs(error) for error in sleep_errors), 1)
        if sleep_errors
        else None,
        "mae_readiness": round(mean(abs(error) for error in readiness_errors), 1)
        if readiness_errors
        else None,
        "bias_sleep": round(mean(sleep_errors), 1) if sleep_errors else None,
        "bias_readiness": round(mean(readiness_errors), 1) if readiness_errors else None,
        "last": last,
    }


def forecast_scenarios(
    store: Store,
    wake: str | None = None,
    need_hours: float = 8.0,
    bedtimes: tuple[str, ...] = ("22:30", "23:00", "23:30", "00:00", "00:30"),
) -> list[Forecast]:
    rows = build_daily_rows(store, 30)
    wake = wake or _default_wake(rows)
    return [
        project(store, bedtime=bedtime, wake=wake, need_hours=need_hours)
        for bedtime in bedtimes
    ]


def forecast_markdown(
    store: Store,
    bedtime: str | None = None,
    wake: str | None = None,
    need_hours: float = 8.0,
    days: int = 30,
) -> str:
    result = project(store, bedtime=bedtime, wake=wake, need_hours=need_hours, days=days)
    lines = [
        f"**Цифровой двойник — прогноз на {format_date_long(parse_date(result.day))}**",
        "",
        f"Сценарий: отбой **{result.bedtime}**, подъём **{result.wake}** · "
        f"сон {format_duration(result.duration_hours * 3600)} · "
        f"latency {result.latency_min:.0f} мин",
        "",
        "| Показатель | Сейчас | Прогноз |",
        "|---|---:|---:|",
        f"| Сон | {format_score(result.current_sleep_score)} | **{result.sleep_score}** |",
        f"| Readiness | {format_score(result.current_readiness_score)} | **{result.readiness_score}** |",
        f"| Сон-долг | — | {result.sleep_debt_hours:.1f} ч |",
        "",
        f"Уверенность: **{result.confidence}** · база: {result.based_on}",
    ]
    accuracy = forecast_accuracy(store)
    if accuracy["sleep_samples"] >= 2:
        lines.append(
            f"Точность сна: **±{accuracy['mae_sleep']:.1f}** за "
            f"{accuracy['sleep_samples']} ночей."
        )
    if result.notes:
        lines.append("")
        lines += [f"- {note}" for note in result.notes]
    lines += [
        "",
        "**Что если лечь в разное время**",
        "",
        "| Отбой | Сон | Прогноз сна | Прогноз readiness |",
        "|---|---:|---:|---:|",
    ]
    for scenario in forecast_scenarios(store, wake=result.wake, need_hours=need_hours):
        lines.append(
            f"| {scenario.bedtime} | {format_duration(scenario.duration_hours * 3600)} | "
            f"{scenario.sleep_score} | {scenario.readiness_score} |"
        )
    lines += [
        "",
        "_Прогноз — эвристика на твоих данных, не медицинская рекомендация._",
    ]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Heart-rate baseline for the daemon
# ----------------------------------------------------------------------


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def heart_rate_baseline(
    store: Store, days: int = 7, now: datetime | None = None
) -> tuple[float | None, int]:
    now = _aware(now or local_now())
    since = (now.date() - timedelta(days=max(1, days) - 1)).isoformat()
    values: list[float] = []
    for document in store.documents_for("heartrate", since):
        timestamp = parse_iso_datetime(document.get("timestamp"))
        bpm = document.get("bpm")
        if timestamp is None or not isinstance(bpm, (int, float)):
            continue
        local_timestamp = _aware(timestamp).astimezone()
        if 8 <= local_timestamp.hour < 22:
            values.append(float(bpm))
    if not values:
        return None, 0
    return float(median(values)), len(values)


def latest_heart_rate(
    store: Store, max_age_minutes: int = 30, now: datetime | None = None
) -> tuple[dict[str, Any] | None, float | None]:
    now = _aware(now or local_now())
    document = store.latest_document("heartrate")
    if not document:
        return None, None
    timestamp = parse_iso_datetime(document.get("timestamp"))
    if timestamp is None:
        return None, None
    age_minutes = (now - _aware(timestamp)).total_seconds() / 60
    if age_minutes < 0 or age_minutes > max_age_minutes:
        return document, age_minutes
    return document, age_minutes
