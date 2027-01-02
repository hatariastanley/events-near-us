import inspect
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.sources import westwake  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "westwake"
START = date(2027, 1, 2)
END = date(2027, 4, 5)


def load(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


class RegistryTests(unittest.TestCase):
    def test_every_source_takes_no_arguments(self):
        self.assertIn("wakeparks", westwake.SOURCES)
        self.assertIn("eventsraleigh", westwake.SOURCES)
        for name, fn in westwake.SOURCES.items():
            self.assertTrue(callable(fn), name)
            params = inspect.signature(fn).parameters
            self.assertEqual(len([p for p in params.values()
                                  if p.default is inspect.Parameter.empty]), 0, name)


class WakeParksTests(unittest.TestCase):
    def test_harris_lake_inline_dates_and_noon(self):
        rows = westwake._wakeparks_page(
            load("wakeparks_harris.html"), "https://page", "Harris Lake County Park",
            "New Hill", START, END)
        by_title = {}
        for r in rows:
            by_title.setdefault(r["title"], r)
        archery = by_title["Archery Adventure"]
        self.assertEqual(archery["event_date"], "2027-01-30")
        self.assertEqual((archery["time_hint"], archery["time_end"]),
                         ("10:00 AM", "12:00 PM"))
        self.assertEqual(archery["ages"], "",
                         "the next program's age line must not leak into Archery")
        kids = by_title["Kids Discover Nature: The Snow Thief"]
        self.assertEqual(kids["event_date"], "2027-01-07")
        self.assertEqual(kids["ages"], "2-5")
        self.assertTrue(all(r["venue"] == "Harris Lake County Park" for r in rows))
        self.assertTrue(all(r["city"] == "New Hill" for r in rows))

    def test_crowder_dates_ages_and_registration_link(self):
        rows = westwake._wakeparks_page(
            load("wakeparks_crowder.html"), "https://page", "Crowder County Park",
            "Apex", START, END)
        by_date = {r["event_date"]: r for r in rows}
        beavers = by_date["2027-01-10"]
        self.assertEqual(beavers["title"], "Busy Beavers")
        self.assertEqual((beavers["time_hint"], beavers["time_end"]),
                         ("2:00 PM", "3:00 PM"))
        self.assertEqual(beavers["ages"], "All ages")
        hike = by_date["2027-01-02"]
        self.assertEqual(hike["cost"], "Free")
        self.assertIn("Activity_Search", hike["url"])

    def test_yates_multi_date_block_splits_per_session(self):
        rows = westwake._wakeparks_page(
            load("wakeparks_yates.html"), "https://page",
            "Historic Yates Mill County Park", "Raleigh", START, END)
        hikes = [r for r in rows if r["title"] == "Hike with a Naturalist"]
        self.assertEqual(sorted(r["event_date"] for r in hikes),
                         ["2027-01-17", "2027-01-18"])
        self.assertTrue(all(r["time_hint"] == "1:00 PM" for r in hikes))
        self.assertEqual(len({r["url"] for r in hikes}), 2,
                         "each session gets its own registration link")
        ponderings = [r for r in rows if r["title"].startswith("Yates Mill Ponderings")]
        self.assertEqual(len(ponderings), 1)
        self.assertEqual(ponderings[0]["event_date"], "2027-01-09")
        self.assertIn("Animal Reputations", ponderings[0]["title"])

    def test_park_time_specs(self):
        self.assertEqual(westwake._park_time("1\u20132 p.m."), ("1:00 PM", "2:00 PM"))
        self.assertEqual(westwake._park_time("10 a.m.\u2013noon"), ("10:00 AM", "12:00 PM"))
        self.assertEqual(westwake._park_time("6:30\u20138 p.m."), ("6:30 PM", "8:00 PM"))
        self.assertEqual(westwake._park_time("10 a.m.\u201312:30 p.m."),
                         ("10:00 AM", "12:30 PM"))
        self.assertEqual(westwake._park_time("come anytime"), ("", ""))

    def test_park_dates_reads_every_session_in_one_paragraph(self):
        found = westwake._park_dates(
            "Monday, Dec. 28, 10\u201311:30 a.m. Sunday, Jan. 17, 1\u20132:30 p.m.", START)
        self.assertEqual([f[0].isoformat() for f in found],
                         ["2026-12-28", "2027-01-17"])


class VisionCalendarTests(unittest.TestCase):
    def test_cary_month_grid_rows_skip_meetings(self):
        rows = westwake._vision_month_rows(
            load("cary_calendar.html"), "cary", "https://www.carync.gov", "Cary",
            "Cary, NC", START, END)
        titles = {r["title"] for r in rows}
        self.assertIn("NC Chinese Lantern Festival", titles)
        self.assertNotIn("Town Council Work Session", titles)
        lantern = next(r for r in rows if r["title"] == "NC Chinese Lantern Festival")
        self.assertEqual(lantern["event_date"], "2027-01-04")
        self.assertEqual(lantern["url"],
                         "https://www.carync.gov/Home/Components/Calendar/Event/26995/1636"
                         "?curm=1&cury=2027")
        self.assertEqual(lantern["city"], "Cary")

    def test_vision_rows_respect_the_date_window(self):
        rows = westwake._vision_month_rows(
            load("cary_calendar.html"), "cary", "https://www.carync.gov", "Cary",
            "Cary, NC", date(2027, 2, 12), date(2027, 2, 15))
        self.assertTrue(all("2027-02-12" <= r["event_date"] <= "2027-02-15" for r in rows))

    def test_meeting_titles_never_make_it_through(self):
        html = (
            '<table><tr><td class="calendar_day" '
            'aria-label="Scheduled events, Tuesday, January 5, 2027">'
            '<div class="calendar_item"><span class="calendar_eventtime">7:00 PM</span>'
            '<a class="calendar_eventlink" href="/x">Town Council Regular Meeting</a>'
            '</div></td></tr></table>')
        self.assertEqual(westwake._vision_month_rows(
            html, "garner", "https://www.garnernc.gov", "Garner", "Garner, NC",
            START, END), [])


class EventsRaleighTests(unittest.TestCase):
    def test_detail_page_jsonld_becomes_a_row(self):
        row = westwake._events_raleigh_detail(
            load("eventsraleigh_detail.html"),
            "https://events.raleigh.com/events/abc-craft-and-learn/apex/2027-01-03", "Apex")
        self.assertEqual(row["title"], "ABC Craft and Learn")
        self.assertEqual(row["event_date"], "2027-01-03")
        self.assertEqual((row["time_hint"], row["time_end"]), ("2:00 PM", "2:45 PM"))
        self.assertEqual(row["cost"], "Free")
        self.assertEqual(row["venue"], "Middle Creek Community Library")
        self.assertEqual(row["city"], "Apex")
        self.assertEqual(row["url"], "https://www.wake.gov/events/abc-craft-and-learn-665")
        self.assertIn("fine motor skills", row["description"])
        self.assertEqual(row["image"], "")
        self.assertEqual(row["source"], "eventsraleigh")

    def test_adult_and_non_family_listings_are_dropped(self):
        adult = (
            '<script type="application/ld+json">{"@context":"https://schema.org",'
            '"@type":"Event","name":"Apex Senior Center Book Club",'
            '"startDate":"2027-01-05T19:00:00-05:00",'
            '"endDate":"2027-01-05T20:00:00-05:00",'
            '"location":{"@type":"Place","name":"Apex Senior Center",'
            '"address":{"@type":"PostalAddress","addressLocality":"Apex"}}}</script>')
        self.assertIsNone(westwake._events_raleigh_detail(
            adult, "https://events.raleigh.com/events/x/apex/2027-01-05", "Apex"))
        senior_room = adult.replace("Apex Senior Center Book Club", "Pizza and Puzzle Night") \
                           .replace('"name":"Apex Senior Center"', '"name":"Cary Seniors Center"')
        self.assertIsNone(westwake._events_raleigh_detail(
            senior_room, "https://events.raleigh.com/events/y/cary/2027-01-05", "Cary"))

    def test_listing_page_links_and_pagination(self):
        urls, nxt = westwake._events_raleigh_list(load("eventsraleigh_list.html"))
        self.assertEqual(len(urls), 3)
        self.assertTrue(urls[0].startswith("/events/"))
        self.assertEqual(nxt, "/events/apex?page=2")

    def test_all_day_camps_do_not_get_a_midnight_time(self):
        camp = (
            '<script type="application/ld+json">{"@context":"https://schema.org",'
            '"@type":"Event","name":"Art Fusion Camp for Kids",'
            '"startDate":"2027-01-11T00:00:00-05:00",'
            '"endDate":"2027-01-11T00:00:00-05:00",'
            '"location":{"@type":"Place","name":"Halle Cultural Arts Center",'
            '"address":{"@type":"PostalAddress","addressLocality":"Apex"}}}</script>')
        row = westwake._events_raleigh_detail(
            camp, "https://events.raleigh.com/events/x/apex/2027-01-11", "Apex")
        self.assertEqual((row["time_hint"], row["time_end"]), ("", ""))


class MorrisvilleTests(unittest.TestCase):
    def test_listing_rows_carry_date_address_and_tags(self):
        items = westwake._morrisville_list(load("morrisville_list.html"))
        titles = [i["title"] for i in items]
        self.assertIn("Holi", titles)
        holi = next(i for i in items if i["title"] == "Holi")
        self.assertEqual(holi["date"].isoformat(), "2027-03-13")
        self.assertIn("Shiloh Park", holi["address"])
        self.assertIn("Kids & family", holi["tags"])
        self.assertNotIn("Tagged as:", holi["tags"])
        self.assertTrue(holi["url"].startswith("https://www.morrisvillenc.gov/"))

    def test_detail_page_gives_time_and_cost(self):
        self.assertEqual(
            westwake._morrisville_detail(load("morrisville_detail.html")),
            ("12:00 PM", "03:00 PM", "Free"))

    def test_household_noise_is_dropped(self):
        html = (
            '<div class="list-item-container"><article>'
            '<a href="https://www.morrisvillenc.gov/Events-directory/x">'
            '<h2 class="list-item-title">Garbage and Recycling Holiday Schedule</h2>'
            '<span class="list-item-block-date"><span class="part-date">5</span>'
            '<span class="part-month">Jan</span><span class="part-year">2027</span></span>'
            '<p class="tagged-as-list">Tagged as: Special Events</p>'
            '</a></article></div>')
        items = westwake._morrisville_list(html)
        self.assertEqual(items[0]["title"], "Garbage and Recycling Holiday Schedule")


if __name__ == "__main__":
    unittest.main()
