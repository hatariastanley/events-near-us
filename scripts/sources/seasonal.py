#!/usr/bin/env python3
"""Seasonal sources: nature preserves, historic sites and park programs.

Adapters for sources with repeatable structured data in the seasonal lane.
Each callable takes no arguments and returns rows in the raw event schema
(title, url, venue, city, event_date, time_hint, time_end, cost, source,
tags, description, image, ages) for dates inside the pipeline window.

The fetch helpers from ``scripts.fetch_events`` are imported inside the
functions so importing this module from tests never pulls in requests/bs4
at import time and never creates an import cycle.
"""

import re
from datetime import date, datetime, timedelta

try:
    from .. import event_utils as eu
except ImportError:  # pragma: no cover - direct script import
    import event_utils as eu

FAMILY_RE = re.compile(
    r"\b(?:kids?|children|child|family|families|toddler|preschool|youth|junior|"
    r"wee\s?ones|egg\s*hunt|easter|bunny|story\s*time|storytime|puppet|craft|"
    r"animals?|farm|nature|hike|bird(?:ing)?|star(?:s|gazing)?|astronomy|"
    r"festival|parade|garden|gardening|science|snake|turtle|owl|bat|explor|"
    r"scavenger|seedling|sapl?ing|plant|tree|pine|maple|lego|train|model\s+rail|"
    r"zoo|petting|goat|lamb|kite|heritage|celebration|dance|drum|new\s+year|"
    r"holi|lantern|tractor|hay|strawberr|pumpkin|holiday|santa|food\s+truck|"
    r"market|fair|earth\s+day|juneteenth|emancipation|black\s+history|"
    r"women'?s\s+history|fossil|grist\s*mill|corn\s+grind|pollinator|wildflower|"
    r"butterfl|frog|insect|bug|honey\s*bee|beekeep|compost|vernal|spring)\b", re.I)
ADULT_RE = re.compile(
    r"\b(?:adults?\s+only|for\s+adults|adult\s+program|lecture|seminar|"
    r"committee|board|meeting|volunteer|workday|trail\s+work|"
    r"master\s+gardener|teacher|educator|credit|ceus?|workshop\s+for\s+"
    r"educators|training|conference|symposium|speed\s+hike|women'?s\s+hike|"
    r"wellness|walking\s+into|bingo|swim\s+lesson|pickleball|yoga|zumba|"
    r"tai\s+chi|strength|cardio|fitness|book\s+club|trivia|chamber|"
    r"lunch\s+and\s+learn|networking|fundraiser\s+gala)\b", re.I)


def _fe():
    try:
        from scripts import fetch_events as fe
    except ImportError:  # pragma: no cover
        from .. import fetch_events as fe
    return fe


def _row(**kw):
    row = {
        "title": "", "url": "", "venue": "", "city": "", "time_hint": "",
        "time_end": "", "cost": "", "source": "", "tags": [], "day_hint": "",
        "date_hint": "", "event_date": "", "description": "", "image": "",
        "ages": "",
    }
    row.update(kw)
    return row


def _clock(dt):
    if not dt or (dt.hour == 0 and dt.minute == 0):
        return ""
    return dt.strftime("%I:%M %p").lstrip("0")


def _hint(d):
    return f"{d.strftime('%b')} {d.day}"


def is_family(text):
    """True when the listing reads like something a family would do."""
    t = text or ""
    if not t.strip():
        return False
    if ADULT_RE.search(t):
        return False
    return bool(FAMILY_RE.search(t))


def _in_window(d, start, end):
    return isinstance(d, date) and start <= d <= end


# ---------------------------------------------------------------------------
# Triangle Land Conservancy (triangleland.org, The Events Calendar REST API)
# ---------------------------------------------------------------------------

TLC_URL = "https://triangleland.org/wp-json/tribe/events/v1/events"


def _tlc_rows(payload, start, end):
    rows = []
    for ev in (payload or {}).get("events", []):
        title = eu.clean_text(ev.get("title", ""))
        if len(title) < 4:
            continue
        desc = eu.clean_description(ev.get("description") or ev.get("excerpt") or "")
        try:
            begins = datetime.fromisoformat(ev.get("start_date") or "")
            ends = datetime.fromisoformat(ev.get("end_date") or "")
        except ValueError:
            continue
        d = begins.date()
        if not _in_window(d, start, end):
            continue
        if not is_family(f"{title} {desc}"):
            continue
        venue = ""
        city = ""
        loc = ev.get("venue") or {}
        if isinstance(loc, dict):
            venue = eu.clean_text(loc.get("venue") or "")
            city = eu.clean_text(loc.get("city") or "")
        if not venue:
            venue = eu.clean_text(ev.get("venue") if isinstance(ev.get("venue"), str) else "")
        city = eu.TOWN_ALIASES.get(eu.norm(city), city) if city else ""
        cost = eu.clean_text(ev.get("cost") or "", 80)
        if not cost and (ev.get("cost_details") or {}).get("values") == ["0"]:
            cost = "Free"
        img = ""
        image = ev.get("image")
        if isinstance(image, dict):
            img = (image.get("url") or "").split("?")[0]
        if img.startswith("http://"):
            img = "https://" + img[len("http://"):]
        cats = [c.get("name", "") for c in (ev.get("categories") or []) if isinstance(c, dict)]
        tags = ["nature", "outdoors"]
        low = " ".join(cats).lower()
        if "bird" in low:
            tags.append("animals")
        if "hike" in low:
            tags.append("hike")
        rows.append(_row(
            title=title,
            url=ev.get("url") or "",
            venue=venue,
            city=city or eu.detect_city({"venue": venue, "title": title}),
            time_hint=_clock(begins),
            time_end=_clock(ends) if ends.date() == d else "",
            cost=cost,
            source="triangleland",
            tags=tags,
            day_hint=d.strftime("%a").lower()[:3],
            date_hint=_hint(d),
            event_date=d.isoformat(),
            description=desc,
            image=img,
            ages=eu.extract_ages(f"{title} {desc}"),
        ))
    return rows


def fetch_triangleland():
    """Free Triangle Land Conservancy hikes, birding and star nights."""
    fe = _fe()
    start, end = fe.get_date_range()
    payload = fe.get_json(TLC_URL, params={
        "per_page": 50,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    })
    if not isinstance(payload, dict) or "events" not in payload:
        raise RuntimeError("triangleland: unexpected payload")
    return _tlc_rows(payload, start, end)


# ---------------------------------------------------------------------------
# NC DNCR Localist API: historic sites and state museums (not state parks,
# which scripts/fetch_events.py already reads)
# ---------------------------------------------------------------------------

DNCR_URL = "https://events.dncr.nc.gov/api/2/events"
SKIP_LOCATION_RE = re.compile(r"state\s+park|state\s+recreation\s+area|natural\s+area|"
                              r"state\s+trail|state\s+forest|preserve", re.I)
DNCR_KEEP_RE = re.compile(
    r"bennett\s+place|mordecai|city\s+of\s+raleigh\s+museum|pope\s+house|"
    r"museum\s+of\s+natural\s+sciences|nature\s+research\s+center|"
    r"north\s+carolina\s+museum\s+of\s+history|state\s+capitol|"
    r"president\s+james\s+k\.?\s+polk|dix\s+park|historic\s+site|"
    r"house\s+in\s+the\s+horseshoe|bentonville|stagville|duke\s+homestead", re.I)
DNCR_CITY = {
    "bennett place state historic site": "Durham",
    "mordecai historic park": "Raleigh",
    "city of raleigh museum": "Raleigh",
    "dr. m.t. pope house museum": "Raleigh",
    "dr. mt pope house museum": "Raleigh",
    "north carolina museum of natural sciences": "Raleigh",
    "nature research center": "Raleigh",
    "dix park": "Raleigh",
    "bentonville battlefield": "Four Oaks",
    "duke homestead state historic site": "Durham",
    "historic stagville site": "Durham",
}


def _dncr_city(location):
    low = eu.norm(location)
    for key, city in DNCR_CITY.items():
        if key in low:
            return city
    return eu.detect_city(location)


def _dncr_rows(payload, start, end):
    rows = []
    for item in (payload or {}).get("events", []):
        e = item.get("event") if isinstance(item, dict) else None
        if not isinstance(e, dict):
            continue
        loc = eu.clean_text(e.get("location_name") or e.get("location") or "")
        if not loc or SKIP_LOCATION_RE.search(loc) or not DNCR_KEEP_RE.search(loc):
            continue
        city = _dncr_city(eu.clean_text(e.get("address") or "") or loc)
        miles = eu.distance_from_home(city)
        if miles is None or miles > 45:
            continue
        title = eu.clean_text(e.get("title", ""))
        if len(title) < 4:
            continue
        desc = eu.clean_description(e.get("description_text") or e.get("description") or "")
        if not is_family(f"{title} {desc}"):
            continue
        cost = eu.clean_text(e.get("ticket_cost") or "", 80)
        if not cost and (e.get("free") or re.search(r"\bfree\b", desc, re.I)):
            cost = "Free"
        url = e.get("localist_url") or e.get("url") or ""
        if url and not url.startswith("http"):
            url = "https://events.dncr.nc.gov" + (url if url.startswith("/") else "/" + url)
        image = e.get("photo_url") or ""
        if image.startswith("http://"):
            image = "https://" + image[len("http://"):]
        if not image.startswith("https://"):
            image = ""
        instances = e.get("event_instances") or []
        seen = set()
        for inst in instances:
            ii = inst.get("event_instance") if isinstance(inst, dict) else {}
            if not isinstance(ii, dict):
                continue
            raw_start = ii.get("start") or ""
            raw_end = ii.get("end") or ""
            try:
                begins = datetime.fromisoformat(raw_start)
            except ValueError:
                continue
            d = begins.date()
            if not _in_window(d, start, end):
                continue
            try:
                ends = datetime.fromisoformat(raw_end) if raw_end else None
            except ValueError:
                ends = None
            key = (d, begins.hour, begins.minute)
            if key in seen:
                continue
            seen.add(key)
            tags = ["history", "museum"]
            if re.search(r"astronom|star|night", title, re.I):
                tags.append("astronomy")
            rows.append(_row(
                title=title,
                url=url,
                venue=loc,
                city=city,
                time_hint=_clock(begins) or "All day",
                time_end=_clock(ends) if ends and ends.date() == d else "",
                cost=cost,
                source="dncr_sites",
                tags=tags,
                day_hint=d.strftime("%a").lower()[:3],
                date_hint=_hint(d),
                event_date=d.isoformat(),
                description=desc,
                image=image,
                ages=eu.extract_ages(f"{title} {desc}"),
            ))
    return rows


def fetch_dncr_sites():
    """Historic-site and state-museum events from the DNCR Localist API."""
    fe = _fe()
    start, end = fe.get_date_range()
    payload = None
    for page in range(1, 7):
        try:
            data = fe.get_json(DNCR_URL, params={"days": 90, "pp": 100, "page": page})
        except Exception:
            if page == 1:
                raise
            break
        if not isinstance(data, dict) or "events" not in data:
            if page == 1:
                raise RuntimeError("dncr_sites: unexpected payload")
            break
        payload = payload or {"events": []}
        payload["events"].extend(data["events"])
        if not (data.get("page") or {}).get("next_page"):
            break
    return _dncr_rows(payload, start, end)


# ---------------------------------------------------------------------------
# Durham Parks & Recreation (CivicPlus calendar, reuses the shared scraper)
# ---------------------------------------------------------------------------

DURHAM_PARKS_BASE = "https://www.dprplaymore.org"


def filter_civic_rows(rows, source, start, end):
    """Keep family-facing rows from a CivicPlus town/parks calendar."""
    out = []
    for e in rows or []:
        title = eu.clean_text(e.get("title", ""))
        desc = eu.clean_description(e.get("description", ""))
        if not is_family(f"{title} {desc}"):
            continue
        try:
            d = date.fromisoformat(e.get("event_date") or "")
        except ValueError:
            continue
        if not _in_window(d, start, end):
            continue
        row = _row(
            title=title,
            url=e.get("url", ""),
            venue=e.get("venue", "") or "",
            city=e.get("city", "") or "",
            time_hint=e.get("time_hint", "") or "",
            time_end=e.get("time_end", "") or "",
            cost=e.get("cost", "") or "",
            source=source,
            tags=[t for t in (e.get("tags") or []) if isinstance(t, str)] + ["parks"],
            day_hint=e.get("day_hint", "") or d.strftime("%a").lower()[:3],
            date_hint=e.get("date_hint", "") or _hint(d),
            event_date=d.isoformat(),
            description=desc,
            image=e.get("image", "") or "",
            ages=eu.extract_ages(f"{title} {desc}") or e.get("ages", "") or "",
        )
        out.append(row)
    return out


def fetch_durham_parks():
    """Family programs from the Durham Parks & Recreation calendar."""
    fe = _fe()
    start, end = fe.get_date_range()
    rows = fe.scrape_civicplus("durhamparks", DURHAM_PARKS_BASE, "Durham")
    return filter_civic_rows(rows, "durhamparks", start, end)


SOURCES = {
    "triangleland": fetch_triangleland,
    "dncr_sites": fetch_dncr_sites,
    "durhamparks": fetch_durham_parks,
}
