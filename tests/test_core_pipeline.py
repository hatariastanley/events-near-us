import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate, enrich, quality_report  # noqa: E402
from scripts import event_utils  # noqa: E402
from scripts.sources import load_lane_sources  # noqa: E402
from scripts import fetch_events  # noqa: E402


def raw_row(source, event_date, title, url=None, venue="Test Venue", start="10:00 AM"):
    return {
        "source": source,
        "event_date": event_date,
        "title": title,
        "url": url or f"https://example.com/{source}/{title.replace(' ', '-')}",
        "venue": venue,
        "time_hint": start,
    }


def make_event(**overrides):
    e = {
        "id": "test-event",
        "title": "Family Storytime",
        "days": [],
        "date": "2027-01-09",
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
        "_curated_fields": set(),
    }
    e.update(overrides)
    return e


class LaneLoaderTests(unittest.TestCase):
    def test_loads_good_lane_and_isolates_broken_modules(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "good.py").write_text(
                "SOURCES = {'lane_good': lambda: []}\n", encoding="utf-8")
            Path(td, "broken.py").write_text(
                "raise RuntimeError('import boom')\n", encoding="utf-8")
            Path(td, "nosources.py").write_text("VALUE = 1\n", encoding="utf-8")
            Path(td, "badcall.py").write_text(
                "SOURCES = {'not_callable': 5}\n", encoding="utf-8")
            errors = []
            sources = load_lane_sources(errors=errors, directory=td)
        self.assertIn("lane_good", sources)
        self.assertTrue(callable(sources["lane_good"]))
        self.assertNotIn("not_callable", sources)
        failed_modules = {item["module"] for item in errors}
        self.assertTrue({"broken", "nosources", "badcall"} <= failed_modules)

    def test_unavailable_source_is_carried_forward(self):
        previous = {
            "fetched_at": "2027-01-01T10:00:00-05:00",
            "raw_events": [raw_row("lane_old", "2027-01-09", "Old Lane Event")],
            "source_last_success": {"lane_old": "2027-01-01"},
        }
        feed = fetch_events.run_fetch(
            {"wakegov": lambda: [raw_row("wakegov", "2027-01-09", "Current")]},
            previous=previous, today=date(2027, 1, 2), days=90)
        self.assertIn("lane_old", feed["carried_forward_sources"])
        self.assertIn("lane_old", feed["unavailable_sources"])
        self.assertIn("Old Lane Event", {e["title"] for e in feed["raw_events"]})

    def test_source_failure_is_isolated_while_others_run(self):
        def boom():
            raise RuntimeError("source down")

        feed = fetch_events.run_fetch(
            {
                "a_good": lambda: [raw_row("a_good", "2027-01-09", "Good A")],
                "b_bad": boom,
                "c_good": lambda: [raw_row("c_good", "2027-01-10", "Good C")],
            },
            previous={}, today=date(2027, 1, 2), days=90)
        self.assertEqual(feed["failed_sources"], ["b_bad"])
        self.assertEqual({e["title"] for e in feed["raw_events"]}, {"Good A", "Good C"})


class CuratedSourceTests(unittest.TestCase):
    def test_lane_curated_files_merge_with_primary(self):
        with tempfile.TemporaryDirectory() as td:
            lane1 = Path(td, "community.json")
            lane2 = Path(td, "seasonal.json")
            primary = Path(td, "curated_events.json")
            lane1.write_text(json.dumps({"events": [{
                "title": "Apex Spring Festival", "date": "2027-03-06",
                "venue": "Apex Nature Park", "city": "Apex", "description": "",
            }]}), encoding="utf-8")
            lane2.write_text(json.dumps({"events": [{
                "title": "Apex Spring Festival 2027", "date": "2027-03-06",
                "venue": "Apex Nature Park", "city": "Apex",
                "description": "A full day of crafts, animals, and music for families.",
                "image": "https://example.com/festival.jpg",
            }]}), encoding="utf-8")
            primary.write_text(json.dumps({"events": [{
                "title": "Apex Spring Festival", "date": "2027-03-06",
                "venue": "Apex Nature Park", "city": "Apex", "cost": "Free",
            }]}), encoding="utf-8")
            loaded = curate.load_curated_sources(
                date(2027, 1, 2), paths=[lane1, lane2, primary])
        self.assertEqual(len(loaded), 1)
        item = loaded[0]
        self.assertEqual(item["cost"], "Free")
        self.assertIn("crafts", item["description"])
        self.assertEqual(item["image"], "https://example.com/festival.jpg")


class SelectionTests(unittest.TestCase):
    def test_routine_programme_collapses_to_one_row_per_weekend(self):
        events = []
        for day in ("2027-01-08", "2027-01-09", "2027-01-10"):
            events.append(make_event(
                id=f"film-{day}", title="Magic Tree House Space Mission",
                date=day, venue="Morehead Planetarium", city="Chapel Hill",
                source="morehead", category="museums", tags=["planetarium"],
                recurring=True, rank_score=90,
                description="A planetarium film for families about space travel and science."))
        special = make_event(
            id="special", title="Apex Spring Family Festival", date="2027-01-09",
            venue="Apex Nature Park", city="Apex", category="festivals",
            tags=["festival", "free"], recurring=False, rank_score=80)
        events.append(special)
        selected = curate.distribute_by_week(events, date(2027, 1, 2))
        films = [e for e in selected if e["title"] == "Magic Tree House Space Mission"]
        self.assertEqual(len(films), 1)
        self.assertEqual(films[0]["date"], "2027-01-09")
        self.assertIn(special["id"], {e["id"] for e in selected})

    def test_routine_cap_and_below_specials(self):
        events = [make_event(
            id="special", title="Apex Spring Family Festival", date="2027-01-09",
            venue="Apex Nature Park", city="Apex", category="festivals",
            tags=["festival"], recurring=False, rank_score=60)]
        for i in range(8):
            events.append(make_event(
                id=f"routine-{i}", title=f"Planetarium Film {i}", date="2027-01-09",
                venue="Morehead Planetarium", city="Chapel Hill", source="morehead",
                category="museums", tags=["planetarium"], recurring=True,
                rank_score=95))
        selected = curate.distribute_by_week(events, date(2027, 1, 2))
        routines = [e for e in selected if e["id"].startswith("routine-")]
        self.assertLessEqual(len(routines), curate.MAX_ROUTINE_PER_WEEKEND)
        self.assertIn("special", {e["id"] for e in selected})
        curate.enforce_weekend_ranking(events)
        special = next(e for e in events if e["id"] == "special")
        for e in routines:
            self.assertLess(e["rank_score"], special["rank_score"])

    def test_low_value_rows_are_dropped(self):
        bad_titles = [
            "Carolina ONE Winter Skills & Competition Clinic",
            "BoutiqueBASH high-end consignment sale",
            "Museum Member Meetup and Tour",
            "Trading Card Night",
            "Spring Registration Opens",
            "An Evening Lecture on Local History",
            "BOCC Retreat",
            "Martin Luther King Jr. Day Schedule",
        ]
        for title in bad_titles:
            evt = make_event(title=title, description="", tags=[])
            self.assertIsNotNone(curate.exclusion_reason(evt), title)
        good = make_event(title="Apex Spring Family Festival", category="festivals",
                          tags=["festival"], description="A free family festival with animals and crafts.")
        self.assertIsNone(curate.exclusion_reason(good))

    def test_title_venue_and_county_faults_are_fixed(self):
        self.assertEqual(
            event_utils.clean_title(
                "NC Collector's Roadshow NC State Fairgrounds, 1025 Blue Ridge Rd, Raleigh, NC 27607 2,"),
            "NC Collector's Roadshow NC State Fairgrounds")
        self.assertEqual(
            event_utils.clean_title(
                "Lit for the Culture: The Next Chapter 3801 Hillsborough St #109, Raleigh, NC 27607 2,"),
            "Lit for the Culture: The Next Chapter")
        self.assertEqual(
            event_utils.clean_title("<b>Fun</b> Event | Registration Required"), "Fun Event")
        self.assertEqual(
            event_utils.clean_title("TEDX Raleigh PLAY at Marbles Museum! Free Admission.Spend an"),
            "TEDX Raleigh PLAY at Marbles Museum")

        wkmap = {("jan", 9): "sat"}
        raw = {
            "title": "NC Collector's Roadshow NC State Fairgrounds, 1025 Blue Ridge Rd, Raleigh, NC 27607 2,",
            "event_date": "2027-01-09", "source": "raleighparent", "venue": "",
            "time_hint": "9:00 AM", "tags": ["family"], "description": "",
        }
        out = curate.normalize_event(raw, wkmap, {"2027-01-09"}, date(2027, 1, 2),
                                     set(), date(2027, 1, 1), date(2027, 4, 1))
        self.assertEqual(out[0]["title"], "NC Collector's Roadshow")
        self.assertEqual(out[0]["venue"], "NC State Fairgrounds")
        self.assertEqual(out[0]["city"], "Raleigh")

        county = {
            "title": "Community Celebration", "event_date": "2027-01-09",
            "source": "orangecounty", "venue": "Whitted Human Services Building",
            "city": "Orange County", "time_hint": "10:00 AM", "tags": [], "description": "",
        }
        out = curate.normalize_event(county, wkmap, {"2027-01-09"}, date(2027, 1, 2),
                                     set(), date(2027, 1, 1), date(2027, 4, 1))
        self.assertEqual(out[0]["city"], "Hillsborough")

    def test_midnight_sentinel_with_tbd_time_becomes_time_tba(self):
        raw = {
            "title": "Carrboro Film Fest", "event_date": "2027-01-30",
            "source": "carrboro", "venue": "Drakeford Library Complex",
            "city": "Carrboro", "time_hint": "12:00 AM", "tags": [],
            "description": ("Carrboro Film Fest The 21 st Annual Carrboro Film Fest is a celebration "
                            "of independent cinema. All Ages Dates: January 29 - 31 Times: TBD"),
        }
        out = curate.normalize_event(raw, {("jan", 30): "sat"}, {"2027-01-30"},
                                     date(2027, 1, 2), set(),
                                     date(2027, 1, 1), date(2027, 4, 1))
        self.assertEqual(out[0]["start"], "Time TBA")
        self.assertFalse(out[0]["description"].startswith("Carrboro Film Fest"))
        self.assertIn("21st", out[0]["description"])

    def test_wrong_date_aggregator_row_dropped_official_row_kept(self):
        curated = [
            {
                "title": "MLK Unity March & Breakfast Reception",
                "date": "2027-01-16", "start": "8:00 AM", "venue": "Apex First Baptist Church",
                "city": "Apex", "verified_at": "2026-12-28",
                "source_urls": ["https://www.apexnc.org/1657/Martin-Luther-King-Jr-Weekend-Events"],
                "image": "", "description": "",
            },
            {
                "title": "FairyTale Tea at Marbles Kids Museum",
                "date": "2027-02-20", "start": "9:30 AM", "venue": "Venture Hall, Marbles",
                "city": "Raleigh", "verified_at": "2026-12-28",
                "source_urls": ["https://marbleskidsmuseum.org/production/fairytale-tea/"],
            },
        ]
        events = [
            make_event(
                id="mlk-aggregator", title="MLK Jr Commemoration Weekend: Unity March and Breakfast Reception",
                date="2027-01-15", start="8:00 AM", venue="Apex First Baptist Church",
                city="Apex", source="raleighparent", editor_pick=False,
                image="https://raleighparent.com/mlk.jpg", description=""),
            make_event(
                id="mlk-curated", title="MLK Unity March & Breakfast Reception",
                date="2027-01-16", start="8:00 AM", venue="Apex First Baptist Church",
                city="Apex", source="curated", editor_pick=True, image="", description=""),
            make_event(
                id="fairy-official", title="FairyTale Tea at Marbles Kids Museum",
                date="2027-02-21", start="9:30 AM", venue="Venture Hall, Marbles",
                city="Raleigh", source="marbles", editor_pick=False),
        ]
        kept = curate.drop_curated_date_conflicts(events, curated)
        ids = {e["id"] for e in kept}
        self.assertNotIn("mlk-aggregator", ids)
        self.assertIn("mlk-curated", ids)
        self.assertIn("fairy-official", ids)
        merged = next(e for e in kept if e["id"] == "mlk-curated")
        self.assertEqual(merged["image"], "https://raleighparent.com/mlk.jpg")

    def test_same_title_same_city_time_duplicates_merge(self):
        a = make_event(
            id="a", title="Speed Puzzling in the Park", date="2027-02-07",
            start="2:00 PM", end="5:00 PM", venue="DCP Academy Pavilion, Cary 2,",
            city="Cary", source="raleighparent", description="",
            image="https://raleighparent.com/puzzle.jpg")
        b = make_event(
            id="b", title="Speed Puzzling in the Park", date="2027-02-07",
            start="2:00 PM", end="5:00 PM", venue="Downtown Cary Park",
            city="Cary", source="carypark",
            description="Put your puzzle skills to the test at Speed Puzzling in the Park!",
            image="")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        self.assertIn("puzzle skills", merged[0]["description"])
        self.assertEqual(merged[0]["image"], "https://raleighparent.com/puzzle.jpg")


class EnrichmentTests(unittest.TestCase):
    def _event(self, **overrides):
        e = {
            "title": "Family Festival", "date": "2027-01-09", "start": "10:00 AM",
            "end": "", "venue": "Test Park", "city": "Cary", "cost": "",
            "cost_condition": "", "url": "https://example.org/event",
            "description": "", "image": "", "ages": "",
        }
        e.update(overrides)
        return e

    def test_jsonld_fills_missing_fields_without_guessing(self):
        html = (
            '<html><head><meta property="og:image" content="https://example.org/logos/site.png">'
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Event","name":"Family Festival",'
            '"description":"A full day of crafts, music, and animals for kids and families.",'
            '"image":"https://example.org/event.jpg",'
            '"offers":{"@type":"Offer","price":"12","priceCurrency":"USD"},'
            '"typicalAgeRange":"5-10","endDate":"2027-01-09T15:00:00-05:00"}'
            '</script></head></html>')
        event = self._event()
        fields = enrich.extract_fields(html, event)
        self.assertIn("crafts, music", fields["description"])
        self.assertEqual(fields["image"], "https://example.org/event.jpg")
        self.assertEqual(fields["cost"], "$12")
        self.assertEqual(fields["ages"], "5-10")
        self.assertEqual(fields["end"], "3:00 PM")

    def test_end_time_from_other_date_is_ignored(self):
        html = ('<script type="application/ld+json">'
                '{"@type":"Event","name":"Family Festival","endDate":"2027-01-10T15:00:00"}'
                '</script>')
        fields = enrich.extract_fields(html, self._event())
        self.assertNotIn("end", fields)

    def test_logo_image_is_rejected(self):
        html = ('<html><head><meta property="og:image" '
                'content="https://example.org/logos/site.png"></head></html>')
        fields = enrich.extract_fields(html, self._event())
        self.assertNotIn("image", fields)

    def test_labelled_page_text_fills_price_ages_and_end(self):
        html = ("<html><body><p>Admission: $8 per child. Ages 4-10. "
                "Time: 10:00 AM - 11:30 AM</p></body></html>")
        event = self._event()
        fields = enrich.extract_fields(html, event)
        self.assertEqual(fields["cost"], "$8")
        self.assertEqual(fields["ages"], "4-10")
        self.assertEqual(fields["end"], "11:30 AM")

    def test_existing_values_are_never_overwritten(self):
        event = self._event(description="Existing copy that is already long enough for families.",
                            image="https://example.org/existing.jpg", cost="Free", ages="All ages",
                            end="11:00 AM")
        fields = {
            "description": "A brand new description from the page that should not overwrite.",
            "image": "https://example.org/new.jpg", "cost": "$20", "ages": "8+", "end": "4:00 PM",
        }
        applied = enrich._apply_fields(event, fields)
        self.assertEqual(applied, 0)
        self.assertEqual(event["description"], "Existing copy that is already long enough for families.")
        self.assertEqual(event["image"], "https://example.org/existing.jpg")
        self.assertEqual(event["cost"], "Free")
        self.assertEqual(event["end"], "11:00 AM")

    def test_cache_reuses_pages_and_cap_limits_fetches(self):
        calls = []

        def fetcher(url):
            calls.append(url)
            return ('<script type="application/ld+json">'
                    '{"@type":"Event","description":"A family science day with hands-on experiments and demos for kids."}'
                    '</script>')

        with tempfile.TemporaryDirectory() as td:
            cache_path = Path(td) / "cache.json"
            events = [
                self._event(title="Science Day", url="https://example.org/a"),
                self._event(title="Science Day", url="https://example.org/a"),
                self._event(title="Science Day", url="https://example.org/b"),
            ]
            stats = enrich.enrich_events(events, cache_path=cache_path, today=date(2027, 1, 2),
                                         fetcher=fetcher, cap=1)
            self.assertEqual(stats["fetched"], 1)
            self.assertEqual(len(calls), 1)
            self.assertEqual(events[0]["description"], events[1]["description"])
            self.assertTrue(events[0]["description"].startswith("A family science day"))

            stats2 = enrich.enrich_events(events, cache_path=cache_path, today=date(2027, 1, 3),
                                          fetcher=fetcher, cap=1)
            self.assertGreaterEqual(stats2["cache_hits"], 1)
            self.assertEqual(stats2["fetched"], 1)
            self.assertEqual(len(calls), 2)

    def test_showtimes_session_end_is_filled(self):
        event = self._event(showtimes=[{"start": "10:00 AM", "end": "", "url": ""}])
        enrich._apply_fields(event, {"end": "11:00 AM"})
        self.assertEqual(event["end"], "11:00 AM")
        self.assertEqual(event["showtimes"][0]["end"], "11:00 AM")


class RankingGateTests(unittest.TestCase):
    def test_incomplete_rows_never_reach_top_five(self):
        events = []
        for i in range(5):
            events.append(make_event(
                id=f"complete-{i}", title=f"Family Festival {i}", date="2027-01-09",
                description="A complete family festival with crafts, music, and animals.",
                start="10:00 AM", rank_score=60))
        events.append(make_event(
            id="no-desc", title="Mystery Event", date="2027-01-09",
            description="", start="10:00 AM", rank_score=99))
        events.append(make_event(
            id="no-time", title="Time TBA Event", date="2027-01-09",
            description="A detailed description of a family event that is missing its start time.",
            start="Time TBA", rank_score=98))
        curate.enforce_weekend_ranking(events)
        top_five = sorted(events, key=lambda e: -e["rank_score"])[:5]
        self.assertTrue(all(e["description"] and curate.has_confirmed_time(e) for e in top_five))
        self.assertTrue(all(e["id"].startswith("complete-") for e in top_five))


class QualityReportTests(unittest.TestCase):
    def _worth_event(self, **overrides):
        e = {
            "title": "Apex Spring Family Festival", "date": "2027-01-09",
            "start": "10:00 AM", "venue": "Apex Nature Park", "city": "Apex",
            "cost": "Free", "url": "https://example.org/festival",
            "description": "A free family festival with animals, crafts, and music for kids.",
            "image": "https://example.org/festival.jpg", "tags": ["festival"],
            "category": "festivals", "recurring": False, "rank_reasons": [],
            "source": "test", "editor_pick": False,
        }
        e.update(overrides)
        return e

    def test_worth_planning_requires_special_complete_close(self):
        good = self._worth_event()
        self.assertTrue(quality_report.is_worth_planning(good))
        self.assertFalse(quality_report.is_worth_planning(self._worth_event(description="")))
        self.assertFalse(quality_report.is_worth_planning(self._worth_event(start="Time TBA")))
        self.assertFalse(quality_report.is_worth_planning(self._worth_event(image="")))
        self.assertFalse(quality_report.is_worth_planning(self._worth_event(cost="")))
        self.assertFalse(quality_report.is_worth_planning(self._worth_event(city="Greensboro")))
        routine = self._worth_event(
            title="Weekly Planetarium Film", category="museums", tags=["planetarium"],
            recurring=True)
        self.assertFalse(quality_report.is_worth_planning(routine))
        annual = self._worth_event(
            title="Apex Spring Festival", category="festivals", tags=["festival"], recurring=True)
        self.assertTrue(quality_report.is_worth_planning(annual))

    def test_duplicate_detection_exact_and_near(self):
        exact_a = self._worth_event()
        exact_b = self._worth_event()
        self.assertEqual(len(quality_report.find_duplicates([exact_a, exact_b])[0]), 1)
        near_a = self._worth_event(venue="Downtown Cary Park", city="Cary")
        near_b = self._worth_event(venue="DCP Academy Pavilion", city="Cary")
        exact, near = quality_report.find_duplicates([near_a, near_b])
        self.assertEqual(len(exact), 0)
        self.assertEqual(len(near), 1)
        sports_a = self._worth_event(title="Duke Blue Devils vs. NC State Wolfpack")
        sports_b = self._worth_event(title="Duke Blue Devils vs. Wake Forest Demon Deacons")
        self.assertEqual(quality_report.find_duplicates([sports_a, sports_b]), ([], []))

    def test_impossible_dates(self):
        events = [
            self._worth_event(title="Bad Calendar", date="2027-02-30"),
            self._worth_event(title="Missing Date", date=""),
            self._worth_event(title="Stale", date="2026-12-20"),
            self._worth_event(title="Too Far", date="2027-05-01"),
            self._worth_event(title="Current Friday", date="2027-01-01"),
            self._worth_event(title="Current Saturday", date="2027-01-02"),
        ]
        problems = quality_report.impossible_dates(events, date(2027, 1, 2), date(2027, 4, 1))
        flagged = {item["title"] for item in problems}
        self.assertEqual(flagged, {"Bad Calendar", "Missing Date", "Stale", "Too Far"})

    def test_report_excludes_past_friday_and_counts_next_weekends(self):
        events = [
            self._worth_event(title="Past Friday", date="2027-01-01"),
            self._worth_event(title="Today Saturday", date="2027-01-02"),
            self._worth_event(title="Next Weekend", date="2027-01-09"),
        ]
        report = quality_report.build_report({"events": events}, today=date(2027, 1, 2), count=2)
        first = report["weekends"]["2027-01-01"]
        second = report["weekends"]["2027-01-08"]
        self.assertEqual(first["rows"], 1)
        self.assertEqual(second["rows"], 1)
        self.assertEqual(report["overall"]["rows"], 2)

    def test_check_flags_baseline_regressions(self):
        report = quality_report.build_report(
            {"events": [self._worth_event(date="2027-01-09")]},
            today=date(2027, 1, 2), count=2)
        baseline = json.loads(json.dumps(report))
        baseline["weekends"]["2027-01-08"]["worth_planning"] = 3
        baseline["overall"]["source_variety"]["distinct_sources"] = 1
        failures = quality_report.check_report(report, baseline)
        self.assertTrue(any("worth_planning" in f for f in failures))
        self.assertTrue(any("recurring_share" in f for f in failures) is False)
        report["duplicate_details"] = [{"kind": "exact", "date": "2027-01-09",
                                        "titles": ["A", "A"]}]
        failures = quality_report.check_report(report, baseline)
        self.assertTrue(any("exact duplicate" in f for f in failures))


class WorkflowGateTests(unittest.TestCase):
    def test_workflow_runs_quality_gate_before_commit_and_commits_cache(self):
        workflow = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
        gate = workflow.index("quality_report.py --check")
        commit = workflow.index("git add")
        self.assertLess(gate, commit)
        self.assertIn("data/enrich_cache.json", workflow)
        self.assertIn("timeout-minutes: 15", workflow)


if __name__ == "__main__":
    unittest.main()
