from __future__ import annotations

import re
from typing import Callable

from .briefing import strip_markdown
from .coach import build_plan, coach_markdown
from .db import Store
from .detective import detective_markdown
from .diary import run_llm
from .experiments import experiments_markdown
from .health import health_markdown
from .i18n import get_language, localize
from .insights import forecast_markdown, radar_markdown
from .report import today_summary, week_summary
from .tags import tags_markdown


def _trim(text: str, limit: int = 3000) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit("\n", 1)[0] + "\n…"


def ask_context(store: Store) -> str:
    parts = [
        "## Сегодня\n" + today_summary(store),
        "## Неделя\n" + week_summary(store, 7),
        "## Радар\n" + radar_markdown(store, 21),
        "## План дня\n" + coach_markdown(build_plan(store)),
        "## Прогноз\n" + forecast_markdown(store),
        "## Apple Health\n" + health_markdown(store, 7),
        "## Эксперименты\n" + experiments_markdown(store),
        "## Теги\n" + tags_markdown(store, 14),
    ]
    detective = detective_markdown(
        store,
        days=45,
        include_weather=False,
        include_calendar=False,
    )
    if "мало данных" not in detective:
        parts.append("## Детектив\n" + detective)
    return localize("\n\n".join(_trim(part, 2800) for part in parts))


def ask_prompt(question: str, context: str) -> str:
    if get_language() == "ru":
        return (
            "Ты — Oura Copilot, локальный аналитик сновидений и восстановления. "
            "Ответь на вопрос пользователя по-русски, опираясь ТОЛЬКО на данные ниже. "
            "Не выдумывай события, еду, тренировки и встречи. Не ставь диагнозы и не "
            "назначай лечение. Если данных мало, скажи это прямо. Ответ — 2–6 предложений, "
            "по делу, без воды и без заголовков.\n\n"
            f"Вопрос: {question.strip()}\n\n"
            f"Данные:\n{context}\n"
        )
    return (
        "You are Oura Copilot, a local sleep and recovery analyst. "
        "Answer the user's question in English, relying ONLY on the data below. "
        "Do not invent events, meals, workouts, or meetings. Do not diagnose or "
        "prescribe treatment. If there is not enough data, say so plainly. "
        "Answer in 2–6 sentences, to the point, with no fluff and no headings.\n\n"
        f"Question: {question.strip()}\n\n"
        f"Data:\n{context}\n"
    )


def _clean(text: str) -> str:
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text).strip()
    return text[:3500].strip()


def answer_question(
    store: Store,
    question: str,
    llm_runner: Callable[[str], str | None] | None = None,
) -> tuple[str, bool]:
    question = question.strip()
    if not question:
        return "Спроси что-нибудь про сон, readiness, HRV, нагрузку или эксперименты.", False
    context = ask_context(store)
    prompt = ask_prompt(question, context)
    runner = llm_runner or (
        lambda value: run_llm(value, timeout=90, title="Oura ask")
    )
    try:
        text = runner(prompt)
    except Exception:
        text = None
    if text:
        return _clean(text), True

    fallback = (
        "Локальная модель сейчас недоступна, поэтому вот сухая выжимка:\n\n"
        + _trim(coach_markdown(build_plan(store)), 1800)
        + "\n\n"
        + _trim(today_summary(store), 1400)
    )
    return fallback, False


def ask_markdown(
    store: Store,
    question: str,
    llm_runner: Callable[[str], str | None] | None = None,
) -> str:
    answer, used_llm = answer_question(store, question, llm_runner=llm_runner)
    note = (
        "Ответ локальной модели по твоим данным."
        if used_llm
        else "Модель недоступна — детерминированная выжимка."
    )
    return "\n".join(
        [
            "# 🧠 Oura Ask",
            f"**{strip_markdown(question)}**",
            "",
            answer,
            "",
            f"_{note} Не медицинская рекомендация._",
        ]
    )
