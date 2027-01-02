# scripts/enrich.py

> Last updated: 2027-01-02 | Protection: STANDARD

## Purpose

Polite, cached event-page enrichment for events that survive selection.

## What It Does

- Fills only missing `description`, `image`, `cost`, `ages`, and `end` (plus matching showtime end) from JSON-LD Event data, Open Graph/meta tags, and labelled page text (`Admission:`, `Ages:`, `Time: 10–11 AM`).
- Never guesses: end times must match the event date (JSON-LD) or the event's confirmed start (labelled range); logo/placeholder images and generic boilerplate descriptions are rejected; existing values are never overwritten.
- `PoliteFetcher` respects robots.txt, rate-limits per host (0.5s), caps response bytes, and handles failures softly.
- Cache: `data/enrich_cache.json` keyed by URL (30-day TTL for filled entries, 7-day for empty, 1200-entry cap). Fetch cap per run: `ENRICH_CAP = 80` (`--enrich-cap`, `ENRICH_CAP` env, `--no-enrich`, `ENRICH=0`).
- Stdlib-only so tests and curate can import it without requests/bs4.
