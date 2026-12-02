from __future__ import annotations

import unittest

from oura_copilot.db import Store


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_upsert_and_series(self) -> None:
        self.store.upsert_documents(
            "daily_sleep",
            [
                {"id": "a", "day": "2026-11-08", "score": 70},
                {"id": "b", "day": "2026-11-09", "score": 80},
            ],
        )
        self.assertEqual(self.store.counts()["daily_sleep"], 2)
        series = self.store.series("daily_sleep")
        self.assertEqual(series["2026-11-09"]["score"], 80)
        self.assertEqual(self.store.latest_day(), "2026-11-09")

    def test_upsert_updates_existing(self) -> None:
        self.store.upsert_documents(
            "daily_sleep", [{"id": "a", "day": "2026-11-09", "score": 70}]
        )
        self.store.upsert_documents(
            "daily_sleep", [{"id": "a", "day": "2026-11-09", "score": 85}]
        )
        self.assertEqual(self.store.counts()["daily_sleep"], 1)
        self.assertEqual(self.store.latest_document("daily_sleep")["score"], 85)

    def test_views(self) -> None:
        self.store.upsert_documents(
            "daily_sleep", [{"id": "s", "day": "2026-11-09", "score": 80}]
        )
        self.store.upsert_documents(
            "daily_readiness",
            [{"id": "r", "day": "2026-11-09", "score": 75}],
        )
        self.store.upsert_documents(
            "daily_activity",
            [{"id": "a", "day": "2026-11-09", "score": 70, "steps": 8000}],
        )
        columns, rows = self.store.query("SELECT * FROM v_daily")
        self.assertIn("sleep_score", columns)
        self.assertEqual(rows[0]["sleep_score"], 80)
        self.assertEqual(rows[0]["steps"], 8000)

    def test_query_rejects_writes(self) -> None:
        with self.assertRaises(ValueError):
            self.store.query("DELETE FROM documents")

    def test_sync_state(self) -> None:
        self.store.set_sync_state("daily_sleep", "2026-11-09", 3)
        state = self.store.get_sync_state("daily_sleep")
        self.assertIsNotNone(state)
        self.assertEqual(state["last_end"], "2026-11-09")
        self.assertEqual(state["documents"], 3)


if __name__ == "__main__":
    unittest.main()
