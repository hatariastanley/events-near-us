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
- `rank_reasons` — array of 0–3 actionable true phrases (`Free`, `Close to Holly Springs`, `One weekend only`, `Last chance`, `Hands-on`, `Animals`, `No signup needed`); `One weekend only` only for single-weekend marquee/seasonal specials
- `recurring` — boolean (runs most weeks or appears on 3+ distinct weekends)
- `editor_pick` — boolean (from/matched `data/curated_events.json`)
- `showtimes` — optional array of session objects `{start, end, url}`, one per session, sorted by start, present only when there are 2+ sessions. Each `end` and `url` is that session's own (`""` when unknown). Top-level `start`, `end`, and `url` mirror the FIRST session; no field carries the last session's end.

## Important Notes / NEVER Change

- Regenerated twice weekly (+ Friday) by the REFRESH.md runbook — don't hand-edit between refreshes.
- `days` is an ARRAY (multi-day events render under each day). `days` is `[]` for dated events outside the current weekend and for notable Mon–Thu events.
- `indoor` is tri-state — `null` means no/conflicting evidence (kept out of BOTH Indoors and Outdoors filters by app.js's `===` tests).
- `start:"All day"` marks true all-day events (was a 4AM→3:59AM sentinel).
- `free` tag only when every attendee is free; conditional admission gets no tag and its carve-out text lives in `cost_condition`.
- `why` is specific copy derived from the real description (or curated `why`); venue-only/location-label text and orphan-pronoun sentences are rejected; `""` rather than filler.
- Multi-session events: `showtimes` is present only for 2+ sessions; top-level `start`/`end`/`url` always mirror the first session. Session ends must be after their start (overnight only when ending by 3 AM), no session may exceed 12 hours except all-day, and sessions must not overlap.
- `cost` holds price only; prose and age gates live in `cost_condition`. Titles have trailing time ranges stripped; `city` is filled from known venues when missing.
- `rank_score` is the sort key; `family_score` remains the rubric-based family-fit score.
- 2026-12-29: `data/curated_events.json` is merged when present (curated values win, empty curated fields fall back to scraped non-empty fields except curated `why`, past dates expire, `editor_pick: true`). Unexpired curated events always survive quotas/score floors/limits.
- 2026-12-29: Places over 45 miles from Holly Springs are excluded unless curated; 30–45 mile towns are penalized. Routine daily films/tours are demoted below special events.
