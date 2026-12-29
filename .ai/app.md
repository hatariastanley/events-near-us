# app.js

> Last updated: 2026-12-29 (v4 review fixes) | Protection: STANDARD

## Purpose

Fetches `data/events.json` (plus optional `data/places.json` and `data/woodcreek_events.json`) and renders a calm weekend guide: weekend strip, sticky filters, Best bets, "Before the weekend", Friday–Sunday ranked lists, "Good any weekend", and the Woodcreek section.

## What It Does

- Loads `events.json`; stamps header with the one-line pitch + `generated_at` date; hides past events (ended today included).
- **Weekend strip**: one option per weekend in the feed; dates derived from `data.weekend` and rolled forward to the current week (ET). `state.weekend` 0 = this weekend. Arrow buttons appear only on ≥1024px when the strip scrolls (`.is-scrollable` adds side padding); below 1024px the arrows are hidden and chips bleed off the edge. Later chips show the range only.
- **Time**: all today/end-time logic uses the device-independent `America/New_York` timezone (`todayISO()` via `Intl.DateTimeFormat("en-CA")`, `nowMinutesET()`). Showtime contract: `showtimes` is a sorted array of `{start, end, url}`, 2+ sessions, each end/url its own ("" when unknown); top-level `start`/`end`/`url` mirror the FIRST session. `timeSlots(e)` returns those sessions (old string entries become `{start, end: "", url: e.url}`, `_showtimes` is tolerated too) sorted by start; no inference from the top-level end. `slotEndMinutes(slot)` returns the session's own end; an end at or before the start is overnight only when it ends by 3 AM (`<= 180`), otherwise unknown. `isOver()` uses `slotBounds()`: unknown end → start + 180 for hiding only; all-day/timeless stays the whole day; past dates always over. `timeLabel()` lists starts for multiple sessions ("9:30 AM, 12:30 PM, 3:30 PM"; compact "9:30 AM +2") and `start–end` for a single session with a known end. Calendar exports use `calendarSlotBounds()`: own session end, else 1 hour with `_endMissing` so the description adds "End time not listed". `slotCalendarEvent(e, slot, index)` keeps the session's own `url`; `singleCalendarEvent(e)` is the first slot; both feed `calendarButtons()` (per-session Details/Google/.ics links) and the `.ics` handler; dialog showtime rows link each session's own url. The current weekend holds through Sunday night.
- **Filters** (combine; live in URL): search `q`, `free=1`, `in=in|out`, `day=fri|sat|sun`, `cat=<category>`, `sort=best|soon|near`, `w=<weekend>`, `e=<event id>`. `Clear all` shows when anything is active. `pushState` on discrete changes; search uses `replaceState` debounce. `popstate` re-reads URL and re-renders (Back works for filters, weekends, dialog).
- **Controls layout**: desktop (CSS ≥1024px) uses a grid: search + primary chips + Sort & distance on row 1, day + category chips on row 2 (`display: contents` exposes panel children to the grid). Mobile: one sticky row (search + Filters toggle); the toggle adds `.is-open` to `#controls`, showing `#filter-panel`; choosing a day/category closes it. Category labels are short (`Arts`, `Sports`, `Food`). Day chips are `Any day / Fri / Sat / Sun`.
- **Grouping**: `groupItems()` groups by `normalizeTitle + shortVenue`. Best bets pick from weekend groups (max 2/category, unique title, non-recurring first). Day lists map each event to its group: best-bet groups become compact one-line rows; a multi-day group is a full card on its first day and compact on the others. Before-the-weekend groups span Mon–Thu dates, show at most 4 (`beforeLimit`), "Show N more" adds 4.
- **Before the weekend**: events with `today < date < chosen Friday`, within 7 days, weekday Mon–Thu. Heading is `Before the weekend, Dec 30–31` (actual dates). Hidden when a day filter is active.
- **Day lists**: each day renders an `.also-wrap` list first ("Also on Friday, from Best bets" when every compact row is a best bet) holding all compact rows full-width, then `.day-list` with full cards only; "Show N more" (`visibleCounts`) counts only full cards; compact rows are rendered by `compactRow()`. Sorted by `state.sort` (`soon` by time, `near` by distance, else `rank_score`).
- **Places**: `.place-btn` cards use the place's `category` icon or `image`, a short `why` and `shortPlaceCost()`; clicking opens `openPlaceDialog()` in the same dialog with full description, cost, ages, official site, map, share/close; deep-linkable with `?p=<id>` (`state.place`).
- **Count line**: totals day-list items for the chosen weekend plus the number of Before-the-weekend groups (or the chosen day's count).
- **Places**: six at a time (`placeLimit`), "Show N more"; section hidden if `places.json` 404s.
- **Dialog** (`<dialog>`): full description, ages, price conditions (neutral text; only `21+ / adults only / scary` turn brick), showtimes from `timeSlots()` (each session with its own url link), "Also on" dates from `_groupDates` or title+venue matches in the weekend, map link, official listing, Google Calendar / `.ics` per showtime, copy/share link. Deep-linkable via `?e=`, Back/Esc/backdrop close. `resolveEvent()` picks the date occurrence with the most showtimes.
- **Cards**: no category label in rows (illustration carries it; dialog shows it). Why is clamped to 2 lines (3 on lead), venue to 1 line via `shortVenue()` (drops parenthesised address and room names), one meta row: price pill + at most 2 reasons on desktop / 1 on mobile. "Contact for pricing" is hidden. `timeLabel(e, compact)` renders `first + N more` (compact: `first +N`).
- **Images**: `usableImage()` rejects non-https, logos (`logo`, `favicon`, `.svg`), and `BLOCKED_IMAGE_HOSTS` (`raleighparent.com`, `marbleskidsmuseum.org`, `media.d3.nhle.com`, including subdomains — they refuse cross-origin embedding: 403 hotlink / CORP). The capture `load` handler also rejects logo-like images by natural size (`w < 400`, `h < 250`, or portrait/square under 700px) or URL keyword (logo/icon/badge/ticket). Images use `referrerpolicy="no-referrer"`, start at opacity 0 over the illustration, and get `.img-loaded` on load; errors add `.img-failed` and remove the element.
- **Footer**: `renderFooter()` builds the source credit list from the distinct `source` values present in the event data (labels in `SOURCE_LABELS`) and states the refresh schedule as "every Monday, Thursday and Friday" (cron is UTC, so no local clock time is claimed).
- **Woodcreek**: quiet section; says plainly when only past events exist and tucks up to 6 into a disclosure. No past events are counted in the count line.
- **Header**: short one-liner `Kid-friendly events near Holly Springs, Apex & Cary, updated Dec 29.`
- **ZIP**: geocoded via api.zippopotam.us (no key), persisted in `localStorage` `home`; with a ZIP, distances are labelled and "Nearest" sorts by distance; "Nearest" without a ZIP measures from Holly Springs.
- **Older-data tolerance**: missing new fields (`rank_score` → `family_score`, no `category` → community icon, no `image`/`showtimes`/`rank_reasons`) degrade gracefully; old feed without `relevance` works; `places.json` missing just hides the section.
- Google Calendar URL and `.ics` escaping preserved: `icsEscape` escapes `\\`, `\n`, `,`, `;`; lines folded at 75 octets, CRLF endings; 1-hour default end when no end time; all-day support.

## Important Notes / NEVER Change

- `data/events.json` schema is THE contract (fields: `days[]`, `family_score`, `why`, `tags`, `cost`, `indoor`, `city`, `url` + additive fields above). Do not rename.
- HTML-escape everything from JSON (`escapeHtml`); only `https?://` URLs render as links/images (`safeUrl`).
- `NEAR_TOWNS` and `TOWN_COORDS` define proximity; `HOME_TOWN` is the default distance origin.
- Never make invented data: missing fields render nothing.

## History

- 2026-11-13: Near-home sort fix — family_score primary, distance tiebreak.
- 2026-12-29: Full frontend redesign for the "better UX" pass — replaced tabs+chips+cards with weekend strip, combined filters, Best bets, day lists, dialog, places, quiet Woodcreek; URL state; accessible controls; rank reasons replace the score badge.
- 2026-12-29 v2 (parent review): collapsed repeated events across days and Mon–Thu dates; compact mobile cards (~150px, page 6257px at 375px); two-row desktop controls and mobile filter panel; redrawn bunting + larger illustrations; logo/blocked-host image skipping; visible weekend-strip scroll buttons; count line includes Before the weekend.
- 2026-12-29 v4 (final review): slot-aware `isOver` (last showtime, 3-hour grace, past-midnight ends, all-day); occurrence tokens in URLs/`data-occ`, exact resolution, next-upcoming fallback for old id links, passed/missing dialog messages; ET clock regression checks (17:00/18:00/20:35/23:30) and 206/206 multi-date round-trips verified in `~/.capy/work/regress_final.mjs`.
