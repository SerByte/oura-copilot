from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from itertools import permutations
from typing import Any

from .db import Store
from .util import local_now

PHASE_INDEX = {"awake": 1, "rem": 2, "light": 3, "deep": 4}
PHASE_LABEL = {
    "awake": "Бодрствование",
    "rem": "REM",
    "light": "Лёгкий",
    "deep": "Глубокий",
}
PHASE_COLOR = {
    "awake": "#fb7185",
    "rem": "#c4b5fd",
    "light": "#2dd4bf",
    "deep": "#818cf8",
}
DEFAULT_PHASE_MAP = {"1": "deep", "2": "light", "3": "rem", "4": "awake"}


@dataclass
class HypnogramSegment:
    phase: str
    start_min: float
    duration_min: float


@dataclass
class Hypnogram:
    day: str
    start: str | None
    end: str | None
    total_min: float
    segments: list[HypnogramSegment] = field(default_factory=list)
    counts: dict[str, float] = field(default_factory=dict)
    awakenings: int = 0
    longest_deep_min: float = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "start": self.start,
            "end": self.end,
            "total_min": round(self.total_min),
            "segments": [
                [
                    PHASE_INDEX[segment.phase],
                    round(segment.start_min, 1),
                    round(segment.duration_min, 1),
                ]
                for segment in self.segments
            ],
            "counts": {key: round(value) for key, value in self.counts.items()},
            "awakenings": self.awakenings,
            "longest_deep_min": round(self.longest_deep_min),
        }

    def compact(self, step_min: float = 5) -> str:
        """Phase letters in fixed buckets, for the Telegram widget."""
        if not self.segments:
            return ""
        letters = {"awake": "a", "rem": "r", "light": "l", "deep": "d"}
        result: list[str] = []
        index = 0
        position = 0.0
        while position < self.total_min:
            while (
                index + 1 < len(self.segments)
                and self.segments[index].start_min + self.segments[index].duration_min
                <= position
            ):
                index += 1
            segment = self.segments[index]
            inside = (
                segment.start_min <= position
                < segment.start_min + segment.duration_min
            )
            result.append(letters[segment.phase] if inside else "l")
            position += step_min
        return "".join(result)


def _clock(value: str | None) -> str | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime("%H:%M")


def _measured_minutes(document: dict[str, Any]) -> float | None:
    try:
        start = datetime.fromisoformat(
            str(document["bedtime_start"]).replace("Z", "+00:00")
        )
        end = datetime.fromisoformat(str(document["bedtime_end"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return None
    value = (end - start).total_seconds() / 60
    return value if value > 0 else None


def _phase_map(
    document: dict[str, Any], phases: str, seconds: float
) -> dict[str, str]:
    targets = {
        "deep": document.get("deep_sleep_duration"),
        "light": document.get("light_sleep_duration"),
        "rem": document.get("rem_sleep_duration"),
        "awake": document.get("awake_time"),
    }
    if not all(isinstance(value, (int, float)) for value in targets.values()):
        return DEFAULT_PHASE_MAP
    counts = Counter(phases)
    codes = [code for code in "1234" if counts.get(code)]
    if not codes:
        return DEFAULT_PHASE_MAP
    best: tuple[float, dict[str, str]] | None = None
    for combination in permutations(
        ["deep", "light", "rem", "awake"], len(codes)
    ):
        mapping = dict(zip(codes, combination))
        error = sum(
            abs(
                counts.get(code, 0) * seconds / 60
                - float(targets[phase]) / 60
            )
            for code, phase in mapping.items()
        )
        if best is None or error < best[0]:
            best = (error, mapping)
    if best is not None and best[0] <= 60:
        return best[1]
    return DEFAULT_PHASE_MAP


def _from_document(document: dict[str, Any]) -> Hypnogram | None:
    phases = document.get("sleep_phase_30_sec")
    seconds = 30.0
    if not isinstance(phases, str) or not phases.strip():
        phases = document.get("sleep_phase_5_min")
        seconds = 300.0
    if not isinstance(phases, str) or not phases.strip():
        return None
    phases = phases.strip()
    mapping = _phase_map(document, phases, seconds)

    segments: list[HypnogramSegment] = []
    counts: dict[str, float] = {phase: 0.0 for phase in PHASE_INDEX}
    for index, code in enumerate(phases):
        phase = mapping.get(code)
        if phase is None:
            continue
        start = index * seconds / 60
        counts[phase] += seconds / 60
        previous = segments[-1] if segments else None
        if (
            previous is not None
            and previous.phase == phase
            and abs(previous.start_min + previous.duration_min - start) < 0.01
        ):
            previous.duration_min += seconds / 60
        else:
            segments.append(HypnogramSegment(phase, start, seconds / 60))

    awakenings = sum(
        1
        for segment in segments
        if segment.phase == "awake" and segment.duration_min >= 5
    )
    longest_deep = max(
        (segment.duration_min for segment in segments if segment.phase == "deep"),
        default=0,
    )
    measured = _measured_minutes(document) or len(phases) * seconds / 60
    return Hypnogram(
        day=str(document.get("day") or local_now().date().isoformat()),
        start=_clock(document.get("bedtime_start")),
        end=_clock(document.get("bedtime_end")),
        total_min=measured,
        segments=segments,
        counts=counts,
        awakenings=awakenings,
        longest_deep_min=longest_deep,
    )


def build_hypnogram(store: Store, day: str | None = None) -> Hypnogram | None:
    documents = store.latest("sleep")
    candidates = [
        document
        for document in documents
        if (
            isinstance(document.get("sleep_phase_30_sec"), str)
            and document["sleep_phase_30_sec"].strip()
        )
        or (
            isinstance(document.get("sleep_phase_5_min"), str)
            and document["sleep_phase_5_min"].strip()
        )
    ]
    if day:
        candidates = [
            document
            for document in candidates
            if str(document.get("day") or "") <= day
        ]
    for document in candidates:
        if document.get("type") not in (None, "long_sleep"):
            continue
        hypnogram = _from_document(document)
        if hypnogram is not None:
            return hypnogram
    return None


def hypnogram_markdown(store: Store, day: str | None = None) -> str:
    data = build_hypnogram(store, day=day)
    if data is None:
        return (
            "# 🌙 Гипнограмма\n\n"
            "Нет фаз сна. Oura отдаёт фазы только для полных ночей — проверь sync."
        )
    symbols = {"a": "▔", "r": "▅", "l": "▂", "d": "█"}
    timeline = "".join(symbols.get(code, "·") for code in data.compact(5))
    lines = [
        "# 🌙 Гипнограмма",
        f"**{data.day}** · {data.start or '—'} → {data.end or '—'} · "
        f"{int(data.total_min) // 60} ч {int(data.total_min) % 60:02d} мин в постели",
        "",
        f"`{timeline}`",
        "",
        f"- Пробуждений (5+ мин): **{data.awakenings}**",
        f"- Самый длинный глубокий блок: **{data.longest_deep_min:.0f} мин**",
        f"- Глубокий: **{data.counts.get('deep', 0):.0f} мин** · "
        f"REM: **{data.counts.get('rem', 0):.0f} мин** · "
        f"лёгкий: **{data.counts.get('light', 0):.0f} мин**",
        "",
        "_▔ бодрствование · ▂ лёгкий · █ глубокий · ▅ REM_",
    ]
    return "\n".join(lines)
