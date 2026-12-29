# Triangle Family Weekend

A static site that gathers kid-friendly weekend events around Holly Springs, Apex, Cary, Fuquay-Varina, Raleigh, Durham, and the rest of the NC Triangle. Within a few seconds a parent sees the five best bets for the chosen weekend, then can browse everything calmly, day by day.

## How it works

```
scripts/fetch_events.py → data/raw_events.json → agent curation (REFRESH.md)
                                             → data/events.json → the site
data/curated_events.json → editor picks / richer copy (merged into events.json)
data/places.json         → "Good any weekend" evergreen destinations
```

- **Frontend:** vanilla HTML/CSS/JS, no build step. Reads `data/events.json`, `data/places.json`, and `data/woodcreek_events.json`.
- **Pipeline:** Python scraper collects raw listings; a scheduled run dedupes, scores, and writes `data/events.json` per `REFRESH.md`. The workflow refreshes every Monday, Thursday and Friday (`.github/workflows/refresh.yml`) — the schedule is in UTC, so local clock times shift with daylight saving.
- **Hosting:** GitHub Pages, repo root on `main`.

## What the page shows

- **Best bets** — the top five for the chosen weekend by `rank_score` with variety: at most two per category, no repeated titles, and recurring programs only fill leftover slots. One large lead card plus four smaller ones. An event that runs on two or three days appears once here (e.g. "Fri–Sat, 5:30 PM"). Reflected by the active filters.
- **Before the weekend** — notable Monday–Thursday events between today and the chosen Friday (New Year's Eve, school holidays), collapsed by title+venue across dates ("Wed–Thu, 4:30 PM"), ranked, four at a time then "Show N more". Titled with the actual dates, e.g. "Before the weekend, Dec 30–31".
- **Friday / Saturday / Sunday** — a full-width "Also on Friday, from Best bets" list of compact one-line rows first (best bets and events already shown as full cards on an earlier day), then the full cards sorted by `rank_score`, six at a time, then "Show N more". Compact rows do not count toward the six. Same-title showtimes on the same date collapse into one row.
- **Good any weekend** — evergreen family destinations from `data/places.json` (optional; the section hides if the file is missing). Each card uses its own category illustration or image, one short why and a short price; opening it shows the full details in the same dialog as events. Six at a time, then "Show N more".
- **Woodcreek neighborhood** — quiet section for the HOA feed. Upcoming events show first; when only past events exist the page says so plainly and tucks them into a "Recent past events" disclosure.
- The count line totals what is on the page: weekend events plus the Before-the-weekend groups.

Every event card opens a native `<dialog>` with the full description, ages, price conditions, showtimes, a map link, the official listing, Google Calendar / `.ics` actions, and a share link. Place cards open the same dialog with their full description and official site (`?p=<place id>`). Cards, filters, weekend, search, and the open dialog all live in the URL, so views are deep-linkable and Back works.

All "today" and end-time logic uses **America/New_York**, regardless of the device timezone: an event that has not ended yet stays listed, and the current weekend stays current through Sunday night. Each showtime is its own session: an end at or before its start is overnight only when it ends by 3 AM, otherwise the end is treated as unknown. An event is over when every session has ended; for hiding only, a session with no known end is estimated at 3 hours (never displayed or exported); all-day or timeless events last the whole day.

When an event has several sessions, cards, compact rows and the dialog list the starts ("9:30 AM, 12:30 PM, 3:30 PM"; compact "9:30 AM +2") and each session row links to its own `url`. A single-session event with a known end shows "6:00 PM–7:00 PM". Calendar exports use each session's own end; with no known end the entry is one hour and its description says "End time not listed". An event whose start is unlisted (empty or "Time TBA") exports as an all-day entry labelled "Add as all-day" / "All-day .ics" with "Start time not listed" in the description, and no calendar button is rendered unless it produces a file.

Event links and share links carry the exact occurrence (`?e=<id>|<date>|<start>`), so a link from one day reopens on that day and calendar buttons use that date. Old id-only links open the next upcoming occurrence; when the occurrence has already passed the dialog says so and hides the calendar actions. Place links use `?p=<place id>`.

### Controls

- **Weekend strip** — horizontally scrollable dates, one per weekend in the feed. On wide screens arrow buttons appear when it scrolls; on touch widths the chips bleed off the edge instead.
- **Search**, **Free**, **Indoors / Outdoors**, **day**, and **category** combine; **Clear all** appears when anything is active.
- On desktop the sticky bar is two rows: search + Free/Indoors/Outdoors + Sort & distance, then day + category chips.
- On mobile the sticky bar is one row (search + Filters); the Filters button opens a panel with the primary chips, day, category, and Sort & distance. Choosing a day or category closes it.
- **Sort & distance** — Best match, Soonest, Nearest, and an optional ZIP for distance labels (geocoded via api.zippopotam.us, no key, stored in `localStorage`).
- Later weekend chips show just the date range (no repeated "Weekend").

### Data contract (additive on top of the original `events.json`)

Every new field is optional; the page falls back gracefully when one is absent (`rank_score` falls back to `family_score`, missing `places.json` hides the section).

| Field | Meaning |
|-------|---------|
| `description` | plain-text description, 0–600 chars |
| `image` | https image URL or `""` — broken/missing images fall back to the category illustration (illustration renders underneath; the photo fades in when loaded, so nothing flashes or shifts) |
| `category` | one of shows, museums, nature, festivals, arts, sports, storytime, play, food, community |
| `ages` | only when the source says so, else `""` |
| `popularity_score`, `rank_score` | 0–100; `rank_score` is the sort key |
| `rank_reasons` | up to 3 parent-readable phrases (at most two shown on a card) |
| `recurring`, `editor_pick` | booleans |
| `showtimes` | array of `{start, end, url}`, one per session, sorted by start, present only when there are 2+ sessions; each `end` and `url` is that session's own (`""` when unknown). Top-level `start`/`end`/`url` mirror the first session. Old string entries are tolerated as `{start, end: "", url: event url}`. |

Mon–Thu events are allowed when notable; `days` stays `[]` for them.

`data/curated_events.json` holds editor-curated events (`{"events":[...]}` with `id, title, date, start, end, venue, city, cost, cost_condition, url, indoor, tags, description, image, category, ages, why`, plus `verified_at`, `source_urls[]`; one entry per date). `data/places.json` holds `{"places":[{id, name, city, category, indoor, cost, ages, description, why, url, image, verified_at}]}`.

## Woodcreek Community Events

The site includes a quiet "Woodcreek neighborhood" section for events in the Woodcreek HOA community (Holly Springs, NC). These events are stored in `data/woodcreek_events.json` and are **never touched by the scraper or weekly refresh** — they're hand-edited from forwarded HOA emails/newsletters.

### Adding a Woodcreek event

Edit `data/woodcreek_events.json` and add an event object to the `events` array:

```json
{
  "id": "woodcreek-event-name-2026-12-15",
  "title": "Pool Party",
  "date": "2026-12-15",
  "day_of_week": "sun",
  "start": "2:00 PM",
  "end": "5:00 PM",
  "venue": "Woodcreek Clubhouse Pool",
  "cost": "Free for residents",
  "description": "End-of-year pool party with snacks and games for kids."
}
```

**Required fields:**
- `id` — Unique identifier (use format: `woodcreek-event-name-YYYY-MM-DD`)
- `title` — Event name
- `date` — Date in `YYYY-MM-DD` format (used for sorting and hiding past events)

**Optional fields:**
- `day_of_week` — e.g. "sun", "sat", "fri" (for display)
- `start` / `end` — Time (e.g. "2:00 PM")
- `venue` — Location within Woodcreek (e.g. "Woodcreek Clubhouse")
- `cost` — Price or leave empty if free
- `description` — Short description of the event

**Notes:**
- Upcoming events show first; if only past events exist, the page says so plainly and shows up to six recent past events under a disclosure.
- The `source_info` block at the top of the file tracks where events came from (e.g., which newsletter)
- The weekly scraper/LLM refresh never touches this file — it only updates `data/events.json`

## Local dev

```bash
python3 -m http.server 8000
# open http://localhost:8000
```

Serve over HTTP rather than opening `index.html` directly — the page fetches JSON files.

## Accessibility & design notes

- Light and dark themes follow `prefers-color-scheme`; palette: cool white `#F5F9FC`, pine ink `#12352F`, Carolina sky `#7BB5E0`, sunny yellow `#FFC93C` (Best bets only), brick `#B6402C` (cautions).
- Gabarito for headings, Figtree for text (loaded from Google Fonts).
- 44px touch targets, visible focus rings, `prefers-reduced-motion` respected, all data HTML-escaped, only `http(s)` URLs rendered as links/images.
- Category illustrations are inline SVG, never emoji; agency logos and SVGs are skipped in favour of the illustration.
- Event photos load with `referrerpolicy="no-referrer"`. Hosts that refuse cross-origin embedding (`raleighparent.com`, `marbleskidsmuseum.org`, `media.d3.nhle.com`) are skipped (`BLOCKED_IMAGE_HOSTS` in `app.js`) and the category illustration is shown instead. Any other host that fails, or returns an image whose URL contains logo/icon/badge/ticket (or `.svg`), or whose natural size has either side under 200px, also falls back to the illustration. Two agency wordmarks without a hint in their file names (the Holly Springs town document images and the First Day Hike state-parks logo) are listed as URL hints; a review of every current image is in the contact sheet kept in the worker scratch folder.
- The footer credits the sources actually present in `data/events.json` (`source` values) and states the workflow's refresh schedule (every Monday, Thursday and Friday — no fixed local clock time, since cron runs in UTC).

## Docs

- Requirements: `docs/brainstorms/2026-10-23-weekend-family-events-requirements.md`
- Plan: `docs/plans/2026-10-23-001-feat-weekend-events-site-plan.md`
- Weekly runbook: `REFRESH.md`
- Agent memory: `.ai/` (file-guardian convention — read before editing code)
