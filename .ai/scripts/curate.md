# scripts/curate.py

> Last updated: 2026-12-29 | Protection: STANDARD

## Purpose

Deterministic curator: `data/raw_events.json` (+ optional `data/curated_events.json`) → `data/events.json`. Runs in the GitHub Actions cron (Mon/Thu/Fri) after unit tests and the scraper.

## What It Does

- **Exclusion:** drops non-events and clearly adult listings (adult age gates, R-rated films, senior programming, adult fitness calendars/classes, alcohol/nightlife including tipsy/martini/bar venues, drag/adult shows, late-night events starting 9pm+ or crossing midnight without a kid signal, business opening hours, wedding/bridal expos, parent health workshops, virtual-only, meetings/lectures, volunteer-only, pruning/gardening workshops, Valentine's dinner promos, etc.). Aggregator `family` tags do not override title-based evidence.
- **Normalization:** cleans titles/descriptions, repairs cities (explicit city → venue last segment → known venue map → title → description), tri-state `indoor`, category classification (two-pass: title → tags → venue → description), explicit-only `ages`, cost/condition split, all-day sentinel handling.
- **Dates:** America/New_York `today_et()`; current weekend on Fri/Sat/Sun; Mon–Thu events allowed only when notable (Dec 28–31 school holidays, New Year's, MLK Day, Presidents Day, or explicit holiday wording) with `days: []`.
- **Dedupe:** groups by date, merges cross-source and differently titled copies (presenter prefixes, edition subtitles, address vs venue name) when title/location/time are compatible; same-show different showtimes collapse into one entry with an additive `showtimes` array (earliest start, latest end). Venue compatibility ignores generic tokens like `state`, `park`, `river`, `library`, so same-titled events at different parks/branches stay separate.
- **Curated merge:** loads `data/curated_events.json` if present (missing/invalid tolerated), expires past dates, matches by date/title/venue/URL, lets curated values win, sets `editor_pick: true`, adds unmatched curated events.
- **Ranking:** `family_score` uses the brainstorm rubric (kid 35 / whole-family 20 / cost 15 / ease 15 / proximity 15). `rank_score` = 0.45×family + 0.20×specialness + 0.15×popularity + 0.10×listing quality + 10 editor bonus − penalties, clamped 0–100. Named constants at top of file. Penalties cover enrollment, adult-leaning listings, adult music (roots/bluegrass/chamber/string quartet/recital), arena concerts, general tours without a kid title, classical, adult workshops, dining promos, scary content, missing dates, weekdays, thin community listings. `popularity_score` uses cross-source coverage, major venues, marquee keywords, r/raleigh rank, multi-day runs, free admission, editor pick, niche recurring penalty. `recurring` is true for weekly-style runs (≥2 dates spanning ≥14 days, ≥3 dates spanning ≥7 days, or recurring title/description wording), not one-off multi-day runs or storytime tags alone.
- **Copy:** `why` is the first sentence(s) of the real description (or curated `why`), with abbreviation-safe sentence splitting and boilerplate/price/volunteer-solicitation cleanup; `""` when no real description. `rank_reasons` are up to 3 true phrases derived from actual fields (`Movie` for film/IMAX listings, `Live show` for stage/music).
- **Distribution:** per-week quotas, `MIN_RANK_SCORE = 30`, `MAX_EVENTS = 360`, highest `rank_score` first; final sort by date then rank.

## Agent Decisions / Thoughts

- 2026-12-29: Rebuilt ranking/sources/dedupe/curated merge for the "better website" pass; added `scripts/event_utils.py` and `tests/` (stdlib unittest, run in workflow before commit).
- 2026-12-29: `fun4raleighkids` is skipped because its robots.txt disallows `/calendar/`; other sources (raleighparent, wakegov, TEC venues, libraries, NC State Parks, Dix Park, Downtown Cary Park, DPAC, RLT, CivicPlus towns) fill coverage.
- 2026-12-29: Detail-page fetches are capped per source and cached by `(base_title, venue)` so recurring shows/dates share one fetch.

## Important Notes / NEVER Change

- `data/events.json` is the frontend contract; all existing fields stay and new fields are additive.
- Never touch `data/woodcreek_events.json`.
- Never invent event facts, dates, prices, quotes, images, or URLs; unknown stays `""`.
- Scary events stay in the list but score low; clearly adult/non-event listings are dropped.
