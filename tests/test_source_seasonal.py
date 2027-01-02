import json
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.sources import seasonal  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "seasonal"
START, END = date(2027, 1, 2), date(2027, 4, 10)
RAW_KEYS = {
    "title", "url", "venue", "city", "event_date", "time_hint", "time_end",
    "cost", "source", "tags", "description", "image", "ages", "day_hint",
    "date_hint",
}


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class SeasonalRowShapeTests(unittest.TestCase):
    def test_triangleland_rows_use_venue_city(self):
        rows = seasonal._tlc_rows(load("triangleland.json"), START, END)
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertTrue(RAW_KEYS <= set(row), set(row))
            self.assertEqual(row["source"], "triangleland")
            self.assertTrue(row["city"], row["title"])
            self.assertTrue(row["event_date"].startswith("2027-"))
        hike = next(r for r in rows
                    if r["title"].startswith("Family Hike: First Hike of 2027"))
        self.assertEqual(hike["event_date"], "2027-01-06")
        self.assertEqual(hike["time_hint"], "10:00 AM")
        self.assertEqual(hike["city"], "Raleigh")
        self.assertTrue(hike["description"])
        stars = next(r for r in rows if r["title"] == "Friday Under the Stars")
        self.assertEqual(stars["event_date"], "2027-01-08")
        self.assertEqual(stars["time_hint"], "6:00 PM")
        self.assertEqual(stars["cost"], "Free")

    def test_triangleland_drops_out_of_window_and_adult_rows(self):
        payload = load("triangleland.json")
        before = len(seasonal._tlc_rows(payload, START, END))
        early = dict(payload["events"][0])
        early["title"] = "Women's Speed Hike"
        early["start_date"] = "2027-01-10 13:00:00"
        payload["events"].append(early)
        late = dict(payload["events"][0])
        late["start_date"] = "2027-05-09 09:00:00"
        payload["events"].append(late)
        rows = seasonal._tlc_rows(payload, START, END)
        self.assertEqual(len(rows), before)
        titles = [r["title"] for r in rows]
        self.assertNotIn("Women's Speed Hike", titles)

    def test_dncr_keeps_historic_sites_and_drops_parks_and_far_sites(self):
        rows = seasonal._dncr_rows(load("dncr.json"), START, END)
        titles = [r["title"] for r in rows]
        self.assertIn("Documenting Freedom: Historical Demonstrations", titles)
        self.assertTrue(any(t.startswith("Teaching the Civil War") for t in titles))
        self.assertNotIn("Deep Space Astronomy", titles)
        self.assertNotIn("Twelfth Night Celebration", titles)
        for row in rows:
            self.assertEqual(row["source"], "dncr_sites")
            self.assertIn(row["city"], ("Raleigh", "Durham"))
            self.assertTrue(row["url"].startswith("https://events.dncr.nc.gov/"))
        pope = next(r for r in rows if r["title"].startswith("Documenting Freedom"))
        self.assertEqual(pope["city"], "Raleigh")
        self.assertEqual(pope["time_hint"], "10:00 AM")
        self.assertEqual(pope["cost"], "FREE")


class SeasonalFilterTests(unittest.TestCase):
    def test_is_family(self):
        self.assertTrue(seasonal.is_family("Family Hike: First Hike of 2027"))
        self.assertTrue(seasonal.is_family("Nature Storytime: Winter Critters"))
        self.assertFalse(seasonal.is_family("Volunteer Trail Workday"))
        self.assertFalse(seasonal.is_family("Walking into Wellness"))
        self.assertFalse(seasonal.is_family(""))

    def test_civicplus_filter_keeps_family_and_drops_routine_programs(self):
        rows = [
            {"title": "MLK Event: Celebrating the Legacy Through the Arts",
             "url": "https://example.org/mlk", "venue": "W.D. Hill Recreation Center",
             "city": "Durham", "event_date": "2027-01-09", "time_hint": "2:00 PM",
             "description": "A family celebration with art and music.", "tags": []},
            {"title": "Walking into Wellness", "event_date": "2027-01-11",
             "venue": "Walltown Park Recreation Center", "description": ""},
            {"title": "Egg Hunt at the Park", "event_date": "2027-04-17",
             "venue": "Buffaloe Road Park", "description": ""},
        ]
        out = seasonal.filter_civic_rows(rows, "durhamparks", START, END)
        self.assertEqual([r["title"] for r in out],
                         ["MLK Event: Celebrating the Legacy Through the Arts"])
        self.assertEqual(out[0]["source"], "durhamparks")
        self.assertEqual(out[0]["event_date"], "2027-01-09")


class SeasonalSourceTableTests(unittest.TestCase):
    def test_sources_expose_callables(self):
        self.assertTrue(seasonal.SOURCES)
        for name, fn in seasonal.SOURCES.items():
            self.assertTrue(name)
            self.assertTrue(callable(fn), name)


if __name__ == "__main__":
    unittest.main()
