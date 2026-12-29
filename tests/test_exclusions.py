import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import curate  # noqa: E402


def ev(title, **overrides):
    e = {
        "title": title,
        "venue": "",
        "city": "",
        "cost": "",
        "description": "",
        "tags": [],
    }
    e.update(overrides)
    return e


class ExclusionTests(unittest.TestCase):
    def test_known_bad_listings_are_excluded(self):
        bad = [
            ev("Christmas Day Dinner", venue="the JB Duke Hotel 230 Science Dr, Durham, NC 27708"),
            ev("Bussin' Pizza is Open Christmas Eve and Christmas Day", cost="See Menu"),
            ev("Mah Jongg Club, 1P-4P, Hunt Center", tags=["Senior Programming"]),
            ev("Power Circuit Bootcamp", tags=["Fitness Calendar"]),
            ev("Yoga with Weights", tags=["Fitness Calendar"]),
            ev("Golden Girls Drag Brunch", venue="Raleigh Improv, Cary", cost="$32.95 - $108.18"),
            ev("Triangle Wedding Show at Agri-Supply Exposition Center", cost="$15 General Admission"),
            ev("Poe Center presents Vaping 101: Family Edition", cost="$45 per adult and child pair"),
            ev("New Year's Eve Dinner"),
            ev("Clouds Brewing Tap Room German New Year's Eve"),
            ev("PJ's & Pints: New Year's Day Brunch"),
            ev("Community Blood Drive", tags=["Adults"]),
            ev("Virtual Storytime"),
            ev("Book Club: Romance Reads"),
            ev("Trivia Night at the Library"),
            ev("Chair Yoga (Adults 55+)"),
            ev("Sound Bath"),
            ev("Women+ Disc Golf Clinic"),
            ev("English Conversation Group"),
            ev("Science Cafe: Water Quality"),
            ev("Triangle Bridal Expo"),
            ev("Tipsy Spelling Bee", venue="Killjoy, Downtown Raleigh", cost="$20",
               description="A spelling competition with craft beverages and a cash prize."),
            ev("Hawt Mess Presents: New Year Party", venue="Neptunes Parlour, Downtown Raleigh",
               start="9:00 PM", end="2:00 AM", cost="$36.30"),
            ev("Museum Admission", venue="Marbles Kids Museum", city="Raleigh"),
            ev("Children's Programming Break", venue="South Regional Library", city="Durham"),
            ev("Children's Team Winter Program Break", venue="Southwest Regional Library", city="Durham"),
            ev("NCMA to Go Art Kits: Symbolic Stories", venue="East Building, Lobby", city="Raleigh"),
            ev("Community Cares Collaborative Meeting"),
            ev("Palm Springs Weekend + Martini Night", venue="The Rialto Theatre"),
            ev("Valentine’s Dinner and Tour", venue="West Building, NCMA Café"),
            ev("Tree Pruning Workshop", venue="Veterans Park Pavilion"),
            ev("Now Clap! Bob The Drag Queen's on Tour", venue="Carolina Theatre - Durham"),
            ev("Animation Is Art: Tekkonkinkreet",
               description="Directed by Michael Arias, 1 hr. 51 min., action/animation/drama, R Black, a boy who seeks to bend the city to his will."),
        ]
        for e in bad:
            self.assertIsNotNone(curate.exclusion_reason(e), e["title"])

    def test_family_listings_are_kept(self):
        good = [
            ev("Page 158 Books Storytime", venue="Page 158 Books", city="Wake Forest"),
            ev("Cary Really Really Free Market", venue="Walnut Street Park", city="Cary"),
            ev("NC Museum of Natural Sciences Live Animal Feeding - Ocean Habitat",
               venue="NC Museum of Natural Sciences", city="Raleigh"),
            ev("Marbles Kids Museum Noon Year's Eve", venue="Marbles Kids Museum", city="Raleigh"),
            ev("Jordan Lake State Recreation Area's First Day Hike", city="Apex"),
            ev("Free Children's Movies at the Holly Springs Cultural Center", city="Holly Springs"),
            ev("Wake Cross Roads Baptist Church's Kids Open Gym", city="Raleigh"),
            ev("Holly Springs Farmers Market - 9 a.m. to Noon", city="Holly Springs"),
            ev("Toddler Tuesday: Frozen Fun", venue="Downtown Cary Park", city="Cary"),
            ev("FairyTale Tea", city="Cary", cost="$25"),
            ev("Kids Yoga", city="Cary"),
            ev("Family Volunteer Day", city="Apex"),
        ]
        for e in good:
            self.assertIsNone(curate.exclusion_reason(e), e["title"])


if __name__ == "__main__":
    unittest.main()
