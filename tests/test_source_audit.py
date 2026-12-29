import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate, fetch_events  # noqa: E402


RANGE = (date(2026, 12, 28), date(2027, 3, 28))


def soup(html):
    return BeautifulSoup(html, "html.parser")


def event(title, event_date, venue="Test Venue", city="Raleigh", start="10:00 AM"):
    return {
        "id": title.lower().replace(" ", "-"),
        "title": title,
        "days": [],
        "date": event_date,
        "start": start,
        "end": "",
        "venue": venue,
        "city": city,
        "cost": "",
        "cost_condition": "",
        "url": f"https://example.test/{title.replace(' ', '-')}",
        "source": "test",
        "indoor": True,
        "family_score": 60,
        "why": "",
        "tags": [],
        "description": "",
        "image": "",
        "category": "",
        "ages": "",
        "popularity_score": 0,
        "rank_score": 0,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": False,
        "_sources": ["test"],
        "_curated_fields": set(),
    }


class SourceAuditTests(unittest.TestCase):
    def setUp(self):
        fetch_events._detail_used.clear()
        fetch_events.PARTIAL_SOURCES.clear()

    def test_raleigh_api_naive_utc_converts_to_et_and_keeps_end(self):
        payload = [
            {
                "title": "Emancipation Day Trolley Tour",
                "start": "2027-01-09T18:00:00",
                "end": "2027-01-09T20:30:00",
                "url": "https://raleighnc.gov/event/emancipation",
            },
            {
                "title": "Late Night Raleigh Event",
                "start": "2027-01-10T02:30:00",
                "end": "2027-01-10T03:30:00",
                "url": "https://raleighnc.gov/event/late",
            },
        ]
        with mock.patch.object(fetch_events, "get_date_range", return_value=RANGE), \
                mock.patch.object(fetch_events, "get_json", return_value=payload):
            events = fetch_events.scrape_raleigh_api()
        by_title = {e["title"]: e for e in events}
        trolley = by_title["Emancipation Day Trolley Tour"]
        self.assertEqual(trolley["event_date"], "2027-01-09")
        self.assertEqual(trolley["time_hint"], "1:00 PM")
        self.assertEqual(trolley["time_end"], "3:30 PM")
        late = by_title["Late Night Raleigh Event"]
        self.assertEqual(late["event_date"], "2027-01-09")
        self.assertEqual(late["time_hint"], "9:30 PM")
        self.assertEqual(late["time_end"], "10:30 PM")

    def test_all_day_span_rejects_non_time_values(self):
        self.assertFalse(curate.is_all_day_span("Time TBA", "11:59 PM"))
        self.assertFalse(curate.is_all_day_span("All day", "11:59 PM"))
        self.assertTrue(curate.is_all_day_span("4:00 AM", "3:59 AM"))

    def test_run_propagation_keeps_distinct_programs_separate(self):
        pairs = [
            (
                event("Toddler Read & Play | Registration Required", "2026-12-29",
                      venue="Hocutt-Ellington Memorial Library", city="Clayton"),
                event("Preschool Read & Play | Registration Required", "2026-12-30",
                      venue="Hocutt-Ellington Memorial Library", city="Clayton"),
            ),
            (
                event("Live Animal Feeding: Lobster", "2026-12-29",
                      venue="NC Museum of Natural Sciences", city="Raleigh", start="1:30 PM"),
                event("Live Animal Feeding – Ocean Habitat", "2026-12-30",
                      venue="NC Museum of Natural Sciences", city="Raleigh", start="10:45 AM"),
            ),
            (
                event("Living In Color Opening Reception", "2027-01-30",
                      venue="The Chapel", city="Raleigh", start="1:30 PM"),
                event("Living in Color: Meet the Artists", "2027-02-05",
                      venue="The Chapel", city="Raleigh", start="6:00 PM"),
            ),
        ]
        for a, b in pairs:
            expected = {a["title"], b["title"]}
            out = curate.propagate_run_fields([a, b])
            self.assertEqual(len(out), 2, expected)
            self.assertEqual({e["title"] for e in out}, expected)

    def test_naturalsciences_uses_event_info_time_not_first_page_time(self):
        listing = soup(
            '<a href="/calendar/event/live-animal-feeding-lobster-27">'
            'Live Animal Feeding: Lobster</a>'
        )
        detail = soup(
            '<div>Open 10:00am - 5:00pm</div>'
            '<h1>Live Animal Feeding: Lobster</h1>'
            '<div class="info-content-item">Tuesday, December 29, 2026</div>'
            '<div class="info-content-item">01:30pm - 01:45pm</div>'
            '<div class="info-content-item">Downtown Raleigh</div>'
            '<main><p>Lobster feedings are offered every Tuesday and Saturday at 1:30pm.</p></main>'
        )

        def fake_get(url):
            return listing if url == "https://naturalsciences.org/events/" else detail

        with mock.patch.object(fetch_events, "get_date_range", return_value=RANGE), \
                mock.patch.object(fetch_events, "get", side_effect=fake_get):
            events = fetch_events.scrape_naturalsciences()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["time_hint"], "01:30pm")
        self.assertEqual(events[0]["time_end"], "01:45pm")

    def test_civicplus_detail_page_fills_missing_end_time(self):
        listing = soup(
            '<div class="calendars"><div class="calendar">'
            '<h2 class="title">Library</h2><ol><li>'
            '<span itemprop="name">Preschool Read &amp; Play</span>'
            '<span itemprop="startDate">2026-12-30T10:30:00</span>'
            '<h3><a href="/Calendar.aspx?EID=2608">Preschool Read &amp; Play</a></h3>'
            '</li></ol></div></div>'
        )
        detail = soup(
            '<div><span class="specificDetailHeader">Date:</span> December 30, 2026</div>'
            '<div><span class="specificDetailHeader">Time:</span> 10:30 AM - 11:30 AM</div>'
            '<div itemprop="description">Read and play.</div>'
        )

        def fake_get(url):
            if "view=list" in url:
                return listing
            if "month=" in url:
                return soup("<html></html>")
            return detail

        with mock.patch.object(fetch_events, "get_date_range", return_value=RANGE), \
                mock.patch.object(fetch_events, "get", side_effect=fake_get):
            events = fetch_events.scrape_civicplus(
                "clayton", "https://example.test", "Clayton")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["time_hint"], "10:30 AM")
        self.assertEqual(events[0]["time_end"], "11:30 AM")

    def test_dixpark_series_detail_adds_second_date(self):
        listing = soup(
            '<div class="c-teaser__content">'
            '<h3><a href="/event/living-color-meet-artists">Living in Color: Meet the Artists</a></h3>'
            '<div class="c-teaser__text">Celebrate the arts</div>'
            '<div class="c-teaser__tags"><ul>'
            '<li>February 5, 2027<span class="visually-hidden">Event dates</span></li>'
            '<li>6:00 PM - 7:00 PM<span class="visually-hidden">Event times</span></li>'
            '<li>The Chapel<span class="visually-hidden">Event location</span></li>'
            '</ul></div></div>'
        )
        detail = soup(
            '<h2>Event details</h2><p>Join us for a special conversation.</p>'
            '<h2>All Dates in this Series</h2>'
            '<div>February 5 6:00 PM - 7:00 PM February 19 6:00 PM - 7:00 PM</div>'
            '<a>To Top</a>'
        )

        def fake_get(url):
            return listing if url == "https://dixpark.org/events" else detail

        with mock.patch.object(fetch_events, "get_date_range", return_value=RANGE), \
                mock.patch.object(fetch_events, "get", side_effect=fake_get):
            events = fetch_events.scrape_dixpark()
        self.assertEqual([e["event_date"] for e in events], ["2027-02-05", "2027-02-19"])
        self.assertTrue(all(e["time_hint"] == "6:00 PM" for e in events))

    def test_marbles_camp_uses_official_age_line_time(self):
        class FakeResponse:
            headers = {}

            def json(self):
                return {"events": [{
                    "title": "School’s Out Camp",
                    "start_date": "2026-12-29 09:00:00",
                    "end_date": "2026-12-29 18:00:00",
                    "url": "https://example.test/event/47359/",
                    "description": "Camp day.",
                    "venue": {},
                    "categories": [],
                    "tags": [],
                }]}

        detail = soup(
            '<div>Open 10:00 AM - 5:00 PM</div>'
            '<h1>School’s Out Camp</h1>'
            '<p>Elementary • Ages 5-10 9am-5pm</p>'
        )

        with mock.patch.object(fetch_events, "get_date_range", return_value=RANGE), \
                mock.patch.object(fetch_events, "_request", return_value=FakeResponse()), \
                mock.patch.object(fetch_events, "get", return_value=detail):
            events = fetch_events.scrape_tec("marbles", "https://example.test")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["time_hint"], "9:00 AM")
        self.assertEqual(events[0]["time_end"], "5:00 PM")

    def test_rlt_show_time_reads_opening_weekday(self):
        show_times = (
            "Friday at 7:30pm Saturday at 2:00pm & 5:00pm "
            "Sunday at 11:00am & 2:00pm"
        )
        self.assertEqual(fetch_events._rlt_show_time(show_times, date(2027, 2, 19)), "7:30 PM")
        self.assertEqual(fetch_events._rlt_show_time(show_times, date(2027, 2, 20)), "2:00 PM")
        self.assertEqual(fetch_events._rlt_show_time(show_times, date(2027, 2, 21)), "11:00 AM")
        grouped = (
            "Wednesdays, Thursdays, and Fridays at 10:00am, 11:15am, & 12:30pm "
            "Saturdays at 3pm & 4:15pm Sundays at 10:00am, 11:15am & 12:30pm"
        )
        self.assertEqual(fetch_events._rlt_show_time(grouped, date(2027, 1, 20)), "10:00 AM")

    def test_curated_audit_fixes_are_present(self):
        curated = json.loads((ROOT / "data" / "curated_events.json").read_text())["events"]
        nemo = [e for e in curated
                if e.get("date") == "2027-02-19" and "Finding Nemo" in e.get("title", "")]
        self.assertEqual(len(nemo), 1)
        self.assertEqual(nemo[0]["start"], "7:30 PM")
        movie = [e for e in curated
                 if e.get("id") == "nc-museum-natural-sciences-movie-night-2027-03-19"]
        self.assertEqual(movie[0]["start"], "6:30 PM")
        falls = [e for e in curated
                 if e.get("id") == "first-day-hike-falls-lake-2027-01-01"]
        self.assertEqual(falls[0]["end"], "")


if __name__ == "__main__":
    unittest.main()
