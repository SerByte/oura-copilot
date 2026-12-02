from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from .config import diary_dir
from .db import Store
from .i18n import get_language, localize
from .insights import RadarResult, forecast_markdown, project, radar
from .report import build_daily_rows
from .util import (
    format_date_long,
    format_duration,
    format_number,
    format_score,
    format_temp,
    iso_now,
    local_now,
    parse_date,
)


def _current_row(store: Store, day: str | None = None) -> dict[str, Any] | None:
    rows = build_daily_rows(store, 14)
    if day:
        rows = [row for row in rows if str(row.get("day")) <= day]
    for row in reversed(rows):
        if any(
            row.get(key) is not None
            for key in ("sleep_score", "readiness_score", "activity_score", "sleep_duration")
        ):
            return row
    return None


def _radar_lines(result: RadarResult) -> list[str]:
    if result.status == "insufficient":
        return [f"Мало данных для базовой линии ({result.baseline_days} дн.)."]
    flagged = [
        signal for signal in result.signals if signal.severity in {"watch", "alert"}
    ]
    if not flagged:
        return ["Отклонений от базовой линии нет."]
    return [
        f"- **{signal.label}**: {signal.detail} ({signal.severity})"
        for signal in flagged
    ]


def _experiments(row: dict[str, Any], result: RadarResult, debt: float) -> list[str]:
    ideas: list[str] = []
    severity = {signal.key: signal.severity for signal in result.signals}
    if severity.get("temp") in {"watch", "alert"}:
        ideas.append("Не перегружать день и следить за температурой.")
    if severity.get("hrv") in {"watch", "alert"}:
        ideas.append("Выбрать лёгкую активность вместо интенсивной тренировки.")
    if severity.get("sleep") in {"watch", "alert"} or severity.get("readiness") in {
        "watch",
        "alert",
    }:
        ideas.append("Приоритет — сон: лечь раньше на 30–45 минут.")
    if severity.get("spo2") in {"watch", "alert"}:
        ideas.append("Понаблюдать за дыханием во сне; при храпе или остановках — к врачу.")
    if debt >= 3:
        ideas.append(f"Добрать сон: накопленный дефицит {debt:.1f} ч.")
    steps = row.get("steps")
    if isinstance(steps, (int, float)) and steps < 5000:
        ideas.append("Добавить прогулку 20–30 минут.")
    if not ideas:
        if result.status == "insufficient":
            ideas.append("Держать режим и набрать 4–5 дней данных для радара.")
        else:
            ideas.append("Держать текущий режим — показатели в норме.")
    return ideas


def _data_block(row: dict[str, Any], result: RadarResult) -> dict[str, Any]:
    return {
        "day": row.get("day"),
        "sleep_score": row.get("sleep_score"),
        "sleep_duration_min": round(float(row["sleep_duration"]) / 60)
        if row.get("sleep_duration")
        else None,
        "deep_sleep_min": round(float(row["deep_sleep"]) / 60)
        if row.get("deep_sleep")
        else None,
        "rem_sleep_min": round(float(row["rem_sleep"]) / 60)
        if row.get("rem_sleep")
        else None,
        "efficiency": row.get("efficiency"),
        "latency_min": round(float(row["latency"]) / 60)
        if row.get("latency")
        else None,
        "hrv": row.get("hrv"),
        "heart_rate": row.get("heart_rate"),
        "readiness_score": row.get("readiness_score"),
        "activity_score": row.get("activity_score"),
        "steps": row.get("steps"),
        "temperature_deviation": row.get("temperature_deviation"),
        "spo2": row.get("spo2"),
        "stress_high_min": round(float(row["stress_high"]) / 60)
        if row.get("stress_high")
        else None,
        "radar_status": result.status,
        "radar_summary": result.summary,
        "radar_signals": [
            {
                "label": signal.label,
                "value": signal.value,
                "baseline": signal.baseline,
                "z": round(signal.z, 2) if signal.z is not None else None,
                "severity": signal.severity,
            }
            for signal in result.signals
            if signal.value is not None
        ],
    }


def llm_prompt(data: dict[str, Any], forecast_text: str) -> str:
    if get_language() == "en":
        return (
            "You are the local Oura Copilot journal. Write a first-person diary entry "
            "in English, 150–220 words. Rely only on the data below; do not invent "
            "events, meetings, meals, or workouts that are not in the data. Do not "
            "diagnose or give medical advice. If there is little data, say so plainly. "
            "Keep the tone calm and observant, without hype. Do not use headings or "
            "lists — only connected prose.\n\n"
            f"Data:\n{localize(json.dumps(data, ensure_ascii=False, indent=2))}\n\n"
            f"Forecast:\n{localize(forecast_text)}\n"
        )
    return (
        "Ты — локальный дневник Oura Copilot. Напиши запись в дневник от первого лица "
        "по-русски, 150–220 слов. Опирайся только на данные ниже; не выдумывай события, "
        "встречи, еду и тренировки, которых нет в данных. Не ставь диагнозы и не давай "
        "медицинских рекомендаций. Если данных мало, скажи об этом прямо. Тон — спокойный, "
        "наблюдательный, без пафоса. Не используй заголовки и списки, только связный текст.\n\n"
        f"Данные:\n{json.dumps(data, ensure_ascii=False, indent=2)}\n\n"
        f"Прогноз:\n{forecast_text}\n"
    )


def run_llm(
    prompt: str,
    model: str | None = None,
    timeout: int = 180,
    title: str = "Oura diary",
) -> str | None:
    executable = shutil.which("opencode")
    if not executable:
        for candidate in ("/opt/homebrew/bin/opencode", "/usr/local/bin/opencode"):
            if Path(candidate).exists():
                executable = candidate
                break
    if not executable:
        return None
    model = model or os.environ.get(
        "OURA_DIARY_MODEL", "opencode/deepseek-v4.1-flash-free"
    )
    command = [
        executable,
        "run",
        "--model",
        model,
        "--title",
        title,
        "--archived",
        prompt,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(Path.home()),
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", result.stdout).strip()
    if len(text) < 40:
        return None
    return text


def diary_markdown(
    store: Store,
    day: str | None = None,
    use_llm: bool = False,
    llm_runner: Callable[[str], str | None] | None = None,
) -> str:
    row = _current_row(store, day=day)
    if row is None:
        target = day or local_now().date().isoformat()
        return (
            f"---\ndate: {target}\ntags: [oura, diary]\n---\n\n"
            f"# {format_date_long(parse_date(target))}\n\n"
            "Нет данных Oura. Запусти `oura-copilot sync`.\n"
        )

    target = str(row["day"])
    result = radar(store, days=21, day=target)
    forecast = project(store)
    debt = forecast.sleep_debt_hours
    duration = row.get("sleep_duration")

    lines = [
        "---",
        f"date: {target}",
        "tags: [oura, diary]",
        f"sleep_score: {row.get('sleep_score') if row.get('sleep_score') is not None else 'null'}",
        f"readiness_score: {row.get('readiness_score') if row.get('readiness_score') is not None else 'null'}",
        f"hrv: {row.get('hrv') if row.get('hrv') is not None else 'null'}",
        f"temperature_deviation: {row.get('temperature_deviation') if row.get('temperature_deviation') is not None else 'null'}",
        f"generated_at: {iso_now()}",
        "---",
        "",
        f"# {format_date_long(parse_date(target))}",
        "",
        "## Ночь",
        "",
        f"- Сон **{format_score(row.get('sleep_score'))}** · {format_duration(duration)} · "
        f"эффективность {format_score(row.get('efficiency'))}%",
        f"- Deep {format_duration(row.get('deep_sleep'))} · "
        f"REM {format_duration(row.get('rem_sleep'))} · "
        f"latency {format_duration(row.get('latency'))}",
        f"- HRV {format_number(row.get('hrv'))} мс · "
        f"пульс {format_number(row.get('heart_rate'))} · "
        f"минимум {format_number(row.get('lowest_heart_rate'))}",
        "",
        "## День",
        "",
    ]
    day_parts = [f"Readiness **{format_score(row.get('readiness_score'))}**"]
    if row.get("activity_score") is not None:
        day_parts.append(f"Activity {format_score(row.get('activity_score'))}")
    if row.get("steps") is not None:
        day_parts.append(f"{format_number(row.get('steps'))} шагов")
    lines.append("- " + " · ".join(day_parts))
    body_parts: list[str] = []
    if row.get("temperature_deviation") is not None:
        body_parts.append(f"Температура {format_temp(row.get('temperature_deviation'))}")
    if row.get("spo2") is not None:
        body_parts.append(f"SpO2 {format_number(row.get('spo2'), digits=1)}%")
    if body_parts:
        lines.append("- " + " · ".join(body_parts))
    if isinstance(row.get("stress_high"), (int, float)) and row["stress_high"] > 0:
        lines.append(f"- Стресс: {format_duration(row.get('stress_high'))} высокого уровня")
    lines += ["", "## Радар", "", *_radar_lines(result), ""]

    lines += [
        "## Прогноз",
        "",
        f"Если лечь в **{forecast.bedtime}** и встать в **{forecast.wake}**, "
        f"прогноз сна {forecast.sleep_score}, readiness {forecast.readiness_score}. "
        f"Сон-долг: {debt:.1f} ч.",
        "",
        "## Что попробовать",
        "",
        *_experiments(row, result, debt),
        "",
    ]

    if use_llm:
        runner = llm_runner or (
            lambda prompt: run_llm(prompt, title=f"Oura diary {target}")
        )
        narrative = runner(llm_prompt(_data_block(row, result), forecast_markdown(store)))
        if narrative:
            lines += ["## Дневник", "", narrative, ""]
        else:
            lines += [
                "## Дневник",
                "",
                "_LLM недоступен — запись собрана из данных._",
                "",
            ]

    lines += ["## Мои заметки", "", ""]
    return "\n".join(lines)


_NOTES_HEADING = r"## (?:Мои заметки|My notes)"


def _preserved_notes(path: Path) -> str:
    if not path.exists():
        return ""
    existing = path.read_text(encoding="utf-8")
    match = re.search(_NOTES_HEADING + r"\s*(.*?)(?=\n## |\Z)", existing, re.S)
    return match.group(1).strip() if match else ""


def write_diary(
    markdown: str,
    day: str,
    path: str | Path | None = None,
) -> Path:
    target = Path(path).expanduser() if path else diary_dir() / f"{day}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    notes = _preserved_notes(target)
    if notes:
        match = re.search(_NOTES_HEADING + r"\s*\Z", markdown)
        heading = match.group(0).strip() if match else "## Мои заметки"
        markdown = re.sub(
            _NOTES_HEADING + r"\s*\Z",
            lambda _match: f"{heading}\n\n{notes}\n",
            markdown,
        )
    if not markdown.endswith("\n"):
        markdown += "\n"
    target.write_text(markdown, encoding="utf-8")
    return target


def diary_for_day(
    store: Store,
    day: str | None = None,
    use_llm: bool = False,
    path: str | Path | None = None,
) -> tuple[Path, str]:
    markdown = localize(diary_markdown(store, day=day, use_llm=use_llm))
    row = _current_row(store, day=day)
    target_day = str(row["day"]) if row else (day or local_now().date().isoformat())
    return write_diary(markdown, target_day, path=path), markdown
