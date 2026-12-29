# app.js

> Last updated: 2026-12-29 | Protection: STANDARD

## Purpose

Fetches `data/events.json` (plus optional `data/places.json` and `data/woodcreek_events.json`) and renders a calm weekend guide: weekend strip, sticky filters, Best bets, "Before the weekend", Friday–Sunday ranked lists, "Good any weekend", and the Woodcreek section.

## What It Does

- Loads `events.json`; stamps header with the one-line pitch + `generated_at` date; hides past events (ended today included).
- **Weekend strip**: one option per weekend in the feed; dates derived from `data.weekend` and rolled forward to the current week. `state.weekend` 0 = this weekend.
- **Filters** (combine; live in URL): search `q`, `free=1`, `in=in|out`, `day=fri|sat|sun`, `cat=<category>`, `sort=best|soon|near`, `w=<weekend>`, `e=<event id>`. `Clear all` shows when anything is active. `pushState` on discrete changes; search uses `replaceState` debounce. `popstate` re-reads URL and re-renders (Back works for filters, weekends, dialog).
- **Best bets**: top 5 for the chosen weekend (or the selected day) by `rank_score`, capped at two per category, unique titles, recurring only as filler. Lead card + four smaller.
- **Before the weekend**: Mon–Thu events in the week before the chosen weekend (notable school-holiday/New Year's items). Hidden when a day filter is active.
- **Day lists**: Friday/Saturday/Sunday by `rank_score`, six at a time, "Show N more"; same `id|date|venue` collapses into showtimes.
- **Event dialog** (`<dialog>`): full description, ages, price conditions, showtimes, "Also on" days, map link, official listing, Google Calendar / `.ics` (per showtime when merged), copy/share link. Deep-linkable via `?e=`, Back/Esc/backdrop close.
- **Good any weekend**: `places.json` cards; section hidden if the file 404s.
- **Woodcreek**: quiet section; says plainly when only past events exist and tucks up to 6 into a disclosure.
- **ZIP**: geocoded via api.zippopotam.us (no key), persisted in `localStorage` `home`; with a ZIP, distances are labelled and "Nearest" sorts by distance; "Nearest" without a ZIP measures from Holly Springs.
- **Images**: lazy, fixed aspect ratio, `error` listener swaps to the category SVG illustration.
- **Older-data tolerance**: missing new fields (`rank_score` → `family_score`, no `category` → Community icon/label + no category filter match) degrade gracefully.
- Google Calendar URL and `.ics` escaping preserved: `icsEscape` escapes `\\`, `\n`, `,`, `;`; lines folded at 75 octets, CRLF endings; 1-hour default end when no end time; all-day support.

## Important Notes / NEVER Change

- `data/events.json` schema is THE contract (fields: `days[]`, `family_score`, `why`, `tags`, `cost`, `indoor`, `city`, `url` + additive fields above). Do not rename.
- HTML-escape everything from JSON (`escapeHtml`); only `https?://` URLs render as links/images (`safeUrl`).
- `NEAR_TOWNS` and `TOWN_COORDS` define proximity; `HOME_TOWN` is the default distance origin.
- Never make invented data: missing fields render nothing.

## History

- 2026-11-13: Near-home sort fix — family_score primary, distance tiebreak.
- 2026-12-29: Full frontend redesign for the "better UX" pass — replaced tabs+chips+cards with weekend strip, combined filters, Best bets, day lists, dialog, places, quiet Woodcreek; URL state; accessible controls; rank reasons replace the score badge.
