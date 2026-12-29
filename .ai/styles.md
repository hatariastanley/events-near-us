# styles.css

> Last updated: 2026-12-29 | Protection: STANDARD

## Purpose

Park-map theme for Triangle Family Weekend: cool white paper, deep pine ink, Carolina sky field, sunny yellow reserved for Best bets, brick for cautions. Flat colour, no shadows, no gradients.

## Tokens

- Light: `--bg:#F5F9FC`, `--surface:#FFFFFF`, `--sky:#7BB5E0`, `--ink:#12352F`, `--sun:#FFC93C`, `--brick:#B6402C`, `--line:#C9DCE9`.
- Dark (`prefers-color-scheme: dark`): `--bg:#0C201D`, `--surface:#12302B`, `--ink:#EAF4F1`, `--sky:#7BB5E0` (header stays sky with fixed dark pine text for contrast; Best bets stays `#FFC93C` with fixed dark pine text and `--bet-hover`).
- Type: Gabarito (`--font-head`) for headings/titles, Figtree (`--font-body`) for text. Loaded from Google Fonts (light weights only: 500/700/800 + 400/600/700).

## Layout

- `.site-head` compact sky band: brand mark, `<h1>`, one-line updated note.
- `.week-strip` horizontal scroll strip of weekend buttons (`.week-opt`, active = ink fill).
- `.controls` sticky top bar: row 1 search + primary chips (Free/Indoors/Outdoors + Clear all) + `.more-opts` details panel (sort + ZIP); row 2 `.rail` horizontal scroll of day chips and category chips (wraps at ≥1024px).
- `.best-bets` sunny yellow panel; `.evt.lead` large horizontal card at ≥640px; `.bets-list` 2 cols.
- `.day-section` headings with 3px ink rule; `.day-list` 2 cols at ≥1024px.
- `.places-grid` 1/2/3 cols; `.woodcreek-section` quiet list rows.
- `.evt-dialog` native dialog max 640px / 92vh; media 16:9 (16:6 on mobile).

## What It Does

`.evt-btn` rows with category SVG tile (`.evt-thumb`, `.has-img`, `.img-failed`), `.pill` (free/cond/dist), `.reason` chips. `.chip`, `.seg`, `.mini-btn`, `.show-more` all ≥44px touch targets. `[hidden]{display:none!important}` guards hidden controls. Focus-visible 3px `--focus` ring. `prefers-reduced-motion` kills transitions/animations. Mobile collapse at 639px (icon-only sort toggle, compact dialog).

## Agent Decisions / Thoughts

- **2026-12-29:** Replaced cream/serif/terracotta with park-map direction. Yellow is reserved for Best bets so it reads as "the thing to look at first". Inline SVG category illustrations (10 categories + default) instead of emoji. No score badge — `rank_reasons` explain the rank. Removed old masthead/tabs/card CSS and dead rules.
