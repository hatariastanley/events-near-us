# data/places.json

> Last updated: 2026-12-28 | Owner: editorial content worker

## Purpose

Evergreen family destinations near Holly Springs/Apex/Cary, each checked on its
official site for current hours/open status and cost.

## Shape

`{"places": [...]}` — each place has:
`id, name, city, category, indoor, cost, ages, description, why, url, image, verified_at`.

- 15 places: Marbles, NC Museum of Natural Sciences, NC Museum of Art,
  Museum of Life and Science, Morehead Planetarium, City of Raleigh Museum,
  Pullen Park, Bass Lake Park, Downtown Cary Park, Hemlock Bluffs,
  Fred G. Bond Metro Park, Historic Yates Mill, White Deer Park,
  Lake Benson Park, JC Raulston Arboretum.
- `cost` reflects the official admission/hours page; `why` names a tradeoff.
- `image` is an official og:image https URL that returns an image, else `""`.
