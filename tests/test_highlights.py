from __future__ import annotations

import unittest
from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.highlights import build_highlights
from oura_copilot.util import local_today


def _seed(store: Store, readiness: list[int], hrv: list[int] | None = None) -> None:
    today = local_today()
    days = len(readiness)
    readiness_docs = []
    sleep_docs = []
    for index, score in enumerate(readiness):
        day = (today - timedelta(days=days - 1 - index)).isoformat()
        readiness_docs.append({"id": day, "day": day, "score": score})
        sleep_docs.append(
            {
                "id": day,
                "day": day,
                "total_sleep_duration": 8 * 3600,
                "deep_sleep_duration": 3600,
                "rem_sleep_duration": 3600,
                "average_hrv": (hrv or [50] * days)[index],
                "average_heart_rate": 55,
                "bedtime_start": f"{day}T23:00:00+00:00",
                "bedtime_end": f"{day}T07:00:00+00:00",
            }
        )
    store.upsert_documents("daily_readiness", readiness_docs)
    store.upsert_documents("daily_sleep", [{"id": doc["id"], "day": doc["day"], "score": 80} for doc in sleep_docs])
    store.upsert_documents("sleep", sleep_docs)


class HighlightsTests(unittest.TestCase):
    def test_high_readiness_highlight(self) -> None:
        with Store(":memory:") as store:
            _seed(store, [70, 70, 70, 70, 70, 70, 95])
            items = build_highlights(store)
        titles = [item.title for item in items]
        self.assertTrue(any("Readiness +" in title for title in titles))
        self.assertLessEqual(len(items), 4)
        self.assertEqual(set(items[0].as_dict()), {"tone", "icon", "title", "detail"})

    def test_low_hrv_highlight(self) -> None:
        with Store(":memory:") as store:
            _seed(store, [80] * 8, hrv=[50, 50, 50, 50, 50, 50, 50, 20])
            items = build_highlights(store)
        self.assertTrue(any("HRV" in item.title for item in items))

    def test_empty(self) -> None:
        with Store(":memory:") as store:
            items = build_highlights(store)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].tone, "info")


if __name__ == "__main__":
    unittest.main()
