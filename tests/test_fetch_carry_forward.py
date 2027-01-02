import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import fetch_events  # noqa: E402


TODAY = date(2026, 12, 29)


def raw(source, event_date, title, url=None):
    return {
        "source": source,
        "event_date": event_date,
        "title": title,
        "url": url or f"https://example.com/{source}/{event_date}/{title.replace(' ', '-')}",
        "venue": "Test Venue",
        "time_hint": "10:00 AM",
    }


def previous(events, fetched_at="2026-12-28T23:00:00-05:00", last_success=None):
    return {
        "fetched_at": fetched_at,
        "raw_events": events,
        "source_last_success": last_success or {},
    }


class CarryForwardTests(unittest.TestCase):
    def test_failed_source_carries_forward_unexpired_listings(self):
        prev = previous(
            [raw("raleighparent", "2027-01-02", "A"), raw("raleighparent", "2027-01-03", "B")],
            last_success={"raleighparent": "2026-12-28"},
        )

        def fail():
            raise RuntimeError("boom")

        def ok():
            return [raw("wakegov", "2027-01-02", "C")]

        feed = fetch_events.run_fetch(
            {"raleighparent": fail, "wakegov": ok}, previous=prev, today=TODAY, days=90)
        self.assertIn("raleighparent", feed["failed_sources"])
        self.assertIn("raleighparent", feed["carried_forward_sources"])
        titles = {e["title"] for e in feed["raw_events"]}
        self.assertEqual(titles, {"A", "B", "C"})
        self.assertEqual(feed["source_last_success"]["raleighparent"], "2026-12-28")
        self.assertEqual(feed["source_last_success"]["wakegov"], TODAY.isoformat())

    def test_partial_source_carries_forward_and_dedupes(self):
        prev = previous(
            [raw("raleighparent", "2027-01-02", "A"), raw("raleighparent", "2027-01-03", "B")],
            last_success={"raleighparent": "2026-12-28"},
        )

        def partial():
            fetch_events.PARTIAL_SOURCES.add("raleighparent")
            return [raw("raleighparent", "2027-01-02", "A")]

        def ok():
            return [raw("wakegov", "2027-01-02", "C")]

        feed = fetch_events.run_fetch(
            {"raleighparent": partial, "wakegov": ok}, previous=prev, today=TODAY, days=90)
        self.assertIn("raleighparent", feed["partial_sources"])
        self.assertIn("raleighparent", feed["carried_forward_sources"])
        titles = [e["title"] for e in feed["raw_events"]]
        self.assertEqual(sorted(titles), ["A", "B", "C"])
        self.assertEqual(feed["source_last_success"]["raleighparent"], "2026-12-28")

    def test_zero_result_source_carries_forward_when_previously_many(self):
        prev = previous(
            [raw("raleighparent", f"2027-01-0{i}", f"E{i}") for i in range(1, 5)],
            last_success={"raleighparent": "2026-12-28"},
        )

        def zero():
            return []

        def ok():
            return [raw("wakegov", "2027-01-02", "C")]

        feed = fetch_events.run_fetch(
            {"raleighparent": zero, "wakegov": ok}, previous=prev, today=TODAY, days=90)
        self.assertIn("raleighparent", feed["carried_forward_sources"])
        titles = {e["title"] for e in feed["raw_events"]}
        self.assertEqual(titles, {"E1", "E2", "E3", "E4", "C"})

    def test_zero_result_with_few_previous_listings_is_not_carried(self):
        prev = previous(
            [raw("raleighparent", "2027-01-02", "A"), raw("raleighparent", "2027-01-03", "B")],
            last_success={"raleighparent": "2026-12-28"},
        )

        def zero():
            return []

        def ok():
            return [raw("wakegov", "2027-01-02", "C")]

        feed = fetch_events.run_fetch(
            {"raleighparent": zero, "wakegov": ok}, previous=prev, today=TODAY, days=90)
        self.assertNotIn("raleighparent", feed["carried_forward_sources"])
        self.assertEqual({e["title"] for e in feed["raw_events"]}, {"C"})

    def test_robots_skipped_source_is_never_carried_forward(self):
        prev = previous(
            [raw("fun4raleighkids", "2027-01-02", "Skipped"),
             raw("raleighparent", "2027-01-02", "A")],
            last_success={"fun4raleighkids": "2026-12-28", "raleighparent": "2026-12-28"},
        )

        def fail():
            raise RuntimeError("boom")

        def ok():
            return [raw("wakegov", "2027-01-02", "C")]

        def skipped_current():
            return [raw("fun4raleighkids", "2027-01-02", "Skipped current")]

        with mock.patch.dict(fetch_events.SKIPPED_SOURCES,
                             {"fun4raleighkids": "test skipped"}, clear=False):
            feed = fetch_events.run_fetch(
                {"raleighparent": fail, "wakegov": ok, "fun4raleighkids": skipped_current},
                previous=prev, today=TODAY, days=90)
        self.assertNotIn("fun4raleighkids", feed["carried_forward_sources"])
        self.assertTrue(all(e["source"] != "fun4raleighkids" for e in feed["raw_events"]))
        self.assertIn("raleighparent", feed["carried_forward_sources"])

    def test_expired_and_stale_listings_are_not_carried_forward(self):
        expired_prev = previous(
            [raw("raleighparent", "2026-12-28", "Expired")],
            last_success={"raleighparent": "2026-12-28"},
        )

        def fail():
            raise RuntimeError("boom")

        def ok():
            return [raw("wakegov", "2027-01-02", "C")]

        feed = fetch_events.run_fetch(
            {"raleighparent": fail, "wakegov": ok},
            previous=expired_prev, today=TODAY, days=90)
        self.assertNotIn("raleighparent", feed["carried_forward_sources"])
        self.assertEqual({e["title"] for e in feed["raw_events"]}, {"C"})

        stale_prev = previous(
            [raw("raleighparent", "2027-01-02", "Stale")],
            last_success={"raleighparent": "2026-12-14"},
        )
        feed = fetch_events.run_fetch(
            {"raleighparent": fail, "wakegov": ok},
            previous=stale_prev, today=TODAY, days=90)
        self.assertNotIn("raleighparent", feed["carried_forward_sources"])
        self.assertEqual({e["title"] for e in feed["raw_events"]}, {"C"})

        boundary_prev = previous(
            [raw("raleighparent", "2027-01-02", "Boundary")],
            last_success={"raleighparent": "2026-12-15"},
        )
        feed = fetch_events.run_fetch(
            {"raleighparent": fail, "wakegov": ok},
            previous=boundary_prev, today=TODAY, days=90)
        self.assertIn("raleighparent", feed["carried_forward_sources"])
        self.assertIn("Boundary", {e["title"] for e in feed["raw_events"]})

    def test_empty_feed_is_refused(self):
        def fail():
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            fetch_events.run_fetch(
                {"raleighparent": fail}, previous={}, today=TODAY, days=90)

    def test_wakegov_page_0_ok_page_1_503_marks_partial(self):
        page0 = fetch_events.BeautifulSoup(
            '<html><div class="views-view-responsive-grid">'
            '<div><div class="event--card">'
            '<h2><a href="/events/test">Test Event</a></h2>'
            '<div class="date-time">Saturday, January 2, 2027 10:00 am - 11:00 am</div>'
            '<div class="eventbrite-card-location">Cary Regional Library</div>'
            '</div></div></div></html>',
            "html.parser",
        )

        def fake_get(url):
            if "page=0" in url:
                return page0
            if "page=1" in url:
                raise requests.HTTPError("503 Service Unavailable")
            raise AssertionError(f"unexpected URL: {url}")

        fetch_events.PARTIAL_SOURCES.clear()
        try:
            with mock.patch.object(fetch_events, "get", side_effect=fake_get), \
                 mock.patch.object(fetch_events, "get_date_range",
                                   return_value=(date(2026, 12, 29), date(2027, 3, 29))), \
                 mock.patch.object(fetch_events, "_detail_budget", return_value=False):
                events = fetch_events.scrape_wakegov()
            self.assertEqual([e["title"] for e in events], ["Test Event"])
            self.assertIn("wakegov", fetch_events.PARTIAL_SOURCES)
        finally:
            fetch_events.PARTIAL_SOURCES.clear()

    def test_wakegov_first_page_failure_raises(self):
        def fake_get(url):
            raise requests.HTTPError("503 Service Unavailable")

        fetch_events.PARTIAL_SOURCES.clear()
        try:
            with mock.patch.object(fetch_events, "get", side_effect=fake_get), \
                 mock.patch.object(fetch_events, "get_date_range",
                                   return_value=(date(2026, 12, 29), date(2027, 3, 29))):
                with self.assertRaises(requests.HTTPError):
                    fetch_events.scrape_wakegov()
        finally:
            fetch_events.PARTIAL_SOURCES.clear()


if __name__ == "__main__":
    unittest.main()
