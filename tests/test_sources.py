import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import event_utils  # noqa: E402


class SourceHelperTests(unittest.TestCase):
    def test_clean_description_strips_html_and_caps(self):
        raw = "<p>Join us for <strong>storytime</strong> &amp; a craft.</p>"
        self.assertEqual(event_utils.clean_description(raw),
                         "Join us for storytime & a craft.")
        long = "A" * 700
        self.assertLessEqual(len(event_utils.clean_description(long)), 600)

    def test_parse_ical_folded_lines_and_escapes(self):
        ical = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:Storytime at the Library\r\n"
            "DESCRIPTION:Join us for songs\\, rhymes\\, and a craft.\\n\r\n"
            "  Bring a friend.\r\n"
            "LOCATION:Cary Regional Library\r\n"
            "DTSTART:20270102T150000Z\r\n"
            "DTEND:20270102T160000Z\r\n"
            "URL:https://example.com/event\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        events = event_utils.parse_ical(ical)
        self.assertEqual(len(events), 1)
        ev = events[0]
        self.assertEqual(ev["SUMMARY"], "Storytime at the Library")
        self.assertIn("songs, rhymes, and a craft.", ev["DESCRIPTION"])
        self.assertIn("Bring a friend.", ev["DESCRIPTION"])
        d, t = event_utils.parse_ical_dt(ev["DTSTART"])
        self.assertEqual((d.isoformat(), t), ("2027-01-02", "10:00 AM"))

    def test_cost_helpers(self):
        self.assertTrue(event_utils.is_unconditional_free("Free"))
        self.assertTrue(event_utils.is_unconditional_free("Free admission"))
        self.assertFalse(event_utils.is_unconditional_free("Members are free"))
        self.assertFalse(event_utils.is_unconditional_free("Free under 3"))
        self.assertEqual(event_utils.parse_cost_min("$15 General Admission | $40 VIP"), 15.0)
        self.assertEqual(event_utils.parse_cost_min("Free"), 0.0)
        self.assertIsNone(event_utils.parse_cost_min("See website"))

    def test_extract_ages(self):
        self.assertEqual(event_utils.extract_ages("All ages welcome"), "All ages")
        self.assertEqual(event_utils.extract_ages("For ages 5-10"), "5-10")
        self.assertEqual(event_utils.extract_ages("Ages 8+"), "8+")
        self.assertEqual(event_utils.extract_ages("Preschool storytime"), "Preschool")
        self.assertEqual(event_utils.extract_ages("A fun family outing"), "")
        self.assertEqual(event_utils.extract_ages("Two orphaned street kids"), "")
        self.assertEqual(event_utils.extract_ages("For kids in grades K-5"), "Kids")

    def test_detect_city_does_not_use_street_names(self):
        self.assertEqual(event_utils.detect_city({
            "venue": "3209 Hillsborough St, Raleigh, NC 27607",
            "title": "Pizza Shop",
            "city": "",
            "description": "",
        }), "Raleigh")
        self.assertEqual(event_utils.detect_city({
            "venue": "415 Brooks St., Suite B, Wake Forest, NC 27587",
            "title": "Page 158 Books Storytime",
            "city": "",
            "description": "",
        }), "Wake Forest")


if __name__ == "__main__":
    unittest.main()
