from __future__ import annotations

import json
import unittest
from datetime import timedelta

from oura_copilot.coach import build_plan, coach_ics, coach_markdown, plan_json
from oura_copilot.db import Store
from oura_copilot.util import local_today


def _seed(store: Store, readiness: float, sleep_hours: float, days: int = 28) -> None:
    today = local_today()
    readiness_docs = []
    sleep_docs = []
    period_docs = []
    for index in range(days):
        day = (today - timedelta(days=days - 1 - index)).isoformat()
        readiness_docs.append(
            {"id": day, "day": day, "score": readiness, "temperature_deviation": 0.0}
        )
        sleep_docs.append({"id": day, "day": day, "score": readiness})
        period_docs.append(
            {
                "id": day,
                "day": day,
                "total_sleep_duration": int(sleep_hours * 3600),
                "deep_sleep_duration": 3600,
                "rem_sleep_duration": 3600,
                "efficiency": 90,
                "latency": 600,
                "average_hrv": 55,
                "average_heart_rate": 55,
                "lowest_heart_rate": 50,
                "average_breath": 14.0,
                "bedtime_start": f"{day}T23:00:00+00:00",
                "bedtime_end": f"{day}T07:00:00+00:00",
            }
        )
    store.upsert_documents("daily_readiness", readiness_docs)
    store.upsert_documents("daily_sleep", sleep_docs)
    store.upsert_documents("sleep", period_docs)


class CoachTests(unittest.TestCase):
    def test_green_plan(self) -> None:
        with Store(":memory:") as store:
            _seed(store, readiness=88, sleep_hours=8.2)
            plan = build_plan(store)
        self.assertEqual(plan.status, "green")
        self.assertEqual(plan.focus, "держать ритм")
        self.assertIn("Силовая", plan.training)
        self.assertLess(plan.sleep_debt, 1)

    def test_red_plan(self) -> None:
        with Store(":memory:") as store:
            _seed(store, readiness=48, sleep_hours=5.2)
            plan = build_plan(store)
        self.assertEqual(plan.status, "red")
        self.assertIn("Восстановление", plan.training)
        self.assertGreater(plan.sleep_debt, 10)

    def test_unknown_plan(self) -> None:
        with Store(":memory:") as store:
            plan = build_plan(store)
        self.assertEqual(plan.status, "unknown")
        self.assertIn("Нет дневных данных", plan.reasons[0])

    def test_markdown_and_ics(self) -> None:
        with Store(":memory:") as store:
            _seed(store, readiness=72, sleep_hours=6.8)
            plan = build_plan(store)
        markdown = coach_markdown(plan)
        self.assertIn("План на", markdown)
        self.assertIn("Отбой", markdown)
        self.assertIn("Почему", markdown)

        ics = coach_ics(plan)
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("BEGIN:VEVENT", ics)
        self.assertIn("DTSTART:", ics)
        self.assertEqual(ics.count("BEGIN:VEVENT"), 2)

        payload = json.loads(plan_json(plan))
        self.assertEqual(payload["day"], plan.day)


if __name__ == "__main__":
    unittest.main()
