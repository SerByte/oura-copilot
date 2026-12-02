from __future__ import annotations

import hashlib
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, BinaryIO, Iterator
from xml.etree import ElementTree

from .db import Store
from .util import (
    format_date_label,
    format_duration,
    format_number,
    iso_now,
    local_today,
    parse_date,
)


STEP_TYPE = "HKQuantityTypeIdentifierStepCount"
DISTANCE_TYPE = "HKQuantityTypeIdentifierDistanceWalkingRunning"
CYCLING_TYPE = "HKQuantityTypeIdentifierDistanceCycling"
FLIGHTS_TYPE = "HKQuantityTypeIdentifierFlightsClimbed"
ACTIVE_ENERGY_TYPE = "HKQuantityTypeIdentifierActiveEnergyBurned"
BASAL_ENERGY_TYPE = "HKQuantityTypeIdentifierBasalEnergyBurned"
EXERCISE_TYPE = "HKQuantityTypeIdentifierAppleExerciseTime"
HEART_RATE_TYPE = "HKQuantityTypeIdentifierHeartRate"
RESTING_HR_TYPE = "HKQuantityTypeIdentifierRestingHeartRate"
HRV_TYPE = "HKQuantityTypeIdentifierHeartRateVariabilitySDNN"
RESPIRATORY_TYPE = "HKQuantityTypeIdentifierRespiratoryRate"
SPO2_TYPE = "HKQuantityTypeIdentifierOxygenSaturation"
VO2_TYPE = "HKQuantityTypeIdentifierVO2Max"
SLEEP_TYPE = "HKCategoryTypeIdentifierSleepAnalysis"


@dataclass
class _Series:
    total: float = 0.0
    count: int = 0
    minimum: float | None = None
    maximum: float | None = None

    def add(self, value: float) -> None:
        self.total += value
        self.count += 1
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)


@dataclass
class _Day:
    steps: dict[str, float] = field(default_factory=dict)
    distance: dict[str, float] = field(default_factory=dict)
    cycling: dict[str, float] = field(default_factory=dict)
    flights: dict[str, float] = field(default_factory=dict)
    active: dict[str, float] = field(default_factory=dict)
    basal: dict[str, float] = field(default_factory=dict)
    exercise: dict[str, float] = field(default_factory=dict)
    sleep: dict[str, float] = field(default_factory=dict)
    hr: dict[str, _Series] = field(default_factory=dict)
    resting: dict[str, list[float]] = field(default_factory=dict)
    hrv: dict[str, list[float]] = field(default_factory=dict)
    respiratory: dict[str, list[float]] = field(default_factory=dict)
    spo2: dict[str, list[float]] = field(default_factory=dict)
    vo2: dict[str, float] = field(default_factory=dict)
    sources: set[str] = field(default_factory=set)


@dataclass
class HealthImportResult:
    days: int
    records: int
    workouts: int
    skipped: int
    first_day: str | None
    last_day: str | None


def _parse_apple_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    for parser in (
        lambda item: datetime.strptime(item, "%Y-%m-%d %H:%M:%S %z"),
        datetime.fromisoformat,
    ):
        try:
            return parser(text)
        except ValueError:
            continue
    return None


def _to_km(value: float, unit: str) -> float:
    unit = (unit or "").strip().lower()
    if unit in {"mi", "mile", "miles"}:
        return value * 1.609344
    if unit in {"m", "meter", "meters"}:
        return value / 1000
    return value


def _to_kcal(value: float, unit: str) -> float:
    unit = (unit or "").strip().lower()
    if unit in {"kj", "kilojoule", "kilojoules"}:
        return value / 4.184
    return value


def _to_minutes(value: float, unit: str) -> float:
    unit = (unit or "").strip().lower()
    if unit in {"s", "sec", "second", "seconds"}:
        return value / 60
    if unit in {"h", "hr", "hour", "hours"}:
        return value * 60
    return value


def _is_oura(source: str) -> bool:
    return "oura" in source.lower()


def _add(mapping: dict[str, float], source: str, value: float) -> None:
    mapping[source] = mapping.get(source, 0.0) + value


def _series(mapping: dict[str, _Series], source: str) -> _Series:
    return mapping.setdefault(source, _Series())


def _pick(mapping: dict[str, float]) -> tuple[float | None, str | None]:
    if not mapping:
        return None, None
    source, value = max(mapping.items(), key=lambda item: item[1])
    return value, source


def _preferred_values(mapping: dict[str, list[float]]) -> list[float]:
    if not mapping:
        return []
    preferred = {key: value for key, value in mapping.items() if not _is_oura(key)}
    selected = preferred or mapping
    return [item for values in selected.values() for item in values]


def _preferred_hr(
    mapping: dict[str, _Series],
) -> tuple[float | None, float | None, float | None]:
    if not mapping:
        return None, None, None
    preferred = {key: value for key, value in mapping.items() if not _is_oura(key)}
    selected = preferred or mapping
    total = sum(series.total for series in selected.values())
    count = sum(series.count for series in selected.values())
    minimum = min(
        (series.minimum for series in selected.values() if series.minimum is not None),
        default=None,
    )
    maximum = max(
        (series.maximum for series in selected.values() if series.maximum is not None),
        default=None,
    )
    return (total / count if count else None), minimum, maximum


def _iter_elements(stream: BinaryIO) -> Iterator[tuple[str, dict[str, str]]]:
    root = None
    for event, element in ElementTree.iterparse(stream, events=("start", "end")):
        if root is None and event == "start":
            root = element
            continue
        if event != "end":
            continue
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in {"Record", "Workout"}:
            yield tag, dict(element.attrib)
            if root is not None:
                root.clear()
            else:
                element.clear()


def _handle_record(days: dict[str, _Day], attrs: dict[str, str]) -> bool:
    record_type = attrs.get("type") or ""
    value_text = attrs.get("value")
    if not record_type or value_text is None:
        return False
    source = attrs.get("sourceName") or "unknown"
    unit = attrs.get("unit") or ""
    start = _parse_apple_datetime(attrs.get("startDate"))
    end = _parse_apple_datetime(attrs.get("endDate"))

    if record_type == SLEEP_TYPE:
        if start is None or end is None:
            return False
        if not value_text.startswith("HKCategoryValueSleepAnalysisAsleep"):
            return False
        seconds = (end - start).total_seconds()
        if seconds <= 0 or seconds > 24 * 3600:
            return False
        day = end.astimezone().date().isoformat()
        aggregate = days.setdefault(day, _Day())
        _add(aggregate.sleep, source, seconds)
        aggregate.sources.add(source)
        return True

    try:
        value = float(value_text)
    except ValueError:
        return False
    if start is None:
        return False
    day = start.astimezone().date().isoformat()
    aggregate = days.setdefault(day, _Day())
    aggregate.sources.add(source)

    if record_type == STEP_TYPE:
        _add(aggregate.steps, source, value)
    elif record_type == DISTANCE_TYPE:
        _add(aggregate.distance, source, _to_km(value, unit))
    elif record_type == CYCLING_TYPE:
        _add(aggregate.cycling, source, _to_km(value, unit))
    elif record_type == FLIGHTS_TYPE:
        _add(aggregate.flights, source, value)
    elif record_type == ACTIVE_ENERGY_TYPE:
        _add(aggregate.active, source, _to_kcal(value, unit))
    elif record_type == BASAL_ENERGY_TYPE:
        _add(aggregate.basal, source, _to_kcal(value, unit))
    elif record_type == EXERCISE_TYPE:
        _add(aggregate.exercise, source, _to_minutes(value, unit))
    elif record_type == HEART_RATE_TYPE:
        _series(aggregate.hr, source).add(value)
    elif record_type == RESTING_HR_TYPE:
        aggregate.resting.setdefault(source, []).append(value)
    elif record_type == HRV_TYPE:
        aggregate.hrv.setdefault(source, []).append(value)
    elif record_type == RESPIRATORY_TYPE:
        aggregate.respiratory.setdefault(source, []).append(value)
    elif record_type == SPO2_TYPE:
        aggregate.spo2.setdefault(source, []).append(
            value * 100 if value <= 1.5 else value
        )
    elif record_type == VO2_TYPE:
        aggregate.vo2[source] = value
    else:
        return False
    return True


def _handle_workout(workouts: dict[str, dict[str, Any]], attrs: dict[str, str]) -> bool:
    start = _parse_apple_datetime(attrs.get("startDate"))
    end = _parse_apple_datetime(attrs.get("endDate"))
    if start is None or end is None:
        return False
    workout_type = (attrs.get("workoutActivityType") or "Workout").removeprefix(
        "HKWorkoutActivityType"
    )
    try:
        duration = _to_minutes(
            float(attrs.get("duration") or 0), attrs.get("durationUnit") or "min"
        )
    except ValueError:
        duration = 0.0
    if duration <= 0:
        duration = max(0.0, (end - start).total_seconds() / 60)
    try:
        energy = _to_kcal(
            float(attrs.get("totalEnergyBurned") or 0),
            attrs.get("totalEnergyBurnedUnit") or "kcal",
        )
    except ValueError:
        energy = 0.0
    try:
        distance = _to_km(
            float(attrs.get("totalDistance") or 0),
            attrs.get("totalDistanceUnit") or "km",
        )
    except ValueError:
        distance = 0.0

    day = start.astimezone().date().isoformat()
    workout_id = hashlib.sha1(
        f"{workout_type}|{start.isoformat()}|{end.isoformat()}".encode("utf-8")
    ).hexdigest()
    workouts[workout_id] = {
        "id": workout_id,
        "day": day,
        "type": workout_type,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "duration_min": round(duration, 1),
        "energy_kcal": round(energy, 1),
        "distance_km": round(distance, 2),
        "source": attrs.get("sourceName") or "unknown",
    }
    return True


@contextmanager
def _open_export(path: Path) -> Iterator[BinaryIO]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.endswith("export.xml")]
            if not names:
                raise ValueError("В архиве нет apple_health_export/export.xml")
            with archive.open(names[0]) as stream:
                yield stream
        return
    with path.open("rb") as stream:
        yield stream


def _finalize(day: str, aggregate: _Day) -> dict[str, Any]:
    steps, steps_source = _pick(aggregate.steps)
    distance, distance_source = _pick(aggregate.distance)
    cycling, _ = _pick(aggregate.cycling)
    flights, _ = _pick(aggregate.flights)
    active, active_source = _pick(aggregate.active)
    basal, _ = _pick(aggregate.basal)
    exercise, _ = _pick(aggregate.exercise)
    sleep, sleep_source = _pick(aggregate.sleep)
    hr_avg, hr_min, hr_max = _preferred_hr(aggregate.hr)
    resting = _preferred_values(aggregate.resting)
    hrv = _preferred_values(aggregate.hrv)
    respiratory = _preferred_values(aggregate.respiratory)
    spo2 = _preferred_values(aggregate.spo2)
    vo2, _ = _pick(aggregate.vo2)

    document: dict[str, Any] = {
        "id": day,
        "day": day,
        "sources": sorted(aggregate.sources),
    }
    if steps is not None:
        document["steps"] = int(round(steps))
        document["steps_source"] = steps_source
    if distance is not None:
        document["distance_km"] = round(distance, 2)
    if cycling is not None:
        document["cycling_km"] = round(cycling, 2)
    if flights is not None:
        document["flights"] = int(round(flights))
    if active is not None:
        document["active_kcal"] = int(round(active))
    if basal is not None:
        document["basal_kcal"] = int(round(basal))
    if exercise is not None:
        document["exercise_min"] = int(round(exercise))
    if sleep is not None:
        document["sleep_hours"] = round(sleep / 3600, 2)
        document["sleep_source"] = sleep_source
    if hr_avg is not None:
        document["hr_avg"] = int(round(hr_avg))
    if hr_min is not None:
        document["hr_min"] = int(round(hr_min))
    if hr_max is not None:
        document["hr_max"] = int(round(hr_max))
    if resting:
        document["resting_hr"] = int(round(median(resting)))
    if hrv:
        document["hrv_sdnn"] = int(round(sum(hrv) / len(hrv)))
    if respiratory:
        document["respiratory_rate"] = round(sum(respiratory) / len(respiratory), 1)
    if spo2:
        document["spo2"] = round(sum(spo2) / len(spo2), 1)
    if vo2 is not None:
        document["vo2_max"] = round(vo2, 1)
    return document


def import_health(
    path: str | Path,
    store: Store,
    replace: bool = False,
) -> HealthImportResult:
    target = Path(path).expanduser()
    if not target.exists():
        raise FileNotFoundError(f"Файл не найден: {target}")

    days: dict[str, _Day] = {}
    workouts: dict[str, dict[str, Any]] = {}
    records = 0
    skipped = 0
    with _open_export(target) as stream:
        for tag, attrs in _iter_elements(stream):
            if tag == "Workout":
                if _handle_workout(workouts, attrs):
                    records += 1
                else:
                    skipped += 1
                continue
            if _handle_record(days, attrs):
                records += 1
            else:
                skipped += 1

    documents = [_finalize(day, aggregate) for day, aggregate in sorted(days.items())]
    if replace:
        store.delete_endpoint("health_daily")
        store.delete_endpoint("health_workout")
    store.upsert_documents("health_daily", documents)
    store.upsert_documents("health_workout", workouts.values())

    return HealthImportResult(
        days=len(documents),
        records=records,
        workouts=len(workouts),
        skipped=skipped,
        first_day=documents[0]["day"] if documents else None,
        last_day=documents[-1]["day"] if documents else None,
    )


_INGEST_FIELDS: dict[str, tuple[str, float, float]] = {
    "steps": ("int", 0, 200_000),
    "distance_km": ("float", 0, 500),
    "cycling_km": ("float", 0, 500),
    "flights": ("int", 0, 2000),
    "active_kcal": ("int", 0, 20_000),
    "basal_kcal": ("int", 0, 20_000),
    "exercise_min": ("int", 0, 1440),
    "sleep_hours": ("float", 0, 24),
    "hr_avg": ("int", 20, 250),
    "hr_min": ("int", 20, 250),
    "hr_max": ("int", 20, 250),
    "resting_hr": ("int", 20, 200),
    "hrv_sdnn": ("int", 0, 500),
    "respiratory_rate": ("float", 0, 60),
    "spo2": ("float", 0, 100),
    "vo2_max": ("float", 0, 100),
}


def ingest_health_day(store: Store, payload: dict[str, Any]) -> dict[str, Any]:
    """Merge a partial health day coming from an iOS Shortcut.

    Unlike ``health-import``, this accepts only daily aggregates, validates
    ranges, and merges with an existing imported document instead of replacing
    it. That way a Shortcut that sends only steps doesn't wipe sleep/HR data.
    """
    if not isinstance(payload, dict):
        raise ValueError("Нужен JSON-объект")
    raw_day = payload.get("day")
    day = (
        parse_date(str(raw_day)).isoformat()
        if raw_day
        else local_today().isoformat()
    )
    existing = store.latest("health_daily", day)
    document: dict[str, Any] = dict(existing[0]) if existing else {"id": day, "day": day}
    source = str(payload.get("source") or "Shortcut")[:60]

    for name, (kind, minimum, maximum) in _INGEST_FIELDS.items():
        if name not in payload or payload[name] is None:
            continue
        try:
            value = float(payload[name])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name}: нужно число") from exc
        if name == "spo2" and 0 < value <= 1.5:
            value *= 100
        if not minimum <= value <= maximum:
            raise ValueError(f"{name}: значение вне диапазона {minimum}–{maximum}")
        if kind == "int":
            document[name] = int(round(value))
        else:
            document[name] = round(value, 2)

    if "steps" in payload and payload.get("steps") is not None:
        document["steps_source"] = source
    if "sleep_hours" in payload and payload.get("sleep_hours") is not None:
        document["sleep_source"] = source
    sources = set(document.get("sources") or [])
    sources.add(source)
    document["sources"] = sorted(sources)
    document["ingested_at"] = iso_now()
    store.upsert_documents("health_daily", [document])
    return document


def format_import_result(result: HealthImportResult) -> str:
    lines = [
        "**Apple Health импортирован**",
        "",
        f"Дней: {result.days} · записей: {result.records} · "
        f"тренировок: {result.workouts} · пропущено: {result.skipped}",
    ]
    if result.first_day and result.last_day:
        lines.append(f"Период: {result.first_day} — {result.last_day}")
    else:
        lines.append(
            "В экспорте не нашлось знакомых записей. Проверь, что это export.zip "
            "из Health → Export All Health Data."
        )
    return "\n".join(lines)


def day_line(document: dict[str, Any]) -> str:
    first: list[str] = []
    if document.get("steps") is not None:
        first.append(f"{format_number(document['steps'])} шагов")
    if document.get("distance_km") is not None:
        first.append(f"{float(document['distance_km']):.1f} км")
    if document.get("exercise_min") is not None:
        first.append(f"упражнения {float(document['exercise_min']):.0f} мин")
    if document.get("sleep_hours") is not None:
        first.append(
            f"сон {format_duration(float(document['sleep_hours']) * 3600)}"
        )

    second: list[str] = []
    if document.get("hr_avg") is not None:
        low = document.get("hr_min")
        high = document.get("hr_max")
        if low is not None and high is not None:
            second.append(
                f"пульс {float(low):.0f}–{float(high):.0f}, "
                f"средний {float(document['hr_avg']):.0f}"
            )
        else:
            second.append(f"пульс {float(document['hr_avg']):.0f}")
    if document.get("resting_hr") is not None:
        second.append(f"покой {float(document['resting_hr']):.0f}")
    if document.get("hrv_sdnn") is not None:
        second.append(f"HRV {float(document['hrv_sdnn']):.0f} мс")
    if document.get("spo2") is not None:
        second.append(f"SpO2 {float(document['spo2']):.1f}%")

    return "\n".join(part for part in (" · ".join(first), " · ".join(second)) if part)


def health_markdown(store: Store, days: int = 7) -> str:
    days = max(1, days)
    since = (local_today() - timedelta(days=days - 1)).isoformat()
    documents = store.documents_for("health_daily", since=since)
    if not documents:
        return (
            "Нет данных Apple Health.\n\n"
            "На iPhone: Health → профиль → Export All Health Data → `export.zip`, "
            "затем `oura-copilot health-import export.zip`."
        )

    lines = [
        f"**Apple Health — {len(documents)} дн.**",
        "",
        "| Дата | Шаги | Дистанция | Упражнения | Сон | Пульс |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for document in documents:
        day = parse_date(str(document["day"]))
        pulse = "—"
        if document.get("hr_avg") is not None:
            low = document.get("hr_min")
            high = document.get("hr_max")
            if low is not None and high is not None:
                pulse = (
                    f"{float(low):.0f}–{float(high):.0f} "
                    f"({float(document['hr_avg']):.0f})"
                )
            else:
                pulse = f"{float(document['hr_avg']):.0f}"
        lines.append(
            "| "
            + " | ".join(
                [
                    format_date_label(day),
                    format_number(document.get("steps")),
                    f"{float(document['distance_km']):.1f} км"
                    if document.get("distance_km") is not None
                    else "—",
                    f"{float(document['exercise_min']):.0f} мин"
                    if document.get("exercise_min") is not None
                    else "—",
                    format_duration(float(document["sleep_hours"]) * 3600)
                    if document.get("sleep_hours") is not None
                    else "—",
                    pulse,
                ]
            )
            + " |"
        )
    workouts = store.documents_for("health_workout", since=since)
    if workouts:
        lines += ["", f"Тренировок: {len(workouts)}"]
    lines += ["", "_Данные Apple Health. Не медицинская рекомендация._"]
    return "\n".join(lines)
