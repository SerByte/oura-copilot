from __future__ import annotations

import unittest
from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.detective import build_dataset, detective_markdown
from oura_copilot.tags import add_tag, remove_tag, tags_by_day, tags_markdown
from oura_copilot.util import local_today


class DetectiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        self.today = local_today()
        self.days = 60
        self._seed_days(self.days)

    def tearDown(self) -> None:
        self.store.close()

    def _seed_days(self, days: int) -> None:
        readiness = []
        activity = []
        sleep = []
        previous_steps = 5000
        for index in range(days):
            day = (self.today - timedelta(days=days - 1 - index)).isoformat()
            steps = 4000 + (index % 7) * 1200
            score = 55 + previous_steps / 400 + (index % 5) * 1.5
            activity.append(
                {"id": day, "day": day, "score": 70 + (index % 9), "steps": steps}
            )
            readiness.append(
                {
                    "id": day,
                    "day": day,
                    "score": round(score, 1),
                    "temperature_deviation": 0.1 * ((index % 3) - 1),
                }
            )
            sleep.append(
                {
                    "id": day,
                    "day": day,
                    "total_sleep_duration": 7 * 3600 + (index % 5) * 600,
                    "average_hrv": 45 + (index % 8),
                    "average_heart_rate": 52 + (index % 4),
                    "lowest_heart_rate": 48,
                    "average_breath": 14.2,
                    "efficiency": 90,
                    "latency": 300,
                    "bedtime_start": f"{day}T{22 + (index % 3):02d}:30:00+00:00",
                    "bedtime_end": f"{day}T07:00:00+00:00",
                }
            )
            previous_steps = steps
        self.store.upsert_documents("daily_activity", activity)
        self.store.upsert_documents("daily_readiness", readiness)
        self.store.upsert_documents("sleep", sleep)

    def test_finds_lagged_relationship(self) -> None:
        result = build_dataset(
            self.store,
            days=self.days,
            include_weather=False,
            include_calendar=False,
        )
        self.assertEqual(result.days_with_readiness, 60)
        top = result.findings[0]
        self.assertEqual(top.driver, "steps")
        self.assertEqual(top.outcome, "readiness")
        self.assertEqual(top.lag, 1)
        self.assertGreater(top.r, 0.8)
        self.assertLess(top.q, 0.05)

    def test_markdown_has_findings_and_experiment_hint(self) -> None:
        text = detective_markdown(
            self.store,
            days=self.days,
            include_weather=False,
            include_calendar=False,
        )
        self.assertIn("Детектив", text)
        self.assertIn("Шаги → Readiness (на следующий день)", text)
        self.assertIn("experiment start", text)
        self.assertIn("не причинность", text)

    def test_weather_and_calendar_merge(self) -> None:
        weather = {
            (self.today - timedelta(days=offset)).isoformat(): {
                "temp_mean": 5.0 + offset,
                "humidity": 90.0,
                "pressure": 1000.0,
                "precipitation": 0.0,
            }
            for offset in range(self.days)
        }
        calendar = {
            (self.today - timedelta(days=offset)).isoformat(): offset % 4
            for offset in range(self.days)
        }
        result = build_dataset(
            self.store,
            days=self.days,
            weather=weather,
            calendar=calendar,
        )
        row = result.rows[-1]
        self.assertIsNotNone(row["weather_temp"])
        self.assertIsNotNone(row["calendar_events"])

    def test_day_analysis(self) -> None:
        target = self.today.isoformat()
        text = detective_markdown(
            self.store,
            days=self.days,
            day=target,
            include_weather=False,
            include_calendar=False,
        )
        self.assertIn("Почему", text)
        self.assertIn("Readiness", text)

    def test_small_sample_message(self) -> None:
        with Store(":memory:") as store:
            day = self.today.isoformat()
            store.upsert_documents(
                "daily_readiness",
                [{"id": day, "day": day, "score": 80}],
            )
            text = detective_markdown(
                store, days=30, include_weather=False, include_calendar=False
            )
            self.assertIn("Данных пока мало", text)

    def test_tags_become_features(self) -> None:
        for offset in range(5):
            day = (self.today - timedelta(days=offset)).isoformat()
            add_tag(self.store, "кофеин", day=day)
        result = build_dataset(
            self.store,
            days=self.days,
            include_weather=False,
            include_calendar=False,
        )
        self.assertIn("кофеин", result.tag_names)
        self.assertIn("tag:кофеин", result.rows[-1])


class TagTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        self.today = local_today()

    def tearDown(self) -> None:
        self.store.close()

    def test_add_and_remove(self) -> None:
        document = add_tag(self.store, "#алкоголь", note="2 бокала")
        self.assertEqual(document["tag"], "алкоголь")
        self.assertEqual(document["day"], self.today.isoformat())
        self.assertEqual(tags_by_day(self.store)[self.today.isoformat()], ["алкоголь"])

        self.assertIn("алкоголь", tags_markdown(self.store))
        self.assertTrue(remove_tag(self.store, "алкоголь"))
        self.assertFalse(remove_tag(self.store, "алкоголь"))
        self.assertEqual(tags_by_day(self.store), {})

    def test_empty_tag(self) -> None:
        with self.assertRaises(ValueError):
            add_tag(self.store, "  ")


if __name__ == "__main__":
    unittest.main()
