from __future__ import annotations

import unittest
from datetime import datetime, timezone

from oura_copilot.db import Store
from oura_copilot.insights import (
    forecast_accuracy,
    forecast_scenarios,
    heart_rate_baseline,
    project,
    radar,
    radar_markdown,
    save_forecast_snapshot,
    sleep_debt,
)
from oura_copilot.report import build_daily_rows
from oura_copilot.util import local_today

from .fixtures import seed_store


class InsightsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        seed_store(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_radar_has_all_signals(self) -> None:
        result = radar(self.store, days=8)
        self.assertEqual(result.day, local_today().isoformat())
        self.assertGreaterEqual(result.baseline_days, 7)
        self.assertIn(result.status, {"ok", "watch", "alert"})
        self.assertEqual(
            {signal.key for signal in result.signals},
            {"hrv", "rhr", "temp", "spo2", "breath", "readiness", "sleep", "stress"},
        )
        self.assertIn("Радар", radar_markdown(self.store, days=8))

    def test_radar_alerts_on_multiple_signals(self) -> None:
        today = local_today().isoformat()
        self.store.upsert_documents(
            "daily_readiness",
            [
                {
                    "id": "bad-readiness",
                    "day": today,
                    "score": 50,
                    "temperature_deviation": 0.8,
                }
            ],
        )
        self.store.upsert_documents(
            "sleep",
            [
                {
                    "id": "bad-sleep",
                    "day": today,
                    "total_sleep_duration": 28800,
                    "average_hrv": 20,
                    "average_heart_rate": 80,
                    "lowest_heart_rate": 70,
                }
            ],
        )
        result = radar(self.store, days=8)
        self.assertEqual(result.status, "alert")
        self.assertGreaterEqual(result.score, 50)

    def test_radar_insufficient_with_one_day(self) -> None:
        store = Store(":memory:")
        try:
            store.upsert_documents(
                "daily_readiness",
                [{"id": "one", "day": local_today().isoformat(), "score": 70}],
            )
            result = radar(store, days=7)
            self.assertEqual(result.status, "insufficient")
            self.assertEqual(result.baseline_days, 0)
        finally:
            store.close()

    def test_sleep_debt(self) -> None:
        rows = build_daily_rows(self.store, 8)
        debt, days, average = sleep_debt(rows, need_hours=8.0, days=8)
        self.assertGreater(debt, 0)
        self.assertEqual(days, 8)
        self.assertIsNotNone(average)

    def test_forecast(self) -> None:
        result = project(self.store, bedtime="23:00", wake="07:00")
        self.assertEqual(result.bedtime, "23:00")
        self.assertEqual(result.wake, "07:00")
        self.assertAlmostEqual(result.duration_hours, 7.87, places=1)
        self.assertGreaterEqual(result.sleep_score, 0)
        self.assertLessEqual(result.sleep_score, 100)
        self.assertGreaterEqual(result.readiness_score, 0)
        self.assertLessEqual(result.readiness_score, 100)
        self.assertIn(result.confidence, {"низкая", "средняя", "выше средней"})

    def test_forecast_accuracy(self) -> None:
        result = project(self.store, bedtime="23:00", wake="07:00")
        save_forecast_snapshot(self.store, result)
        self.store.upsert_documents(
            "daily_sleep",
            [{"id": f"actual-sleep-{result.day}", "day": result.day, "score": result.sleep_score - 5}],
        )
        self.store.upsert_documents(
            "daily_readiness",
            [
                {
                    "id": f"actual-readiness-{result.day}",
                    "day": result.day,
                    "score": result.readiness_score + 3,
                }
            ],
        )
        accuracy = forecast_accuracy(self.store, days=8)
        self.assertEqual(accuracy["sleep_samples"], 1)
        self.assertEqual(accuracy["mae_sleep"], 5.0)
        self.assertEqual(accuracy["bias_sleep"], 5.0)
        self.assertEqual(accuracy["mae_readiness"], 3.0)
        self.assertEqual(accuracy["bias_readiness"], -3.0)
        self.assertEqual(accuracy["last"]["day"], result.day)

    def test_forecast_accuracy_empty(self) -> None:
        accuracy = forecast_accuracy(self.store, days=8)
        self.assertEqual(accuracy["sleep_samples"], 0)
        self.assertIsNone(accuracy["mae_sleep"])
        self.assertIsNone(accuracy["last"])

    def test_forecast_after_midnight(self) -> None:
        result = project(self.store, bedtime="00:30", wake="07:00")
        self.assertAlmostEqual(result.duration_hours, 6.33, places=1)

    def test_forecast_scenarios(self) -> None:
        scenarios = forecast_scenarios(self.store, wake="07:00")
        self.assertEqual(len(scenarios), 5)
        self.assertEqual([scenario.bedtime for scenario in scenarios][0], "22:30")

    def test_heart_rate_baseline(self) -> None:
        now = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)
        self.store.upsert_documents(
            "heartrate",
            [
                {"timestamp": "2026-11-10T09:00:00Z", "bpm": 60},
                {"timestamp": "2026-11-10T10:00:00Z", "bpm": 64},
                {"timestamp": "2026-11-10T11:00:00Z", "bpm": 62},
            ],
        )
        baseline, count = heart_rate_baseline(self.store, days=2, now=now)
        self.assertEqual(count, 3)
        self.assertAlmostEqual(baseline or 0, 62.0)


if __name__ == "__main__":
    unittest.main()
