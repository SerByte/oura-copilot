from __future__ import annotations

import unittest
from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.pulse import build_pulse, pulse_markdown, sparkline
from oura_copilot.util import local_now


class PulseTests(unittest.TestCase):
    def test_summary_and_downsampling(self) -> None:
        now = local_now()
        documents = []
        for index in range(20):
            documents.append(
                {
                    "id": f"hr-{index}",
                    "timestamp": (now - timedelta(minutes=60 - index * 3)).isoformat(),
                    "bpm": 50 + index,
                }
            )
        with Store(":memory:") as store:
            store.upsert_documents("heartrate", documents)
            data = build_pulse(store, hours=12)
        self.assertFalse(data.empty)
        self.assertEqual(data.samples, 20)
        self.assertAlmostEqual(data.average or 0, 59.5)
        self.assertEqual(data.minimum, 50)
        self.assertEqual(data.maximum, 69)
        self.assertIsNotNone(data.start)
        self.assertIsNotNone(data.end)
        payload = data.as_dict(max_points=10)
        self.assertLessEqual(len(payload["points"]), 10)
        self.assertEqual(payload["min"], 50)
        self.assertEqual(payload["max"], 69)

    def test_sparkline(self) -> None:
        line = sparkline([50, 55, 60, 65, 70])
        self.assertEqual(len(line), 5)
        self.assertIn("▁", line)
        self.assertIn("█", line)
        self.assertEqual(len(sparkline(list(range(200)), width=40)), 40)

    def test_empty_and_markdown(self) -> None:
        with Store(":memory:") as store:
            data = build_pulse(store)
            text = pulse_markdown(store)
        self.assertTrue(data.empty)
        self.assertIn("Нет сырых замеров", text)
        self.assertIn("--include-heart-rate", text)

    def test_markdown_with_data(self) -> None:
        now = local_now()
        with Store(":memory:") as store:
            store.upsert_documents(
                "heartrate",
                [
                    {
                        "id": f"hr-{index}",
                        "timestamp": (now - timedelta(minutes=30 - index)).isoformat(),
                        "bpm": 52 + index % 8,
                    }
                    for index in range(20)
                ],
            )
            text = pulse_markdown(store)
        self.assertIn("Пульс", text)
        self.assertIn("Средний", text)
        self.assertIn("Ночной покой", text)


if __name__ == "__main__":
    unittest.main()
