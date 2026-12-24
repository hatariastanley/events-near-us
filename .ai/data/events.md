# data/events.json

> Last updated: 2026-10-23 | Protection: CRITICAL

## Purpose

THE contract between the refresh pipeline and the frontend — the curated, ranked weekend list.

## What It Does

`generated_at`, `weekend {fri,sun}`, `events[]` with `days` array, `family_score` (0–100), `why`, `tags`, `cost`, `indoor`, `city`, `venue`, `url`, `source`.

## Important Notes / NEVER Change

- Regenerated twice weekly by the REFRESH.md runbook — don't hand-edit between refreshes.
- `days` is an ARRAY (multi-day events render under each day) — changed from single `day` during initial build.
- Scores must reflect the requirements-doc rubric, seeded file is the reference example.
- 2026-12-23: `why` and descriptive `tags` are now populated by curate.py's
  copy-enrichment layer on every run (was blank before). `indoor` is now
  venue/keyword-classified rather than keyword-only.
- 2026-12-24: `indoor` is tri-state — `null` means no/conflicting evidence
  (kept out of BOTH Indoors and Outdoors filters by app.js's `===` tests).
  `start:"All day"` marks true all-day events (was a 4AM→3:59AM sentinel).
  The `free` tag is only set when every attendee is free — conditional
  admission gets no tag, and its carve-out text ("free under 3",
  "members are free") lives in `cost_condition` (new field, emitted on
  every event, empty string when unconditional) while `cost` keeps the
  display price. Frontend chip fallbacks: `condition`, `admission_note`,
  `charge_conditions`.
