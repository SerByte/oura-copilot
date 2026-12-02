from __future__ import annotations

import unittest
from datetime import date

from oura_copilot.util import (
    date_range,
    format_clock,
    format_duration,
    format_temp,
    mean,
    minutes_from_midnight,
    pearson,
    sparkline,
    stdev,
)


class UtilTests(unittest.TestCase):
    def test_date_range_ascending(self) -> None:
        values = date_range(date(2026, 11, 9), 3)
        self.assertEqual(
            [value.isoformat() for value in values],
            ["2026-11-07", "2026-11-08", "2026-11-09"],
        )

    def test_format_duration(self) -> None:
        self.assertEqual(format_duration(27000), "7 ч 30 мин")
        self.assertEqual(format_duration(600), "10 мин")
        self.assertEqual(format_duration(None), "—")

    def test_format_clock_wraps(self) -> None:
        self.assertEqual(format_clock(83400), "23:10")
        self.assertEqual(format_clock(87000), "00:10")
        self.assertEqual(format_clock(-600), "23:50")

    def test_format_temp(self) -> None:
        self.assertEqual(format_temp(0.2), "+0.2 °C")
        self.assertEqual(format_temp(-0.4), "-0.4 °C")

    def test_sparkline(self) -> None:
        chart = sparkline([1, 2, 3, 2, 1])
        self.assertEqual(len(chart), 5)
        self.assertNotEqual(len(set(chart)), 0)
        self.assertEqual(sparkline([]), "")

    def test_stats(self) -> None:
        self.assertAlmostEqual(mean([1, 2, 3, None]), 2.0)
        self.assertAlmostEqual(stdev([1, 2, 3]), 1.0)
        self.assertAlmostEqual(pearson([1, 2, 3], [2, 4, 6]) or 0, 1.0)
        self.assertIsNone(pearson([1, 2, 3], [1, 1, 1]))

    def test_minutes_from_midnight(self) -> None:
        self.assertAlmostEqual(
            minutes_from_midnight("2026-11-09T23:10:00+03:00") or 0,
            23 * 60 + 10,
        )


if __name__ == "__main__":
    unittest.main()
