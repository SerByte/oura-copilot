from __future__ import annotations

import unittest
from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.util import local_today
from oura_copilot.weekly import build_weekly, weekly_markdown, weekly_prompt


def _seed(store: Store, days: int = 14, previous: int = 65, current: int = 80) -> None:
    today = local_today()
    readiness = []
    sleep = []
    periods = []
    for index in range(days):
        day = (today - timedelta(days=days - 1 - index)).isoformat()
        score = previous if index < days // 2 else current
        readiness.append({"id": day, "day": day, "score": score})
        sleep.append({"id": day, "day": day, "score": score})
        periods.append(
            {
                "id": day,
                "day": day,
                "total_sleep_duration": 7 * 3600,
                "deep_sleep_duration": 3600,
                "rem_sleep_duration": 3600,
                "efficiency": 90,
                "latency": 600,
                "average_hrv": 50,
                "average_heart_rate": 55,
                "bedtime_start": f"{day}T23:00:00+00:00",
                "bedtime_end": f"{day}T07:00:00+00:00",
            }
        )
    store.upsert_documents("daily_readiness", readiness)
    store.upsert_documents("daily_sleep", sleep)
    store.upsert_documents("sleep", periods)


class WeeklyTests(unittest.TestCase):
    def test_comparison(self) -> None:
        with Store(":memory:") as store:
            _seed(store)
            stats = build_weekly(store, days=7)
        self.assertEqual(stats.days, 7)
        self.assertGreater(stats.delta["readiness"] or 0, 0)
        self.assertIsNotNone(stats.best_day)
        self.assertIsNotNone(stats.worst_day)

    def test_markdown_and_llm(self) -> None:
        with Store(":memory:") as store:
            _seed(store)
            text = weekly_markdown(
                store,
                days=7,
                use_llm=True,
                llm_runner=lambda prompt: "Неделя была ровной.",
            )
        self.assertIn("Неделя", text)
        self.assertIn("Фокус", text)
        self.assertIn("Разбор", text)
        self.assertIn("Неделя была ровной.", text)

    def test_prompt(self) -> None:
        with Store(":memory:") as store:
            _seed(store)
            stats = build_weekly(store, days=7)
        prompt = weekly_prompt(stats, "норма", "прогулка")
        self.assertIn("недельный обзор", prompt)
        self.assertIn("сон-долг", prompt)

    def test_empty(self) -> None:
        with Store(":memory:") as store:
            text = weekly_markdown(store, days=7)
        self.assertIn("Неделя", text)
        self.assertIn("—", text)


if __name__ == "__main__":
    unittest.main()
