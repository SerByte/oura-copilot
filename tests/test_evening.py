from __future__ import annotations

import unittest

from oura_copilot.briefing import tomorrow_weather_line
from oura_copilot.db import Store
from oura_copilot.evening import evening_markdown

from .fixtures import seed_store


class EveningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        seed_store(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_digest_has_today_and_tomorrow(self) -> None:
        text = evening_markdown(self.store)
        self.assertIn("Итоги дня", text)
        self.assertIn("readiness", text)
        self.assertIn("сон-долг", text)
        self.assertIn("Завтра:", text)
        self.assertIn("Окно сна", text)
        self.assertIn("не медицинская рекомендация", text)

    def test_empty_store(self) -> None:
        with Store(":memory:") as store:
            self.assertIn("Нет данных", evening_markdown(store))

    def test_tomorrow_weather_line(self) -> None:
        line = tomorrow_weather_line(
            {
                "tomorrow_min": 2.0,
                "tomorrow_max": 9.0,
                "tomorrow_code": 61,
                "tomorrow_precip_probability": 70,
            },
            "Дублин",
        )
        self.assertIn("Завтра — Дублин", line)
        self.assertIn("+2…+9 °C", line)
        self.assertIn("дождь", line)
        self.assertIn("осадки 70%", line)


if __name__ == "__main__":
    unittest.main()
