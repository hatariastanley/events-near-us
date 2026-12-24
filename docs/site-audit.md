# Site Audit — Triangle Family Weekend

Audited 2026-12-23 against the current `data/events.json` (400 events, generated 2026-12-21),
`index.html`, `app.js`, `styles.css`, and the `scripts/` pipeline. Read-only findings;
each item names the file/area and a one-line fix.

## P0 — must fix

1. **Every event has an empty `why`.** `scripts/curate.py:569` hardcodes `"why": ""`, and the
   LLM curation pass described in `REFRESH.md` (the only thing that writes real `why` copy)
   has not run — the latest commits are all automated bot refreshes. Result: all 400 cards
   show title/meta/tags but no family pitch, which is the site's stated core value
   (`.ai/PROJECT_CONTEXT.md`: "ranking is the product's point").
   *Fix:* run the agent curation pass per `REFRESH.md`, or have `curate.py` compose a
   template `why` from score signals.

2. **Three of six filter chips are broken or no-ops.** `indoor` is `false` on all 400 events
   (`curate.py:567` only tags indoor when the literal word appears in title/venue/tags), so
   "Indoors" always shows the empty state and "Outdoors" shows everything; "Little-kid
   friendly" excludes `scary`/`21+` tags that exist on zero events.
   *Fix:* infer `indoor` from known-venue/source heuristics in `curate.py`, and hide or
   relabel chips the data can't support.

3. **37% of curated events are unreachable.** The feed spans 90 days (through 2027-03-14)
   but `WEEKEND_COUNT = 6` (`app.js:332`) caps the selector at weekends ending 2027-01-31 —
   149 dated events can never render in any view, and bloat the 225 KB payload.
   *Fix:* generate selector options for every distinct weekend present in the feed (or cap
   the feed to reachable dates in `curate.py`).

4. **Scraper noise and placeholder copy render on cards.** A navigation link
   ("Events next weekend >>") is listed as an event; `"See listing"` fills `cost` on 192
   events and `start` on others; ~61 cost strings are cut mid-word by a 60-char slice
   (`scripts/fetch_events.py:232`, `:540`).
   *Fix:* drop nav/boilerplate listings in the scraper, omit empty fields on the card
   instead of printing "See listing", and truncate on sentence boundaries or not at all.

## P1 — high value

5. **Woodcreek tab is permanently empty.** All 4 events in `data/woodcreek_events.json`
   are in the past (latest 2026-12-06; source newsletter dated 11/16–11/22), so the tab
   always shows the empty state.
   *Fix:* refresh from the current newsletter, or auto-hide the tab when no upcoming
   events exist.

6. **Duplicate showtime cards clutter the listing.** Same title+date renders once per
   showtime — 6 identical "Birthday Party" cards and 3× "Dune: Part Three" on 2026-12-26,
   all with empty venue/city.
   *Fix:* collapse same title+date+venue into one card listing its showtimes
   (`merge_duplicate_events` in `curate.py`, or at render time in `cardHtml`).

7. **Missing venue/city on ~28% of events.** 118 events lack `venue`, 108 lack `city`;
   cards show a thin meta line and city-less events are silently dropped by the
   "Near home" filter.
   *Fix:* backfill `city` via `detect_city()` on venue/URL in `curate.py` before emit.

8. **Filter and tab state is invisible to assistive tech.** Chips (`index.html:41-46`)
   have no `aria-pressed`; tabs (`index.html:30-31`) aren't a `tablist`/`tab`/`aria-selected`
   pattern, so screen readers can't tell which is active.
   *Fix:* add `aria-pressed` toggling in `bindFilters`, and tablist/tab/tabpanel roles
   with `aria-selected` in `switchTab`.

9. **Accent color fails WCAG AA at small sizes.** `#c2521e` on `#faf5ec` is 4.28:1
   (< 4.5) and is used for `.kicker` (0.8rem), `.event-link` (0.82rem), and footnote
   links; the free-tag green `#3d7a4a` on `#e3efe0` is 4.33:1 at 0.72rem.
   *Fix:* darken `--accent`/`--score-good` ~10% or use `--accent-deep` for text under
   ~1rem.

10. **Repeated "Details →" link text.** Every card's outbound link has the same label,
    ambiguous out of context (WCAG 2.4.4) and weak for scanning.
    *Fix:* include the title in the accessible name (`aria-label="Details for {title}"`).

11. **No share image or structured data.** `index.html` has `og:title`/`og:description`/
    `og:type` but no `og:image` or `og:url`, and no JSON-LD despite being an event list —
    rich-result eligibility is left on the table.
    *Fix:* add a static `og:image` + `og:url`, and emit `ItemList`/`Event` JSON-LD from
    the pipeline for the current weekend.

## P2 — polish

12. **Re-render rebuilds all of `<main>` on every filter change** (`restoreWeekendView`,
    `app.js:519`) — wipes focus, replays all card animations, duplicates the day-section
    markup that also lives in `index.html:56-68`. *Fix:* keep persistent section
    containers and only replace card contents; use `<template>` or the static markup.

13. **No `prefers-reduced-motion` handling** for the `.card` rise animation
    (`styles.css:270-282`). *Fix:* wrap in `@media (prefers-reduced-motion: no-preference)`.

14. **No text search** — five chips are the only discovery path across ~65 weekend
    events. *Fix:* add a simple title/venue search input alongside the chips.

15. **ZIP can't be cleared** once set; `localStorage` persists it forever with no reset
    affordance. *Fix:* add a small "clear" control next to `#zip-status`.

16. **Inconsistent time casing and scraped-title artifacts** — "9:00 am" vs "9:00 AM";
    titles like "Morehead Planetarium & Science Center's presents Carolina Skies" and
    "…Farmers Market - 9 a.m. to Noon" (time baked into the title). *Fix:* normalize
    `am/pm` casing and strip trailing time fragments in `curate.py`.

17. **Two `<main>` landmarks** (`index.html:55`, `:71`). Only one is un-hidden at a time,
    but a `<div>` for the Woodcreek panel is cleaner. *Fix:* demote `#woodcreek-root`
    to `<div>`/`<section>`.

18. **Results changes aren't announced** — filtering swaps cards silently; only
    `#zip-status` has `role="status"`. *Fix:* put `aria-live="polite"` + a result count
    on the events region.

19. **Inline `onclick` + `window._evtMap` global for .ics downloads** (`app.js:308`) —
    brittle if an event id ever contains a quote, and blocks any future CSP.
    *Fix:* bind a delegated listener with `data-key` attributes.

20. **Dead CSS** — `.range-btn`, `.week-section`, `.week-heading` (`styles.css:238-253`,
    `:475`) style elements that no longer exist. *Fix:* delete.

21. **Payload bloat** — `data/events.json` is 225 KB with 37% unreachable events (see #3),
    and ~1 MB `data/raw_events.json` is committed and deployed although the page never
    fetches it. *Fix:* trim the feed to reachable dates; move raw output out of the
    deployed tree or `.gitignore` it.

22. **Font payload** — the Google Fonts request pulls 7 weights across 2 families;
    cards only use ~4. Render-blocking is mitigated by `preconnect`+`display=swap` but
    the CSS itself is sizable. *Fix:* trim to Fraunces 700/900 + Work Sans 400/600/700.

23. **No `<noscript>` fallback** — JS-less browsers and some crawlers see three empty
    day sections. *Fix:* add a `<noscript>` note linking to source sites.

24. **Minor**: `.zip-status` keeps announcing "Sorting from ZIP" after the user leaves
    the "nearby" filter; ICS output doesn't fold >75-octet lines or escape backslashes
    (`buildIcsContent`); `app.js` could take `defer` for hygiene.

## Quick wins (do first)

- Run the `REFRESH.md` agent pass → fixes #1 (the biggest content gap) and #6.
- Fix `indoor` tagging or hide the Indoors/Outdoors chips → fixes #2's visible breakage.
- Extend the weekend selector to the feed's real range → recovers #3's 149 lost events.
- Darken `--accent` → fixes #9 in one line.
