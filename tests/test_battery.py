from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from oura_copilot.battery import battery_forecast
from oura_copilot.db import Store

START = datetime(2026, 11, 10, 8, 0, tzinfo=timezone.utc)


def _doc(hours: float, level: float, charging: bool = False) -> dict:
    return {
        "timestamp": (START + timedelta(hours=hours)).isoformat().replace("+00:00", "Z"),
        "level": level,
        "charging": charging,
        "in_charger": charging,
    }


class BatteryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_empty_store(self) -> None:
        forecast = battery_forecast(self.store)
        self.assertIsNone(forecast.level)
        self.assertEqual(forecast.status, "insufficient")

    def test_linear_discharge_forecast(self) -> None:
        documents = [
            _doc(hour, 80 - hour * 0.5) for hour in range(0, 41, 5)
        ]
        self.store.upsert_documents("ring_battery_level", documents)
        forecast = battery_forecast(self.store)
        self.assertEqual(forecast.status, "ok")
        self.assertEqual(forecast.level, 60)
        self.assertAlmostEqual(forecast.rate_per_day or 0, 12.0, places=1)
        self.assertAlmostEqual(forecast.days_left or 0, 5.0, places=1)
        self.assertIn("≈5 дн", forecast.summary)

    def test_charging(self) -> None:
        self.store.upsert_documents(
            "ring_battery_level",
            [_doc(0, 40), _doc(1, 45), _doc(2, 50, charging=True)],
        )
        forecast = battery_forecast(self.store)
        self.assertTrue(forecast.charging)
        self.assertEqual(forecast.status, "charging")
        self.assertIn("заряжается", forecast.summary)

    def test_only_current_segment_after_charge(self) -> None:
        documents = [
            _doc(0, 90),
            _doc(10, 80),
            _doc(20, 70, charging=True),
            _doc(21, 75),
            _doc(31, 70),
            _doc(41, 65),
            _doc(51, 60),
        ]
        self.store.upsert_documents("ring_battery_level", documents)
        forecast = battery_forecast(self.store)
        self.assertEqual(forecast.status, "ok")
        self.assertEqual(forecast.samples, 4)
        self.assertAlmostEqual(forecast.rate_per_day or 0, 12.0, places=1)

    def test_stable_level(self) -> None:
        self.store.upsert_documents(
            "ring_battery_level",
            [_doc(hour, 55) for hour in range(0, 13, 3)],
        )
        forecast = battery_forecast(self.store)
        self.assertEqual(forecast.status, "stable")
        self.assertIsNone(forecast.days_left)


if __name__ == "__main__":
    unittest.main()
