import json
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate  # noqa: E402


def ev(**overrides):
    e = {
        "id": "x",
        "title": "Family Studio: Guerilla Mural Making",
        "days": [],
        "date": "2027-02-13",
        "start": "10:00 AM",
        "end": "12:00 PM",
        "venue": "North Carolina Museum of Art, East Building Studios",
        "city": "Raleigh",
        "cost": "",
        "cost_condition": "",
        "url": "https://example.com/session-1",
        "source": "ncartmuseum",
        "indoor": True,
        "family_score": 60,
        "why": "",
        "tags": ["arts"],
        "description": "A family studio workshop.",
        "image": "",
        "category": "arts",
        "ages": "5-11",
        "popularity_score": 0,
        "rank_score": 0,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": False,
        "_sources": ["ncartmuseum"],
        "_curated_fields": set(),
    }
    e.update(overrides)
    return e


def minutes(value):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*([AP]M)", (value or "").strip().upper())
    if not m:
        return None
    hour = int(m.group(1)) % 12
    if m.group(3) == "PM":
        hour += 12
    return hour * 60 + int(m.group(2))


def validate_session(testcase, start, end, label):
    if not end:
        return
    if (start or "").strip().lower() == "all day":
        return
    sm, em = minutes(start), minutes(end)
    testcase.assertIsNotNone(sm, f"{label}: unparseable start {start!r}")
    testcase.assertIsNotNone(em, f"{label}: unparseable end {end!r}")
    testcase.assertNotEqual(sm, em, f"{label}: end equals start")
    if em > sm:
        duration = em - sm
    else:
        testcase.assertLessEqual(em, 3 * 60, f"{label}: overnight end after 3 AM")
        duration = em + 24 * 60 - sm
    testcase.assertLessEqual(duration, 12 * 60, f"{label}: session over 12 hours")


class ShowtimesContractTests(unittest.TestCase):
    def test_merge_cluster_builds_session_objects_and_mirrors_first(self):
        a = ev(start="10:00 AM", end="12:00 PM", url="https://example.com/a")
        b = ev(start="1:00 PM", end="3:00 PM", url="https://example.com/b")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertEqual(m["start"], "10:00 AM")
        self.assertEqual(m["end"], "12:00 PM")
        self.assertEqual(m["url"], "https://example.com/a")
        self.assertEqual(m["showtimes"], [
            {"start": "10:00 AM", "end": "12:00 PM", "url": "https://example.com/a"},
            {"start": "1:00 PM", "end": "3:00 PM", "url": "https://example.com/b"},
        ])

    def test_single_session_has_no_showtimes_and_keeps_own_end(self):
        a = ev(start="10:00 AM", end="12:00 PM", url="https://example.com/a")
        merged = curate.merge_duplicate_events([a])
        self.assertEqual(len(merged), 1)
        self.assertNotIn("showtimes", merged[0])
        self.assertEqual(merged[0]["end"], "12:00 PM")

    def test_curated_showtimes_override_and_mirror_first_session(self):
        scraped = ev(
            start="9:30 AM", end="5:00 PM", url="https://example.com/scraped",
            showtimes=[
                {"start": "9:30 AM", "end": "5:00 PM", "url": "https://example.com/scraped"},
                {"start": "12:30 PM", "end": "5:00 PM", "url": "https://example.com/scraped-2"},
            ],
        )
        curated = [{
            "id": "curated", "title": "Family Studio: Guerilla Mural Making",
            "date": "2027-02-13", "start": "9:30 AM", "end": "5:00 PM",
            "venue": "North Carolina Museum of Art, East Building Studios",
            "city": "Raleigh", "url": "https://example.com/curated",
            "showtimes": [
                {"start": "9:30 AM", "end": "11:00 AM", "url": "https://example.com/s1"},
                {"start": "12:30 PM", "end": "2:00 PM", "url": "https://example.com/s2"},
                {"start": "3:30 PM", "end": "5:00 PM", "url": "https://example.com/s3"},
            ],
        }]
        merged = curate.merge_curated([scraped], curated, {}, date(2026, 12, 28))
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertEqual(m["start"], "9:30 AM")
        self.assertEqual(m["end"], "11:00 AM")
        self.assertEqual(m["url"], "https://example.com/s1")
        self.assertEqual(m["showtimes"], [
            {"start": "9:30 AM", "end": "11:00 AM", "url": "https://example.com/s1"},
            {"start": "12:30 PM", "end": "2:00 PM", "url": "https://example.com/s2"},
            {"start": "3:30 PM", "end": "5:00 PM", "url": "https://example.com/s3"},
        ])

    def test_run_propagation_preserves_per_date_showtimes_and_matches_end_to_start(self):
        day1 = ev(
            date="2027-02-19", start="10:00 AM", end="12:00 PM",
            url="https://example.com/day1-a",
            showtimes=[
                {"start": "10:00 AM", "end": "12:00 PM", "url": "https://example.com/day1-a"},
                {"start": "1:00 PM", "end": "3:00 PM", "url": "https://example.com/day1-b"},
            ],
        )
        day2 = ev(
            date="2027-02-20", start="10:00 AM", end="",
            url="https://example.com/day2-a",
            showtimes=[
                {"start": "10:00 AM", "end": "", "url": "https://example.com/day2-a"},
                {"start": "1:00 PM", "end": "", "url": "https://example.com/day2-b"},
            ],
        )
        curated = ev(
            date="2027-02-19", start="10:00 AM", end="12:00 PM",
            url="https://example.com/day1-a", editor_pick=True,
            _curated_fields={"title", "venue", "start", "end", "url", "showtimes"},
            showtimes=[
                {"start": "10:00 AM", "end": "12:00 PM", "url": "https://example.com/day1-a"},
                {"start": "1:00 PM", "end": "3:00 PM", "url": "https://example.com/day1-b"},
            ],
        )
        out = curate.propagate_run_fields([day1, day2, curated])
        by_date = {e["date"]: e for e in out}
        self.assertEqual(by_date["2027-02-20"]["start"], "10:00 AM")
        self.assertEqual(by_date["2027-02-20"]["end"], "12:00 PM")
        self.assertEqual(by_date["2027-02-20"]["url"], "https://example.com/day2-a")
        self.assertEqual(by_date["2027-02-20"]["showtimes"], [
            {"start": "10:00 AM", "end": "12:00 PM", "url": "https://example.com/day2-a"},
            {"start": "1:00 PM", "end": "", "url": "https://example.com/day2-b"},
        ])

    def test_invalid_session_ends_are_dropped(self):
        self.assertEqual(curate._clean_session_end("10:00 AM", "10:00 AM"), "")
        self.assertEqual(curate._clean_session_end("10:00 AM", "11:00 PM"), "")
        self.assertEqual(curate._clean_session_end("10:00 PM", "1:00 AM"), "1:00 AM")
        self.assertEqual(curate._clean_session_end("10:00 PM", "4:00 AM"), "")

    def test_real_events_json_sessions_are_valid(self):
        data = json.loads((ROOT / "data" / "events.json").read_text())
        events = data["events"]
        for e in events:
            label = f"{e.get('date')} {e.get('title')}"
            validate_session(self, e.get("start", ""), e.get("end", ""), label)
            showtimes = e.get("showtimes")
            if showtimes is None:
                continue
            self.assertGreaterEqual(len(showtimes), 2, label)
            starts = [s.get("start", "") for s in showtimes]
            self.assertEqual(starts, sorted(starts, key=lambda s: (minutes(s) or 0, s)), label)
            self.assertEqual(e.get("start"), showtimes[0].get("start"), label)
            self.assertEqual(e.get("end"), showtimes[0].get("end"), label)
            self.assertEqual(e.get("url"), showtimes[0].get("url"), label)
            for i, session in enumerate(showtimes):
                self.assertEqual(set(session.keys()), {"start", "end", "url"}, label)
                validate_session(self, session["start"], session["end"], f"{label} session {i+1}")
                if i + 1 < len(showtimes):
                    end_m = minutes(session["end"]) if session["end"] else None
                    next_start_m = minutes(showtimes[i + 1]["start"])
                    if end_m is not None and next_start_m is not None:
                        if end_m <= minutes(session["start"]):
                            end_m += 24 * 60
                        self.assertLessEqual(end_m, next_start_m, f"{label}: overlapping sessions")

    def test_known_multi_session_cases(self):
        events = json.loads((ROOT / "data" / "events.json").read_text())["events"]
        by_key = {(e["date"], e["title"]): e for e in events}
        mural = by_key[("2027-02-13", "Family Studio: Guerilla Mural Making")]
        self.assertEqual(mural["showtimes"], [
            {"start": "10:00 AM", "end": "12:00 PM",
             "url": "https://ncartmuseum.org/event/family-studio-guerilla-mural-making/"},
            {"start": "1:00 PM", "end": "3:00 PM",
             "url": "https://ncartmuseum.org/event/family-studio-guerilla-mural-making-2/"},
        ])
        for day, ids in (("2027-02-20", ("49122", "49123", "49124")),
                         ("2027-02-21", ("49125", "49126", "49127"))):
            tea = by_key[(day, "FairyTale Tea at Marbles Kids Museum")]
            self.assertEqual(tea["showtimes"], [
                {"start": "9:30 AM", "end": "11:00 AM",
                 "url": f"https://marbleskidsmuseum.org/event/{ids[0]}/"},
                {"start": "12:30 PM", "end": "2:00 PM",
                 "url": f"https://marbleskidsmuseum.org/event/{ids[1]}/"},
                {"start": "3:30 PM", "end": "5:00 PM",
                 "url": f"https://marbleskidsmuseum.org/event/{ids[2]}/"},
            ])


if __name__ == "__main__":
    unittest.main()
