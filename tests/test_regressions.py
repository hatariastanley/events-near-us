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
            ev(title="Good Friday"),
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

    def test_one_weekend_only_is_reserved_for_single_weekend_marquee_specials(self):
        cases = [
            ev(title="Lego Party!", description="Build something for our display."),
            ev(title="Family Storytime", description="Stories and songs."),
            ev(title="Wake Forest Guild of Artists Exhibit",
               description="Come see the exhibit by local artists, on display through the spring."),
            ev(title="Carolina Hurricanes vs. Vegas Golden Knights",
               description="The Hurricanes host the Golden Knights."),
        ]
        for e in cases:
            reasons = curate.make_rank_reasons(
                e, {curate.base_title(e["title"]): 1}, {"2027-01-02"})
            self.assertNotIn("One weekend only", reasons, e["title"])

        marquee = ev(title="First Night Raleigh 2027",
                     description="Downtown Raleigh's New Year's Eve arts festival.")
        reasons = curate.make_rank_reasons(
            marquee, {curate.base_title(marquee["title"]): 1}, {"2027-01-02"})
        self.assertIn("One weekend only", reasons)

        recurring = ev(title="First Night Raleigh 2027", recurring=True)
        reasons = curate.make_rank_reasons(
            recurring, {curate.base_title(recurring["title"]): 1}, {"2027-01-02"})
        self.assertNotIn("One weekend only", reasons)

    def test_adult_and_teen_crafts_excluded_but_kids_versions_kept(self):
        bad = [
            ev(title="Knitting Level 1: Intro To Knitting",
               cost="$70, ages 12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!",
               description="This hands-on workshop introduces beginners to knitting.",
               venue="Craft Habit", city="Raleigh", tags=["arts"]),
            ev(title="Sewing Level 1: Get to Know Your Sewing Machine",
               cost="$45, 12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!",
               description="This hands-on workshop helps you master your sewing machine.",
               venue="Craft Habit", city="Raleigh", tags=["arts"]),
            ev(title="Paint and Sip: Starry Night",
               cost="$43.99", description="A guided painting workshop with beverages.",
               venue="House of Hops, RDU/Brier Creek", city="Raleigh", tags=["arts"]),
            ev(title="In the Moment: Cultural Activities for the Memory Community",
               description="A program series for those living with memory changes and their care partners.",
               venue="Museum Park", city="Raleigh", tags=["accessiblity"]),
            ev(title="All Things Equal: The Life & Trials of Ruth Bader Ginsburg",
               description="RBG welcomes a friend of the family to her cozy chambers.",
               venue="Martin Marietta Center", city="Raleigh", tags=["arts"]),
            ev(title="Craft It: Paint a Birdhouse", ages="Adults",
               description="Sign up to assemble and paint a birdhouse.",
               venue="East Regional Library", city="Raleigh", tags=["arts"]),
            ev(title="Trails & Tales: An Audiobook Walking Group", ages="Adults",
               description="January Location: Community Center Park",
               venue="Community Center Park", city="Chapel Hill", tags=["library"]),
            ev(title="New Year’s Eve Dinner at Overlook at Overlook Restaurant",
               description="Celebrate New Year’s Eve with a three-course prix fixe dinner.",
               venue="Residence Inn Raleigh Downtown", city="Raleigh", tags=["food"]),
        ]
        for e in bad:
            self.assertIsNotNone(curate.exclusion_reason(e), e["title"])

        good = [
            ev(title="ABC Craft and Learn", ages="Kids",
               description="Children ages 3-5 and their caregivers make an alphabet craft.",
               venue="Holly Springs Community Library", city="Holly Springs", tags=["arts"]),
            ev(title="Family Studio: Guerilla Mural Making", ages="5-11",
               cost="$15 general; $12 members",
               description="Families make a street-art-style mural.",
               venue="North Carolina Museum of Art", city="Raleigh", tags=["arts"]),
            ev(title="SuperFun Saturday at The Halle", ages="4-12", cost="Free",
               description="Drop in for free arts and crafts for children ages 4-12.",
               venue="Halle Cultural Arts Center", city="Apex", tags=["crafts"]),
            ev(title="Kids Knitting Club", ages="8-12", cost="$20",
               description="A knitting class for children ages 8-12.",
               venue="Cary Arts Center", city="Cary", tags=["arts"]),
        ]
        for e in good:
            self.assertIsNone(curate.exclusion_reason(e), e["title"])

    def test_why_repairs_folded_text_and_rejects_boilerplate_or_orphan_pronouns(self):
        ical = (
            "BEGIN:VEVENT\n"
            "SUMMARY:Noon Year's Eve Party\n"
            "DESCRIPTION:This daytime event \r\n enables everyone without \r\n staying up.\n"
            "END:VEVENT\n"
        )
        parsed = event_utils.parse_ical(ical)
        self.assertIn("event enables", parsed[0]["DESCRIPTION"])
        self.assertIn("without staying", parsed[0]["DESCRIPTION"])
        self.assertEqual(event_utils.clean_text("event<b>enables</b>"), "event enables")

        self.assertEqual(curate.make_why(ev(
            title="Science for All Youth Summit",
            venue="Morehead Planetarium and Science Center",
            description="@ Morehead Planetarium and Science Center Add to calendar Google Calendar iCalendar Outlook 365 Outlook Live",
        )), "")
        self.assertEqual(curate.make_why(ev(
            title="Trails & Tales: An Audiobook Walking Group",
            venue="Community Center Park, Chapel Hill Public Library",
            description="January Location: Community Center Park",
        )), "")
        self.assertEqual(curate.make_why(ev(
            title="Notes on View: Katie Glumac",
            description="Her playing is transformative, taking the audience on a journey.",
        )), "")
        why = curate.make_why(ev(
            title="Holly Springs Farmers Market",
            description=(
                "The Holly Springs Farmers Market is one of the area's few year-round markets! "
                "Farmers markets are essential to the livelihood of farmers and food producers. "
                "They offer an efficient way for residents to obtain a diverse selection of healthy foods."
            ),
        ))
        self.assertTrue(why)
        self.assertNotIn("They offer", why)

    def test_cost_prose_is_split_into_price_and_condition(self):
        self.assertEqual(
            curate.split_cost_details(
                "$70, ages 12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!"),
            ("$70", "ages 12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!"))
        self.assertEqual(
            curate.split_cost_details(
                "$45, 12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!"),
            ("$45", "12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!"))
        self.assertEqual(
            curate.split_cost_details("Each participant must raise a minimum of $50 to take the plunge with…"),
            ("$50", "Each participant must raise a minimum of $50 to take the plunge with…"))
        self.assertEqual(
            curate.split_cost_details("$10 adults; $5 children under 12"),
            ("$10 adults; $5 children under 12", ""))

        e = ev(title="Knitting Level 1: Intro To Knitting",
               cost="$70, ages 12+ years of age. Bring a friend - we have a 4 person minimum for a class to take place!",
               description="This hands-on workshop introduces beginners to knitting.")
        out, _ = curate.finalize_events([e], set(), date(2026, 12, 28))
        self.assertEqual(out[0]["cost"], "$70")
        self.assertIn("ages 12+", out[0]["cost_condition"])
        self.assertEqual(out[0]["ages"], "12+")

    def test_titles_strip_times_and_missing_cities_come_from_venues(self):
        self.assertEqual(
            event_utils.clean_title("Holly Springs Farmers Market - 9 a.m. to Noon"),
            "Holly Springs Farmers Market")
        self.assertEqual(
            event_utils.detect_city({"venue": "Richard B. Harrison Community Library"}),
            "Raleigh")
        self.assertEqual(
            event_utils.detect_city({"venue": "Middle Creek Community Library"}),
            "Apex")
        self.assertEqual(
            event_utils.detect_city({"venue": "Haw River State Park - Iron Ore Belt Access"}),
            "Greensboro")
        self.assertEqual(
            event_utils.detect_city({"venue": "Singletary Lake State Park"}),
            "Kelly")
        self.assertEqual(
            event_utils.detect_city({"venue": "", "description": "Lit for the Culture returns to Raleigh on March 27, 2027."}),
            "Raleigh")
        e = ev(title="Deep Space Astronomy",
               venue="Haw River State Park - Iron Ore Belt Access", city="",
               description="Join local astronomers for an evening under the stars.")
        out, _ = curate.finalize_events([e], set(), date(2026, 12, 28))
        self.assertEqual(out[0]["city"], "Greensboro")

    def test_run_end_propagates_only_when_start_matches(self):
        scraped = [
            ev(title="FestiBull of Lights", date="2027-01-01", start="5:30 PM", end="",
               editor_pick=False),
            ev(title="FestiBull of Lights", date="2027-01-02", start="5:30 PM", end="",
               editor_pick=False),
            ev(title="FestiBull of Lights", date="2027-01-03", start="7:00 PM", end="",
               editor_pick=False),
            ev(title="FestiBull of Lights", date="2027-01-04", start="5:30 PM", end="8:00 PM",
               editor_pick=False),
        ]
        curated = ev(
            title="FestiBull of Lights", date="2027-01-02", start="5:30 PM", end="9:00 PM",
            editor_pick=True, _curated_fields={"title", "venue", "start", "end"},
        )
        out = curate.propagate_run_fields(scraped + [curated])
        by_date = {e["date"]: e for e in out}
        self.assertEqual(by_date["2027-01-01"]["end"], "9:00 PM")
        self.assertEqual(by_date["2027-01-02"]["end"], "9:00 PM")
        self.assertEqual(by_date["2027-01-03"]["end"], "")
        self.assertEqual(by_date["2027-01-04"]["end"], "8:00 PM")

        scraped2 = [
            ev(title="FestiBull of Lights", date="2027-01-01", start="5:30 PM", end="",
               editor_pick=False),
            ev(title="FestiBull of Lights", date="2027-01-02", start="5:30 PM", end="",
               editor_pick=False),
        ]
        uncurated_end = ev(
            title="FestiBull of Lights", date="2027-01-02", start="5:30 PM", end="9:00 PM",
            editor_pick=True, _curated_fields={"title", "venue", "start"},
        )
        out = curate.propagate_run_fields(scraped2 + [uncurated_end])
        by_date = {e["date"]: e for e in out}
        self.assertEqual(by_date["2027-01-01"]["end"], "")


if __name__ == "__main__":
    unittest.main()
