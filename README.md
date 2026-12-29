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
- **Pipeline:** Python scraper collects raw listings; a scheduled agent session (Mon + Thu) dedupes, scores, and writes `data/events.json` per `REFRESH.md`.
- **Hosting:** GitHub Pages, repo root on `main`.

## What the page shows

- **Best bets** — the top five for the chosen weekend by `rank_score` with variety: at most two per category, no repeated titles, and recurring programs only fill leftover slots. One large lead card plus four smaller ones. An event that runs on two or three days appears once here (e.g. "Fri–Sat, 5:30 PM"). Reflected by the active filters.
- **Before the weekend** — notable Monday–Thursday events between today and the chosen Friday (New Year's Eve, school holidays), collapsed by title+venue across dates ("Wed–Thu, 4:30 PM"), ranked, four at a time then "Show N more". Titled with the actual dates, e.g. "Before the weekend, Dec 30–31".
- **Friday / Saturday / Sunday** — sorted by `rank_score`, six at a time, then "Show N more". Same-title showtimes on the same date collapse into one row. An event already shown as a full card or best bet appears as a compact one-line row in its day list, so nothing is repeated as a second full card.
- **Good any weekend** — evergreen family destinations from `data/places.json` (optional; the section hides if the file is missing). Six at a time, then "Show N more".
- **Woodcreek neighborhood** — quiet section for the HOA feed. Upcoming events show first; when only past events exist the page says so plainly and tucks them into a "Recent past events" disclosure.
- The count line totals what is on the page: weekend events plus the Before-the-weekend groups.

Every card opens a native `<dialog>` with the full description, ages, price conditions, showtimes, a map link, the official listing, Google Calendar / `.ics` actions, and a share link. Cards, filters, weekend, search, and the open dialog all live in the URL, so views are deep-linkable and Back works.

### Controls

- **Weekend strip** — horizontally scrollable dates, one per weekend in the feed.
- **Search**, **Free**, **Indoors / Outdoors**, **day**, and **category** combine; **Clear all** appears when anything is active.
- On desktop the sticky bar is two rows: search + Free/Indoors/Outdoors + Sort & distance, then day + category chips.
- On mobile the sticky bar is one row (search + Filters); the Filters button opens a panel with the primary chips, day, category, and Sort & distance. Choosing a day or category closes it.
- **Sort & distance** — Best match, Soonest, Nearest, and an optional ZIP for distance labels (geocoded via api.zippopotam.us, no key, stored in `localStorage`).
- The weekend strip scrolls horizontally with arrow buttons at its edges; later chips show just the date range.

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
- Event photos load with `referrerpolicy="no-referrer"`. Two hosts (`raleighparent.com`, `marbleskidsmuseum.org`) refuse cross-origin embedding, so their images are skipped (`BLOCKED_IMAGE_HOSTS` in `app.js`) and the category illustration is shown instead. Any other host that fails falls back the same way.

## Docs

- Requirements: `docs/brainstorms/2026-10-23-weekend-family-events-requirements.md`
- Plan: `docs/plans/2026-10-23-001-feat-weekend-events-site-plan.md`
- Weekly runbook: `REFRESH.md`
- Agent memory: `.ai/` (file-guardian convention — read before editing code)
