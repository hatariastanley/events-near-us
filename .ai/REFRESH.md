# REFRESH.md

> Last updated: 2027-01-02 | Protection: PROTECTED

## Purpose

The weekly runbook a scheduled agent executes Mon ~7am + Thu ~6pm + Fri ~1pm ET to regenerate `data/events.json`.

## What It Does

Run unit tests → scrape (core + lane modules in `scripts/sources/`) → read non-scraped sources (Axios, town calendars, confirmed community leads) → dedupe → merge `data/curated/*.json` + `data/curated_events.json` → propagate multi-date run copy → score per rubric + specialness/popularity/quality → select by value per Fri–Sun weekend (routine programmes one row per weekend, below specials; low-value filler dropped) → enrich surviving events from event pages (`scripts/enrich.py`, cached in `data/enrich_cache.json`) → enforce top-five quality order → write events.json → `scripts/quality_report.py --check` → commit/push → Pages redeploys.

## Important Notes / NEVER Change

- Ranking rubric weights live in `docs/brainstorms/` — `family_score` uses kid 35 / whole-family 20 / cost 15 / ease 15 / proximity 15; `rank_score` blends family fit, specialness, popularity, listing quality, and editor picks with named constants in `scripts/curate.py`.
- Never fabricate event URLs, dates, prices, quotes, images, or descriptions; unknown stays `""`.
- Scary events stay in the list (low score + `scary` tag); non-events and clearly adult listings are dropped. Places over 45 miles from Holly Springs are excluded unless curated; 30–45 mile towns get a proximity/rank penalty. Routine daily films/tours are demoted below special events.
- `rank_reasons` is limited to actionable phrases (`Free`, `Close to Holly Springs`, `One weekend only`, `Last chance`, `Hands-on`, `Animals`, `No signup needed`); `One weekend only` is only for single-weekend marquee/seasonal specials, and `Last chance` requires a verified explicit final date.
- Selection is value-first: routine programmes (planetarium/museum films, daily tours, open studios, farmers markets, baby classes) collapse to one row per programme per weekend, always below specials, capped per weekend; low-value rows (clinics, consignment sales, member meetups, trading-card nights, registration notices, adult talks, board/planning meetings, schedule notices) are dropped. A row without a description or confirmed clock time never reaches the top five (`enforce_weekend_ranking` tiers).
- Adult/teen crafts and classes with a stated minimum age above 10 or an adult audience are excluded; genuine kids' versions stay. Cost prose/age gates split into `cost_condition`; trailing times, HTML, promo suffixes, address/venue remnants are stripped from titles; missing cities are filled from known venues; county names are not cities; iCal folded lines unfold with spaces preserved.
- `data/curated/*.json` and `data/curated_events.json` are optional; missing files are tolerated, lane files merge with primary winning conflicts, curated values win, empty curated fields fall back to scraped non-empty fields (except curated `why`), past dates expire, and unexpired curated events always survive quotas/score floors/limits. A verified curated event drops an aggregator row dated one day off (donating image/copy first); official venue rows on adjacent dates stay.
- `fun4raleighkids` is skipped because robots.txt disallows `/calendar/` and is never carried forward.
- Source outages: failed, partial, unavailable (missing lane/source), or suddenly-zero sources carry forward unexpired previous listings for up to 14 days since last successful fetch (`carried_forward_sources`, `source_last_success`); an empty raw feed is refused. Partial sources carry forward missing unexpired listings without duplicating returned ones and do not advance `source_last_success`; first-page failures raise, later-page/month/day failures mark partial, detail-only failures stay soft. The workflow refuses to commit an empty `events.json` or one under 40% of the previous committed count, and runs `quality_report.py --check` before committing.
- Enrichment (`scripts/enrich.py`) fills only missing description/image/price/ages/end from JSON-LD, Open Graph, and labelled page text; respects robots.txt and per-host delays, caps fetches, caches in `data/enrich_cache.json`, rejects logo images/boilerplate/other-date end times, and never overwrites existing values.
- Quality gate (`scripts/quality_report.py --check`) fails on exact/near duplicates, impossible dates, and regressions versus `data/quality_baseline.json` (worth-planning drop, recurring increase, overall completeness drop, source-variety collapse, top-source concentration).
- Run end times propagate from curated data only when the occurrence's start time matches; otherwise the source's own end (or `""`) stays.
- Never touch `data/woodcreek_events.json`.
