from __future__ import annotations

import unittest
import zlib
from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.experiments import start_experiment
from oura_copilot.tags import add_tag
from oura_copilot.util import local_today
from oura_copilot.wrapped import (
    build_wrapped,
    wrapped_caption,
    wrapped_html,
    wrapped_markdown,
)


class WrappedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        today = local_today()
        readiness = []
        sleep = []
        periods = []
        health = []
        for index in range(30):
            day = (today - timedelta(days=29 - index)).isoformat()
            score = 60 + (index % 10) * 3
            readiness.append({"id": day, "day": day, "score": score})
            sleep.append({"id": day, "day": day, "score": score - 2})
            periods.append(
                {
                    "id": day,
                    "day": day,
                    "total_sleep_duration": (7 if index % 3 else 6) * 3600,
                    "deep_sleep_duration": 3600,
                    "rem_sleep_duration": 3600,
                    "efficiency": 90,
                    "latency": 600,
                    "average_hrv": 50,
                    "average_heart_rate": 55,
                    "bedtime_start": f"{day}T{22 + (index % 3):02d}:30:00+00:00",
                }
            )
            health.append(
                {"id": day, "day": day, "steps": 8000 + index * 100}
            )
        self.store.upsert_documents("daily_readiness", readiness)
        self.store.upsert_documents("daily_sleep", sleep)
        self.store.upsert_documents("sleep", periods)
        self.store.upsert_documents("health_daily", health)
        add_tag(self.store, "кофеин")

    def tearDown(self) -> None:
        self.store.close()

    def test_stats(self) -> None:
        stats = build_wrapped(self.store, days=30)
        self.assertEqual(stats.days, 30)
        self.assertIsNotNone(stats.avg_readiness)
        self.assertIsNotNone(stats.avg_sleep_hours)
        self.assertGreater(stats.total_steps, 200_000)
        self.assertGreater(stats.sleep_debt, 0)
        self.assertEqual(stats.tags[0][0], "кофеин")
        self.assertIsNotNone(stats.best_day)
        self.assertIsNotNone(stats.worst_day)
        self.assertNotEqual(stats.best_score, stats.worst_score)

    def test_markdown_and_html(self) -> None:
        stats = build_wrapped(self.store, days=30)
        markdown = wrapped_markdown(stats)
        self.assertIn("Oura Wrapped", markdown)
        self.assertIn("Суперлативы", markdown)
        self.assertIn("кофеин", markdown)

        raw = wrapped_html(stats).encode("utf-8")
        self.assertLessEqual(len(raw), 32768)
        self.assertLessEqual(len(zlib.compress(raw, 9)), 4096)
        self.assertIn(b"OURA WRAPPED", raw)
        self.assertIn("Oura Wrapped", wrapped_caption(stats))

    def test_empty_store(self) -> None:
        with Store(":memory:") as store:
            stats = build_wrapped(store, days=30)
        self.assertIsNone(stats.avg_readiness)
        self.assertEqual(stats.total_steps, 0)
        self.assertIn("Oura Wrapped", wrapped_markdown(stats))

    def test_experiments_count(self) -> None:
        start_experiment(self.store, "без кофе", days=7)
        stats = build_wrapped(self.store, days=30)
        self.assertEqual(stats.experiments, 1)


if __name__ == "__main__":
    unittest.main()
