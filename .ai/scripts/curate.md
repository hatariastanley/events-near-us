# scripts/curate.py

> Last updated: 2026-12-29 | Protection: STANDARD

## Purpose

Deterministic curator: `data/raw_events.json` (+ optional `data/curated_events.json`) → `data/events.json`. Runs in the GitHub Actions cron (Mon/Thu/Fri) after unit tests and the scraper.

## What It Does

- **Exclusion:** drops non-events and clearly adult listings: program/programming breaks, museum admission, NCMA to Go/art kits, holiday/school breaks and closures, library closing notices, bare holiday names (New Year's Day, MLK Birthday), solid-waste schedule notices, adult age gates, PG-13/R wording, IMAX features, senior 50+ programming, adult fitness calendars/classes, bar/music venues and alcohol/nightlife, adult music (roots/bluegrass/chamber/recital), drag/adult shows, late-night events starting 9pm+ or crossing midnight without a kid signal, business opening hours, wedding/bridal expos, parent health workshops, virtual-only, meetings/lectures, volunteer-only, pruning/gardening workshops, Valentine's dinner promos, etc. Aggregator `family` tags do not override title-based evidence. Places over 45 miles from Holly Springs are excluded unless curated.
- **Normalization:** cleans titles/descriptions, repairs cities (explicit city → venue last segment → known venue map → title → description), tri-state `indoor`, category classification (two-pass: title → tags → venue → description), explicit-only `ages`, cost/condition split, all-day sentinel handling.
- **Dates:** America/New_York `today_et()`; current weekend on Fri/Sat/Sun; Mon–Thu events allowed only when notable (Dec 28–31 school holidays, New Year's, MLK Day, Presidents Day, or explicit holiday wording) with `days: []`.
- **Dedupe:** groups by date, merges cross-source and differently titled copies (presenter prefixes, edition subtitles, `(TM)` suffixes, `with`/`&` variants, shared distinctive title tokens) when location-compatible; same-show different showtimes collapse into one entry with an additive `showtimes` array (earliest start, latest end). Sports opponents and different venues stay separate; venue compatibility ignores generic tokens like `state`, `park`, `river`, `library`, but preserves meaningful venue names containing a city.
- **Curated merge:** loads `data/curated_events.json` if present (missing/invalid tolerated), expires past dates, matches by date and location-compatible title similarity/shared distinctive tokens (absorbing multiple scraped matches), lets curated values win, preserves scraped non-empty fields when a curated field is empty except curated `why`, sets `editor_pick: true`, adds unmatched curated events. Unexpired curated events always survive quotas, score floors, and max limits.
- **Run propagation:** groups multi-date runs, merges same-date duplicates, uses curated title/venue/description/image/why across dates, and propagates non-date-specific copy.
- **Ranking:** `family_score` uses the brainstorm rubric (kid 35 / whole-family 20 / cost 15 / ease 15 / proximity 15); proximity is distance from Holly Springs (≤15 mi full, <30 mi 11, 30–45 mi 5, >45 mi 0). `rank_score` = 0.45×family + 0.20×specialness + 0.15×popularity + 0.10×listing quality + 10 editor bonus − penalties, clamped 0–100. Named constants at top of file. Penalties cover enrollment, adult-leaning listings, adult music (roots/bluegrass/chamber/string quartet/recital), arena concerts, general concerts, general tours without a kid title, classical, adult workshops, dining promos, routine daily films/tours (IMAX/3D/Art on the Dot/public tours/planetarium shows), 30–45 mile towns, scary content, missing dates, weekdays, thin community listings. `popularity_score` uses cross-source coverage, major venues, marquee keywords, r/raleigh rank, multi-day runs, free admission, editor pick, niche recurring penalty. `recurring` is true for weekly-style runs (≥2 dates spanning ≥14 days, ≥3 dates spanning ≥7 days, 3+ distinct weekends, or recurring title/description wording), not one-off multi-day runs or storytime tags alone.
- **Copy:** `why` is the most informative sentence(s) of the real description (or curated `why`), with abbreviation-safe sentence splitting, punctuation/quote cleanup, boilerplate/price/volunteer-solicitation/promo/date-restatement removal; `""` when no real description. `rank_reasons` are up to 3 actionable true phrases: `Free`, `Close to Holly Springs`, `One weekend only`, `Last chance`, `Hands-on`, `Animals`, `No signup needed`. `Last chance` only when an explicit final date matches the event date; `No signup needed` only when stated.
- **Distribution:** per-week quotas, `MIN_RANK_SCORE = 30`, `MAX_EVENTS = 360`, highest `rank_score` first; curated events always survive; final sort by date then rank.

## Agent Decisions / Thoughts

- 2026-12-29: Rebuilt ranking/sources/dedupe/curated merge for the "better website" pass; added `scripts/event_utils.py` and `tests/` (stdlib unittest, run in workflow before commit).
- 2026-12-29: `fun4raleighkids` is skipped because its robots.txt disallows `/calendar/`; other sources (raleighparent, wakegov, TEC venues, libraries, NC State Parks, Dix Park, Downtown Cary Park, DPAC, RLT, CivicPlus towns) fill coverage.
- 2026-12-29: Detail-page fetches are capped per source and cached by `(base_title, venue)` so recurring shows/dates share one fetch.
- 2026-12-29: Fixed nine pipeline defects: curated merge/run propagation, curated survival, non-event/adult exclusions, distance limits, routine demotion, actionable rank reasons, verified last-chance, and text cleanup; regression tests in `tests/test_regressions.py`.

## Important Notes / NEVER Change

- `data/events.json` is the frontend contract; all existing fields stay and new fields are additive.
- Never touch `data/woodcreek_events.json`.
- Never invent event facts, dates, prices, quotes, images, or URLs; unknown stays `""`.
- Scary events stay in the list but score low; clearly adult/non-event listings are dropped.
