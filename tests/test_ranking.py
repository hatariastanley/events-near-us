import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate  # noqa: E402


def make_event(**overrides):
    e = {
        "id": "test-event",
        "title": "Family Storytime",
        "days": [],
        "date": "2027-01-02",
        "start": "10:00 AM",
        "end": "11:00 AM",
        "venue": "Cary Regional Library",
        "city": "Cary",
        "cost": "Free",
        "cost_condition": "",
        "url": "https://example.com/event",
        "source": "wakegov",
        "indoor": True,
        "family_score": 0,
        "why": "",
        "tags": ["free", "storytime"],
        "description": "A lively storytime with songs, rhymes, and a craft for young children.",
        "image": "https://example.com/image.jpg",
        "category": "storytime",
        "ages": "All ages",
        "popularity_score": 0,
        "rank_score": 0,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": False,
        "_sources": ["wakegov"],
    }
    e.update(overrides)
    return e


class RankingTests(unittest.TestCase):
    def test_family_score_and_rank_are_bounded(self):
        e = make_event()
        e["family_score"] = curate.score_family(e)
        curate.compute_rank(e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
        self.assertGreaterEqual(e["family_score"], 0)
        self.assertLessEqual(e["family_score"], 100)
        self.assertGreaterEqual(e["rank_score"], 0)
        self.assertLessEqual(e["rank_score"], 100)
        self.assertGreaterEqual(e["popularity_score"], 0)
        self.assertLessEqual(e["popularity_score"], 100)

    def test_one_off_free_core_festival_beats_recurring_paid_far_class(self):
        good = make_event(
            title="Apex Spring Family Festival",
            venue="Apex Nature Park",
            city="Apex",
            cost="Free",
            tags=["free", "festival", "outdoor"],
            description="A free one-day family festival with music, crafts, animals, and hands-on games for kids.",
            category="festivals",
            ages="All ages",
            image="https://example.com/festival.jpg",
        )
        weak = make_event(
            title="Weekly Craft Class",
            venue="Hillsborough Arts Studio",
            city="Hillsborough",
            cost="$45",
            tags=["class"],
            description="A weekly craft class. Registration required.",
            category="arts",
            ages="",
            image="",
            start="6:00 PM",
            end="",
        )
        good["family_score"] = curate.score_family(good)
        weak["family_score"] = curate.score_family(weak)
        counts = {curate.base_title(good["title"]): 1, curate.base_title(weak["title"]): 8}
        curate.compute_rank(good, counts, {"2027-01-02"})
        curate.compute_rank(weak, counts, {"2027-01-02"})
        self.assertGreater(good["rank_score"], weak["rank_score"])

    def test_adult_music_ranks_below_family_show(self):
        family = make_event(
            title="Family Concert",
            venue="Cary Arts Center",
            city="Cary",
            cost="Free",
            tags=["free", "music"],
            description="A lively family concert with songs and movement for kids.",
            category="shows",
            ages="All ages",
        )
        adult = make_event(
            title="Bluegrass Band",
            venue="Cary Arts Center",
            city="Cary",
            cost="Free",
            tags=["free", "music", "family"],
            description="A bluegrass band performing a roots rock concert for adults.",
            category="shows",
            ages="",
        )
        for e in (family, adult):
            e["family_score"] = curate.score_family(e)
            curate.compute_rank(e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
        self.assertGreater(family["rank_score"], adult["rank_score"])

    def test_clean_event_description_strips_price_and_boilerplate(self):
        self.assertEqual(
            curate.clean_event_description("$31 Members $28 Students $23 Chamber Music Raleigh brings live music."),
            "Chamber Music Raleigh brings live music.")
        self.assertEqual(
            curate.clean_event_description("All guests age 2 & older are required to have a ticket. NO re-entry."),
            "")
        self.assertEqual(
            curate.clean_event_description("Find new favorites on these playful tours. Photo: Courtney Klemens Share:"),
            "Find new favorites on these playful tours.")

    def test_editor_pick_gets_boost(self):
        plain = make_event()
        picked = make_event(editor_pick=True)
        for e in (plain, picked):
            e["family_score"] = curate.score_family(e)
            curate.compute_rank(e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
        self.assertGreater(picked["rank_score"], plain["rank_score"])

    def test_rank_reasons_are_true_and_capped(self):
        e = make_event(cost="Free", city="Cary", tags=["free", "storytime"])
        e["family_score"] = curate.score_family(e)
        curate.compute_rank(e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
        self.assertLessEqual(len(e["rank_reasons"]), 3)
        self.assertIn("Free", e["rank_reasons"])
        self.assertIn("Close to Holly Springs", e["rank_reasons"])

        paid = make_event(cost="$30", city="Durham", tags=[], title="Durham Museum Day")
        paid["family_score"] = curate.score_family(paid)
        curate.compute_rank(paid, {curate.base_title(paid["title"]): 1}, {"2027-01-02"})
        self.assertNotIn("Free", paid["rank_reasons"])
        self.assertNotIn("Close to Holly Springs", paid["rank_reasons"])

    def test_why_is_derived_from_description_or_empty(self):
        e = make_event(description="Build a birdhouse and take it home. All tools provided.")
        self.assertEqual(curate.make_why(e), "Build a birdhouse and take it home.")
        empty = make_event(description="")
        self.assertEqual(curate.make_why(empty), "")
        curated = make_event(description="Something else.", _curated_why="")
        self.assertEqual(curate.make_why(curated), "")

    def test_scores_spread_out(self):
        events = [
            make_event(title="Free Family Festival", city="Apex", cost="Free",
                       description="A free family festival with animals, crafts, music, and hands-on games.",
                       category="festivals", ages="All ages", tags=["free", "festival"]),
            make_event(title="Weekly Craft Class", city="Hillsborough", cost="$45",
                       description="A weekly craft class. Registration required.",
                       category="arts", ages="", tags=["class"], image=""),
            make_event(title="Museum Tour", city="Raleigh", cost="$20",
                       description="A guided museum tour for adults.", category="museums",
                       ages="Adults", tags=[]),
        ]
        for e in events:
            e["family_score"] = curate.score_family(e)
            curate.compute_rank(e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
        scores = [e["rank_score"] for e in events]
        self.assertGreaterEqual(max(scores) - min(scores), 20)

    def test_category_classification(self):
        cases = {
            "Toddler Storytime": "storytime",
            "Carolina Lantern Festival": "festivals",
            "Marbles Kids Museum Noon Year's Eve": "museums",
            "Jordan Lake First Day Hike": "nature",
            "Free Children's Movies": "shows",
            "Hurricanes Hockey Game": "sports",
            "Art Cart": "arts",
            "Toddler Tuesday: Frozen Fun": "play",
            "Holly Springs Farmers Market": "food",
        }
        for title, expected in cases.items():
            e = make_event(title=title, tags=[], description="")
            self.assertEqual(curate.classify_category(e), expected, title)

    def test_ages_only_when_source_says_so(self):
        self.assertEqual(curate.extract_ages("A fun event for the whole family."), "")
        self.assertEqual(curate.extract_ages("Storytime for ages 3-5."), "3-5")
        self.assertEqual(curate.extract_ages("Recommended for ages 5+."), "5+")
        self.assertEqual(curate.extract_ages("All ages welcome."), "All ages")
        self.assertEqual(curate.normalize_ages("Kids, Teens, Adults"), "All ages")
        self.assertEqual(curate.normalize_ages("Young Children, School-Age Children"), "Kids")


if __name__ == "__main__":
    unittest.main()
