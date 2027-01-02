# Weekly Refresh Runbook

Two refresh tiers:

1. **Automatic (baseline):** `.github/workflows/refresh.yml` runs the unit tests, the scraper, `scripts/curate.py` (with page enrichment), and `scripts/quality_report.py --check` on GitHub Actions every **Mon 7am + Thu 6pm + Fri 1pm ET**, then commits `data/events.json`, `data/raw_events.json`, and `data/enrich_cache.json`. The job is capped at 15 minutes; sources run concurrently across domains and serialize per domain, and enrichment is capped per run and cached between runs.
2. **Agent pass (better):** the runbook below. An LLM curation run can add hand-verified entries to `data/curated_events.json` or `data/curated/<lane>.json` (real `why` text, exact dates/times, corrected venues) and re-run `curate.py`; curated values win over scraped values.

## Agent runbook (the LLM pass)

1. **Run the tests and collect raw listings**
   ```bash
   pip install -r requirements.txt   # first run only
   python -m unittest discover -s tests -v
   python scripts/fetch_events.py --days 90
   python scripts/curate.py
   python scripts/quality_report.py
   ```
   Check `data/raw_events.json`. If `failed_sources` is non-empty, note which sources broke — the curation step compensates by reading them directly. If `partial_sources` is non-empty, treat that source's coverage as incomplete and fill gaps directly. `skipped_sources` lists sources intentionally skipped for robots.txt reasons (currently `fun4raleighkids`, whose robots.txt disallows `/calendar/`). `failed_lane_modules` lists lane modules in `scripts/sources/` that failed to import. `fetch_events.py` carries forward unexpired listings from the previous raw feed for failed, partial, unavailable (missing lane/source), or suddenly-zero sources (recorded in `carried_forward_sources`, capped at 14 days since `source_last_success`, never for robots-skipped sources), and refuses to write an empty feed. Partial sources carry forward missing unexpired listings without duplicating returned ones and do not advance `source_last_success`; first-page request/parse failures raise, while later-page/month/day failures mark the source partial (detail-only failures stay soft). The workflow also refuses to commit an `events.json` that is empty or under 40% of the previous committed count.

2. **Read non-scraped sources directly** (these publish late-week or resist scraping):
   - Axios Raleigh "what to do this weekend" — search `site:axios.com/local/raleigh what to do this weekend`
   - Town of Cary / Apex / Holly Springs parks & rec event calendars
   - Community leads from Reddit, Facebook, and Nextdoor: confirm each at the organizer's official page before using it; never publish a private person's name or post text.
   - `data/raw_events.json` for everything else

3. **Merge + dedupe.** Same event appearing on multiple sources → keep one entry, prefer the canonical event/venue URL. Never fabricate a URL — when no direct event page exists, link the source's listing page. `curate.py` dedupes cross-source and differently titled copies (presenter prefixes, edition subtitles, `(TM)` suffixes, `with`/`&` variants, shared distinctive title tokens) when the date and location are compatible; same-date duplicates collapse and multi-date runs share curated title/venue/description/image/why. Sports opponents and different venues stay separate. Same title + date + city + compatible time also merges even when two sources name the same venue differently. A verified curated event with the same title, place, and confirmed start time drops an aggregator row dated one day off, donating its image/copy first; official venue rows are kept.

4. **Optional hand-verified overrides: `data/curated_events.json` and `data/curated/<lane>.json`**
   - Shape: `{"events":[{id,title,date,start,end,venue,city,cost,cost_condition,url,indoor,tags,description,image,category,ages,why,verified_at,source_urls[]}]}` — one entry per date.
   - `curate.py` merges every `data/curated/*.json` plus `data/curated_events.json` (missing files are fine; primary wins conflicting fields, lane items fill gaps; same-date near-duplicates across files collapse). It matches entries to scraped events by date and location-compatible title similarity/shared distinctive tokens (absorbing multiple scraped copies), lets curated values win, preserves scraped non-empty fields when a curated field is empty except curated `why`, sets `editor_pick: true`, and expires past dates. Unexpired curated events always survive score floors, per-weekend quotas, and the max-event limit.
   - Only add facts you verified on the source page. Unknown stays `""`.

5. **Selection, enrichment, and ranking** into the `data/events.json` schema (see `docs/plans/`). Every event carries:
   - `days` — array subset of `["fri","sat","sun"]` for the current weekend; `[]` for dated events outside this weekend and for notable Mon–Thu events (New Year's Eve, school holidays such as MLK Day)
   - `date` — ISO `YYYY-MM-DD` for every event with a known date
   - `family_score` — per the rubric in `docs/brainstorms/` (kid appeal 35, whole-family 20, cost 15, ease 15, proximity 15)
   - `rank_score` — 0–100, THE sort key: family fit (45%), specialness (20%), popularity (15%), listing quality (10%), editor-pick bonus (+10), minus penalties for enrolment classes, adult-leaning listings, adult/general music and arena concerts, routine daily films/tours, 30–45 mile towns, scary content, missing dates, missing description, unconfirmed time, etc. Places over 45 miles from Holly Springs are excluded unless curated.
   - **Weekend selection by value:** weekend buckets align to Fri–Sun. A recurring routine programme (planetarium and museum films, daily tours, open studios, farmers markets, baby classes) becomes at most one row per programme per weekend (Saturday first, then Sunday, then Friday), always ranked below specials, and routine rows are capped per weekend (`MAX_ROUTINE_PER_WEEKEND = 5`, `MAX_ROUTINE_SHARE_OF_QUOTA = 0.25`). Low-value filler is dropped: clinics, consignment sales, member meetups, trading-card nights, registration notices, adult-leaning talks, board/planning meetings, day-schedule notices, bar/tavern music.
   - **Top-five quality guard:** `enforce_weekend_ranking` orders each weekend by tier — complete specials first, then complete routine, then rows missing a description or confirmed clock time — so an incomplete row can never reach the top five.
   - **Page enrichment:** after selection, `scripts/enrich.py` fetches missing description/image/price/ages/end time from the event page's JSON-LD Event data, Open Graph/meta tags, and clearly labelled page text (never guessing; rejects logo images, boilerplate descriptions, and end times from other dates). Fetches respect robots.txt and per-host delays, are capped (`ENRICH_CAP = 80` default, `--enrich-cap`, `ENRICH_CAP` env), cached in `data/enrich_cache.json` (30-day TTL for filled entries, 7-day for empty; 1200-entry cap), and skipped with `--no-enrich` or `ENRICH=0`.
   - `popularity_score` — 0–100 cross-source coverage, major venues, marquee keywords, r/raleigh roundup prominence, multi-day runs
   - `rank_reasons` — up to 3 actionable, true phrases: `Free`, `Close to Holly Springs`, `One weekend only`, `Last chance`, `Hands-on`, `Animals`, `No signup needed`. `One weekend only` is reserved for marquee or seasonal specials that verifiably occur on a single weekend (never ordinary classes, storytimes, exhibits, or games). `Last chance` requires an explicit verified final date matching the event date; `No signup needed` requires the source to say so.
   - `description` — plain text 0–600 chars from the source or event page, `""` if none; iCal folded lines are unfolded with spaces preserved, HTML tags become spaces, and venue-only/location-label boilerplate is dropped
   - `image` — https URL or `""`
   - `category` — one of `shows`, `museums`, `nature`, `festivals`, `arts`, `sports`, `storytime`, `play`, `food`, `community`
   - `cost` / `cost_condition` — price only in `cost`; prose, age gates, and conditions split into `cost_condition` (e.g., `$70` + `ages 12+ ...`)
   - `title` — trailing time ranges, HTML, promo suffixes (`| Registration Required`, `! Free Admission...`), address/venue remnants, and stray listing-count digits stripped; missing `city` is filled from known venue names or explicit description wording; county names are not accepted as cities
   - `ages` — only when the source states it (`All ages`, `5+`, …), else `""`
   - `recurring` — true when the event runs most weeks or appears on 3+ distinct weekends (not a one-off multi-day run)
   - `editor_pick` — true when it came from or matched `data/curated_events.json` or `data/curated/*.json`
   - `why` — one specific sentence (or short sentence group) derived from the real description (or curated `why`); venue-only/location-label text and orphan-pronoun sentences are rejected; `""` rather than filler
   - `end` — run end times propagate from a curated occurrence across the run only when the occurrence's start time matches; otherwise the source's own end (or `""`) stays
   - `showtimes` — optional array of `{start, end, url}` session objects, one per session, sorted by start, present only when there are 2+ sessions; each end/url is that session's own (`""` when unknown), and top-level `start`/`end`/`url` mirror the first session
   - `tags` — include `scary` for haunts/spooky events, `free` where unconditional, `indoor`/`outdoor` where evidenced
   - Scary events stay in the list but score low. Non-events and clearly adult listings are dropped: program/programming breaks, museum admission, NCMA to Go/art kits, holiday/school breaks and closures, library closing notices, bare holiday names (New Year's Day, MLK Birthday, Good Friday), solid-waste schedule notices, adult fitness, senior 50+ clubs, business hours, wedding shows, parent workshops, bar/music venues, adult music/recitals, PG-13/R films, IMAX features, late-night 9pm+ events without a kid signal, meetings/workdays, adult/teen crafts and classes with a stated minimum age above 10 or an adult audience (genuine kids' versions stay), and dining promos such as New Year's Eve dinner. Routine daily IMAX/3D films, Art on the Dot, public tours, and planetarium shows are heavily demoted so special events fill the top of each week.

6. **Quality gate: `python scripts/quality_report.py --check`**
   - Reports, for each of the next 12 weekends: rows, distinct outings, outings worth planning around (`special` + `complete` + `close`, defined in code from facts: not routine, within 45 miles, description ≥40 chars, confirmed clock time, price info, image, venue, https URL), recurring share, field completeness, exact/near duplicates, and source variety, plus an overall summary.
   - `--check` fails on exact or near duplicates, impossible dates (invalid/missing, before the current weekend, beyond feed range), and regressions against `data/quality_baseline.json` (worth-planning drops per shared weekend or overall, recurring share increase, overall completeness drop, source-variety collapse, top-source concentration). Update the baseline deliberately with `python scripts/quality_report.py --update-baseline` after an intentional improvement.

7. **Write `data/events.json`** with fresh `generated_at` (America/New_York ISO time), `weekend` dates (current/upcoming Fri–Sun), and `range` covering the next 90 days.

8. **Commit and push:**
   ```bash
   git add data/events.json data/raw_events.json data/enrich_cache.json
   git commit -m "Refresh weekend events (Fri–Sun)"
   git push
   ```
   GitHub Pages redeploys automatically.

## Sources

Structured core sources include Raleigh Parent, Wake County (libraries/parks), City of Raleigh API, Marbles, Morehead Planetarium, Duke Gardens, NC Museum of Art (The Events Calendar APIs), NC Museum of Natural Sciences, Chapel Hill Public Library, Durham County Library (iCal), NC State Parks (DNCR Localist API), Dix Park, Downtown Cary Park, DPAC, Raleigh Little Theatre, and CivicPlus town calendars (Holly Springs, Apex, Fuquay-Varina, Carrboro, Clayton, Orange County). Lane modules in `scripts/sources/*.py` expose `SOURCES = {name: callable}` and are discovered by `scripts/sources/__init__.py`; a broken lane module is isolated and recorded in `failed_lane_modules`. Each source is isolated so one failure never fails the run; robots.txt and per-domain rate limits are respected, and detail-page fetches are capped and cached by show/venue.

## Guardrails

- Always verify a suspicious listing against its source page before including it.
- Prefer broad coverage of high-quality outings: enough dated weekend events to make the upcoming-weekend selector useful, ranked, not a firehose.
- If the scraper output looks empty/broken, still produce the list by reading sources directly — the scraper is a convenience, not a dependency.
- **Never touch `data/woodcreek_events.json`** — it's hand-edited for HOA community events and is completely separate from the scraper/curation pipeline.
