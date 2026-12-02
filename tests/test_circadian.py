from __future__ import annotations

import unittest
from datetime import timedelta

from oura_copilot.circadian import build_circadian
from oura_copilot.coach import build_plan
from oura_copilot.db import Store
from oura_copilot.util import local_today


def _seed(store: Store, days: int = 21, weekend_shift: int = 0) -> None:
    today = local_today()
    periods = []
    for index in range(days):
        day_date = today - timedelta(days=days - 1 - index)
        day = day_date.isoformat()
        bedtime = (23 * 60 + (weekend_shift if day_date.weekday() >= 5 else 0)) % 1440
        periods.append(
            {
                "id": day,
                "day": day,
                "total_sleep_duration": 8 * 3600,
                "deep_sleep_duration": 3600,
                "rem_sleep_duration": 3600,
                "efficiency": 90,
                "latency": 600,
                "average_hrv": 50,
                "average_heart_rate": 55,
                "bedtime_start": f"{day}T{bedtime // 60:02d}:{bedtime % 60:02d}:00+00:00",
                "bedtime_end": f"{day}T07:00:00+00:00",
            }
        )
    store.upsert_documents("sleep", periods)
    store.upsert_documents(
        "daily_readiness",
        [{"id": row["day"], "day": row["day"], "score": 80} for row in periods],
    )
    store.upsert_documents(
        "daily_sleep",
        [{"id": row["day"], "day": row["day"], "score": 80} for row in periods],
    )


class CircadianTests(unittest.TestCase):
    def test_regular_schedule(self) -> None:
        with Store(":memory:") as store:
            _seed(store)
            plan = build_circadian(store, bedtime="23:00", wake="07:00")
        self.assertEqual(plan.caffeine_cutoff, "15:00")
        self.assertEqual(plan.light_window, "08:00–10:00")
        self.assertTrue((plan.midpoint or "").startswith("03:0"))
        self.assertLessEqual(plan.regularity_min or 0, 10)
        self.assertLessEqual(plan.social_jetlag_min or 0, 10)

    def test_social_jetlag(self) -> None:
        with Store(":memory:") as store:
            _seed(store, weekend_shift=120)
            plan = build_circadian(store)
        self.assertIsNotNone(plan.social_jetlag_min)
        self.assertGreater(plan.social_jetlag_min or 0, 0)

    def test_coach_includes_circadian(self) -> None:
        with Store(":memory:") as store:
            _seed(store)
            plan = build_plan(store)
        self.assertIsNotNone(plan.caffeine_cutoff)
        self.assertIsNotNone(plan.light_window)
        self.assertFalse(plan.sick)


if __name__ == "__main__":
    unittest.main()
