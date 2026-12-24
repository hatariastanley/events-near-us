"""Shared checks for fresh scrapes and previously saved raw listings."""

import json
import re


def is_noise(row):
    title = " ".join((row.get("title") or "").lower().split())
    if re.fullmatch(r"(?:events (?:this|next) weekend|see listing|view all events)[ >»→]*", title):
        return True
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
