import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate, event_utils  # noqa: E402


def ev(**overrides):
    e = {
        "id": "x",
        "title": "Carolina Skies",
        "days": [],
        "date": "2027-01-02",
        "start": "4:30 PM",
        "end": "5:30 PM",
        "venue": "Morehead Planetarium & Science Center",
        "city": "Chapel Hill",
        "cost": "",
        "cost_condition": "",
        "url": "https://example.com/a",
        "source": "morehead",
        "indoor": True,
        "family_score": 60,
        "why": "",
        "tags": ["planetarium"],
        "description": "A tour of the night sky.",
        "image": "https://example.com/skies.jpg",
        "category": "museums",
        "ages": "",
        "popularity_score": 0,
        "rank_score": 0,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": False,
        "_sources": ["morehead"],
    }
    e.update(overrides)
    return e


class DedupeTests(unittest.TestCase):
    def test_morehead_carolina_skies_differently_titled_copies_collapse(self):
        a = ev(
            title="Morehead Planetarium & Science Center presents: Carolina Skies",
            venue="250 East Franklin Street, Chapel Hill, NC 27514",
            city="Chapel Hill",
            source="fun4raleighkids",
            url="https://fun4raleighkids.com/event/1",
            description="",
            image="",
            _sources=["fun4raleighkids"],
        )
        b = ev()
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertEqual(m["title"], "Carolina Skies")
        self.assertEqual(set(m["_sources"]), {"fun4raleighkids", "morehead"})
        self.assertEqual(m["description"], "A tour of the night sky.")
        self.assertEqual(m["image"], "https://example.com/skies.jpg")

    def test_edition_subtitle_collapses_at_same_showtime(self):
        a = ev(title="Carolina Skies: Valentine Edition")
        b = ev(
            title="Morehead Planetarium & Science Center presents: Carolina Skies",
            venue="250 East Franklin Street, Chapel Hill, NC 27514",
            source="fun4raleighkids",
            _sources=["fun4raleighkids"],
        )
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        self.assertIn("Valentine Edition", merged[0]["title"])

    def test_same_show_different_showtimes_collapse_with_showtimes(self):
        a = ev(start="4:30 PM", end="5:30 PM", url="https://example.com/a")
        b = ev(start="6:00 PM", end="7:30 PM", url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["start"], "4:30 PM")
        self.assertEqual(merged[0]["end"], "5:30 PM")
        self.assertEqual(merged[0]["url"], "https://example.com/a")
        self.assertEqual(merged[0]["showtimes"], [
            {"start": "4:30 PM", "end": "5:30 PM", "url": "https://example.com/a"},
            {"start": "6:00 PM", "end": "7:30 PM", "url": "https://example.com/b"},
        ])

    def test_edition_different_showtimes_stay_separate(self):
        a = ev(title="Carolina Skies", start="4:30 PM")
        b = ev(title="Carolina Skies: Valentine Edition", start="6:00 PM",
               url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 2)

    def test_different_venues_stay_separate(self):
        a = ev(title="Family Storytime", venue="Cary Regional Library", city="Cary")
        b = ev(title="Family Storytime", venue="Apex Community Library", city="Apex",
               url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 2)

    def test_same_title_different_state_parks_stay_separate(self):
        a = ev(title="First Day Hike", venue="William B. Umstead State Park - Crabtree Creek Entrance",
               city="Raleigh", url="https://example.com/umstead")
        b = ev(title="First Day Hike", venue="Eno River State Park - Fews Ford Access",
               city="Durham", url="https://example.com/eno")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 2)

    def test_same_event_different_city_not_merged(self):
        a = ev(title="Family Storytime", venue="Library", city="Cary")
        b = ev(title="Family Storytime", venue="Library", city="Durham",
               url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 2)

    def test_city_repair(self):
        self.assertEqual(event_utils.detect_city({
            "venue": "Raleigh Improv, Cary", "title": "Golden Girls Drag Brunch",
            "city": "", "description": ""}), "Cary")
        self.assertEqual(event_utils.detect_city({
            "venue": "3209 Hillsborough St, Raleigh, NC 27607", "title": "Pizza",
            "city": "", "description": ""}), "Raleigh")
        self.assertEqual(event_utils.detect_city({
            "venue": "250 East Franklin Street, Chapel Hill, NC 27514",
            "title": "Carolina Skies", "city": "", "description": ""}), "Chapel Hill")
        self.assertEqual(event_utils.detect_city({
            "venue": "NC Museum of Natural Sciences", "title": "Story Time",
            "city": "", "description": ""}), "Raleigh")
        self.assertEqual(event_utils.detect_city({
            "venue": "W.E. Hunt Center", "title": "Kids Open Gym",
            "city": "", "description": ""}), "Holly Springs")

    def test_titles_similar_handles_presenter_and_edition(self):
        self.assertTrue(event_utils.titles_similar(
            "Morehead Planetarium & Science Center presents: Carolina Skies",
            "Carolina Skies"))
        self.assertTrue(event_utils.titles_similar(
            "Carolina Skies: Valentine Edition", "Carolina Skies"))
        self.assertFalse(event_utils.titles_similar(
            "Family Storytime", "Farmers Market"))


if __name__ == "__main__":
    unittest.main()
