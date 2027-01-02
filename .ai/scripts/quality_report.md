# scripts/quality_report.py

> Last updated: 2027-01-02 | Protection: STANDARD

## Purpose

Weekend quality report and regression gate for `data/events.json`.

## What It Does

- Builds per-weekend metrics for the next 12 Fri–Sun weekends (dates before today in the current weekend are excluded from metrics but Friday of the current weekend is not flagged as impossible): rows, distinct outings, outings worth planning, recurring share, completeness for description/time/cost/image/venue/city/url/ages, exact/near duplicates, and source variety.
- `worth_planning` is defined from facts in code: special (not a routine recurring programme), close (≤45 miles from Holly Springs), and complete (description ≥40 chars, confirmed clock time, price/cost info, https image, venue, https URL).
- Flags exact duplicates (same date/title/venue/city/time) and near duplicates (same date, similar title, compatible location, compatible time, non-sports), plus impossible dates (missing/invalid, before the current weekend, beyond feed range).
- `--check` fails on duplicates, impossible dates, and regressions versus `data/quality_baseline.json`: per-weekend and overall worth-planning drops, recurring-share increases, overall completeness drops, source-variety collapse, top-source concentration. `--update-baseline` rewrites the committed baseline; `--json` prints the raw report.
