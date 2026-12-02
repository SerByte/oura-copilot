from __future__ import annotations

import unittest

from oura_copilot.breakdown import (
    breakdown_markdown,
    build_breakdown,
    build_breakdown_trend,
)
from oura_copilot.db import Store


class BreakdownTests(unittest.TestCase):
    def test_items_order_and_null_filtering(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": "ready-1",
                        "day": "2026-11-11",
                        "score": 60,
                        "contributors": {
                            "previous_night": 27,
                            "recovery_index": 35,
                            "resting_heart_rate": 84,
                            "hrv_balance": None,
                            "body_temperature": 91,
                        },
                    }
                ],
            )
            store.upsert_documents(
                "daily_sleep",
                [
                    {
                        "id": "sleep-1",
                        "day": "2026-11-11",
                        "score": 48,
                        "contributors": {
                            "total_sleep": 26,
                            "efficiency": 83,
                            "rem_sleep": 20,
                            "deep_sleep": 62,
                        },
                    }
                ],
            )
            data = build_breakdown(store, "2026-11-11")
        assert data is not None
        self.assertEqual(data["readiness"]["score"], 60)
        self.assertEqual(data["sleep"]["score"], 48)
        self.assertEqual(
            [item["key"] for item in data["readiness"]["items"]],
            ["previous_night", "recovery_index", "resting_heart_rate", "body_temperature"],
        )
        self.assertEqual(
            [item["key"] for item in data["sleep"]["items"]],
            ["total_sleep", "efficiency", "rem_sleep", "deep_sleep"],
        )
        self.assertEqual(data["readiness"]["items"][0]["label"], "Прошлая ночь")

    def test_latest_document_wins(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": "old",
                        "day": "2026-11-11",
                        "score": 80,
                        "contributors": {"previous_night": 80},
                    },
                    {
                        "id": "new",
                        "day": "2026-11-11",
                        "score": 60,
                        "contributors": {"previous_night": 27},
                    },
                ],
            )
            with store.conn:
                store.conn.execute(
                    "UPDATE documents SET fetched_at = '2026-11-11T09:00:00+00:00' WHERE id = 'old'"
                )
                store.conn.execute(
                    "UPDATE documents SET fetched_at = '2026-11-11T10:00:00+00:00' WHERE id = 'new'"
                )
            data = build_breakdown(store, "2026-11-11")
        assert data is not None
        self.assertEqual(data["readiness"]["score"], 60)
        self.assertEqual(data["readiness"]["items"][0]["value"], 27)

    def test_breakdown_trend_averages(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": "trend-1",
                        "day": "2026-11-10",
                        "score": 60,
                        "contributors": {
                            "previous_night": 40,
                            "resting_heart_rate": 70,
                        },
                    },
                    {
                        "id": "trend-2",
                        "day": "2026-11-11",
                        "score": 70,
                        "contributors": {
                            "previous_night": 50,
                            "resting_heart_rate": 80,
                        },
                    },
                    {
                        "id": "trend-3",
                        "day": "2026-11-12",
                        "score": 80,
                        "contributors": {
                            "previous_night": 60,
                            "resting_heart_rate": 90,
                        },
                    },
                ],
            )
            trend = build_breakdown_trend(store, days=30)
        assert trend is not None
        self.assertEqual(trend["days"], 30)
        self.assertEqual(trend["nights"], 3)
        self.assertEqual(trend["readiness"]["score"], 70)
        items = {item["key"]: item for item in trend["readiness"]["items"]}
        self.assertEqual(items["previous_night"]["value"], 50)
        self.assertEqual(items["previous_night"]["samples"], 3)
        self.assertEqual(items["resting_heart_rate"]["value"], 80)

    def test_markdown_includes_month_trend(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": f"trend-md-{index}",
                        "day": day,
                        "score": 70,
                        "contributors": {
                            "previous_night": value,
                            "resting_heart_rate": 80,
                        },
                    }
                    for index, (day, value) in enumerate(
                        [("2026-11-10", 60), ("2026-11-11", 60), ("2026-11-12", 60)]
                    )
                ],
            )
            text = breakdown_markdown(store, "2026-11-12")
        self.assertIn("Среднее за 3 ночей", text)
        self.assertIn("слабое — **Прошлая ночь 60**", text)

    def test_breakdown_trend_needs_three_samples(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": "only",
                        "day": "2026-11-12",
                        "score": 80,
                        "contributors": {"previous_night": 80},
                    }
                ],
            )
            self.assertIsNone(build_breakdown_trend(store, days=30))

    def test_markdown_highlights_weakest(self) -> None:
        with Store(":memory:") as store:
            store.upsert_documents(
                "daily_readiness",
                [
                    {
                        "id": "ready-1",
                        "day": "2026-11-11",
                        "score": 60,
                        "contributors": {"previous_night": 27, "resting_heart_rate": 84},
                    }
                ],
            )
            text = breakdown_markdown(store, "2026-11-11")
        self.assertIn("Разбор оценки", text)
        self.assertIn("Слабое звено — **Прошлая ночь 27**", text)
        self.assertIn("Пульс покоя", text)

    def test_markdown_empty(self) -> None:
        with Store(":memory:") as store:
            self.assertIn("не отдала вклады", breakdown_markdown(store, "2026-11-11"))

    def test_empty(self) -> None:
        with Store(":memory:") as store:
            self.assertIsNone(build_breakdown(store, "2026-11-11"))


if __name__ == "__main__":
    unittest.main()
