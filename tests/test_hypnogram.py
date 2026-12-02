from __future__ import annotations

import unittest

from oura_copilot.db import Store
from oura_copilot.hypnogram import (
    build_hypnogram,
    hypnogram_markdown,
)


def _seed_sleep(store: Store, day: str = "2026-11-10") -> None:
    phases = "1" * 20 + "2" * 40 + "3" * 10 + "4" * 14
    store.upsert_documents(
        "sleep",
        [
            {
                "id": f"sleep-{day}",
                "day": day,
                "type": "long_sleep",
                "bedtime_start": f"{day}T23:00:00+00:00",
                "bedtime_end": f"{day}T23:42:00+00:00",
                "sleep_phase_30_sec": phases,
                "deep_sleep_duration": 20 * 30,
                "light_sleep_duration": 40 * 30,
                "rem_sleep_duration": 10 * 30,
                "awake_time": 14 * 30,
            }
        ],
    )


class HypnogramTests(unittest.TestCase):
    def test_phase_mapping_and_counts(self) -> None:
        with Store(":memory:") as store:
            _seed_sleep(store)
            data = build_hypnogram(store)
        self.assertIsNotNone(data)
        assert data is not None
        self.assertEqual(data.day, "2026-11-10")
        self.assertEqual(data.total_min, 42)
        self.assertEqual(len(data.segments), 4)
        self.assertAlmostEqual(data.counts["deep"], 10)
        self.assertAlmostEqual(data.counts["light"], 20)
        self.assertAlmostEqual(data.counts["rem"], 5)
        self.assertAlmostEqual(data.counts["awake"], 7)
        self.assertEqual(data.awakenings, 1)
        self.assertAlmostEqual(data.longest_deep_min, 10)

    def test_compact_and_markdown(self) -> None:
        with Store(":memory:") as store:
            _seed_sleep(store)
            data = build_hypnogram(store)
            text = hypnogram_markdown(store)
        assert data is not None
        compact = data.compact()
        self.assertEqual(len(compact), 9)
        self.assertTrue(compact.startswith("d"))
        self.assertIn("Гипнограмма", text)
        self.assertIn("Пробуждений", text)

    def test_default_mapping_without_durations(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "sleep",
                [
                    {
                        "id": "sleep-default",
                        "day": "2026-11-10",
                        "sleep_phase_5_min": "1234",
                    }
                ],
            )
            data = build_hypnogram(store)
        assert data is not None
        self.assertAlmostEqual(data.counts["deep"], 5)
        self.assertAlmostEqual(data.counts["light"], 5)
        self.assertAlmostEqual(data.counts["rem"], 5)
        self.assertAlmostEqual(data.counts["awake"], 5)

    def test_empty(self) -> None:
        with Store(":memory:") as store:
            self.assertIsNone(build_hypnogram(store))
            self.assertIn("Нет фаз", hypnogram_markdown(store))


if __name__ == "__main__":
    unittest.main()
