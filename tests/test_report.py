from __future__ import annotations

import unittest

from oura_copilot.db import Store
from oura_copilot.report import (
    report_markdown,
    sql_table,
    status,
    today_summary,
    trend,
    week_summary,
)

from .fixtures import seed_store


class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        seed_store(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_today(self) -> None:
        text = today_summary(self.store)
        self.assertIn("Oura", text)
        self.assertIn("Сон:", text)
        self.assertIn("Readiness:", text)
        self.assertIn("Activity:", text)
        self.assertIn("Оптимальное окно сна", text)
        self.assertIn("Батарея", text)

    def test_week(self) -> None:
        text = week_summary(self.store, days=7)
        self.assertIn("| Дата | Сон | Readiness | Activity |", text)
        self.assertIn("Среднее", text)
        self.assertIn("Δ к предыдущему периоду", text)

    def test_report(self) -> None:
        text = report_markdown(self.store, days=8)
        self.assertIn("# Oura: отчёт за 8 дней", text)
        self.assertIn("## Сон", text)
        self.assertIn("## Readiness", text)
        self.assertIn("## Корреляции", text)
        self.assertIn("## Наблюдения", text)
        self.assertIn("coffee", text)
        self.assertIn("running", text)
        self.assertIn("медицин", text)

    def test_trend(self) -> None:
        text = trend(self.store, "sleep", days=8)
        self.assertIn("Сон", text)
        self.assertIn("Среднее", text)
        self.assertIn("▁", text)
        with self.assertRaises(ValueError):
            trend(self.store, "nope")

    def test_status(self) -> None:
        text = status(self.store)
        self.assertIn("Oura Copilot", text)
        self.assertIn("База", text)

    def test_sql_table(self) -> None:
        text = sql_table(self.store, "SELECT day, sleep_score FROM v_daily ORDER BY day")
        self.assertIn("sleep_score", text)
        self.assertIn("2026-", text)


if __name__ == "__main__":
    unittest.main()
