import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import fetch_events  # noqa: E402
from scripts.sources import community  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "community"


def _fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def _soup(name):
    from bs4 import BeautifulSoup
    return BeautifulSoup(_fixture(name), "html.parser")


class TimeAndFilterTests(unittest.TestCase):
    def test_parse_time_range(self):
        self.assertEqual(community._parse_time_range("Sat., 1pm and 4pm"), ("1:00 PM", ""))
        self.assertEqual(community._parse_time_range("Sat., 9-11pm"), ("9:00 PM", "11:00 PM"))
        self.assertEqual(community._parse_time_range("Daily 9am-5pm"), ("9:00 AM", "5:00 PM"))
        self.assertEqual(community._parse_time_range("Fri., noon-6pm and Sat., noon-3pm"),
                         ("12:00 PM", "6:00 PM"))
        self.assertEqual(community._parse_time_range("Fri., 6:30-7:45pm and 8:30-9:45pm"),
                         ("6:30 PM", "7:45 PM"))
        self.assertEqual(community._parse_time_range("After dark"), ("", ""))
        self.assertEqual(community._parse_time_range("Sat., TBA"), ("", ""))
        self.assertEqual(community._parse_time_range("11am-2pm"), ("11:00 AM", "2:00 PM"))

    def test_clean_cost_and_filters(self):
        self.assertEqual(community._clean_cost("Free"), "Free")
        self.assertEqual(community._clean_cost("$25/ person | Kids 12 & under FREE"),
                         "$25/ person | Kids 12 & under FREE")
        self.assertEqual(community._clean_cost("Ask the organizer about admission fees"), "")
        self.assertEqual(community._clean_cost("Ticketed"), "")
        self.assertTrue(community._is_adult("Yarn Habit", "Free, 18+ yrs. Please RSVP"))
        self.assertTrue(community._is_adult("Adults Only Wine Walk", "$30; ages 21+ only"))
        self.assertFalse(community._is_adult("Cow Cuddles", "$25/ person | Kids 12 & under FREE"))
        self.assertTrue(community._is_routine("Family Storytime"))
        self.assertTrue(community._is_routine("K-5th Adventures: Mini Cabins"))
        self.assertTrue(community._is_routine("North Carolina Museum of Art Public Tour"))
        self.assertFalse(community._is_routine("There's a Yeti in the Garden at JC Raulston Arboretum"))
        self.assertFalse(community._is_routine("Skywatch with CHAOS"))


class VisitRaleighTests(unittest.TestCase):
    def test_parse_docs(self):
        docs = json.loads(_fixture("visitraleigh.json"))
        rows = community.parse_visitraleigh_docs(docs, date(2027, 1, 1), date(2027, 1, 31))
        self.assertEqual([r["title"] for r in rows], ["Epic Adventures from Narnia & More"])
        row = rows[0]
        self.assertEqual(row["event_date"], "2027-01-02")
        self.assertEqual(row["time_hint"], "1:00 PM")
        self.assertEqual(row["time_end"], "")
        self.assertEqual(row["cost"], "$58.62")
        self.assertEqual(row["venue"], "Martin Marietta Center for the Performing Arts")
        self.assertEqual(row["city"], "Raleigh")
        self.assertEqual(row["source"], "visitraleigh")
        self.assertTrue(row["url"].startswith("https://www.visitraleigh.com/event/"))
        self.assertTrue(row["image"].startswith("https://"))
        self.assertIn("family", row["tags"])

    def test_adapter_offline(self):
        docs = json.loads(_fixture("visitraleigh.json"))
        with mock.patch.object(fetch_events, "get_date_range",
                               return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "get_json", return_value={"docs": docs}):
            rows = community.SOURCES["visitraleigh"]()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "visitraleigh")


class VisitChapelHillTests(unittest.TestCase):
    def test_parse_docs(self):
        docs = json.loads(_fixture("visitchapelhill.json"))
        rows = community.parse_visitchapelhill_docs(docs, date(2027, 1, 1), date(2027, 1, 31))
        self.assertEqual([(r["event_date"], r["title"]) for r in rows],
                         [("2027-01-02", "Cow Cuddles"), ("2027-01-03", "Cow Cuddles")])
        row = rows[0]
        self.assertEqual(row["time_hint"], "12:00 PM")
        self.assertEqual(row["time_end"], "4:00 PM")
        self.assertEqual(row["venue"], "Brajboro Cow Sanctuary")
        self.assertEqual(row["city"], "Chapel Hill")
        self.assertTrue(row["cost"].startswith("$25"))
        self.assertTrue(row["image"].startswith("https://res.cloudinary.com/"))
        self.assertEqual(row["source"], "visitchapelhill")

    def test_adapter_offline(self):
        docs = json.loads(_fixture("visitchapelhill.json"))
        with mock.patch.object(fetch_events, "get_date_range",
                               return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "get_json", return_value={"docs": docs}):
            rows = community.SOURCES["visitchapelhill"]()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["source"] for r in rows}, {"visitchapelhill"})


class Fun4RaleighKidsTests(unittest.TestCase):
    def test_parse_month(self):
        occ = community.parse_f4_month(_soup("f4_month.html"), 2027, 1)
        self.assertEqual(len(occ), 2)
        self.assertEqual(occ[0]["date"], "2027-01-30")
        self.assertEqual(occ[0]["time_hint"], "9:00 AM")
        self.assertEqual(occ[0]["title"], "There's a Yeti in the Garden at JC Raulston Arboretum")
        self.assertEqual(occ[0]["slug"], "there-s-a-yeti-in-the-garden-at-jc-raulston-arboretum")
        self.assertIn("Yeti", occ[0]["description"])
        self.assertEqual(occ[1]["title"], "Weekly Kids Storytime at Haven Farm")

    def test_parse_detail(self):
        info = community.parse_f4_detail(_soup("f4_detail.html"))
        self.assertEqual(info["title"], "There's a Yeti in the Garden at JC Raulston Arboretum")
        self.assertEqual(info["venue"], "4415 Beryl Road, Raleigh, NC 27606")
        self.assertEqual(info["cost"], "Free")
        self.assertEqual(info["time_hint"], "9:00 AM")
        self.assertEqual(info["time_end"], "4:30 PM")
        self.assertTrue(info["image"].startswith("https://fun4raleighkids.com/images/jevents/yeti.jpeg"))
        self.assertEqual(info["website"], "https://jcra.ncsu.edu/events/details.php?ID=4506")
        self.assertIn("Free", info["categories"])
        self.assertIn("search the gardens", info["description"])

    def test_adapter_offline(self):
        month = _soup("f4_month.html")
        detail = _soup("f4_detail.html")

        def fake_get(url):
            if "monthcalendar" in url:
                return month
            if "eventdetail" in url:
                return detail
            raise AssertionError(url)

        with mock.patch.object(fetch_events, "get_date_range",
                               return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "get", side_effect=fake_get):
            rows = community.SOURCES["fun4raleighkids"]()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["event_date"], "2027-01-30")
        self.assertEqual(row["time_hint"], "9:00 AM")
        self.assertEqual(row["time_end"], "4:30 PM")
        self.assertEqual(row["venue"], "4415 Beryl Road, Raleigh, NC 27606")
        self.assertEqual(row["city"], "Raleigh")
        self.assertEqual(row["cost"], "Free")
        self.assertEqual(row["source"], "fun4raleighkids")
        self.assertIn("free", row["tags"])


class EventsRaleighTests(unittest.TestCase):
    def test_parse_list(self):
        rows = community.parse_eventsraleigh_list(_soup("eventsraleigh_list.html"))
        titles = [r["title"] for r in rows]
        self.assertIn("The Cat in the Hat", titles)
        cat = next(r for r in rows if r["title"] == "The Cat in the Hat")
        self.assertEqual(cat["venue"], "The Cary Theater")
        self.assertEqual(cat["city"], "Cary")
        self.assertEqual(cat["time_hint"], "1:00 PM")
        self.assertEqual(cat["cost"], "")
        self.assertTrue(cat["ticketed"])
        self.assertTrue(any(d == date(2027, 1, 2) for d in cat["dates"]))

    def test_parse_detail(self):
        info = community.parse_eventsraleigh_detail(_soup("eventsraleigh_detail.html"))
        self.assertEqual(info["organizer"], "https://thecarytheater.com/event/the-cat-in-the-hat-4/the-cary/cary/")
        self.assertEqual(info["image"], "")

    def test_adapter_offline(self):
        listing = _soup("eventsraleigh_list.html")
        detail = _soup("eventsraleigh_detail.html")

        def fake_get(url):
            if "/events/family" in url:
                return listing
            if "the-cat-in-the-hat" in url:
                return detail
            from bs4 import BeautifulSoup
            return BeautifulSoup("<html></html>", "html.parser")

        with mock.patch.object(community, "today_et", return_value=date(2027, 1, 2)), \
                mock.patch.object(fetch_events, "get_date_range",
                                  return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "get", side_effect=fake_get):
            rows = community.SOURCES["raleighcom_family"]()
        titles = [r["title"] for r in rows]
        self.assertIn("The Cat in the Hat", titles)
        self.assertIn("Come Meet Baby Joeys at Color Me Mine", titles)
        self.assertNotIn("Ready, Set, School: Marbles Community Playdates", titles)
        self.assertNotIn("Family Storytime", titles)
        cat = next(r for r in rows if r["title"] == "The Cat in the Hat")
        self.assertEqual(cat["url"], "https://thecarytheater.com/event/the-cat-in-the-hat-4/the-cary/cary/")
        self.assertEqual(cat["source"], "raleighcom_family")
        self.assertEqual(cat["event_date"], "2027-01-02")


class FamilyWeekendGuideTests(unittest.TestCase):
    def test_sitemap_and_events(self):
        urls = community.parse_fwg_sitemap(_fixture("fwg_sitemap.xml"))
        self.assertEqual(len(urls), 2)
        self.assertTrue(all("/raleigh/events/" in u for u in urls))
        dates = community.parse_fwg_event(_soup("fwg_event_dates.html"))
        self.assertEqual(dates["start_date"], date(2026, 12, 4))
        self.assertEqual(dates["end_date"], date(2027, 1, 3))
        self.assertEqual(dates["time_hint"], "")
        self.assertEqual(dates["time_end"], "")
        self.assertEqual(dates["cost"], "Free")
        self.assertEqual(dates["url"], "https://downtownraleigh.org/illuminate")
        times = community.parse_fwg_event(_soup("fwg_event_times.html"))
        self.assertEqual(times["time_hint"], "5:30 PM")
        self.assertEqual(times["time_end"], "9:00 PM")

    def test_adapter_offline(self):
        sitemap = _soup("fwg_sitemap.xml")
        dates = _soup("fwg_event_dates.html")
        times = _soup("fwg_event_times.html")

        def fake_get(url):
            if url.endswith("/sitemap.xml"):
                return sitemap
            if "illuminate" in url:
                return dates
            if "festibull" in url:
                return times
            raise AssertionError(url)

        with mock.patch.object(fetch_events, "get_date_range",
                               return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "get", side_effect=fake_get):
            rows = community.SOURCES["familyweekendguide"]()
        self.assertEqual(len(rows), 5)
        illum = [r for r in rows if r["title"].startswith("Illuminate")]
        self.assertEqual([r["event_date"] for r in illum], ["2027-01-01", "2027-01-02", "2027-01-03"])
        self.assertEqual({r["time_hint"] for r in illum}, {""})
        fest = [r for r in rows if r["title"].startswith("FestiBull")]
        self.assertEqual([r["event_date"] for r in fest], ["2027-01-01", "2027-01-02"])
        self.assertEqual({(r["time_hint"], r["time_end"]) for r in fest},
                         {("5:30 PM", "9:00 PM")})
        self.assertEqual({r["source"] for r in rows}, {"familyweekendguide"})


class RegistryTests(unittest.TestCase):
    def test_sources_registry(self):
        self.assertEqual(set(community.SOURCES), {
            "visitraleigh", "visitchapelhill", "fun4raleighkids",
            "raleighcom_family", "familyweekendguide",
        })
        for name, fn in community.SOURCES.items():
            self.assertTrue(callable(fn), name)


if __name__ == "__main__":
    unittest.main()
