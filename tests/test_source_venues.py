import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import fetch_events  # noqa: E402
from scripts.sources import venues  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "venues"
START = date(2027, 1, 2)
END = date(2027, 4, 2)


def load_text(name):
    return (FIX / name).read_text(encoding="utf-8")


def load_json(name):
    return json.loads(load_text(name))


class FairgroundsParserTests(unittest.TestCase):
    def setUp(self):
        self.rows = venues.parse_fairgrounds(load_text("fairgrounds.html"), START, END)

    def test_family_expos_parsed_with_times_and_costs(self):
        tet = [r for r in self.rows if "Tet Festival" in r["title"]]
        self.assertEqual(len(tet), 1)
        row = tet[0]
        self.assertEqual(row["event_date"], "2027-01-17")
        self.assertEqual(row["time_hint"], "10:00 AM")
        self.assertEqual(row["time_end"], "6:30 PM")
        self.assertEqual(row["venue"], "Dorton Arena, NC State Fairgrounds")
        self.assertEqual(row["city"], "Raleigh")
        self.assertEqual(row["source"], "fairgrounds")
        self.assertIn("$15", row["cost"])
        self.assertIn("lion dance", row["description"])
        self.assertIn("festival", row["tags"])
        self.assertEqual(row["url"], venues.FAIRGROUNDS_URL)

    def test_boat_show_cost_is_the_admission_price_not_description_prose(self):
        boat = [r for r in self.rows if "Boat Show" in r["title"] and r["event_date"] == "2027-01-22"]
        self.assertEqual(len(boat), 1)
        self.assertIn("$12", boat[0]["cost"])
        self.assertNotIn("tickets are good", boat[0]["cost"])

    def test_multi_day_event_emits_each_day_with_day_specific_times(self):
        rv = [r for r in self.rows if "RV Show" in r["title"]]
        self.assertEqual([r["event_date"] for r in rv], ["2027-02-19", "2027-02-20", "2027-02-21"])
        self.assertIn("Under 12 free", rv[0]["cost"])
        kids = [r for r in self.rows if "Kids Exchange" in r["title"]]
        self.assertEqual([r["event_date"] for r in kids],
                         ["2027-02-11", "2027-02-12", "2027-02-13", "2027-02-14", "2027-02-15"])

    def test_non_family_and_recurring_rows_dropped(self):
        titles = " | ".join(r["title"] for r in self.rows)
        self.assertNotIn("Wedding Show", titles)
        self.assertNotIn("Gun", titles)
        self.assertNotIn("Water Fowl", titles)
        self.assertNotIn("Raleigh Market", titles)
        self.assertIn("Repticon", titles)
        self.assertIn("Dixie Deer Classic", titles)


class NasherParserTests(unittest.TestCase):
    def test_family_events_only_with_times(self):
        events = load_json("nasher_events.json")
        rows = venues.parse_tribe_events(
            events, "nasher", "Nasher Museum of Art at Duke University", "Durham", START, END)
        titles = [r["title"] for r in rows]
        self.assertTrue(any("Bilingual Story Time" in t for t in titles))
        self.assertTrue(any("Second Sundays" in t for t in titles))
        self.assertFalse(any("Gallery Guide" in t for t in titles))
        story = [r for r in rows if "Bilingual Story Time" in r["title"]][0]
        self.assertEqual(story["event_date"], "2027-01-07")
        self.assertEqual(story["time_hint"], "10:30 AM")
        self.assertEqual(story["time_end"], "11:30 AM")
        self.assertEqual(story["city"], "Durham")
        self.assertEqual(story["source"], "nasher")
        self.assertIn("family", story["tags"])


class NCMHParserTests(unittest.TestCase):
    def test_family_programs_parsed_and_adult_lecture_dropped(self):
        rows = venues.parse_ncmh(load_text("ncmh_events.html"), START, END)
        by_title = {r["title"]: r for r in rows}
        self.assertIn("Revolutionary War Adventure", by_title)
        self.assertIn("26th Annual African American Cultural Celebration", by_title)
        self.assertNotIn("History at High Noon : Fight Songs: A Story of Love and Sports in a Complicated South",
                         by_title)
        rev = by_title["Revolutionary War Adventure"]
        self.assertEqual(rev["event_date"], "2027-01-24")
        self.assertEqual((rev["time_hint"], rev["time_end"]), ("2:00 PM", "3:00 PM"))
        self.assertEqual(rev["venue"], "West Regional Library")
        self.assertEqual(rev["city"], "Cary")
        self.assertEqual(rev["cost"], "Free")
        self.assertTrue(rev["description"].startswith("Are you a Patriot"))
        self.assertEqual(rev["url"],
                         "https://www.ncmuseumofhistory.org/news/events/revolutionary-war-adventure")
        aacc = by_title["26th Annual African American Cultural Celebration"]
        self.assertEqual(aacc["event_date"], "2027-01-30")
        self.assertEqual(aacc["venue"], "North Carolina Museum of Art")
        self.assertEqual(aacc["city"], "Raleigh")
        self.assertTrue(aacc["description"].startswith("The North Carolina Museum of History"))


class LifeAndScienceParserTests(unittest.TestCase):
    def test_dated_family_programs_parsed_adult_workshop_dropped(self):
        rows = venues.parse_lifeandscience(load_text("lifeandscience_events.html"), START, END)
        by_title = {r["title"]: r for r in rows}
        self.assertNotIn("Adult Workshops: Paper Lanterns", by_title)
        kno = by_title["Kids Night Out"]
        self.assertEqual(kno["event_date"], "2027-01-08")
        self.assertEqual((kno["time_hint"], kno["time_end"]), ("5:30 PM", "8:30 PM"))
        self.assertIn("$40", kno["cost"])
        self.assertEqual(kno["venue"], "Museum of Life and Science")
        self.assertEqual(kno["city"], "Durham")
        self.assertIn("kids-only", kno["description"].lower())
        self.assertEqual(by_title["Biotech Blast"]["event_date"], "2027-01-10")
        self.assertEqual(by_title["Heartthrob"]["event_date"], "2027-02-14")
        self.assertTrue(kno["image"].startswith("https://"))


class CollegeSportsTests(unittest.TestCase):
    def test_sidearm_payload_extracts_games(self):
        games = venues.parse_sidearm_payload(load_json("sidearm_nuxt.json"))
        self.assertEqual(len(games), 2)
        self.assertEqual(games[0]["opponent"], "Pitt")
        self.assertEqual(games[0]["facility"], "Lenovo Center")
        self.assertEqual(games[0]["date"][:10], "2027-01-06")
        self.assertEqual(games[0]["home_away"], "H")
        self.assertEqual(games[0]["game_center_link"], "/game-center/24862")

    def test_nccu_jsonld_keeps_home_games(self):
        games = venues.parse_nccu_jsonld(load_json("nccu_jsonld.json"))
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["opponent"], "Coppin State")
        self.assertEqual(games[0]["facility"], "McDougald-McLendon Arena")
        self.assertEqual(games[0]["date"], "2027-01-09")
        self.assertEqual(games[0]["time"], "5:00 PM")

    def test_weekend_filter_and_multi_opponent_meet_combine(self):
        games = [
            {"date": "2027-01-06", "time": "7:00 PM", "opponent": "Pitt",
             "facility": "Reynolds Coliseum", "url": "https://gopack.com/game-center/1"},
            {"date": "2027-01-23", "time": "12:00 PM", "opponent": "Wake Forest",
             "facility": "Lenovo Center", "url": "https://gopack.com/game-center/2"},
            {"date": "2027-03-05", "time": "6:00 PM", "opponent": "Minnesota",
             "facility": "Reynolds Coliseum", "url": "https://gopack.com/game-center/3"},
            {"date": "2027-03-05", "time": "6:00 PM", "opponent": "George Washington",
             "facility": "Reynolds Coliseum", "url": "https://gopack.com/game-center/3"},
        ]
        rows = venues._college_game_rows(
            "NC State", "Raleigh", "Gymnastics", "gymnastics", False, games,
            "https://gopack.com/sports/womens-gymnastics/schedule", START, END)
        self.assertEqual([r["event_date"] for r in rows], ["2027-01-23", "2027-03-05"])
        self.assertEqual(rows[0]["title"], "NC State Gymnastics vs. Wake Forest")
        self.assertEqual(rows[1]["title"], "NC State Gymnastics: Minnesota, George Washington")
        self.assertEqual(rows[1]["venue"], "Reynolds Coliseum")

    def test_opener_only_keeps_first_home_series(self):
        games = [
            {"date": "2027-02-19", "time": "3:00 PM", "opponent": "Northern Kentucky",
             "facility": "Doak Field", "url": ""},
            {"date": "2027-02-20", "time": "2:00 PM", "opponent": "Northern Kentucky",
             "facility": "Doak Field", "url": ""},
            {"date": "2027-02-21", "time": "1:00 PM", "opponent": "Northern Kentucky",
             "facility": "Doak Field", "url": ""},
            {"date": "2027-02-26", "time": "3:00 PM", "opponent": "Wright State",
             "facility": "Doak Field", "url": ""},
        ]
        rows = venues._college_game_rows(
            "NC State", "Raleigh", "Baseball", "baseball", True, games,
            "https://gopack.com/sports/baseball/schedule", START, END)
        self.assertEqual([r["event_date"] for r in rows],
                         ["2027-02-19", "2027-02-20", "2027-02-21"])
        self.assertEqual(rows[0]["title"], "NC State Baseball vs. Northern Kentucky")
        self.assertEqual(rows[0]["url"], "https://gopack.com/sports/baseball/schedule")


class ProSportsTests(unittest.TestCase):
    def test_milb_schedule_home_games_only_with_et_times(self):
        payload = load_json("mlb_schedule.json")
        team = venues.MILB_TEAMS[0]
        rows = venues.parse_mlb_schedule(payload, team, START, END)
        self.assertEqual([r["event_date"] for r in rows], ["2027-03-26", "2027-03-27"])
        first = rows[0]
        self.assertEqual(first["title"], "Durham Bulls vs. Nashville Sounds")
        self.assertEqual(first["time_hint"], "6:35 PM")
        self.assertEqual(first["venue"], "Durham Bulls Athletic Park")
        self.assertEqual(first["city"], "Durham")
        self.assertEqual(first["source"], "milb")

    def test_nhl_schedule_home_games_only(self):
        payload = load_json("nhl_schedule.json")
        rows = venues.parse_nhl_schedule(payload, START, END)
        self.assertEqual([r["event_date"] for r in rows], ["2027-01-02", "2027-01-05"])
        first = rows[0]
        self.assertEqual(first["title"], "Carolina Hurricanes vs. Nashville Predators")
        self.assertEqual(first["time_hint"], "7:00 PM")
        self.assertEqual(first["venue"], "Lenovo Center")
        self.assertEqual(first["city"], "Raleigh")
        self.assertEqual(first["source"], "nhl_canes")


class AdapterWiringTests(unittest.TestCase):
    def test_sources_registry_shape(self):
        self.assertEqual(set(venues.SOURCES), {
            "fairgrounds", "nasher", "ncmuseumofhistory", "lifeandscience",
            "collegesports", "milb", "nhl_canes"})
        for name, fn in venues.SOURCES.items():
            self.assertTrue(callable(fn), name)
        self.assertFalse(set(venues.SOURCES) & set(fetch_events.SOURCES))

    def _mock_get(self, url):
        if "ncagr.gov" in url:
            return BeautifulSoup(load_text("fairgrounds.html"), "html.parser")
        if "ncmuseumofhistory.org" in url:
            return BeautifulSoup(load_text("ncmh_events.html"), "html.parser")
        if "lifeandscience.org" in url:
            return BeautifulSoup(load_text("lifeandscience_events.html"), "html.parser")
        if "nccueaglepride.com" in url:
            html = ('<html><head><script type="application/ld+json">'
                    + load_text("nccu_jsonld.json") + "</script></head></html>")
            return BeautifulSoup(html, "html.parser")
        html = ('<html><head><script id="__NUXT_DATA__" type="application/json">'
                + load_text("sidearm_nuxt.json") + "</script></head></html>")
        return BeautifulSoup(html, "html.parser")

    def _mock_json(self, url, params=None, **kwargs):
        if "nasher.duke.edu" in url:
            return {"events": load_json("nasher_events.json")}
        if "statsapi.mlb.com" in url:
            return load_json("mlb_schedule.json")
        if "api-web.nhle.com" in url:
            return load_json("nhl_schedule.json")
        raise RuntimeError(f"unexpected json url {url}")

    def test_adapters_run_offline_through_fetch_helpers(self):
        with mock.patch.object(fetch_events, "get_date_range", return_value=(START, END)), \
                mock.patch.object(fetch_events, "get", side_effect=self._mock_get), \
                mock.patch.object(fetch_events, "get_json", side_effect=self._mock_json):
            for name in ("fairgrounds", "ncmuseumofhistory", "lifeandscience", "milb", "nhl_canes"):
                rows = venues.SOURCES[name]()
                self.assertGreater(len(rows), 0, name)
                for row in rows:
                    self.assertEqual(set(row), {
                        "title", "url", "venue", "city", "time_hint", "time_end",
                        "cost", "source", "tags", "day_hint", "date_hint",
                        "event_date", "description", "image", "ages"})
                    self.assertTrue(START.isoformat() <= row["event_date"] <= END.isoformat())
                    self.assertEqual(row["source"], name)

    def test_adapters_raise_on_total_failure(self):
        with mock.patch.object(fetch_events, "get_date_range", return_value=(START, END)), \
                mock.patch.object(fetch_events, "get", side_effect=RuntimeError("down")), \
                mock.patch.object(fetch_events, "get_json", side_effect=RuntimeError("down")):
            for name, fn in venues.SOURCES.items():
                with self.assertRaises(Exception, msg=name):
                    fn()

    def test_unknown_prices_and_ages_stay_empty(self):
        rows = venues.parse_nhl_schedule(load_json("nhl_schedule.json"), START, END)
        self.assertEqual(rows[0]["cost"], "")
        self.assertEqual(rows[0]["ages"], "")
        rows = venues.parse_fairgrounds(load_text("fairgrounds.html"), START, END)
        kids = [r for r in rows if "Kids Exchange" in r["title"]][0]
        self.assertEqual(kids["time_hint"], "")
        self.assertEqual(kids["ages"], "")


if __name__ == "__main__":
    unittest.main()
