# REFRESH.md

> Last updated: 2026-12-29 | Protection: PROTECTED

## Purpose

The weekly runbook a scheduled agent executes Mon ~7am + Thu ~6pm + Fri ~1pm ET to regenerate `data/events.json`.

## What It Does

Run unit tests → scrape → read non-scraped sources (Axios, town calendars) → dedupe → merge optional `data/curated_events.json` → score per rubric + specialness/popularity/quality → write events.json → commit/push → Pages redeploys.

## Important Notes / NEVER Change

- Ranking rubric weights live in `docs/brainstorms/` — `family_score` uses kid 35 / whole-family 20 / cost 15 / ease 15 / proximity 15; `rank_score` blends family fit, specialness, popularity, listing quality, and editor picks with named constants in `scripts/curate.py`.
- Never fabricate event URLs, dates, prices, quotes, images, or descriptions; unknown stays `""`.
- Scary events stay in the list (low score + `scary` tag); non-events and clearly adult listings are dropped.
- `data/curated_events.json` is optional; missing file is tolerated, curated values win, past dates expire.
- `fun4raleighkids` is skipped because robots.txt disallows `/calendar/`.
- Never touch `data/woodcreek_events.json`.
