import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate, event_utils  # noqa: E402


def ev(**overrides):
    e = {
        "id": "x",
        "title": "Family Storytime",
        "days": [],
        "date": "2027-01-02",
        "start": "10:00 AM",
        "end": "11:00 AM",
        "venue": "Cary Regional Library",
        "city": "Cary",
        "cost": "",
        "cost_condition": "",
        "url": "https://example.com/a",
        "source": "wakegov",
        "indoor": True,
        "family_score": 60,
        "why": "",
        "tags": ["storytime"],
        "description": "A family storytime with songs and a craft.",
        "image": "https://example.com/a.jpg",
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


class RegressionTests(unittest.TestCase):
    def test_curated_absorbs_differently_titled_scraped_copies(self):
        cases = [
            (
                "NC Symphony: Epic Adventures from Narnia & More",
                "North Carolina Symphony - Epic Adventures from Narnia & More",
                "Meymandi Concert Hall, Martin Marietta Center for the Performing Arts",
                "Martin Marietta Center for the Performing Arts",
            ),
            (
                "GLOW Under the Silver Moon Lantern Parade: Our Town",
                "GLOW Under the Silver Moon Parade: Our Town",
                "Downtown Cary Park, Frantz Square Lawn",
                "DCP Frantz Square Lawn",
            ),
            (
                "Harry Potter and the Prisoner of Azkaban in Concert",
                "Harry Potter And The Prisoner Of Azkaban(TM) In Concert",
                "DPAC (Durham Performing Arts Center)",
                "DPAC",
            ),
        ]
        for curated_title, scraped_title, curated_venue, scraped_venue in cases:
            scraped = ev(title=scraped_title, venue=scraped_venue, city="Raleigh")
            curated = [{
                "id": "curated", "title": curated_title, "date": "2027-01-02",
                "start": "10:00 AM", "venue": curated_venue, "city": "Raleigh",
                "description": "Curated copy.", "why": "Curated why.",
            }]
            merged = curate.merge_curated([scraped], curated, {}, date(2026, 12, 28))
            self.assertEqual(len(merged), 1, curated_title)
            self.assertEqual(merged[0]["title"], curated_title)
            self.assertTrue(merged[0]["editor_pick"])

    def test_curated_absorbs_person_name_title_with_different_start(self):
        scraped = ev(
            title="Donna Washington: One Woman Storytelling Show",
            venue="Cary Arts Center", city="Cary", start="5:00 PM",
        )
        curated = [{
            "id": "donna", "title": "Dreamfest Cultural Arts Performance: Donna Washington",
            "date": "2027-01-02", "start": "6:30 PM", "venue": "Cary Arts Center",
            "city": "Cary", "description": "Curated copy.", "why": "Curated why.",
        }]
        merged = curate.merge_curated([scraped], curated, {}, date(2026, 12, 28))
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "Dreamfest Cultural Arts Performance: Donna Washington")
        self.assertEqual(merged[0]["start"], "6:30 PM")

    def test_sports_opponents_and_different_venues_do_not_merge(self):
        a = ev(title="Carolina Hurricanes vs. Nashville Predators", venue="Lenovo Center",
               city="Raleigh", date="2027-01-02")
        b = ev(title="Carolina Hurricanes vs. Utah Mammoth", venue="Lenovo Center",
               city="Raleigh", date="2027-01-02", url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 2)

        c = ev(title="Noon Year's Eve at Downtown Cary Park",
               venue="Downtown Cary Park", city="Cary", date="2026-12-31")
        d = ev(title="Noon Year's Eve Party @ North Regional Library",
               venue="North Regional Library", city="Raleigh", date="2026-12-31",
               url="https://example.com/d")
        merged = curate.merge_duplicate_events([c, d])
        self.assertEqual(len(merged), 2)

    def test_wu_fei_with_and_ampersand_collapse(self):
        a = ev(title="Wu Fei with Shanir Ezra Blumenkranz",
               venue="East Building, SECU Auditorium", city="Raleigh")
        b = ev(title="Wu Fei & Shanir Ezra Blumenkranz",
               venue="East Building, SECU Auditorium", city="Raleigh",
               url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)

    def test_curated_events_survive_quotas_and_score_floor(self):
        today = date(2026, 12, 28)
        events = []
        for i in range(120):
            events.append(ev(
                id=f"high-{i}", title=f"High Event {i}", date="2027-01-02",
                rank_score=95, editor_pick=False,
            ))
        curated = ev(
            id="curated-low", title="Curated Low Score", date="2027-01-02",
            rank_score=0, editor_pick=True,
        )
        selected = curate.distribute_by_week(events + [curated], today, max_total=50)
        self.assertIn("curated-low", {e["id"] for e in selected})

    def test_non_events_are_excluded(self):
        bad = [
            ev(title="Children's Programming Break"),
            ev(title="Children's Team Winter Program Break"),
            ev(title="Museum Admission", venue="Marbles Kids Museum"),
            ev(title="NCMA to Go Art Kits: Symbolic Stories"),
            ev(title="New Year's Day"),
            ev(title="New Year’s Day (Solid Waste Schedule Delayed)"),
            ev(title="Martin Luther King, Jr. Birthday"),
            ev(title="Library Closing at 5pm"),
        ]
        for e in bad:
            self.assertIsNotNone(curate.exclusion_reason(e), e["title"])

    def test_far_towns_excluded_and_30_to_45_band_penalized(self):
        far = ev(title="Campfire Cooking", city="Southern Pines")
        self.assertEqual(curate.exclusion_reason(far), "too far")
        spring = ev(title="Longleaf Pine Hike", city="Spring Lake")
        self.assertEqual(curate.exclusion_reason(spring), "too far")

        near = ev(title="Same Event", city="Cary", rank_score=0)
        band = ev(title="Same Event", city="Sanford", rank_score=0)
        for e in (near, band):
            e["family_score"] = curate.score_family(e)
            curate.compute_rank(e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
        self.assertGreater(near["rank_score"], band["rank_score"])

    def test_rank_reasons_are_actionable_only(self):
        e = ev(
            title="Family Festival", city="Cary", cost="Free", tags=["free"],
            indoor=True, editor_pick=True, popularity_score=90,
            description="No registration required. Hands-on crafts and animals.",
            date="2027-01-02",
        )
        e["_last_chance"] = True
        reasons = curate.make_rank_reasons(e, {curate.base_title(e["title"]): 3}, {"2027-01-02"})
        for banned in ("This weekend", "Editor pick", "Indoor", "Outdoor", "Popular", "Multi-day run"):
            self.assertNotIn(banned, reasons)
        self.assertIn("Free", reasons)
        self.assertIn("Close to Holly Springs", reasons)
        self.assertIn("Last chance", reasons)

        e2 = ev(
            title="Family Festival", city="Durham", cost="$10", tags=[],
            description="No registration required. Hands-on crafts and animals.",
            date="2027-01-02",
        )
        reasons2 = curate.make_rank_reasons(e2, {curate.base_title(e2["title"]): 2}, {"2027-01-02"})
        self.assertIn("Hands-on", reasons2)
        self.assertIn("Animals", reasons2)
        self.assertIn("No signup needed", reasons2)

    def test_last_chance_requires_verified_final_date(self):
        events = [
            ev(title="Lantern Festival", date="2027-01-09", description="Continues through January 10, 2027."),
            ev(title="Lantern Festival", date="2027-01-10", description="Continues through January 10, 2027."),
        ]
        for e in events:
            e["_curated_fields"] = set()
        out, _ = curate.finalize_events(events, set(), date(2026, 12, 28))
        by_date = {e["date"]: e for e in out}
        self.assertNotIn("Last chance", by_date["2027-01-09"]["rank_reasons"])
        self.assertIn("Last chance", by_date["2027-01-10"]["rank_reasons"])

    def test_text_cleanup_and_why_prefers_informative_sentence(self):
        self.assertEqual(
            curate.clean_event_description(
                "North Carolina Chinese Lantern Festival live at Koka Booth Amphitheatre in Cary on Monday, December 28, 2026 at 4:30 PM.",
                "North Carolina Chinese Lantern Festival", "Koka Booth Amphitheatre"),
            "")
        self.assertEqual(
            curate.clean_event_description("Join us for crafts!Tickets on sale now! All ages welcome."),
            "Join us for crafts! All ages welcome.")
        self.assertEqual(curate.clean_cost("Contact for pricing"), "")
        why = curate.make_why(ev(
            title="MAMMA MIA!",
            description="A mother. A daughter. 3 possible dads. And a trip down the aisle you'll never forget!",
        ))
        self.assertEqual(why, "And a trip down the aisle you'll never forget!")

    def test_run_propagation_uses_curated_title_and_copy_across_dates(self):
        scraped = ev(
            title="North Carolina Chinese Lantern Festival at Koka Booth Amphitheatre",
            venue="Regency Park", city="Cary", date="2026-12-29",
            description="North Carolina Chinese Lantern Festival live at Koka Booth Amphitheatre on Monday, December 28, 2026 at 4:30 PM.",
            why="", image="", editor_pick=False,
        )
        curated = ev(
            title="NC Chinese Lantern Festival", venue="Koka Booth Amphitheatre", city="Cary",
            date="2027-01-02", description="Wander through illuminated lantern displays.",
            why="A spectacular walk-through light display.", image="https://example.com/lantern.jpg",
            editor_pick=True, _curated_fields={"title", "venue", "description", "why", "image"},
            _curated_why="A spectacular walk-through light display.",
        )
        out = curate.propagate_run_fields([scraped, curated])
        self.assertEqual(len(out), 2)
        for e in out:
            self.assertEqual(e["title"], "NC Chinese Lantern Festival")
            self.assertEqual(e["venue"], "Koka Booth Amphitheatre")
            self.assertEqual(e["description"], "Wander through illuminated lantern displays.")
            self.assertEqual(e["why"], "A spectacular walk-through light display.")
            self.assertEqual(e["image"], "https://example.com/lantern.jpg")

    def test_three_weekend_run_is_recurring(self):
        events = [
            ev(title="Weekend Market", date="2027-01-02", description="A market."),
            ev(title="Weekend Market", date="2027-01-09", description="A market."),
            ev(title="Weekend Market", date="2027-01-16", description="A market."),
        ]
        out, _ = curate.finalize_events(events, set(), date(2026, 12, 28))
        self.assertTrue(all(e["recurring"] for e in out))


if __name__ == "__main__":
    unittest.main()
