from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

from .db import Store
from .insights import Forecast, RadarResult, project, radar, sleep_debt
from .report import build_daily_rows
from .util import minutes_from_midnight

TONE_ORDER = {"bad": 0, "warn": 1, "good": 2, "info": 3}


@dataclass
class Highlight:
    tone: str
    icon: str
    title: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {
            "tone": self.tone,
            "icon": self.icon,
            "title": self.title,
            "detail": self.detail,
        }


def _has_data(row: dict[str, Any]) -> bool:
    return any(
        row.get(key) is not None
        for key in ("readiness_score", "sleep_score", "hrv", "sleep_duration", "steps")
    )


def _bedtime_minutes(rows: list[dict[str, Any]]) -> list[float]:
    values: list[float] = []
    for row in rows:
        minutes = minutes_from_midnight(row.get("bedtime_start"))
        if minutes is None:
            continue
        values.append(minutes + 1440 if minutes < 12 * 60 else minutes)
    return values


def _stdev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    average = sum(values) / len(values)
    return (sum((value - average) ** 2 for value in values) / (len(values) - 1)) ** 0.5


def _average(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [float(row[key]) for row in rows if isinstance(row.get(key), (int, float))]
    return sum(values) / len(values) if values else None


def _streak(rows: list[dict[str, Any]], threshold: float = 80) -> int:
    count = 0
    for row in reversed(rows):
        score = row.get("readiness_score")
        if not isinstance(score, (int, float)) or float(score) < threshold:
            break
        count += 1
    return count


def build_highlights(
    store: Store,
    rows: list[dict[str, Any]] | None = None,
    radar_result: RadarResult | None = None,
    forecast: Forecast | None = None,
) -> list[Highlight]:
    rows = rows or build_daily_rows(store, 14)
    radar_result = radar_result or radar(store, days=21)
    forecast = forecast or project(store)
    filled = [row for row in rows if _has_data(row)]
    if not filled:
        return [
            Highlight(
                "info",
                "📭",
                "Мало данных",
                "Запусти sync — радар, тренды и гипнограмма появятся после первой ночи.",
            )
        ]

    current = filled[-1]
    history = [
        row for row in filled if str(row.get("day")) < str(current.get("day"))
    ][-7:]
    highlights: list[Highlight] = []

    readiness = current.get("readiness_score")
    baseline = _average(history, "readiness_score")
    if isinstance(readiness, (int, float)) and baseline is not None:
        delta = float(readiness) - baseline
        if delta >= 6:
            highlights.append(
                Highlight(
                    "good",
                    "🚀",
                    f"Readiness +{delta:.0f} к неделе",
                    f"Сегодня {float(readiness):.0f} против среднего {baseline:.0f}. "
                    "Хороший день для нагрузки.",
                )
            )
        elif delta <= -6:
            highlights.append(
                Highlight(
                    "warn",
                    "🪫",
                    f"Readiness {delta:.0f} к неделе",
                    f"Сегодня {float(readiness):.0f} против среднего {baseline:.0f}. "
                    "Снизь интенсивность и добавь сна.",
                )
            )

    debt, nights, _ = sleep_debt(rows, days=7)
    if nights and debt >= 2:
        highlights.append(
            Highlight(
                "warn",
                "🌙",
                f"Сон-долг {debt:.1f} ч",
                f"За {nights} ночей накопилось {debt:.1f} ч недосыпа. "
                f"Сдвинь отбой к {forecast.bedtime}.",
            )
        )
    elif nights and debt < 0.5:
        highlights.append(
            Highlight(
                "good",
                "😴",
                "Сон-долг закрыт",
                "Недосыпа нет — держи окно сна стабильным.",
            )
        )

    hrv = current.get("hrv")
    hrv_history = [
        float(row["hrv"]) for row in filled[:-1] if isinstance(row.get("hrv"), (int, float))
    ][-14:]
    if isinstance(hrv, (int, float)) and len(hrv_history) >= 3:
        hrv_baseline = median(hrv_history)
        if hrv_baseline:
            change = (float(hrv) - hrv_baseline) / hrv_baseline * 100
            if change <= -12:
                highlights.append(
                    Highlight(
                        "warn",
                        "💓",
                        f"HRV {change:.0f}%",
                        f"{float(hrv):.0f} мс против медианы {hrv_baseline:.0f} мс. "
                        "Похоже на стресс или недосып.",
                    )
                )
            elif change >= 12:
                highlights.append(
                    Highlight(
                        "good",
                        "💚",
                        f"HRV +{change:.0f}%",
                        f"{float(hrv):.0f} мс против медианы {hrv_baseline:.0f} мс. "
                        "Восстановление выше обычного.",
                    )
                )

    bedtime_values = _bedtime_minutes(history[-7:])
    bedtime_sd = _stdev(bedtime_values)
    if bedtime_sd is not None and bedtime_sd > 45:
        highlights.append(
            Highlight(
                "warn",
                "⏰",
                f"Отбой плавает ±{bedtime_sd:.0f} мин",
                "Нерегулярное засыпание сбивает циркадный ритм. "
                f"Цель — {forecast.bedtime} ± 20 минут.",
            )
        )

    duration = current.get("sleep_duration")
    if isinstance(duration, (int, float)):
        hours = float(duration) / 3600
        if hours < 6.5:
            highlights.append(
                Highlight(
                    "bad",
                    "🥱",
                    f"Сон {hours:.1f} ч",
                    "Меньше 6,5 ч — приоритет на сон, тренировку перенеси или сократи.",
                )
            )
        elif hours >= 9.5:
            highlights.append(
                Highlight(
                    "info",
                    "🛌",
                    f"Сон {hours:.1f} ч",
                    "Организм добирает восстановление. Проверь, не сбился ли ритм.",
                )
            )

    temperature = current.get("temperature_deviation")
    if isinstance(temperature, (int, float)) and abs(float(temperature)) >= 0.4:
        highlights.append(
            Highlight(
                "warn",
                "🌡",
                f"Температура {float(temperature):+.1f} °C",
                "Отклонение от личной базы. Понаблюдай за самочувствием и не грузи себя.",
            )
        )

    steps = current.get("steps")
    steps_history = [
        float(row["steps"]) for row in history if isinstance(row.get("steps"), (int, float))
    ]
    if isinstance(steps, (int, float)) and steps_history:
        steps_baseline = sum(steps_history) / len(steps_history)
        if steps_baseline and float(steps) < steps_baseline * 0.5:
            highlights.append(
                Highlight(
                    "info",
                    "🚶",
                    "Мало движения",
                    f"{float(steps):.0f} шагов против обычных {steps_baseline:.0f}. "
                    "Короткая прогулка поможет сну.",
                )
            )

    streak = _streak(filled)
    if streak >= 3:
        highlights.append(
            Highlight(
                "good",
                "🔥",
                f"Серия {streak} дней",
                "Readiness стабильно 80+. Организм держит ритм.",
            )
        )

    if radar_result.status == "alert":
        highlights.append(
            Highlight(
                "bad",
                "📡",
                "Радар: тревога",
                radar_result.summary,
            )
        )
    elif radar_result.status == "watch":
        highlights.append(
            Highlight(
                "warn",
                "📡",
                "Радар: внимание",
                radar_result.summary,
            )
        )

    active = [
        document
        for document in store.documents_for("experiment")
        if document.get("status") == "active"
    ]
    if active:
        document = active[-1]
        highlights.append(
            Highlight(
                "info",
                "🧪",
                f"Эксперимент: {document.get('name')}",
                f"Метрика — {document.get('metric')}. Продолжай отмечать дни.",
            )
        )

    highlights.sort(key=lambda item: TONE_ORDER.get(item.tone, 9))
    unique: list[Highlight] = []
    seen: set[str] = set()
    for item in highlights:
        if item.title in seen:
            continue
        seen.add(item.title)
        unique.append(item)
    return unique[:4]
