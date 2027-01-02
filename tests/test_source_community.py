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


VISIT_PAGE = """<html><body>
<script type="application/ld+json">{"@type":"Event","name":"Family Craft Day",
"description":"A fun family craft day with puppets and stories for kids.",
"startDate":"2027-01-09","endDate":"2027-01-09","keywords":"Family, Arts",
"url":"https://www.visitraleigh.com/event/family-craft-day/123/",
"image":{"url":"https://example.com/craft.jpg"},
"location":{"name":"Pullen Park","address":{"addressLocality":"Raleigh"}},
"offers":{"price":"0","priceCurrency":"USD"}}</script>
<strong>Times:</strong><span class="info-list-value ">10:00am-12:00pm</span>
</body></html>"""

VISIT_RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Family Craft Day</title>
<link>https://www.visitraleigh.com/event/family-craft-day/123/</link>
<category><![CDATA[Family]]></category>
<pubDate>Sat, 02 Jan 2027 10:00:00 -0500</pubDate>
<description><![CDATA[<img src='https://example.com/craft.jpg'/> 01/09/2027 to 01/10/2027 -
<p>A family craft day with puppets and stories for kids.</p>]]></description></item>
<item><title>Comedy Night</title>
<link>https://www.visitraleigh.com/event/comedy-night/124/</link>
<category><![CDATA[Comedy]]></category>
<pubDate>Sat, 02 Jan 2027 20:00:00 -0500</pubDate>
<description><![CDATA[01/09/2027 - <p>Stand-up comedy for adults.</p>]]></description></item>
</channel></rss>"""


class _Resp:
    def __init__(self, text):
        self.text = text


class VisitRaleighTests(unittest.TestCase):
    def test_parse_public_event_page_jsonld_and_labels(self):
        rows = community.parse_visit_event_page(
            VISIT_PAGE, "https://www.visitraleigh.com/event/family-craft-day/123/",
            date(2027, 1, 1), date(2027, 1, 31), "visitraleigh",
            "https://www.visitraleigh.com")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["event_date"], "2027-01-09")
        self.assertEqual(row["time_hint"], "10:00 AM")
        self.assertEqual(row["time_end"], "12:00 PM")
        self.assertEqual(row["venue"], "Pullen Park")
        self.assertEqual(row["city"], "Raleigh")
        self.assertEqual(row["cost"], "Free")
        self.assertEqual(row["image"], "https://example.com/craft.jpg")
        self.assertIn("family", row["tags"])
        self.assertEqual(row["source"], "visitraleigh")

    def test_parse_public_rss_keeps_family_only(self):
        items = community._parse_visit_rss(
            VISIT_RSS, "visitraleigh", "https://www.visitraleigh.com",
            date(2027, 1, 1), date(2027, 1, 31))
        self.assertEqual([i["title"] for i in items], ["Family Craft Day"])
        self.assertEqual(items[0]["start_date"], date(2027, 1, 9))
        self.assertEqual(items[0]["end_date"], date(2027, 1, 10))
        self.assertEqual(items[0]["image"], "https://example.com/craft.jpg")

    def test_adapter_offline_uses_rss_and_public_page(self):
        def fake_request(url, *args, **kwargs):
            if url.endswith("/event/rss/"):
                return _Resp(VISIT_RSS)
            if "family-craft-day" in url:
                return _Resp(VISIT_PAGE)
            raise AssertionError(url)

        with mock.patch.object(fetch_events, "get_date_range",
                               return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "_request", side_effect=fake_request):
            rows = community.SOURCES["visitraleigh"]()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Family Craft Day")
        self.assertEqual(rows[0]["source"], "visitraleigh")


class VisitChapelHillTests(unittest.TestCase):
    def test_adapter_offline_uses_rss_and_public_page(self):
        rss = VISIT_RSS.replace("visitraleigh.com", "visitchapelhill.org")
        page = VISIT_PAGE.replace("visitraleigh.com", "visitchapelhill.org")

        def fake_request(url, *args, **kwargs):
            if url.endswith("/event/rss/"):
                return _Resp(rss)
            if "family-craft-day" in url:
                return _Resp(page)
            raise AssertionError(url)

        with mock.patch.object(fetch_events, "get_date_range",
                               return_value=(date(2027, 1, 1), date(2027, 1, 31))), \
                mock.patch.object(fetch_events, "_request", side_effect=fake_request):
            rows = community.SOURCES["visitchapelhill"]()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "visitchapelhill")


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
            "familyweekendguide",
        })
        for name, fn in community.SOURCES.items():
            self.assertTrue(callable(fn), name)


if __name__ == "__main__":
    unittest.main()
