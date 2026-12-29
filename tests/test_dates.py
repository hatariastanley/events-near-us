import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate, event_utils  # noqa: E402


class DateTests(unittest.TestCase):
    def test_upcoming_weekend_on_monday(self):
        fri, sun = event_utils.upcoming_weekend(date(2026, 12, 28))
        self.assertEqual(fri, date(2027, 1, 1))
        self.assertEqual(sun, date(2027, 1, 3))

    def test_upcoming_weekend_keeps_current_weekend_fri_sat_sun(self):
        for d in (date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3)):
            fri, sun = event_utils.upcoming_weekend(d)
            self.assertEqual(fri, date(2027, 1, 1), d)
            self.assertEqual(sun, date(2027, 1, 3), d)

    def test_resolve_dates_across_year_boundary(self):
        start, end = date(2026, 12, 28), date(2027, 3, 28)
        self.assertEqual(event_utils.resolve_dates("Dec 31", start, end), [date(2026, 12, 31)])
        self.assertEqual(event_utils.resolve_dates("Jan 2", start, end), [date(2027, 1, 2)])
        self.assertEqual(event_utils.resolve_dates("Jan 2-3", start, end),
                         [date(2027, 1, 2), date(2027, 1, 3)])

    def test_notable_weekday_dates(self):
        notable = curate.notable_weekday_dates(2027)
        self.assertIn(date(2026, 12, 31), notable)
        self.assertIn(date(2027, 1, 18), notable)  # MLK Day
        self.assertIn(date(2027, 2, 15), notable)  # Presidents Day
        self.assertNotIn(date(2027, 1, 5), notable)

    def test_weekday_events_only_when_notable(self):
        wkmap = {(1, 1): "fri", (1, 2): "sat", (1, 3): "sun"}
        notable = curate.notable_weekday_dates(2027)
        start, end = date(2026, 12, 28), date(2027, 3, 28)

        new_years_eve = {
            "title": "First Night Raleigh",
            "event_date": "2026-12-31",
            "source": "raleighparent",
            "tags": ["family"],
        }
        out = curate.normalize_event(new_years_eve, wkmap, {"2027-01-01", "2027-01-02", "2027-01-03"},
                                     date(2026, 12, 28), notable, start, end)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["days"], [])
        self.assertEqual(out[0]["date"], "2026-12-31")

        ordinary_tuesday = {
            "title": "Random Tuesday Lecture",
            "event_date": "2027-01-05",
            "source": "raleighparent",
            "tags": ["family"],
        }
        out = curate.normalize_event(ordinary_tuesday, wkmap, {"2027-01-01", "2027-01-02", "2027-01-03"},
                                     date(2026, 12, 28), notable, start, end)
        self.assertEqual(out, [])

    def test_weekend_days_map(self):
        raw = {"weekend": {"fri": "2027-01-01", "sat": "2027-01-02", "sun": "2027-01-03"}}
        self.assertEqual(curate.weekend_day_map(raw), {(1, 1): "fri", (1, 2): "sat", (1, 3): "sun"})

    def test_ical_utc_converts_to_et(self):
        d, t = event_utils.parse_ical_dt("20270102T143000Z")
        self.assertEqual(d, date(2027, 1, 2))
        self.assertEqual(t, "9:30 AM")


if __name__ == "__main__":
    unittest.main()
