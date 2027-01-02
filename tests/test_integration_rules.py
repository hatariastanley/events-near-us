import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate  # noqa: E402


def ev(**overrides):
    e = {
        "id": "test-event",
        "title": "Family Festival",
        "days": [],
        "date": "2027-01-09",
        "start": "10:00 AM",
        "end": "11:00 AM",
        "venue": "Cary Regional Library",
        "city": "Cary",
        "cost": "Free",
        "cost_condition": "",
        "url": "https://example.org/event",
        "source": "wakegov",
        "indoor": True,
        "family_score": 50,
        "why": "",
        "tags": ["family", "free"],
        "description": "A complete family festival with crafts, music, and animals for kids.",
        "image": "https://example.org/image.jpg",
        "category": "festivals",
        "ages": "All ages",
        "popularity_score": 0,
        "rank_score": 60,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": False,
        "_sources": [],
        "_curated_fields": set(),
    }
    e.update(overrides)
    return e


class FactConflictTests(unittest.TestCase):
    def test_official_date_beats_aggregator_date_and_donates_fields(self):
        official = ev(title="Apex MLK Walk", date="2027-01-16", source="apex",
                      city="Apex", venue="Apex Town Hall", image="", cost="")
        agg = ev(title="Apex MLK Walk", date="2027-01-15", source="raleighparent",
                 city="Apex", venue="Apex Town Hall", image="https://example.org/mlk.jpg",
                 cost="$5")
        out = curate.resolve_fact_conflicts([official, agg])
        self.assertEqual([e["date"] for e in out], ["2027-01-16"])
        self.assertEqual(out[0]["image"], "https://example.org/mlk.jpg")
        self.assertEqual(out[0]["cost"], "$5")

    def test_two_aggregator_dates_from_different_sources_are_disputed(self):
        a = ev(title="Spring Fair", date="2027-03-13", source="macaronikid",
               city="Cary", venue="Cary Park")
        b = ev(title="Spring Fair", date="2027-03-14", source="rdunow",
               city="Cary", venue="Cary Park")
        out = curate.resolve_fact_conflicts([a, b])
        self.assertEqual(out, [])

    def test_same_source_listing_two_dates_is_kept(self):
        a = ev(title="Spring Fair", date="2027-03-13", source="macaronikid",
               city="Cary", venue="Cary Park")
        b = ev(title="Spring Fair", date="2027-03-14", source="macaronikid",
               city="Cary", venue="Cary Park")
        out = curate.resolve_fact_conflicts([a, b])
        self.assertEqual(len(out), 2)


class MergeTrustTests(unittest.TestCase):
    def test_official_time_wins_over_aggregator_and_keeps_official_url(self):
        official = ev(title="Story Show", date="2027-01-09", start="10:00 AM",
                      source="raleighlittletheatre", url="https://official.example/show")
        agg = ev(title="Story Show", date="2027-01-09", start="2:00 PM",
                 source="macaronikid", url="https://cary.macaronikid.com/events?x=1")
        merged = curate.merge_duplicate_events([official, agg])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["start"], "10:00 AM")
        self.assertEqual(merged[0]["url"], "https://official.example/show")
        self.assertNotIn("showtimes", merged[0])

    def test_aggregator_time_disagreement_drops_disputed_time(self):
        a = ev(title="Story Show", date="2027-01-09", start="10:00 AM",
               source="macaronikid", city="Cary", venue="Cary Park")
        b = ev(title="Story Show", date="2027-01-09", start="2:00 PM",
               source="rdunow", city="Cary", venue="Cary Park")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["start"], "Time TBA")
        self.assertEqual(merged[0]["end"], "")
        self.assertNotIn("showtimes", merged[0])

    def test_official_multiple_starts_become_showtimes(self):
        a = ev(title="Story Show", date="2027-01-09", start="10:00 AM",
               source="raleighlittletheatre")
        b = ev(title="Story Show", date="2027-01-09", start="2:00 PM",
               source="raleighlittletheatre")
        merged = curate.merge_duplicate_events([a, b])
        self.assertEqual(len(merged), 1)
        self.assertEqual([s["start"] for s in merged[0]["showtimes"]],
                         ["10:00 AM", "2:00 PM"])

    def test_date_specific_official_url_follows_run_dates(self):
        curated = ev(title="Little Fentonian Skate the Square", date="2027-01-09",
                     source="curated", editor_pick=True,
                     url="https://fentonnc.com/event/little-fentonian-skate-the-square/2027-01-09/",
                     _curated_fields={"title", "url"})
        raw = ev(title="Little Fentonian Skate the Square", date="2027-01-16",
                 source="macaronikid", editor_pick=False,
                 url="https://cary.macaronikid.com/events?x=1")
        out = curate.propagate_run_fields([curated, raw])
        row = next(e for e in out if e["date"] == "2027-01-16")
        self.assertEqual(row["url"], "https://fentonnc.com/event/little-fentonian-skate-the-square/2027-01-16/")


class SelectionGuardTests(unittest.TestCase):
    def test_sports_capped_and_never_lead_when_non_sports_exist(self):
        rows = [ev(id="fest", title="Spring Festival", date="2027-01-09",
                   rank_score=70, description="A family festival with music and crafts.",
                   url="https://example.org/fest")]
        for i in range(4):
            rows.append(ev(id=f"sport-{i}", title=f"Team {i} vs Team {i+1}",
                           date="2027-01-09", category="sports", rank_score=95,
                           venue="Lenovo Center", city="Raleigh",
                           url=f"https://example.org/sport{i}",
                           description="A college basketball game at the arena."))
        selected = curate.distribute_by_week(rows, date(2027, 1, 2))
        self.assertLessEqual(sum(1 for e in selected if curate.is_sports_event(e)), 2)
        curate.enforce_weekend_ranking(selected)
        top = sorted(selected, key=lambda e: -e["rank_score"])[0]
        self.assertFalse(curate.is_sports_event(top))

    def test_top_ten_uses_only_official_links(self):
        rows = []
        for i in range(12):
            rows.append(ev(id=f"official-{i}", title=f"Family Festival {i}",
                           date="2027-01-09", rank_score=60,
                           venue=f"Park {i}", url=f"https://official.example/{i}",
                           description=f"A complete family festival number {i} with crafts."))
        rows.append(ev(id="agg-top", title="Aggregator Festival", date="2027-01-09",
                       rank_score=99, source="macaronikid",
                       url="https://cary.macaronikid.com/events?x=1",
                       description="An aggregator-only listing with a high score."))
        curate.enforce_weekend_ranking(rows)
        top_ten = sorted(rows, key=lambda e: -e["rank_score"])[:10]
        self.assertTrue(all(not curate._is_aggregator_url(e["url"]) for e in top_ten))


class FilterTests(unittest.TestCase):
    def test_new_low_value_and_camp_rules(self):
        cases = [
            "46th Annual Dixie Deer Classic",
            "Cupid's Undie Run",
            "Viral Bites Cooking Camp",
            "Toddler Storytime",
        ]
        for title in cases:
            e = ev(title=title, description="A family event at the park.",
                   ages="Toddlers" if "Toddler" in title else "")
            reason = curate.exclusion_reason(e)
            self.assertIsNotNone(reason, title)

    def test_midnight_placeholder_is_not_a_confirmed_time(self):
        raw = {
            "source": "macaronikid", "event_date": "2027-01-09",
            "title": "Finding Nemo", "time_hint": "12:00 AM",
            "venue": "Cantey V. Sutton Theatre", "city": "Raleigh",
            "url": "https://cary.macaronikid.com/events?x=1",
            "description": "A family theater performance of Finding Nemo.",
        }
        out = curate.normalize_event(raw, {}, {"2027-01-09"}, date(2027, 1, 2),
                                     set(), date(2027, 1, 2), date(2027, 4, 1))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["start"], "Time TBA")
        self.assertFalse(curate.has_confirmed_time(out[0]))


if __name__ == "__main__":
    unittest.main()
