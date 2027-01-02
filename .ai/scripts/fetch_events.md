# scripts/fetch_events.py

> Last updated: 2027-01-02 | Protection: STANDARD

## Purpose

Collects raw event listings from Triangle sources → `data/raw_events.json`.

## What It Does

- **Sources:** raleighparent (listing + detail meta/price/category), wakegov (Drupal cards + detail descriptions/audience), raleighnc API (naive ISO timestamps treated as UTC and converted to ET, including end time), The Events Calendar APIs (marbles, morehead, dukegardens, ncartmuseum), naturalsciences.org events + detail pages (event date/time from `.info-content-item`), Chapel Hill Public Library (listing + JSON-LD details), Durham County Library (iCal feed), NC State Parks DNCR Localist API (nearby parks only), Dix Park (detail series dates), Downtown Cary Park Eventbrite feed + detail pages, DPAC (detail performance dates/times), Raleigh Little Theatre (show listing + opening-weekday show time from detail page), CivicPlus towns (hollysprings, apex, fuquayvarina, carrboro, clayton, orangecounty; detail page fills missing end times).
- **Structured fields captured:** `description` (plain text, ≤600 chars), `image` (https only), `cost`, `ages` (only when source states it), `event_date`, `time_hint`/`time_end`, `venue`, `city`, `tags`.
- **Safety:** each source is try/except isolated; failures go to `failed_sources`, partial coverage to `partial_sources`, robots-skipped sources to `skipped_sources`. `fun4raleighkids` is skipped because robots.txt disallows `/calendar/` and is never carried forward. Failed, partial, or suddenly-zero sources (previous count ≥3) carry forward unexpired previous listings for up to 14 days since `source_last_success`; carried sources are recorded in `carried_forward_sources`, and an empty raw feed is refused. First-page request/parse failures raise; later-page/month/day failures mark the source partial; detail-only failures stay soft. Partial sources carry forward missing unexpired listings without duplicating returned ones and do not advance `source_last_success`.
- **Robots + rate limits:** `_Robots` caches robots.txt per origin and `_request` enforces `can_fetch`; `_rate_limit` enforces per-domain delays (default 0.35s; 1s for events.dncr.nc.gov; 10s for durhamcountylibrary.libcal.com and raleighlittletheatre.org).
- **Detail caps + cache:** `DETAIL_CAPS` limits detail-page fetches per source (raleighparent 120, TEC 80, CivicPlus 100, etc.); `_apply_cached`/`_store_cache` reuse detail data by `(base_title, venue)` so recurring dates/shows share one fetch. `_dedupe_raw` removes duplicate listing cards before detail fetches. NCMA detail pages parse `.entry-content` Overview copy; Duke Gardens and naturalsciences fall back to `main p` paragraphs when meta descriptions are absent.
- **Dates:** `today_et()` uses America/New_York; `upcoming_weekend` keeps the current weekend on Fri/Sat/Sun and returns the coming weekend otherwise; `--days 90` range starts at today (or current weekend Friday).

## Important Notes / NEVER Change

- 2027-01-02: Lane modules in `scripts/sources/*.py` load via `scripts/sources/__init__.py` (`SOURCES = {name: callable}`) with failure isolation; `failed_lane_modules` recorded. Sources run concurrently across domains (`MAX_CONCURRENT_SOURCES = 8`) with per-host locks serializing requests within a domain, keeping robots.txt/rate limits intact; unavailable previous sources carry forward; raleighparent trailing listing-count artifacts stripped in scraper and curator.

- NEVER let one source failure kill the run (global rule).
- Respect robots.txt and rate limits; cap detail-page fetches.
- Output is input to `scripts/curate.py`; raw/partial is acceptable, precision happens downstream.
- Never invent descriptions, images, prices, ages, or URLs; unknown stays `""`.

## Bug Fixes

| Date | Bug | Cause | Fix |
|------|-----|-------|-----|
| 2026-10-23 | All sources failed SSL verify | Corporate Zscaler TLS inspection | `truststore.inject_into_ssl()` |
| 2026-10-23 | stufftodoinrdu returned 0 listings | Zscaler browser isolation wrapper | Detect wrapper → raise "blocked by proxy" |
| 2026-10-23 | UnicodeEncodeError writing JSON | Windows cp1252 default | `write_text(..., encoding="utf-8")` |
| 2026-11-13 | Listing blob pollution | raleighparent nav links / distance text | RP_HEAD regex + `mi away` split |
| 2026-12-29 | Weak sources / missing copy | No structured description/image/age capture; detail fetches uncapped | TEC/JSON-LD/iCal/detail extraction, caps + cache, new family sources |
| 2026-12-29 | Dix Park returned 0 | Date regex required weekday; cards say "January 3, 2027" | Optional weekday in date regex |
| 2026-12-29 | Duplicate detail fetches burned budget | Duplicate listing cards + recurring dates | `_dedupe_raw` + `(base_title, venue)` detail cache |
| 2026-12-29 | fun4raleighkids robots conflict | robots.txt disallows `/calendar/` | Source skipped and recorded in `skipped_sources` |
| 2026-12-29 | Source outage erased upcoming events | Failed source overwrote raw feed with only successful sources | Carry forward unexpired previous listings for failed/partial/zero sources (14-day cap, no robots-skipped sources), record `carried_forward_sources`/`source_last_success`, refuse empty feed; workflow rejects empty or <40% collapsed `events.json` |
| 2026-12-29 | Pagination failures dropped later pages silently | `wakegov`, `ncparks`, `chapelhilllib` caught page errors and broke; `raleigh_api` returned empty; `civicplus` swallowed list-view failure | First-page failures raise; later-page/month failures mark source partial; partial carry-forward skips returned rows and keeps `source_last_success` unchanged |
| 2026-12-29 | Raleigh API events shifted 5 hours and duplicated at 6 PM | Naive ISO timestamps were treated as local ET instead of UTC; end time was dropped | Parse naive ISO as UTC, convert to ET before deriving date/time, and capture `time_end` |
| 2026-12-29 | Naturalsciences times showed museum hours (10 AM) instead of event time | Parser took the first time anywhere on the page | Read date/time from `.info-content-item` fields, with full-text fallback |
| 2026-12-29 | CivicPlus events lacked end times | List view only exposes start time | Parse `Time:` range from detail page `.specificDetailHeader` and fill missing `time_end` |
| 2026-12-29 | Dix Park series missed later dates (e.g. Feb 19) | Listing card only shows first date | Parse `All Dates in this Series` on detail page and emit each in-range date/time |
| 2026-12-29 | Marbles School’s Out Camp ended at 6 PM | TEC API end time disagreed with official page | Parse official age-line time (`Ages 5-10 9am-5pm`) from detail page |
| 2026-12-29 | Raleigh Little Theatre events showed `Time TBA` | Listing page has no show times | Parse opening weekday show time from detail page `Show Times` |
