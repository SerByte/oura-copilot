from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass
from datetime import date, timedelta
from math import sqrt
from statistics import mean, stdev
from typing import Any

from .db import Store
from .report import build_daily_rows
from .util import (
    iso_now,
    local_today,
    parse_date,
)


EXPERIMENT_ENDPOINT = "experiment"
LOG_ENDPOINT = "experiment_log"

METRICS: dict[str, tuple[str, str, float]] = {
    "readiness": ("readiness_score", "Readiness", 1.0),
    "hrv": ("hrv", "HRV, мс", 1.0),
    "sleep": ("sleep_score", "Сон", 1.0),
    "sleep_hours": ("sleep_duration", "Сон, ч", 1 / 3600),
    "steps": ("steps", "Шаги", 1.0),
    "activity": ("activity_score", "Activity", 1.0),
    "rhr": ("heart_rate", "Пульс сна", 1.0),
    "temp": ("temperature_deviation", "Температура", 1.0),
}

STATUS_LABELS = {
    "active": "идёт",
    "stopped": "остановлен",
    "finished": "завершён",
}

_TRANSLIT = str.maketrans(
    {
        "а": "a",
        "б": "b",
        "в": "v",
        "г": "g",
        "д": "d",
        "е": "e",
        "ё": "e",
        "ж": "zh",
        "з": "z",
        "и": "i",
        "й": "y",
        "к": "k",
        "л": "l",
        "м": "m",
        "н": "n",
        "о": "o",
        "п": "p",
        "р": "r",
        "с": "s",
        "т": "t",
        "у": "u",
        "ф": "f",
        "х": "kh",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "щ": "shch",
        "ъ": "",
        "ы": "y",
        "ь": "",
        "э": "e",
        "ю": "yu",
        "я": "ya",
    }
)


@dataclass
class ExperimentReport:
    experiment: dict[str, Any]
    metric_label: str
    total_days: int
    done_days: int
    skipped_days: int
    adherence: float
    mean_done: float | None
    mean_skipped: float | None
    difference: float | None
    baseline_mean: float | None
    cohens_d: float | None
    p_value: float | None
    interpretation: str


def _slug(name: str) -> str:
    base = name.lower()
    base = base.translate(_TRANSLIT)
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    if not base:
        base = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return base[:40]


def _experiments(store: Store) -> list[dict[str, Any]]:
    return store.documents_for(EXPERIMENT_ENDPOINT)


def find_experiment(store: Store, name_or_id: str) -> dict[str, Any] | None:
    needle = name_or_id.strip()
    documents = _experiments(store)
    for document in documents:
        if document.get("id") == needle:
            return document
    lowered = needle.casefold()
    matches = [
        document
        for document in documents
        if str(document.get("name", "")).casefold() == lowered
    ]
    if not matches:
        return None
    for document in reversed(matches):
        if document.get("status") == "active":
            return document
    return matches[-1]


def start_experiment(
    store: Store,
    name: str,
    metric: str = "readiness",
    days: int = 21,
    hypothesis: str = "",
    start_day: str | None = None,
) -> dict[str, Any]:
    name = name.strip()
    if not name:
        raise ValueError("Название эксперимента не может быть пустым")
    if metric not in METRICS:
        raise ValueError(
            f"Неизвестная метрика: {metric}. Доступно: {', '.join(sorted(METRICS))}"
        )
    if days < 3:
        raise ValueError("Эксперимент должен длиться хотя бы 3 дня")
    start = parse_date(start_day) if start_day else local_today()
    end = start + timedelta(days=days - 1)

    experiment_id = _slug(name)
    existing_ids = {str(document.get("id")) for document in _experiments(store)}
    if experiment_id in existing_ids:
        suffix = hashlib.sha1(f"{name}|{iso_now()}".encode("utf-8")).hexdigest()[:4]
        experiment_id = f"{experiment_id}-{suffix}"

    document = {
        "id": experiment_id,
        "day": start.isoformat(),
        "name": name,
        "metric": metric,
        "hypothesis": hypothesis.strip(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": days,
        "status": "active",
        "created_at": iso_now(),
    }
    store.upsert_documents(EXPERIMENT_ENDPOINT, [document])
    return document


def stop_experiment(store: Store, name_or_id: str) -> dict[str, Any]:
    document = find_experiment(store, name_or_id)
    if document is None:
        raise ValueError(f"Эксперимент не найден: {name_or_id}")
    updated = dict(document)
    updated["status"] = "stopped"
    updated["stopped_at"] = iso_now()
    store.upsert_documents(EXPERIMENT_ENDPOINT, [updated])
    return updated


def log_experiment(
    store: Store,
    name_or_id: str,
    adhered: bool,
    day: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    document = find_experiment(store, name_or_id)
    if document is None:
        raise ValueError(f"Эксперимент не найден: {name_or_id}")
    target = parse_date(day) if day else local_today()
    start = parse_date(str(document["start"]))
    end = parse_date(str(document["end"]))
    if target < start or target > end:
        raise ValueError(
            f"День {target.isoformat()} вне окна эксперимента "
            f"{start.isoformat()} — {end.isoformat()}"
        )
    log = {
        "id": f"{document['id']}:{target.isoformat()}",
        "day": target.isoformat(),
        "experiment": document["id"],
        "adhered": bool(adhered),
        "note": note.strip(),
        "created_at": iso_now(),
    }
    store.upsert_documents(LOG_ENDPOINT, [log])
    return log


def _logs_for(store: Store, experiment_id: str) -> dict[str, dict[str, Any]]:
    logs: dict[str, dict[str, Any]] = {}
    for document in store.documents_for(LOG_ENDPOINT):
        if document.get("experiment") == experiment_id and document.get("day"):
            logs[str(document["day"])] = document
    return logs


def _metric_value(row: dict[str, Any], metric: str) -> float | None:
    key, _, scale = METRICS[metric]
    value = row.get(key)
    if value is None:
        return None
    return float(value) * scale


def _window_rows(store: Store, start: date, end: date) -> list[dict[str, Any]]:
    span = max(1, (local_today() - start).days + 1)
    rows = build_daily_rows(store, min(span, 730))
    return [
        row
        for row in rows
        if start.isoformat() <= str(row.get("day")) <= end.isoformat()
    ]


def _cohens_d(first: list[float], second: list[float]) -> float | None:
    if len(first) < 2 or len(second) < 2:
        return None
    variance_first = stdev(first) ** 2
    variance_second = stdev(second) ** 2
    pooled = sqrt(
        (
            (len(first) - 1) * variance_first
            + (len(second) - 1) * variance_second
        )
        / (len(first) + len(second) - 2)
    )
    if pooled == 0:
        return None
    return (mean(first) - mean(second)) / pooled


def _permutation_p(
    first: list[float], second: list[float], iterations: int = 2000
) -> float | None:
    if len(first) < 2 or len(second) < 2:
        return None
    observed = mean(first) - mean(second)
    combined = first + second
    rng = random.Random(20261110)
    hits = 0
    for _ in range(iterations):
        rng.shuffle(combined)
        diff = mean(combined[: len(first)]) - mean(combined[len(first) :])
        if abs(diff) >= abs(observed):
            hits += 1
    return (hits + 1) / (iterations + 1)


def _interpretation(
    difference: float | None, p_value: float | None, done_days: int, skipped_days: int
) -> str:
    if difference is None or p_value is None:
        return (
            "Мало данных для вывода. Нужно хотя бы 3 дня с вмешательством и "
            "3 контрольных дня."
        )
    if done_days < 5 or skipped_days < 3:
        return (
            "Сигнал есть, но выборка маленькая — считай это гипотезой, "
            "а не доказательством."
        )
    if p_value < 0.05:
        direction = "лучше" if difference > 0 else "хуже"
        return (
            f"Похоже на реальный эффект: в дни вмешательства метрика {direction} "
            f"в среднем на {abs(difference):.1f}. Но это n-of-1, не клиническое "
            "исследование."
        )
    if p_value < 0.1:
        return (
            "Слабый сигнал: возможно, эффект есть, но данных пока мало. "
            "Продолжай собирать дни."
        )
    return (
        "Надёжного эффекта не видно. Либо его нет, либо шума больше, чем сигнала."
    )


def experiment_report(store: Store, name_or_id: str) -> ExperimentReport:
    experiment = find_experiment(store, name_or_id)
    if experiment is None:
        raise ValueError(f"Эксперимент не найден: {name_or_id}")
    metric = str(experiment.get("metric") or "readiness")
    if metric not in METRICS:
        raise ValueError(f"Неизвестная метрика эксперимента: {metric}")
    start = parse_date(str(experiment["start"]))
    end = parse_date(str(experiment["end"]))
    rows = _window_rows(store, start, end)
    logs = _logs_for(store, str(experiment["id"]))

    done: list[float] = []
    skipped: list[float] = []
    done_days = 0
    skipped_days = 0
    for row in rows:
        day = str(row["day"])
        log = logs.get(day)
        if log is None:
            continue
        value = _metric_value(row, metric)
        if value is None:
            continue
        if log.get("adhered"):
            done.append(value)
            done_days += 1
        else:
            skipped.append(value)
            skipped_days += 1

    baseline_start = start - timedelta(days=14)
    baseline_rows = _window_rows(store, baseline_start, start - timedelta(days=1))
    baseline_values = [
        value
        for value in (_metric_value(row, metric) for row in baseline_rows)
        if value is not None
    ]
    baseline_mean = mean(baseline_values) if baseline_values else None

    difference = mean(done) - mean(skipped) if done and skipped else None
    total_logged = done_days + skipped_days
    adherence = (done_days / total_logged * 100) if total_logged else 0.0
    p_value = _permutation_p(done, skipped) if done and skipped else None
    cohens_d = _cohens_d(done, skipped) if done and skipped else None

    return ExperimentReport(
        experiment=experiment,
        metric_label=METRICS[metric][1],
        total_days=len(rows),
        done_days=done_days,
        skipped_days=skipped_days,
        adherence=adherence,
        mean_done=mean(done) if done else None,
        mean_skipped=mean(skipped) if skipped else None,
        difference=difference,
        baseline_mean=baseline_mean,
        cohens_d=cohens_d,
        p_value=p_value,
        interpretation=_interpretation(difference, p_value, done_days, skipped_days),
    )


def _format_value(value: float | None, metric: str) -> str:
    if value is None:
        return "—"
    if metric == "sleep_hours":
        return f"{value:.1f} ч"
    if metric == "temp":
        return f"{value:+.2f} °C"
    if metric in {"hrv", "rhr"}:
        return f"{value:.0f}"
    return f"{value:.1f}"


def experiment_markdown(store: Store, name_or_id: str) -> str:
    report = experiment_report(store, name_or_id)
    experiment = report.experiment
    metric = str(experiment.get("metric") or "readiness")
    status = STATUS_LABELS.get(str(experiment.get("status")), str(experiment.get("status")))
    lines = [
        f"**Эксперимент — {experiment.get('name')}**",
        "",
        f"Метрика: {report.metric_label} · {experiment.get('start')} — "
        f"{experiment.get('end')} · статус: {status}",
        f"Соблюдено: **{report.done_days}** из {report.done_days + report.skipped_days} "
        f"отмеченных дней ({report.adherence:.0f}%)",
    ]
    if experiment.get("hypothesis"):
        lines.append(f"Гипотеза: {experiment['hypothesis']}")
    lines += [
        "",
        "| | Дни с вмешательством | Контроль | Разница |",
        "|---|---:|---:|---:|",
        f"| {report.metric_label} | {_format_value(report.mean_done, metric)} | "
        f"{_format_value(report.mean_skipped, metric)} | "
        f"{_format_value(report.difference, metric)} |",
    ]
    if report.baseline_mean is not None:
        lines.append(
            f"| База до старта | {_format_value(report.baseline_mean, metric)} | — | — |"
        )
    lines.append("")
    if report.p_value is not None:
        lines.append(
            f"p = {report.p_value:.3f} · d = "
            f"{report.cohens_d:+.2f}" if report.cohens_d is not None else
            f"p = {report.p_value:.3f}"
        )
    lines += ["", report.interpretation, ""]
    if report.done_days + report.skipped_days == 0:
        lines.append(
            f"Отмечай дни: `oura-copilot experiment log "
            f"\"{experiment.get('name')}\" yes` или `no`."
        )
        lines.append("")
    lines.append("_n-of-1: вывод относится к тебе, не к популяции._")
    return "\n".join(lines)


def experiments_markdown(store: Store) -> str:
    documents = _experiments(store)
    if not documents:
        return (
            "Экспериментов пока нет.\n\n"
            "Начать: `oura-copilot experiment start \"без кофе после 14:00\" "
            "--metric hrv --days 21`."
        )
    lines = [
        "**Эксперименты**",
        "",
        "| ID | Название | Метрика | Период | Статус | Дней |",
        "|---|---|---|---|---|---:|",
    ]
    for document in reversed(documents):
        metric = str(document.get("metric") or "readiness")
        logs = _logs_for(store, str(document.get("id")))
        lines.append(
            f"| `{document.get('id')}` | {document.get('name')} | "
            f"{METRICS.get(metric, ('', metric, 1))[1]} | "
            f"{document.get('start')} — {document.get('end')} | "
            f"{STATUS_LABELS.get(str(document.get('status')), document.get('status'))} | "
            f"{len(logs)} |"
        )
    return "\n".join(lines)
