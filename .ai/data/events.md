# data/events.json

> Last updated: 2026-12-29 | Protection: CRITICAL

## Purpose

THE contract between the refresh pipeline and the frontend — the curated, ranked weekend list.

## What It Does

Top-level: `generated_at` (America/New_York ISO), `weekend {fri,sat,sun}`, `range {start,end,mode}`, `events[]`.

Every event keeps the existing fields: `id`, `title`, `days` (array), `date`, `start`, `end`, `venue`, `city`, `cost`, `cost_condition`, `url`, `source`, `indoor` (tri-state), `family_score`, `why`, `tags`.

New shared-contract fields on every event:
- `description` — plain text 0–600 chars, faithful to source, `""` if none
- `image` — https URL or `""`
- `category` — `shows|museums|nature|festivals|arts|sports|storytime|play|food|community`
- `ages` — only when source states it (`All ages`, `5+`, …), else `""`
- `popularity_score` — int 0–100
- `rank_score` — int 0–100, THE sort key
- `rank_reasons` — array of 0–3 true parent-readable phrases
- `recurring` — boolean (runs most weeks)
- `editor_pick` — boolean (from/matched `data/curated_events.json`)
- `showtimes` — optional additive array of start times when the same show/venue has multiple showtimes on one date

## Important Notes / NEVER Change

- Regenerated twice weekly (+ Friday) by the REFRESH.md runbook — don't hand-edit between refreshes.
- `days` is an ARRAY (multi-day events render under each day). `days` is `[]` for dated events outside the current weekend and for notable Mon–Thu events.
- `indoor` is tri-state — `null` means no/conflicting evidence (kept out of BOTH Indoors and Outdoors filters by app.js's `===` tests).
- `start:"All day"` marks true all-day events (was a 4AM→3:59AM sentinel).
- `free` tag only when every attendee is free; conditional admission gets no tag and its carve-out text lives in `cost_condition`.
- `why` is specific copy derived from the real description (or curated `why`); `""` rather than filler.
- `rank_score` is the sort key; `family_score` remains the rubric-based family-fit score.
- 2026-12-29: `data/curated_events.json` is merged when present (curated values win, past dates expire, `editor_pick: true`).
