from __future__ import annotations

import unittest

from oura_copilot.briefing import briefing_text, strip_markdown, weather_line
from oura_copilot.db import Store
from oura_copilot.util import local_today

from .fixtures import seed_store


class BriefingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        seed_store(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_weather_line(self) -> None:
        line = weather_line(
            {
                "temperature": 5,
                "feels_like": 2,
                "max": 5,
                "min": 3,
                "code": 3,
                "precip_probability": 40,
            },
            city="Москва",
        )
        self.assertIn("Погода — Москва", line)
        self.assertIn("+5 °C", line)
        self.assertIn("пасмурно", line)
        self.assertIn("осадки 40%", line)

    def test_briefing_contains_sleep_weather_calendar(self) -> None:
        text = briefing_text(
            self.store,
            weather={
                "temperature": 5,
                "feels_like": 2,
                "max": 5,
                "min": 3,
                "code": 3,
                "precip_probability": 0,
            },
            events=[{"time": "10:00", "title": "Созвон", "all_day": False}],
            city="Москва",
        )
        self.assertIn("сон", text)
        self.assertIn("readiness", text)
        self.assertIn("Погода — Москва", text)
        self.assertIn("10:00 — Созвон", text)

    def test_briefing_mentions_weak_readiness_link(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": "ready-weak",
                        "day": local_today().isoformat(),
                        "score": 60,
                        "contributors": {"previous_night": 27, "resting_heart_rate": 84},
                    }
                ],
            )
            text = briefing_text(
                store, include_weather=False, include_calendar=False
            )
        self.assertIn("Слабое звено readiness — прошлая ночь 27", text)

    def test_strip_markdown(self) -> None:
        self.assertEqual(strip_markdown("**жирный** и `код`"), "жирный и код")


if __name__ == "__main__":
    unittest.main()
