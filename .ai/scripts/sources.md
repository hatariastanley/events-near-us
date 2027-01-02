# scripts/sources/__init__.py

> Last updated: 2027-01-02 | Protection: STANDARD

## Purpose

Discovers and loads lane source modules in `scripts/sources/*.py`.

## What It Does

- Each lane module exposes `SOURCES = {source_name: callable_returning_raw_rows}`.
- Imports every module independently; a broken module, missing/non-dict `SOURCES`, non-callable entry, or duplicate source name is recorded in `errors` and skipped, never fatal. `load_lane_sources(errors=..., directory=...)` supports test directories.
- Makes `fetch_events`, `event_utils`, and `clean_listings` importable in both script mode and package mode (shared module state).
- `fetch_events.all_sources()` merges core `SOURCES` with lane sources; lane load failures are written to `failed_lane_modules`; sources missing from the current run carry forward previous unexpired rows (`unavailable_sources`).
- `fetch_events.run_fetch` runs sources concurrently across domains (`MAX_CONCURRENT_SOURCES = 8`) while `_request` serializes per host with per-host locks, preserving robots.txt and rate limits.
