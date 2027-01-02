import json
import sys
import unittest
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import fetch_events  # noqa: E402
from scripts.sources import aggregators  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "aggregators"
START, END = date(2026, 12, 30), date(2027, 4, 4)


class FakeResponse:
    def __init__(self, text):
        self.text = text
        self.content = text.encode("utf-8")
        self.status_code = 200

    def json(self):
        return json.loads(self.text)


@contextmanager
def fake_network(mapping, window=(START, END)):
    """Route fetch_events network helpers to saved fixtures."""
    def fake_request(url, params=None, headers=None, timeout=20):
        if params and str(params.get("page", 1)) not in ("1", "None"):
            return FakeResponse("<html><body></body></html>")
        for needle, name in mapping.items():
            if needle in url:
                return FakeResponse((FIX / name).read_text(encoding="utf-8"))
        raise AssertionError(f"unexpected URL: {url}")

    def fake_get_json(url, params=None, headers=None, timeout=20):
        return json.loads(fake_request(url, params, headers, timeout).text)

    with mock.patch.object(fetch_events, "_request", side_effect=fake_request), \
         mock.patch.object(fetch_events, "get_json", side_effect=fake_get_json), \
         mock.patch.object(fetch_events, "get_date_range", return_value=window), \
         mock.patch.object(fetch_events, "PARTIAL_SOURCES", set()):
        yield


def by_title(rows, title):
    return [r for r in rows if r["title"] == title]


class MacaroniKidTests(unittest.TestCase):
    def test_parses_list_payload_and_filters(self):
        with fake_network({"macaronikid.com/events": "macaronikid_events.html"}):
            rows = aggregators.scrape_macaronikid()
        titles = [r["title"] for r in rows]
        self.assertNotIn("Old Holiday Market", titles)
        self.assertNotIn("Adult Only Poker Night", titles)
        skate = by_title(rows, "Skate the Square")
        self.assertEqual([r["event_date"] for r in skate], ["2027-01-02", "2027-01-03"])
        self.assertEqual(skate[0]["time_hint"], "11:00 AM")
        self.assertEqual(skate[0]["time_end"], "9:00 PM")
        self.assertEqual(skate[0]["city"], "Cary")
        self.assertEqual(skate[0]["source"], "macaronikid")
        self.assertIn("family", skate[0]["tags"])
        self.assertTrue(skate[0]["image"].startswith("https://"))
        self.assertTrue(skate[0]["description"])
        self.assertIn("yodelEventId=", skate[0]["url"])
        # Multi-day listing emits each in-window day with the same session time.
        cards = [r for r in rows if r["title"].startswith("Raleigh’s Sports Cards")]
        self.assertEqual([r["event_date"] for r in cards], ["2027-01-02", "2027-01-03"])
        self.assertEqual(cards[0]["venue"], "NC State Fair Expo Center")

    def test_missing_payload_raises(self):
        with fake_network({"macaronikid.com/events": "macaronikid_events.html"}):
            with self.assertRaises(RuntimeError):
                aggregators._parse_macaroni("<html></html>", START, END)


class RdunowTests(unittest.TestCase):
    def test_parses_cards_with_times_venue_and_cost(self):
        text = (FIX / "rdunow_day.html").read_text(encoding="utf-8")
        rows = aggregators._parse_rdunow_day(text, date(2027, 1, 2), START, END)
        titles = [r["title"] for r in rows]
        self.assertNotIn("DJ King Leo", titles)
        self.assertNotIn("Forging Intro", titles)
        garden = by_title(rows, "Garden Story Walk")[0]
        self.assertEqual(garden["time_hint"], "9:00 AM")
        self.assertEqual(garden["time_end"], "5:00 PM")
        self.assertEqual(garden["venue"], "JC Raulston Arboretum")
        self.assertEqual(garden["city"], "Raleigh")
        self.assertIn("family", garden["tags"])
        self.assertTrue(garden["description"])
        self.assertTrue(garden["image"].startswith("https://"))
        wonder = by_title(rows, "Winter Wonder Weeks")[0]
        self.assertEqual(wonder["time_hint"], "")
        self.assertEqual(wonder["venue"], "Marbles Kids Museum")
        self.assertEqual(wonder["city"], "Raleigh")

    def test_scrape_dedupes_recurring_by_weekday(self):
        with fake_network({"rdunow.com/day/": "rdunow_day.html"},
                          window=(date(2027, 1, 2), date(2027, 1, 4))):
            rows = aggregators.scrape_rdunow()
        self.assertTrue(rows)
        self.assertEqual({r["source"] for r in rows}, {"rdunow"})
        # Only the weekend days are fetched (Sat Jan 2, Sun Jan 3); the Monday
        # in the window is skipped, so one row per family card per day.
        self.assertEqual(len(rows), 8)
        self.assertEqual(sorted({r["event_date"] for r in rows}),
                         ["2027-01-02", "2027-01-03"])


class TribeTests(unittest.TestCase):
    def test_family_filter_and_official_link(self):
        with fake_network({"wp-json/tribe/events/v1/events": "tribe_midtownmag.json"}):
            rows = aggregators.scrape_midtownmag()
        titles = [r["title"] for r in rows]
        self.assertIn("Town of Apex Science Night – Agar Art", titles)
        self.assertIn("Winter Storytime", titles)
        self.assertFalse(any("DISTILLERY" in t for t in titles))
        science = by_title(rows, "Town of Apex Science Night – Agar Art")[0]
        self.assertEqual(science["url"], "https://www.cognitoforms.com/TownOfApex1/RSVPForScienceNightsAtFoxtail")
        self.assertEqual(science["event_date"], "2027-01-05")
        self.assertEqual(science["time_hint"], "6:00 PM")
        self.assertEqual(science["venue"], "Foxtail Coffee")
        self.assertEqual(science["city"], "Apex")
        self.assertTrue(science["description"])

    def test_unexpected_payload_raises(self):
        with self.assertRaises(RuntimeError):
            aggregators._parse_tribe({"error": "nope"}, "midtownmag", START, END)


class RaleighMomClubTests(unittest.TestCase):
    def test_feed_and_weekend_picks(self):
        with fake_network({"events/feed.xml": "raleighmomclub_feed.xml",
                           "api/weekend-picks": "raleighmomclub_weekend.json"}):
            rows = aggregators.scrape_raleighmomclub()
        cardio = by_title(rows, "Cardio & Strength Intervals")[0]
        self.assertEqual(cardio["event_date"], "2027-01-28")
        self.assertEqual(cardio["time_hint"], "10:00 AM")
        self.assertEqual(cardio["venue"], "W.E. Hunt Recreation Center")
        self.assertEqual(cardio["city"], "Holly Springs")
        self.assertTrue(cardio["description"])
        bridge = by_title(rows, "Bridge Club, 9A-1P, Cultural Center")[0]
        self.assertEqual(bridge["time_hint"], "9:00 AM")
        self.assertEqual(bridge["time_end"], "1:00 PM")
        abc = by_title(rows, "ABC Craft and Learn")[0]
        self.assertEqual(abc["event_date"], "2027-01-03")
        self.assertEqual(abc["time_hint"], "2:00 PM")
        self.assertEqual(abc["time_end"], "2:45 PM")
        self.assertEqual(abc["city"], "Apex")
        self.assertEqual(abc["cost"], "Free")
        self.assertEqual(abc["ages"], "3-5")
        lantern = by_title(rows, "NC Chinese Lantern Festival - Cary, NC")[0]
        self.assertEqual(lantern["time_hint"], "")
        self.assertEqual(lantern["city"], "Cary")
        kwanzaa = by_title(rows, "Kwanzaa Finger Puppet Play at Cary Arts Center")[0]
        self.assertEqual(kwanzaa["event_date"], "2027-01-02")


class AllEventsTests(unittest.TestCase):
    def test_listing_plus_detail_enrichment(self):
        mapping = {
            "allevents.in/raleigh/family": "allevents_list.html",
            "allevents.in/raleigh/the-greater-raleigh-boat-show": "allevents_detail.html",
            "allevents.in/raleigh/picture-perfect-princess": "allevents_detail.html",
        }
        with fake_network(mapping):
            rows = aggregators.scrape_allevents()
        boat = by_title(rows, "The Greater Raleigh Boat Show")
        self.assertEqual([r["event_date"] for r in boat], ["2027-01-23", "2027-01-24"])
        self.assertEqual(boat[0]["time_hint"], "9:00 AM")
        self.assertEqual(boat[0]["city"], "Raleigh")
        self.assertTrue(boat[0]["description"])
        self.assertTrue(boat[0]["image"].startswith("https://"))
        princess = by_title(rows, "Picture Perfect Princess Winter Ball")[0]
        self.assertEqual(princess["event_date"], "2027-01-09")
        self.assertEqual(princess["cost"], "$23.18")
        self.assertEqual(princess["time_hint"], "")


class HollySpringsDailyTests(unittest.TestCase):
    def test_event_jsonld_with_official_links(self):
        with fake_network({"hollyspringsdaily.com/things-to-do-this-weekend/": "hollyspringsdaily_weekend.html",
                           "hollyspringsdaily.com/things-to-do-this-month/": "hollyspringsdaily_weekend.html"}):
            rows = aggregators.scrape_hollyspringsdaily()
        hike = by_title(rows, "First Day Hike at Jordan Lake")[0]
        self.assertEqual(hike["event_date"], "2027-01-01")
        self.assertEqual(hike["time_hint"], "9:00 AM")
        self.assertEqual(hike["time_end"], "10:30 AM")
        self.assertEqual(hike["city"], "Apex")
        self.assertEqual(hike["url"], "https://events.dncr.nc.gov/event/2027-first-day-hike-9665")
        self.assertTrue(hike["image"].startswith("https://"))
        self.assertEqual(len(rows), 3)


class EventsRaleighTests(unittest.TestCase):
    def test_family_api_records_and_dates(self):
        with fake_network({"events.raleigh.com/api/events": "eventsraleigh_family.json"}):
            rows = aggregators.scrape_eventsraleigh()
        skies = by_title(rows, "Carolina Skies")
        self.assertEqual([r["event_date"] for r in skies], ["2027-01-02", "2027-01-03"])
        self.assertEqual(skies[0]["time_hint"], "4:30 PM")
        self.assertEqual(skies[0]["time_end"], "5:30 PM")
        self.assertEqual(skies[0]["venue"], "Morehead Planetarium and Science Center")
        self.assertEqual(skies[0]["city"], "Chapel Hill")
        self.assertEqual(skies[0]["cost"], "")
        self.assertEqual(skies[0]["url"], "https://moreheadplanetarium.org/show/carolina-skies/")
        self.assertTrue(skies[0]["description"])
        # Long runs emit only the next confirmed date.
        art = by_title(rows, "Artspace Open Studio (free)")
        self.assertEqual([r["event_date"] for r in art], ["2027-01-03"])
        self.assertEqual(art[0]["cost"], "Free")
        tree = by_title(rows, "Magic Tree House Space Mission")
        self.assertEqual([r["event_date"] for r in tree], ["2027-01-02"])
        self.assertEqual(tree[0]["time_hint"], "10:30 AM")

    def test_unexpected_payload_raises(self):
        with self.assertRaises(RuntimeError):
            with fake_network({"events.raleigh.com/api/events": "tribe_midtownmag.json"}):
                aggregators.scrape_eventsraleigh()


class RegistryTests(unittest.TestCase):
    def test_sources_registry(self):
        expected = {"macaronikid", "rdunow", "midtownmag", "raleighmag",
                    "raleighmomclub", "allevents", "hollyspringsdaily",
                    "eventsraleigh"}
        self.assertEqual(set(aggregators.SOURCES), expected)
        for name, fn in aggregators.SOURCES.items():
            self.assertTrue(callable(fn), name)

    def test_family_filter_rejects_adult_only_listings(self):
        self.assertFalse(aggregators._family_relevant(
            "DISTILLERY TOURS at Boatman Spirits Co.",
            "Tours include a tasting and cost $45.", ["Events"]))
        self.assertTrue(aggregators._family_relevant(
            "Winter Storytime", "Bring the kids for a story and craft.", ["Events"]))
        self.assertTrue(aggregators._family_relevant(
            "Garden Walk", "A relaxed morning in the garden.", ["family"]))

    def test_clock_helpers(self):
        self.assertEqual(aggregators._clean_clock("9:00 am"), "9:00 AM")
        self.assertEqual(aggregators._clean_clock("11:00 am-9:00 pm"), "11:00 AM")
        self.assertEqual(aggregators._clean_clock("All day"), "")


if __name__ == "__main__":
    unittest.main()
