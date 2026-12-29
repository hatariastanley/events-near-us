# Weekly Refresh Runbook

Two refresh tiers:

1. **Automatic (baseline):** `.github/workflows/refresh.yml` runs the unit tests, the scraper, and `scripts/curate.py` on GitHub Actions every **Mon 7am + Thu 6pm + Fri 1pm ET** and commits `data/events.json` and `data/raw_events.json`.
2. **Agent pass (better):** the runbook below. An LLM curation run can add hand-verified `data/curated_events.json` entries (real `why` text, exact dates/times, corrected venues) and re-run `curate.py`; curated values win over scraped values.

## Agent runbook (the LLM pass)

1. **Run the tests and collect raw listings**
   ```bash
   pip install -r requirements.txt   # first run only
   python -m unittest discover -s tests -v
   python scripts/fetch_events.py --days 90
   python scripts/curate.py
   ```
   Check `data/raw_events.json`. If `failed_sources` is non-empty, note which sources broke — the curation step compensates by reading them directly. If `partial_sources` is non-empty, treat that source's coverage as incomplete and fill gaps directly. `skipped_sources` lists sources intentionally skipped for robots.txt reasons (currently `fun4raleighkids`, whose robots.txt disallows `/calendar/`). `fetch_events.py` carries forward unexpired listings from the previous raw feed for failed, partial, or suddenly-zero sources (recorded in `carried_forward_sources`, capped at 14 days since `source_last_success`, never for robots-skipped sources), and refuses to write an empty feed. Partial sources carry forward missing unexpired listings without duplicating returned ones and do not advance `source_last_success`; first-page request/parse failures raise, while later-page/month/day failures mark the source partial (detail-only failures stay soft). The workflow also refuses to commit an `events.json` that is empty or under 40% of the previous committed count.

2. **Read non-scraped sources directly** (these publish late-week or resist scraping):
   - Axios Raleigh "what to do this weekend" — search `site:axios.com/local/raleigh what to do this weekend`
   - Town of Cary / Apex / Holly Springs parks & rec event calendars
   - `data/raw_events.json` for everything else

3. **Merge + dedupe.** Same event appearing on multiple sources → keep one entry, prefer the canonical event/venue URL. Never fabricate a URL — when no direct event page exists, link the source's listing page. `curate.py` dedupes cross-source and differently titled copies (presenter prefixes, edition subtitles, `(TM)` suffixes, `with`/`&` variants, shared distinctive title tokens) when the date and location are compatible; same-date duplicates collapse and multi-date runs share curated title/venue/description/image/why. Sports opponents and different venues stay separate.

4. **Optional hand-verified overrides: `data/curated_events.json`**
   - Shape: `{"events":[{id,title,date,start,end,venue,city,cost,cost_condition,url,indoor,tags,description,image,category,ages,why,verified_at,source_urls[]}]}` — one entry per date.
   - `curate.py` merges it when present (missing file is fine), matches entries to scraped events by date and location-compatible title similarity/shared distinctive tokens (absorbing multiple scraped copies), lets curated values win, preserves scraped non-empty fields when a curated field is empty except curated `why`, sets `editor_pick: true`, and expires past dates. Unexpired curated events always survive score floors, per-week quotas, and the max-event limit.
   - Only add facts you verified on the source page. Unknown stays `""`.

5. **Normalize + rank** into the `data/events.json` schema (see `docs/plans/`). Every event carries:
   - `days` — array subset of `["fri","sat","sun"]` for the current weekend; `[]` for dated events outside this weekend and for notable Mon–Thu events (New Year's Eve, school holidays such as MLK Day)
   - `date` — ISO `YYYY-MM-DD` for every event with a known date
   - `family_score` — per the rubric in `docs/brainstorms/` (kid appeal 35, whole-family 20, cost 15, ease 15, proximity 15)
   - `rank_score` — 0–100, THE sort key: family fit (45%), specialness (20%), popularity (15%), listing quality (10%), editor-pick bonus (+10), minus penalties for enrolment classes, adult-leaning listings, adult/general music and arena concerts, routine daily films/tours, 30–45 mile towns, scary content, missing dates, etc. Places over 45 miles from Holly Springs are excluded unless curated.
   - `popularity_score` — 0–100 cross-source coverage, major venues, marquee keywords, r/raleigh roundup prominence, multi-day runs
   - `rank_reasons` — up to 3 actionable, true phrases: `Free`, `Close to Holly Springs`, `One weekend only`, `Last chance`, `Hands-on`, `Animals`, `No signup needed`. `One weekend only` is reserved for marquee or seasonal specials that verifiably occur on a single weekend (never ordinary classes, storytimes, exhibits, or games). `Last chance` requires an explicit verified final date matching the event date; `No signup needed` requires the source to say so.
   - `description` — plain text 0–600 chars from the source, `""` if none; iCal folded lines are unfolded with spaces preserved, HTML tags become spaces, and venue-only/location-label boilerplate is dropped
   - `image` — https URL or `""`
   - `category` — one of `shows`, `museums`, `nature`, `festivals`, `arts`, `sports`, `storytime`, `play`, `food`, `community`
   - `cost` / `cost_condition` — price only in `cost`; prose, age gates, and conditions split into `cost_condition` (e.g. `$70` + `ages 12+ ...`)
   - `title` — trailing time ranges stripped (e.g. `Holly Springs Farmers Market - 9 a.m. to Noon` → `Holly Springs Farmers Market`); missing `city` is filled from known venue names or explicit description wording
   - `ages` — only when the source states it (`All ages`, `5+`, …), else `""`
   - `recurring` — true when the event runs most weeks or appears on 3+ distinct weekends (not a one-off multi-day run)
   - `editor_pick` — true when it came from or matched `data/curated_events.json`
   - `why` — one specific sentence (or short sentence group) derived from the real description (or curated `why`); venue-only/location-label text and orphan-pronoun sentences are rejected; `""` rather than filler
   - `end` — run end times propagate from a curated occurrence across the run only when the occurrence's start time matches; otherwise the source's own end (or `""`) stays
   - `showtimes` — optional array of `{start, end, url}` session objects, one per session, sorted by start, present only when there are 2+ sessions; each end/url is that session's own (`""` when unknown), and top-level `start`/`end`/`url` mirror the first session
   - `tags` — include `scary` for haunts/spooky events, `free` where unconditional, `indoor`/`outdoor` where evidenced
   - Scary events stay in the list but score low. Non-events and clearly adult listings are dropped: program/programming breaks, museum admission, NCMA to Go/art kits, holiday/school breaks and closures, library closing notices, bare holiday names (New Year's Day, MLK Birthday, Good Friday), solid-waste schedule notices, adult fitness, senior 50+ clubs, business hours, wedding shows, parent workshops, bar/music venues, adult music/recitals, PG-13/R films, IMAX features, late-night 9pm+ events without a kid signal, meetings/workdays, adult/teen crafts and classes with a stated minimum age above 10 or an adult audience (genuine kids' versions stay), and dining promos such as New Year's Eve dinner. Routine daily IMAX/3D films, Art on the Dot, public tours, and planetarium shows are heavily demoted so special events fill the top of each week.

6. **Write `data/events.json`** with fresh `generated_at` (America/New_York ISO time), `weekend` dates (current/upcoming Fri–Sun), and `range` covering the next 90 days.

7. **Commit and push:**
   ```bash
   git add data/events.json data/raw_events.json
   git commit -m "Refresh weekend events (Fri–Sun)"
   git push
   ```
   GitHub Pages redeploys automatically.

## Sources

Structured sources include Raleigh Parent, Wake County (libraries/parks), City of Raleigh API, Marbles, Morehead Planetarium, Duke Gardens, NC Museum of Art (The Events Calendar APIs), NC Museum of Natural Sciences, Chapel Hill Public Library, Durham County Library (iCal), NC State Parks (DNCR Localist API), Dix Park, Downtown Cary Park, DPAC, Raleigh Little Theatre, and CivicPlus town calendars (Holly Springs, Apex, Fuquay-Varina, Carrboro, Clayton, Orange County). Each source is isolated so one failure never fails the run; robots.txt and per-domain rate limits are respected, and detail-page fetches are capped and cached by show/venue.

## Guardrails

- Always verify a suspicious listing against its source page before including it.
- Prefer broad coverage: enough dated weekend events to make the upcoming-weekend selector useful, ranked, not a firehose.
- If the scraper output looks empty/broken, still produce the list by reading sources directly — the scraper is a convenience, not a dependency.
- **Never touch `data/woodcreek_events.json`** — it's hand-edited for HOA community events and is completely separate from the scraper/curation pipeline.
