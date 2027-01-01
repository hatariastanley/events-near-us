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
- `.week-strip` horizontal scroller with `.strip-btn` arrows (shown only when scrollable); `.week-strip.is-scrollable` adds side padding.
- `.controls` sticky top bar. Desktop (≥1024px): `.top-row` grid — search + primary chips + Sort & distance on row 1, `.rail` (day + category chips) on row 2; panel wrappers use `display: contents`. Mobile: one row (search + `.filter-toggle`); `.controls.is-open .filter-panel` expands the full panel (chips wrap, sort control static).
- `.best-bets` sunny yellow panel; `.evt.lead` large horizontal card at ≥640px; `.bets-list` 2 cols.
- `.evt` cards: 56px tile, clamped 2-line title/why, 1-line venue; `.evt.compact` is a 44px one-line row (`.compact-btn`, `.mini-ico`, `.compact-title`, `.compact-when`).
- `.day-section` headings with 3px ink rule; `.also-wrap` / `.also-heading` / `.also-list` sit above `.day-list` (full-width compact rows, outside the 2-col grid); `.day-list` is 2 cols at ≥1024px.
- `.places-grid` 1/2/3 cols; `.place-btn` is a flat card button with a 52px `.place-thumb` (illustration or image) and a 2-line `.place-why`.
- `.woodcreek-section { margin-bottom: 0 }` and `main` bottom padding 18px keep the footer close under the Woodcreek disclosure; `.week-strip.is-scrollable` padding only applies ≥1024px (arrows hidden ≤1023px).
- `.evt-dialog` native dialog max 640px / 92vh; `.dlg-media.has-img` is 16:9 (16:6 mobile); `.dlg-media.no-img` is a slim 96px band with a 52px icon.
- Images: `.evt-img { opacity: 0 }` → `.img-loaded` shows it over the illustration; `.img-failed` removes it.
- `.dlg-passed` is a brick-tinted inline notice at the top of the dialog for ended occurrences.

## What It Does

`.evt-btn` rows with category SVG tile (`.evt-thumb`, `.has-img`, `.img-failed`), `.pill` (free/cond/dist), `.reason` chips. `.chip`, `.seg`, `.mini-btn`, `.show-more` all ≥44px touch targets. `[hidden]{display:none!important}` guards hidden controls. Focus-visible 3px `--focus` ring. `prefers-reduced-motion` kills transitions/animations. Mobile collapse at 639px (icon-only sort toggle, compact dialog).

## Agent Decisions / Thoughts

- **2026-12-29:** Replaced cream/serif/terracotta with park-map direction. Yellow is reserved for Best bets so it reads as "the thing to look at first". Inline SVG category illustrations (10 categories + default) instead of emoji. No score badge — `rank_reasons` explain the rank. Removed old masthead/tabs/card CSS and dead rules.
- **2026-12-29 v2:** Redrew the festivals bunting and enlarged all illustrations (~64% of tile). Cards are compact flat rows (no category label; 2-line clamps; single meta row) so the mobile page stays under 6,500px. Brick is reserved for real cautions; price pills are neutral sky tint. `.week-opt` no longer repeats "Weekend" for later dates.
