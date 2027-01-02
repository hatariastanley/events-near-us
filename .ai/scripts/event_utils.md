# scripts/event_utils.py

> Last updated: 2027-01-02 | Protection: STANDARD

## Purpose

Stdlib-only shared helpers for the scraper, curator, and tests.

## What It Does

- `today_et()` / `ET` — America/New_York date handling.
- `clean_text` / `clean_description` / `clean_title` — HTML/entity cleanup, 600-char description cap, trailing title time-range stripping.
- `title_key` / `base_title` / `titles_similar` — presenter-prefix, edition-subtitle, `(TM)`, `with`/`&`, and distinctive-token aware title matching.
- `TOWN_DISTANCE_MILES` / `distance_from_home` — approximate road miles from Holly Springs for proximity scoring and the 45-mile cutoff.
- `detect_city` — explicit city → venue last segment → known venue map → title → description (including `in`/`at`/`to <Town>`); strips street addresses.
- `extract_ages` / `normalize_ages` — explicit-only age labels.
- `parse_cost_min` / `is_unconditional_free` — cost helpers.
- `parse_date_hint` / `resolve_dates` / `upcoming_weekend` — date helpers (current weekend on Fri/Sat/Sun).
- `parse_ical` / `parse_ical_dt` — minimal iCalendar parser with UTC→ET conversion and folded-line unfolding that preserves/inserts spaces.

## Important Notes / NEVER Change

- 2027-01-02: `clean_title` strips HTML, promo suffixes, address/venue remnants, known-city tails, and stray listing-count digits; `clean_venue` normalizes venue artifacts; `COUNTY_NAMES` rejects county names as cities; `VENUE_CITY` gained Athens Drive Community Library, Whitted Human Services Building, Southern Human Services Center, Efland Cheeks Community Park; `ADDRESS_RE` no longer consumes a 4-digit year before a street number.

- Keep stdlib-only so tests and curate can import without requests/bs4.
- Never infer ages or prices that the source did not state.
