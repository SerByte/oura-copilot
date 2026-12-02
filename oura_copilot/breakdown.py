from __future__ import annotations

from datetime import timedelta
from statistics import mean
from typing import Any

from .db import Store
from .util import local_today

READINESS_CONTRIBUTORS: list[tuple[str, str]] = [
    ("previous_night", "Прошлая ночь"),
    ("recovery_index", "Восстановление"),
    ("resting_heart_rate", "Пульс покоя"),
    ("hrv_balance", "HRV-баланс"),
    ("body_temperature", "Температура"),
    ("activity_balance", "Баланс активности"),
    ("previous_day_activity", "Вчерашняя нагрузка"),
    ("sleep_balance", "Баланс сна"),
    ("sleep_regularity", "Регулярность"),
]

SLEEP_CONTRIBUTORS: list[tuple[str, str]] = [
    ("total_sleep", "Длительность"),
    ("efficiency", "Эффективность"),
    ("restfulness", "Спокойствие"),
    ("rem_sleep", "REM"),
    ("deep_sleep", "Глубокий сон"),
    ("latency", "Засыпание"),
    ("timing", "Тайминг"),
]


def _document_for(store: Store, endpoint: str, day: str) -> dict[str, Any]:
    documents = store.latest(endpoint, day)
    return documents[0] if documents else {}


def _items(
    document: dict[str, Any], labels: list[tuple[str, str]]
) -> list[dict[str, Any]]:
    contributors = document.get("contributors")
    if not isinstance(contributors, dict):
        return []
    items: list[dict[str, Any]] = []
    for key, label in labels:
        value = contributors.get(key)
        if not isinstance(value, (int, float)):
            continue
        items.append({"key": key, "label": label, "value": round(float(value))})
    return items


def breakdown_markdown(store: Store, day: str | None = None) -> str:
    """Render Oura score contributors as a compact Markdown card."""
    target = day or store.latest_day()
    if not target:
        return "# 🧩 Разбор оценки\n\nНет данных. Запусти `oura-copilot sync`."
    data = build_breakdown(store, target)
    if data is None:
        return f"# 🧩 Разбор оценки — {target}\n\nOura не отдала вклады для этого дня."
    lines = [f"# 🧩 Разбор оценки — {target}"]
    for key, title in (("readiness", "Readiness"), ("sleep", "Сон")):
        block = data.get(key) or {}
        items = block.get("items") or []
        if not items:
            continue
        score = block.get("score")
        lines.extend(["", f"## {title}: **{score if score is not None else '—'}**"])
        weakest = min(items, key=lambda item: item["value"])
        lines.append(
            f"Слабое звено — **{weakest['label']} {weakest['value']}**"
        )
        for item in items:
            filled = max(1, min(10, round(item["value"] / 10)))
            bar = "█" * filled + "░" * (10 - filled)
            lines.append(f"- {item['label']}: **{item['value']}** `{bar}`")
    trend = build_breakdown_trend(store, days=30)
    if trend:
        lines.extend(["", f"## Среднее за {trend['nights']} ночей"])
        for key, title in (("readiness", "Readiness"), ("sleep", "Сон")):
            block = trend.get(key) or {}
            items = block.get("items") or []
            if not items:
                continue
            weakest = min(items, key=lambda item: item["value"])
            score = block.get("score")
            lines.append(
                f"- {title}: **{score if score is not None else '—'}**, "
                f"слабое — **{weakest['label']} {weakest['value']}**"
            )
    return "\n".join(lines)


def _average_items(
    documents: list[dict[str, Any]], labels: list[tuple[str, str]]
) -> dict[str, Any]:
    scores = [
        float(document["score"])
        for document in documents
        if isinstance(document.get("score"), (int, float))
    ]
    values: dict[str, list[float]] = {}
    for document in documents:
        contributors = document.get("contributors")
        if not isinstance(contributors, dict):
            continue
        for key, _ in labels:
            value = contributors.get(key)
            if isinstance(value, (int, float)):
                values.setdefault(key, []).append(float(value))
    items = [
        {
            "key": key,
            "label": label,
            "value": round(mean(values[key])),
            "samples": len(values[key]),
        }
        for key, label in labels
        if len(values.get(key, [])) >= 3
    ]
    return {
        "score": round(mean(scores)) if scores else None,
        "nights": sum(
            1 for document in documents if isinstance(document.get("contributors"), dict)
        ),
        "items": items,
    }


def build_breakdown_trend(store: Store, days: int = 30) -> dict[str, Any] | None:
    """Average Oura contributors over a window, to expose chronic weak links."""
    since = (local_today() - timedelta(days=max(1, days) - 1)).isoformat()
    readiness = _average_items(
        list(store.series("daily_readiness", since).values()), READINESS_CONTRIBUTORS
    )
    sleep = _average_items(
        list(store.series("daily_sleep", since).values()), SLEEP_CONTRIBUTORS
    )
    if not readiness["items"] and not sleep["items"]:
        return None
    return {
        "days": max(1, days),
        "nights": max(readiness["nights"], sleep["nights"]),
        "readiness": readiness,
        "sleep": sleep,
    }


def build_breakdown(store: Store, day: str) -> dict[str, Any] | None:
    """Explain the latest readiness and sleep scores with Oura contributors."""
    readiness = _document_for(store, "daily_readiness", day)
    sleep = _document_for(store, "daily_sleep", day)
    readiness_items = _items(readiness, READINESS_CONTRIBUTORS)
    sleep_items = _items(sleep, SLEEP_CONTRIBUTORS)
    if not readiness_items and not sleep_items:
        return None
    return {
        "readiness": {
            "score": readiness.get("score"),
            "items": readiness_items,
        },
        "sleep": {
            "score": sleep.get("score"),
            "items": sleep_items,
        },
    }
