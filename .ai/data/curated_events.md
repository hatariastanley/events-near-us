# data/curated_events.json

> Last updated: 2026-12-28 | Owner: editorial content worker

## Purpose

Verified, hand-researched dated family events for Dec 28 2026 – late March 2027,
weighted to the next four weekends and within roughly 45 minutes of Holly Springs.
Every entry was checked against its official event or venue page.

## Shape

`{"events": [...]}` — one entry per date. Each event has:
`id, title, date, start, end, venue, city, cost, cost_condition, url, indoor,
tags, description, image, category, ages, why, verified_at, source_urls`.

- `category` is one of: shows, museums, nature, festivals, arts, sports, storytime, play, food, community.
- `description` is original plain text (0–600 chars) about what kids actually do.
- `why` is one honest sentence including a tradeoff (cost, crowds, cold, booking).
- `image` is an official og:image https URL that returns an image, else `""`.
- `ages` is only set when the source states an age range, else `""`.
- `cost` is left `""` when the official page does not state a price.
- `source_urls` lists the official page(s) used to verify the entry.

## Notes

- 61 dated entries as of 2026-12-29.
- Fuquay-Varina's Adaptive Egg Hunt date and details come from the town's 2027
  January-April program brochure; the town's older Easter Events page still shows 2026 dates.
- First Day Hikes are free to access in January per NC State Parks fee pages.
- NC Museum of History is closed for renovation; its AACC festival is at the NC Museum of Art.
- Some official sites block automated requests (403/406) or have an expired TLS cert
  (`raleighstpats.org`); those were verified through browser-style fetches or official
  search listings.
- 2026-12-29 audit: added Finding Nemo on Feb 19 at 7:30 PM from the official RLT show
  times; corrected Museum Movie Night start to 6:30 PM (official event time); cleared
  the Falls Lake First Day Hike end time because the official page lists only 9:30 AM.
