# app.js

> Last updated: 2026-10-23 | Protection: STANDARD

## Purpose

Fetches `data/events.json` and renders ranked event cards grouped by day, with filter chips.

## What It Does

- Loads events.json; stamps header with `generated_at` + event count; fills day dates.
- Renders each event under every day in its `days` array (multi-day events repeat) with both `family fit` and `popularity` score badges.
- Sort selector (`#sort-select`): `family` (default, `family_score` desc), `popularity` (`popularity_score` desc), or `combined` (`family_score + popularity_score` desc). Score ≥85 gets accent `top` on family fit; popularity ≥80 gets `hot`.
- Filters: all / free / outdoor / indoor / nearby / gentle (excludes `scary`/`21+` tags). `reddit` tag renders as `r/raleigh`.
- ZIP box: geocodes via api.zippopotam.us (no key), persists to localStorage `home`. With a ZIP set, "nearby" shows ALL events sorted by haversine distance (TOWN_COORDS lookup, town-name fallback scan) and cards get a `{n} mi` badge. Without a ZIP, "nearby" falls back to the NEARBY_TOWNS town-list filter.

## Important Notes / NEVER Change

- `data/events.json` schema is THE contract (fields: `days[]`, `family_score`, `why`, `tags`, `cost`, `indoor`, `city`, `url`…). Changing names breaks the pipeline + REFRESH.md together.
- `NEARBY_TOWNS` defines the "Near home" filter — user's core area.
- HTML-escape everything from JSON (`escapeHtml`).

## Bug fix — 2026-11-13 (Near-home sort order)

**Symptom:** With a ZIP set, "Near home" cards were sorted purely by
distance — low family-score events ranked above high-score ones.
**Fix:** family_score desc is now primary everywhere (consistent with the
rest of the site); distance only breaks score ties within the nearby view.
