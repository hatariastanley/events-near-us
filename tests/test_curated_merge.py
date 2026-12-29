import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate  # noqa: E402


def scraped(**overrides):
    e = {
        "id": "storytime",
        "title": "Family Storytime",
        "days": [],
        "date": "2027-01-02",
        "start": "10:00 AM",
        "end": "11:00 AM",
        "venue": "Cary Regional Library",
        "city": "Cary",
        "cost": "",
        "cost_condition": "",
        "url": "https://example.com/scraped",
        "source": "wakegov",
        "indoor": True,
        "family_score": 60,
        "why": "",
        "tags": ["storytime"],
        "description": "Scraped description.",
        "image": "",
        "category": "storytime",
        "ages": "",
        "popularity_score": 0,
        "rank_score": 0,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": False,
        "_sources": ["wakegov"],
        "_curated_fields": set(),
    }
    e.update(overrides)
    return e


class CuratedMergeTests(unittest.TestCase):
    def test_missing_curated_file_is_tolerated(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(curate.load_curated_events(Path(td) / "missing.json", date(2026, 12, 28)), [])

    def test_past_curated_dates_expire(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "curated_events.json"
            p.write_text(json.dumps({"events": [
                {"id": "old", "title": "Old Event", "date": "2026-12-27"},
                {"id": "new", "title": "New Event", "date": "2027-01-02"},
            ]}), encoding="utf-8")
            loaded = curate.load_curated_events(p, date(2026, 12, 28))
            self.assertEqual([x["id"] for x in loaded], ["new"])

    def test_curated_values_win_and_editor_pick_set(self):
        events = [scraped()]
        curated = [{
            "id": "storytime",
            "title": "Family Storytime",
            "date": "2027-01-02",
            "start": "10:30 AM",
            "end": "11:15 AM",
            "venue": "Cary Regional Library",
            "city": "Cary",
            "cost": "Free",
            "cost_condition": "",
            "url": "https://example.com/curated",
            "indoor": True,
            "tags": ["free", "storytime"],
            "description": "Curated description with songs and a craft.",
            "image": "https://example.com/curated.jpg",
            "category": "storytime",
            "ages": "All ages",
            "why": "Curated why text.",
        }]
        merged = curate.merge_curated(events, curated, {}, date(2026, 12, 28))
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertTrue(m["editor_pick"])
        self.assertEqual(m["start"], "10:30 AM")
        self.assertEqual(m["cost"], "Free")
        self.assertEqual(m["url"], "https://example.com/curated")
        self.assertEqual(m["description"], "Curated description with songs and a craft.")
        self.assertEqual(m["why"], "Curated why text.")
        self.assertIn("curated", m["_sources"])

    def test_unmatched_curated_event_is_added(self):
        curated = [{
            "id": "special-pick",
            "title": "Special Family Festival",
            "date": "2027-01-02",
            "start": "10:00 AM",
            "end": "2:00 PM",
            "venue": "Downtown Cary Park",
            "city": "Cary",
            "cost": "Free",
            "cost_condition": "",
            "url": "https://example.com/special",
            "indoor": False,
            "tags": ["free", "festival"],
            "description": "A special family festival.",
            "image": "https://example.com/special.jpg",
            "category": "festivals",
            "ages": "All ages",
            "why": "A special family festival.",
        }]
        merged = curate.merge_curated([], curated, {(1, 2): "sat"}, date(2026, 12, 28))
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertTrue(m["editor_pick"])
        self.assertEqual(m["days"], ["sat"])
        self.assertEqual(m["source"], "curated")

    def test_curated_empty_why_is_preserved(self):
        events = [scraped()]
        curated = [{
            "id": "storytime",
            "title": "Family Storytime",
            "date": "2027-01-02",
            "why": "",
            "description": "A description that would otherwise become why.",
        }]
        merged = curate.merge_curated(events, curated, {}, date(2026, 12, 28))
        self.assertEqual(merged[0]["why"], "")
        self.assertEqual(merged[0]["_curated_why"], "")


if __name__ == "__main__":
    unittest.main()
