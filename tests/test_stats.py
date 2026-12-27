"""Тесты plbot/stats.py: дневной журнал, агрегаты и текстовые графики."""
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import plbot.stats as st


def _day(sales=0, sales_sum=0.0, refunds=0, refund_sum=0.0, raises=0.0, reviews=0):
    return {
        "sales_count": sales,
        "sales_sum": sales_sum,
        "refund_count": refunds,
        "refund_sum": refund_sum,
        "raises_sum": raises,
        "reviews_count": reviews,
        "items": {},
    }


class TestDailyValues(unittest.TestCase):
    def setUp(self):
        self.today = date.today()
        st._stats.daily = {
            (self.today - timedelta(days=1)).isoformat(): _day(sales=2, sales_sum=3200.5),
            self.today.isoformat(): _day(sales=4, sales_sum=12450.0, raises=30.0),
        }

    def tearDown(self):
        st._stats.daily = {}

    def test_week_has_seven_days_ordered(self):
        values = st.daily_values("week")
        self.assertEqual(len(values), 7)
        dates = [v["date"] for v in values]
        self.assertEqual(dates[0], (self.today - timedelta(days=6)).isoformat())
        self.assertEqual(dates[-1], self.today.isoformat())

    def test_missing_days_are_zero(self):
        values = st.daily_values("week")
        empty = [v for v in values if v["sales_count"] == 0]
        self.assertEqual(len(empty), 5)

    def test_values_match_journal(self):
        values = st.daily_values("week")
        self.assertEqual(values[-1]["sales_sum"], 12450.0)
        self.assertEqual(values[-1]["raises_sum"], 30.0)
        self.assertEqual(values[-2]["sales_count"], 2)

    def test_bad_period_raises(self):
        with self.assertRaises(ValueError):
            st.daily_values("year")


class TestRenderChart(unittest.TestCase):
    def setUp(self):
        self.today = date.today()
        st._stats.daily = {
            self.today.isoformat(): _day(sales=4, sales_sum=12450.0),
            (self.today - timedelta(days=1)).isoformat(): _day(sales=2, sales_sum=3200.5),
        }

    def tearDown(self):
        st._stats.daily = {}

    def test_lines_count_matches_period(self):
        lines = st.render_daily_chart("week", "sales_sum")
        self.assertEqual(len(lines), 7)

    def test_max_day_is_full_bar(self):
        lines = st.render_daily_chart("week", "sales_sum")
        # Последняя строка (сегодня) — максимум: полный столбик из 14 блоков
        self.assertIn("█" * 14, lines[-1])
        self.assertIn("12 450₽", lines[-1])

    def test_smaller_day_shorter_bar(self):
        lines = st.render_daily_chart("week", "sales_sum")
        bar_line = lines[-2]
        bar = bar_line.split("│")[1].split()[0]
        self.assertLess(len(bar.replace("▅", "")), 14)

    def test_zero_day_shows_dash(self):
        st._stats.daily[self.today.isoformat()] = _day()
        lines = st.render_daily_chart("week", "sales_sum")
        self.assertTrue(lines[-1].endswith("│—"))

    def test_counts_have_space_before_unit(self):
        lines = st.render_daily_chart("week", "sales_count")
        self.assertIn("4 шт", lines[-1])

    def test_unknown_metric_falls_back(self):
        lines = st.render_daily_chart("week", "nonsense")
        self.assertEqual(len(lines), 7)

    def test_empty_journal_all_dashes(self):
        st._stats.daily = {}
        lines = st.render_daily_chart("week", "sales_sum")
        self.assertEqual(len(lines), 7)
        self.assertTrue(all(line.endswith("│—") for line in lines))


class TestChartTotal(unittest.TestCase):
    def setUp(self):
        self.today = date.today()
        st._stats.daily = {
            self.today.isoformat(): _day(sales=4, sales_sum=12450.0),
            (self.today - timedelta(days=1)).isoformat(): _day(sales=2, sales_sum=3200.55),
        }

    def tearDown(self):
        st._stats.daily = {}

    def test_total_sums_metric(self):
        self.assertEqual(st.chart_period_total("week", "sales_sum"), 15650.55)

    def test_total_unknown_metric_falls_back(self):
        self.assertEqual(st.chart_period_total("week", "nonsense"), 15650.55)


class TestLegacyHelpers(unittest.TestCase):
    def test_period_days_month_starts_at_first(self):
        today = date.today()
        keys = st.period_days("month", today)
        self.assertEqual(keys[0], today.replace(day=1).isoformat())
        self.assertEqual(keys[-1], today.isoformat())

    def test_summarize_days_counts(self):
        today = date.today()
        st._stats.daily = {
            today.isoformat(): _day(sales=3, sales_sum=900.0, refunds=1, refund_sum=100.0),
        }
        summary = st.summarize_days(st.period_days("week", today))
        self.assertEqual(summary["sales_count"], 3)
        self.assertEqual(summary["sales_sum"], 900.0)
        self.assertEqual(summary["refund_count"], 1)
        self.assertEqual(summary["best_day"]["sum"], 900.0)


if __name__ == "__main__":
    unittest.main()
