"""Shared checks for fresh scrapes and previously saved raw listings."""

import json
import re


KIDSOUTANDABOUT_LINKS = {
    "today's events", "this week's events", "event reviews",
    "holiday concerts and performances", "upcoming online events",
    "ad donations for charity",
}


def is_noise(row):
    title = " ".join((row.get("title") or "").lower().split())
    if re.fullmatch(r"(?:events (?:this|next) weekend|see listing|view all events)[ >»→]*", title):
        return True
    # A weekday alone can come from the curator's default day assignment.
    if (row.get("source") == "kidsoutandabout"
            and title.replace("’", "'").rstrip(" >»→") in KIDSOUTANDABOUT_LINKS):
        details = ("event_date", "date_hint", "date", "time_hint", "start", "venue", "city", "cost")
        return not any((row.get(field) or "").strip() for field in details)
    # Marbles publishes private party booking slots alongside public screenings.
    return (row.get("source") == "marbles"
            and title in {"birthday party", "mini birthday party"}
            and "Birthday Parties" in row.get("tags", []))


def clean_listings(rows):
    """Drop only exact repeats here. Curation merges complementary records."""
    seen = set()
    for row in rows:
        if is_noise(row):
            continue
        key = json.dumps(row, sort_keys=True)
        if key not in seen:
            seen.add(key)
            yield row
