from __future__ import annotations

import unittest
from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.experiments import (
    experiment_markdown,
    experiment_report,
    experiments_markdown,
    find_experiment,
    log_experiment,
    start_experiment,
    stop_experiment,
)
from oura_copilot.util import local_today


class ExperimentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        self.today = local_today()
        readiness = []
        sleep = []
        for offset in range(40):
            day = self.today - timedelta(days=39 - offset)
            score = 82 if offset % 2 == 0 else 68
            readiness.append(
                {"id": day.isoformat(), "day": day.isoformat(), "score": score}
            )
            sleep.append(
                {"id": day.isoformat(), "day": day.isoformat(), "score": score - 3}
            )
        self.store.upsert_documents("daily_readiness", readiness)
        self.store.upsert_documents("daily_sleep", sleep)

    def tearDown(self) -> None:
        self.store.close()

    def _start(self, **kwargs) -> dict:
        options = {
            "metric": "readiness",
            "days": 10,
            "start_day": (self.today - timedelta(days=9)).isoformat(),
        }
        options.update(kwargs)
        return start_experiment(self.store, "без кофе после 14:00", **options)

    def test_start_transliterates_and_validates(self) -> None:
        document = self._start()
        self.assertEqual(document["id"], "bez-kofe-posle-14-00")
        self.assertEqual(document["status"], "active")
        self.assertEqual(document["start"], (self.today - timedelta(days=9)).isoformat())
        self.assertEqual(document["end"], self.today.isoformat())

        with self.assertRaises(ValueError):
            start_experiment(self.store, "  ")
        with self.assertRaises(ValueError):
            start_experiment(self.store, "плохая метрика", metric="unknown")
        with self.assertRaises(ValueError):
            start_experiment(self.store, "слишком короткий", days=2)

    def test_duplicate_names_get_unique_ids(self) -> None:
        first = self._start()
        second = self._start()
        self.assertNotEqual(first["id"], second["id"])
        self.assertTrue(second["id"].startswith(first["id"]))

    def test_log_and_report(self) -> None:
        document = self._start()
        for offset in range(10):
            day = self.today - timedelta(days=9) + timedelta(days=offset)
            log_experiment(
                self.store,
                document["id"],
                adhered=offset % 2 == 0,
                day=day.isoformat(),
                note="тест",
            )

        report = experiment_report(self.store, document["id"])
        self.assertEqual(report.done_days, 5)
        self.assertEqual(report.skipped_days, 5)
        self.assertAlmostEqual(report.mean_done, 82.0)
        self.assertAlmostEqual(report.mean_skipped, 68.0)
        self.assertAlmostEqual(report.difference, 14.0)
        self.assertAlmostEqual(report.adherence, 50.0)
        self.assertIsNotNone(report.p_value)
        self.assertLess(report.p_value, 0.05)

        markdown = experiment_markdown(self.store, document["id"])
        self.assertIn("Эксперимент", markdown)
        self.assertIn("без кофе", markdown)
        self.assertIn("Соблюдено", markdown)
        self.assertIn("n-of-1", markdown)

    def test_log_outside_window(self) -> None:
        document = self._start()
        with self.assertRaises(ValueError):
            log_experiment(
                self.store,
                document["id"],
                adhered=True,
                day=(self.today - timedelta(days=30)).isoformat(),
            )

    def test_stop_and_list(self) -> None:
        document = self._start()
        stopped = stop_experiment(self.store, document["id"])
        self.assertEqual(stopped["status"], "stopped")
        self.assertEqual(find_experiment(self.store, document["id"])["status"], "stopped")

        markdown = experiments_markdown(self.store)
        self.assertIn("без кофе", markdown)
        self.assertIn("остановлен", markdown)
        self.assertIn("| `bez-kofe-posle-14-00` |", markdown)

    def test_unknown_experiment(self) -> None:
        with self.assertRaises(ValueError):
            experiment_report(self.store, "нет такого")
        with self.assertRaises(ValueError):
            stop_experiment(self.store, "нет такого")


if __name__ == "__main__":
    unittest.main()
