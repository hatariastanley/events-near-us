#!/usr/bin/env python3
"""Fetch raw event listings from Triangle-area sources -> data/raw_events.json.

Best-effort, tolerant scraping: one broken source never kills the run.
Respects robots.txt and per-domain rate limits, and caps detail-page fetches.
The curator (scripts/curate.py) cleans, dedupes, ranks, and merges curated
overrides.

Usage:  python scripts/fetch_events.py [--days N]
Deps:   pip install -r requirements.txt
"""

import argparse
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

if __name__ == "__main__":
    sys.modules.setdefault("fetch_events", sys.modules[__name__])

if __package__:
    from .clean_listings import clean_listings, is_noise
    from .event_utils import (
        ET, base_title, clean_description, clean_text, detect_city, extract_ages,
        norm, normalize_ages, parse_ical, parse_ical_dt, resolve_dates, today_et,
        upcoming_weekend,
    )
    from .sources import load_lane_sources
else:
    from clean_listings import clean_listings, is_noise
    from event_utils import (
        ET, base_title, clean_description, clean_text, detect_city, extract_ages,
        norm, normalize_ages, parse_ical, parse_ical_dt, resolve_dates, today_et,
        upcoming_weekend,
    )
    from sources import load_lane_sources

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("Missing deps — run: pip install -r requirements.txt")

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw_events.json"
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT = 20
MAX_CONCURRENT_SOURCES = 8
PARTIAL_SOURCES = set()
SKIPPED_SOURCES = {
    "fun4raleighkids": "robots.txt disallows /calendar/",
}

FETCH_DAYS = 90
CARRY_FORWARD_MAX_DAYS = 14
ZERO_RESULT_PREVIOUS_MIN = 3
DEFAULT_DELAY = 0.35
DOMAIN_DELAYS = {
    "events.dncr.nc.gov": 1.0,
    "durhamcountylibrary.libcal.com": 10.0,
    "raleighlittletheatre.org": 10.0,
}
DETAIL_CAPS = {
    "raleighparent": 120,
    "wakegov": 60,
    "civicplus": 100,
    "chapelhilllib": 20,
    "dixpark": 15,
    "dpac": 15,
    "carypark": 25,
    "naturalsciences": 10,
    "tec": 80,
}
_detail_used = {}
_DETAIL_LOCK = threading.Lock()
_HOST_LOCKS = {}
_HOST_LOCKS_GUARD = threading.Lock()


def _host_lock(url):
    host = urlparse(url).netloc.lower()
    with _HOST_LOCKS_GUARD:
        lock = _HOST_LOCKS.get(host)
        if lock is None:
            lock = threading.RLock()
            _HOST_LOCKS[host] = lock
        return lock


def get_date_range(today=None):
    """Return (start_date, end_date) based on FETCH_DAYS."""
    today = today or today_et()
    fri, sun = upcoming_weekend(today)
    if FETCH_DAYS <= 3:
        return fri, sun
    start = min(today, fri)
    return start, today + timedelta(days=FETCH_DAYS)


def _date_hint(d):
    return f"{d.strftime('%b')} {d.day}"


def _day_in_range(d, start, end):
    if isinstance(d, datetime):
        d = d.date()
    return start <= d <= end


def _time_key(value):
    m = re.search(r"(\d{1,2}):(\d{2})\s*([AP]M)", (value or "").upper())
    if not m:
        return ""
    hour = int(m.group(1)) % 12
    if m.group(3) == "PM":
        hour += 12
    return f"{hour:02d}:{m.group(2)}"


def _time_minutes(value):
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([AP]M)", (value or "").upper())
    if not m:
        return None
    hour = int(m.group(1)) % 12
    if m.group(3) == "PM":
        hour += 12
    return hour * 60 + int(m.group(2) or 0)


def _fmt_clock(hour, minute, ampm):
    h = int(hour) % 12
    if h == 0:
        h = 12
    return f"{h}:{minute or '00'} {str(ampm).upper()}"


def _https_url(value, base=""):
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        value = "https:" + value
    elif base and value.startswith("/"):
        value = urljoin(base, value)
    if value.startswith("http://"):
        value = "https://" + value[len("http://"):]
    return value if value.startswith("https://") else ""


def _detail_budget(source_key):
    cap = DETAIL_CAPS.get(source_key, 0)
    with _DETAIL_LOCK:
        used = _detail_used.get(source_key, 0)
        if used >= cap:
            return False
        _detail_used[source_key] = used + 1
        return True


def _dedupe_raw(events):
    seen, out = set(), []
    for e in events:
        key = (e.get("source"), e.get("url") or "", e.get("event_date") or "",
               _time_key(e.get("time_hint", "")), norm(e.get("title", "")),
               norm(e.get("venue", "")))
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def _cache_key(e):
    return (base_title(e.get("title", "")), norm(e.get("venue", "")))


def _apply_cached(e, cache):
    key = _cache_key(e)
    if key not in cache:
        return False
    for field in ("description", "image", "ages", "cost"):
        if cache[key].get(field) and not e.get(field):
            e[field] = cache[key][field]
    return True


def _store_cache(e, cache):
    cache[_cache_key(e)] = {f: e.get(f, "") for f in ("description", "image", "ages", "cost")}


SKIP_DETAIL_RE = re.compile(
    r"\b(?:bootcamp|power\s+circuit|yoga|zumba|tai\s+chi|stretch|dancefit|"
    r"sculpt|sound\s+bath|breathwork|meditation|mah\s*jongg?|mahjong|senior|"
    r"fitness|chair|pickleball|volleyball|adult|english\s+conversation|esl|"
    r"book\s+club|trivia|bingo)\b", re.I)
KID_TITLE_RE = re.compile(r"\b(?:kids?|children|toddler|preschool|family|youth)\b", re.I)


def _skip_detail(e):
    tags = " ".join(e.get("tags", [])).lower()
    if "fitness calendar" in tags or "senior programming" in tags:
        return True
    title = e.get("title", "")
    if KID_TITLE_RE.search(title):
        return False
    return bool(SKIP_DETAIL_RE.search(title))


class _Robots:
    def __init__(self):
        self.cache = {}

    def allowed(self, url):
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        with _host_lock(url):
            if origin not in self.cache:
                rp = None
                try:
                    r = requests.get(origin + "/robots.txt", headers=UA, timeout=10)
                    if r.status_code == 200:
                        rp = RobotFileParser()
                        rp.parse(r.text.splitlines())
                except Exception:
                    rp = None
                self.cache[origin] = rp
            rp = self.cache[origin]
        if rp is None:
            return True
        return rp.can_fetch(UA["User-Agent"], url)


_ROBOTS = _Robots()
_LAST_HIT = {}


def _rate_limit(url):
    host = urlparse(url).netloc.lower()
    delay = DOMAIN_DELAYS.get(host, DEFAULT_DELAY)
    last = _LAST_HIT.get(host)
    now = time.monotonic()
    if last is not None and now - last < delay:
        time.sleep(delay - (now - last))
    _LAST_HIT[host] = time.monotonic()


def _request(url, params=None, headers=None, timeout=TIMEOUT):
    with _host_lock(url):
        if not _ROBOTS.allowed(url):
            raise RuntimeError(f"robots.txt disallows {url}")
        last_exc = None
        for attempt in range(3):
            _rate_limit(url)
            try:
                r = requests.get(url, params=params, headers=headers or UA, timeout=timeout)
                if r.status_code in (406, 429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                r.raise_for_status()
                if "Browser Isolation" in r.text or "Zscaler" in r.text[:5000]:
                    raise RuntimeError("blocked by proxy browser isolation")
                return r
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError(f"request failed: {url}")


def get(url):
    return BeautifulSoup(_request(url).content, "html.parser")


def get_json(url, params=None, headers=None, timeout=TIMEOUT):
    return _request(url, params=params, headers=headers, timeout=timeout).json()


def _extract_jsonld_events(soup):
    out = []
    for sc in soup.select('script[type="application/ld+json"]'):
        raw = sc.string or sc.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for item in items:
            if isinstance(item, dict) and item.get("@type") in ("Event", ["Event"]):
                out.append(item)
    return out


def _meta(soup, *selectors):
    for sel in selectors:
        el = soup.select_one(sel)
        if el and el.get("content"):
            return el.get("content").strip()
    return ""


# ============================================================================
# Source scrapers
# ============================================================================

RP_HEAD = re.compile(
    r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+([A-Z][a-z]{2}\s+\d{1,2}),\s+"
    r"(?:(\d{1,2}:\d{2}\s*[AP]M)(?:\s*-\s*(\d{1,2}:\d{2}\s*[AP]M))?\s+)?(.*)$")
DAY_MAP = {"mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu",
           "fri": "fri", "sat": "sat", "sun": "sun"}
RP_CATEGORIES = [
    "Annual Events", "Family", "Featured", "Festival", "Holiday",
    "Nature & Outdoor", "New Year", "Free", "Sports", "Arts", "Music",
    "Theater", "Movies", "Storytime", "Educational", "Community",
]


def scrape_raleighparent():
    """Events calendar with date-prefixed links; detail pages add copy/images."""
    events = []
    start_date, end_date = get_date_range()
    soup = get("https://raleighparent.com/events/")
    for a in soup.select("a.event-list-item, a[href*='event']"):
        blob = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        m = RP_HEAD.match(blob)
        if not m:
            continue
        wday, date_hint, start, end, rest = m.groups()
        body, _, tail = rest.partition(" mi away")
        body = re.sub(r"\s*See details\s*→?\s*$", "", body).strip()
        body = re.sub(r"[\s,]*\d+(\.\d+)?[\s,]*$", "", body).strip()
        title, sep, venue = body.rpartition(" at ")
        if not sep or len(title) < 4:
            title, venue = body, ""
        cost = ""
        for seg in re.split(r"[•�]", tail):
            seg = seg.strip(" -")
            if re.match(r"(?i)(free|\$)", seg):
                cost = seg
                break
        if len(title) < 5:
            continue
        resolved = resolve_dates(date_hint, start_date, end_date)
        if not resolved:
            continue
        img = a.select_one("img")
        image = _https_url(img.get("src") if img else "", "https://raleighparent.com")
        tags = ["family"] + [c for c in RP_CATEGORIES if c.lower() in blob.lower()]
        events.append({
            "title": title,
            "url": urljoin("https://raleighparent.com", a.get("href", "")),
            "venue": venue.strip(),
            "time_hint": start or "",
            "time_end": end or "",
            "cost": cost,
            "source": "raleighparent",
            "tags": sorted(set(tags)),
            "day_hint": DAY_MAP[wday.lower()],
            "date_hint": date_hint,
            "event_date": resolved[0].isoformat(),
            "image": image,
            "description": "",
            "ages": "",
        })

    # Detail pages: prioritize the soonest events, cache by show/venue, cap fetches.
    events = _dedupe_raw(events)
    events.sort(key=lambda e: e.get("event_date", "9999"))
    cache = {}
    for e in events:
        if _apply_cached(e, cache):
            continue
        if not _detail_budget("raleighparent"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        desc = _meta(s, 'meta[name="description"]', 'meta[property="og:description"]')
        if desc:
            e["description"] = clean_description(desc)
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img:
            e["image"] = _https_url(img, "https://raleighparent.com") or e.get("image", "")
        txt = s.get_text(" ", strip=True)
        pm = re.search(r"\bPrice\s+(.+?)\s+(?:Description|Admission|Website|Directions|Call|Contact)\b", txt)
        if pm and not e.get("cost"):
            e["cost"] = clean_text(pm.group(1), 80)
        cm = re.search(r"\bCategory\s+(.+?)\s+(?:Location|Address|Price|Description)\b", txt)
        if cm:
            cats = clean_text(cm.group(1), 120)
            for c in RP_CATEGORIES:
                if c.lower() in cats.lower() and c.lower() not in {t.lower() for t in e["tags"]}:
                    e["tags"].append(c)
        ages = extract_ages(" ".join([e["title"], e.get("description", ""), " ".join(e["tags"])]))
        if ages:
            e["ages"] = ages
        _store_cache(e, cache)
    return events


def scrape_wakegov(pages=8):
    """wake.gov/events — Drupal responsive-grid cards + detail descriptions."""
    events = []
    start_date, end_date = get_date_range()
    for pg in range(pages):
        try:
            soup = get(f"https://www.wake.gov/events?page={pg}")
        except Exception:
            if pg == 0:
                raise
            PARTIAL_SOURCES.add("wakegov")
            break
        grid = soup.select_one(".views-view-responsive-grid")
        if not grid:
            if pg == 0:
                raise RuntimeError("wakegov first page parse failed")
            break
        cells = grid.find_all(True, recursive=False)
        if not cells:
            if pg == 0:
                raise RuntimeError("wakegov first page parse failed")
            break
        for cell in cells:
            card = cell.select_one(".event--card") or cell
            h2a = card.select_one("h2 a")
            if not h2a:
                continue
            title = h2a.get_text(" ", strip=True)
            if title.lower().startswith(("canceled:", "cancelled:")):
                continue
            url = urljoin("https://www.wake.gov", h2a.get("href", ""))
            dt_el = card.select_one(".date-time")
            dt_text = dt_el.get_text(" ", strip=True) if dt_el else ""
            dm = re.search(r"(\w+day),?\s+(\w+)\s+(\d{1,2}),\s+(\d{4})", dt_text)
            tm = re.search(r"(\d{1,2}:\d{2}\s*[ap]m)(?:\s*-\s*(\d{1,2}:\d{2}\s*[ap]m))?", dt_text, re.I)
            if not dm:
                continue
            mon = {"january": 1, "february": 2, "march": 3, "april": 4,
                   "may": 5, "june": 6, "july": 7, "august": 8,
                   "september": 9, "october": 10, "november": 11,
                   "december": 12}.get(dm.group(2).lower())
            if not mon:
                continue
            try:
                event_date = date(int(dm.group(4)), mon, int(dm.group(3)))
            except ValueError:
                continue
            if not _day_in_range(event_date, start_date, end_date):
                continue
            loc_el = card.select_one(".eventbrite-card-location")
            venue = loc_el.get_text(" ", strip=True) if loc_el else ""
            venue = re.sub(r"\s+", " ", venue).strip()
            img = card.select_one("img")
            image = _https_url(img.get("src") if img else "")
            tail = card.get_text(" ", strip=True)
            tail = tail.replace(title, "", 1).replace(dt_text, "").strip()
            tags = []
            for label in ("Libraries", "Parks", "Kids & Families", "Arts", "Nature",
                          "Sports", "Community", "Family", "Teens", "Adults"):
                if label.lower() in tail.lower():
                    tags.append(label)
            events.append({
                "title": title, "url": url,
                "venue": venue, "time_hint": tm.group(1) if tm else "",
                "time_end": tm.group(2) if tm and tm.group(2) else "",
                "cost": "", "source": "wakegov",
                "tags": tags or (["Libraries"] if "library" in venue.lower() else []),
                "day_hint": event_date.strftime("%a").lower()[:3],
                "date_hint": _date_hint(event_date),
                "event_date": event_date.isoformat(),
                "image": image, "description": "", "ages": "",
            })

    events = _dedupe_raw(events)
    events.sort(key=lambda e: e.get("event_date", "9999"))
    cache = {}
    for e in events:
        if _apply_cached(e, cache):
            continue
        if not _detail_budget("wakegov"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        desc_el = (s.select_one(".event--description-items__description")
                   or s.select_one(".event__description")
                   or s.select_one(".event--description-items"))
        if desc_el:
            desc = clean_text(desc_el.get_text(" ", strip=True))
            if desc and not desc.lower().startswith("about this event"):
                e["description"] = clean_description(desc)
        aud_el = s.select_one(".event--description-items__audience")
        if aud_el:
            ages = normalize_ages(aud_el.get_text(" ", strip=True))
            if ages:
                e["ages"] = ages
        if not e.get("ages"):
            ages = extract_ages(" ".join([e["title"], e.get("description", "")]))
            if ages:
                e["ages"] = ages
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img:
            e["image"] = _https_url(img) or e.get("image", "")
        _store_cache(e, cache)
    return events


def scrape_raleigh_api():
    """City of Raleigh JSON API — returns all events, filter by date range."""
    events = []
    start_date, end_date = get_date_range()
    data = get_json("https://raleighnc.gov/api/events")
    if not isinstance(data, list):
        raise RuntimeError("raleighnc API returned non-list payload")
    for e in data:
        title = e.get("title", "")
        if len(title) < 5:
            continue
        start_str = e.get("start", "")
        if not start_str:
            continue
        try:
            dt = datetime.fromisoformat(start_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(ET)
        except Exception:
            continue
        end_str = e.get("end", "")
        dt_end = None
        if end_str:
            try:
                dt_end = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                if dt_end.tzinfo is None:
                    dt_end = dt_end.replace(tzinfo=timezone.utc)
                dt_end = dt_end.astimezone(ET)
            except Exception:
                dt_end = None
        event_date = dt.date()
        if not _day_in_range(event_date, start_date, end_date):
            continue
        events.append({
            "title": title,
            "url": e.get("url", ""),
            "venue": "",
            "city": "Raleigh",
            "time_hint": dt.strftime("%I:%M %p").lstrip("0") if (dt.hour or dt.minute) else "",
            "time_end": dt_end.strftime("%I:%M %p").lstrip("0") if dt_end and (dt_end.hour or dt_end.minute) else "",
            "cost": "",
            "source": "raleighnc",
            "tags": ["city"],
            "day_hint": event_date.strftime("%a").lower()[:3],
            "date_hint": _date_hint(event_date),
            "event_date": event_date.isoformat(),
            "image": "", "description": "", "ages": "",
        })
    return events


def scrape_civicplus(source_name, base, city, months_ahead=3):
    """CivicPlus calendar. Combines list view with month grids for extended ranges."""
    events = []
    seen_keys = {}
    start_date, end_date = get_date_range()

    def add_event(title, url, venue, time_hint, time_end, tags, day_hint, date_hint, event_date):
        item = {
            "title": title,
            "url": url,
            "venue": venue,
            "time_hint": time_hint,
            "time_end": time_end,
            "cost": "",
            "source": source_name,
            "city": city,
            "tags": tags,
            "day_hint": day_hint,
            "date_hint": date_hint,
            "event_date": event_date,
            "image": "", "description": "", "ages": "",
        }
        key = (re.sub(r"\s+", " ", title.lower()).strip(), event_date or "", _time_key(time_hint))
        if key in seen_keys:
            idx = seen_keys[key]
            old = events[idx]
            generic_venues = {"", "event location"}
            new_venue = (venue or "").strip().lower()
            old_venue = (old.get("venue") or "").strip().lower()
            if (new_venue not in generic_venues and old_venue in generic_venues) or (time_end and not old.get("time_end")):
                events[idx] = item
            return
        seen_keys[key] = len(events)
        events.append(item)

    list_failed = False
    try:
        soup = get(f"{base}/calendar.aspx?view=list")
        items = soup.select(".calendars .calendar ol li")
    except Exception:
        list_failed = True
        items = []
    for li in items:
        nm = li.select_one('[itemprop="name"]')
        st = li.select_one('[itemprop="startDate"]')
        a = li.select_one("h3 a[href]")
        if not (nm and st and a):
            continue
        title = nm.get_text(" ", strip=True)
        if len(title) < 5:
            continue
        try:
            dt = datetime.fromisoformat(st.get_text(strip=True))
            event_date = dt.date()
        except Exception:
            continue
        if not _day_in_range(event_date, start_date, end_date):
            continue
        loc = li.select_one('span[itemprop="location"] [itemprop="name"]')
        group = li.find_parent(class_="calendar")
        gtitle = group.select_one("h2.title").get_text(strip=True) if group and group.select_one("h2.title") else ""
        add_event(
            title, urljoin(base, a["href"]),
            loc.get_text(" ", strip=True) if loc else "",
            dt.strftime("%I:%M %p").lstrip("0"), "",
            [gtitle] if gtitle else [],
            dt.strftime("%a").lower()[:3], _date_hint(dt.date()), event_date.isoformat(),
        )

    months_to_fetch = set()
    current = start_date.replace(day=1)
    while current <= end_date:
        months_to_fetch.add((current.month, current.year))
        next_month = current.month % 12 + 1
        next_year = current.year + (1 if current.month == 12 else 0)
        current = current.replace(year=next_year, month=next_month)

    failed_months = 0
    for month, year in sorted(months_to_fetch):
        try:
            soup = get(f"{base}/calendar.aspx?month={month}&year={year}")
        except Exception:
            failed_months += 1
            continue
        for tip in soup.select('div[name="showDetailsBox"]'):
            a = tip.find("a", href=re.compile(r"EID=\d+"))
            q = {}
            if a:
                for part in a["href"].split("?", 1)[-1].split("&"):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        q[k] = v
            try:
                ev = date(int(q["year"]), int(q["month"]), int(q["day"]))
            except Exception:
                continue
            if not _day_in_range(ev, start_date, end_date):
                continue
            h3 = tip.find("h3")
            title = h3.get_text(" ", strip=True) if h3 else ""
            title = re.sub(r"^\d{1,2}:\d{2}\s*[AP]M\s*", "", title).rstrip(":").strip()
            if len(title) < 5:
                continue
            dts, dds = tip.find_all("dt"), tip.find_all("dd")
            meta = {dt.get_text(strip=True).rstrip(":"): dd.get_text(" ", strip=True)
                    for dt, dd in zip(dts, dds)}
            when = meta.get("When", "")
            tm = re.match(r"(\d{1,2}:\d{2}\s*[AP]M)", when)
            te = re.search(r"-\s*(\d{1,2}:\d{2}\s*[AP]M)", when)
            cat = ""
            prev = tip.find_previous("a")
            if prev:
                vh = prev.find(class_="visuallyHidden")
                if vh:
                    cat = vh.get_text(strip=True).replace("Category:", "").strip()
            add_event(
                title, urljoin(base, a["href"]) if a else base + "/calendar.aspx",
                meta.get("Location", ""),
                tm.group(1) if tm else "", te.group(1) if te else "",
                [cat] if cat else [],
                ev.strftime("%a").lower()[:3], _date_hint(ev), ev.isoformat(),
            )

    if list_failed:
        PARTIAL_SOURCES.add(source_name)
    if failed_months and (events or failed_months < len(months_to_fetch)):
        PARTIAL_SOURCES.add(source_name)
    if not events and (list_failed or (months_to_fetch and failed_months == len(months_to_fetch))):
        raise RuntimeError("calendar list and months failed")

    events = _dedupe_raw(events)
    events.sort(key=lambda e: e.get("event_date", "9999"))
    cache = {}
    for e in events:
        if _apply_cached(e, cache):
            continue
        if _skip_detail(e):
            continue
        if not _detail_budget("civicplus"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        header_txt = " ".join(
            el.parent.get_text(" ", strip=True)
            for el in s.select(".specificDetailHeader")
            if "Time:" in el.get_text(" ", strip=True))
        if not header_txt:
            header_txt = s.get_text(" ", strip=True)
        tm = re.search(r"Time:\s*(\d{1,2}:\d{2}\s*[AP]M)\s*[-–—]\s*(\d{1,2}:\d{2}\s*[AP]M)", header_txt)
        if tm:
            if not e.get("time_hint"):
                e["time_hint"] = tm.group(1)
            if not e.get("time_end"):
                e["time_end"] = tm.group(2)
        desc_el = s.select_one('[itemprop="description"]')
        desc = clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
        if not desc:
            desc = _meta(s, 'meta[property="og:description"]', 'meta[name="description"]')
        if desc:
            e["description"] = clean_description(desc)
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img:
            e["image"] = _https_url(img) or e.get("image", "")
        ages = extract_ages(" ".join([e["title"], e.get("description", "")]))
        if ages:
            e["ages"] = ages
        _store_cache(e, cache)
    return events


def scrape_tec(source_name, base, per_page=50):
    """WordPress 'The Events Calendar' REST API — structured copy/images/cost."""
    start_date, end_date = get_date_range()
    raw_events = []
    page = 1
    total_pages = None
    first_exc = None
    while True:
        try:
            r = _request(
                f"{base}/wp-json/tribe/events/v1/events",
                params={"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                        "per_page": per_page, "status": "publish", "page": page},
            )
            payload = r.json()
            if not isinstance(payload, dict) or "events" not in payload:
                raise RuntimeError("TEC response missing events")
            batch = payload.get("events", [])
        except Exception as exc:
            if first_exc is None:
                first_exc = exc
            if raw_events:
                PARTIAL_SOURCES.add(source_name)
            break
        raw_events.extend(batch)
        try:
            header_pages = r.headers.get("X-WP-TotalPages")
            if header_pages:
                total_pages = int(header_pages)
        except (TypeError, ValueError):
            pass
        if len(batch) < per_page or (total_pages is not None and page >= total_pages) or page >= 10:
            break
        page += 1
    if not raw_events and first_exc is not None:
        raise first_exc

    defaults = {
        "marbles": ("Marbles Kids Museum", "Raleigh"),
        "morehead": ("Morehead Planetarium & Science Center", "Chapel Hill"),
        "dukegardens": ("Sarah P. Duke Gardens", "Durham"),
        "ncartmuseum": ("North Carolina Museum of Art", "Raleigh"),
    }
    default_venue, default_city = defaults.get(source_name, ("", ""))
    events = []
    for e in raw_events:
        start = e.get("start_date", "")
        end_str = e.get("end_date", "")
        day_hint = date_hint = time_hint = time_end = ""
        event_date = None
        try:
            dt = datetime.fromisoformat(start.replace(" ", "T"))
            event_date = dt.date()
            day_hint = dt.strftime("%a").lower()[:3]
            date_hint = _date_hint(dt.date())
            time_hint = dt.strftime("%I:%M %p").lstrip("0") if (dt.hour or dt.minute) else ""
        except Exception:
            pass
        try:
            dt_end = datetime.fromisoformat(end_str.replace(" ", "T"))
            time_end = dt_end.strftime("%I:%M %p").lstrip("0") if (dt_end.hour or dt_end.minute) else ""
        except Exception:
            pass
        if not event_date or not _day_in_range(event_date, start_date, end_date):
            continue
        venue = e.get("venue") or {}
        cost = e.get("cost", "") or ""
        if isinstance(cost, list):
            cost = " ".join(str(c) for c in cost if c)
        cats = [clean_text(c.get("name", "")) for c in e.get("categories", []) if isinstance(c, dict)]
        tags = [c for c in cats if c]
        for t in e.get("tags", []) or []:
            if isinstance(t, dict) and t.get("name"):
                tags.append(clean_text(t["name"]))
        tags = sorted(set(tags))
        image = ""
        img = e.get("image")
        if isinstance(img, dict):
            image = _https_url(img.get("url", ""))
        elif isinstance(img, str):
            image = _https_url(img)
        desc = clean_description(e.get("description") or e.get("excerpt") or "")
        if source_name == "ncartmuseum":
            desc = re.sub(r"^/\s*Events\s*/\s*Overview\s*", "", desc)
            desc = re.sub(r"^.*?\bShare:\s*", "", desc).strip()
            if len(desc) < 20:
                desc = ""
        ages = ""
        joined = " ".join(tags)
        if "kids & families" in joined.lower() or "family" in joined.lower():
            ages = "All ages"
        elif "kids" in joined.lower() or "children" in joined.lower():
            ages = "Kids"
        elif "teens" in joined.lower():
            ages = "Teens"
        elif "adults" in joined.lower():
            ages = "Adults"
        if not ages:
            ages = extract_ages(" ".join([e.get("title", ""), desc]))
        events.append({
            "title": BeautifulSoup(e.get("title", ""), "html.parser").get_text(),
            "url": e.get("url", ""),
            "venue": (venue.get("venue", "") if isinstance(venue, dict) else "") or default_venue,
            "city": (venue.get("city", "") if isinstance(venue, dict) else "") or default_city,
            "time_hint": time_hint, "time_end": time_end, "cost": str(cost),
            "source": source_name,
            "tags": tags,
            "day_hint": day_hint, "date_hint": date_hint,
            "event_date": event_date.isoformat(),
            "description": desc, "image": image, "ages": ages,
        })

    # Detail-page fallback for events whose API record has no description.
    events = _dedupe_raw(events)
    cache = {}
    for e in events:
        needs_time = (source_name == "marbles"
                      and "school" in e.get("title", "").lower()
                      and "camp" in e.get("title", "").lower())
        if e.get("description") and not needs_time:
            _store_cache(e, cache)
            continue
        if not needs_time and _apply_cached(e, cache):
            continue
        if not e.get("url") or not _detail_budget("tec"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        if needs_time:
            txt = s.get_text(" ", strip=True)
            tm = re.search(
                r"Ages?\s+\d+\s*[-–—]\s*\d+\s*"
                r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*[-–—]\s*"
                r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", txt, re.I)
            if tm:
                e["time_hint"] = _fmt_clock(tm.group(1), tm.group(2), tm.group(3))
                e["time_end"] = _fmt_clock(tm.group(4), tm.group(5), tm.group(6))
        desc = _meta(s, 'meta[name="description"]', 'meta[property="og:description"]')
        if source_name == "ncartmuseum":
            content = s.select_one(".entry-content")
            if content:
                txt = content.get_text(" ", strip=True)
                idx = txt.find("Overview")
                if idx != -1:
                    rest = txt[idx + len("Overview"):].strip()
                    rest = re.sub(r"^.*?\b(?:General Admission|Admission)\b", "", rest, count=1)
                    rest = re.sub(r"^\s*Free\b", "", rest, count=1)
                    rest = re.sub(
                        r"^(?:\s*(?:Members?|Students?|Seniors?|Children?|Child|Adult|Military|"
                        r"Fellow-level members and above)\b[^A-Za-z]*\$?\d*(?:\.\d+)?)+",
                        "", rest)
                    rest = re.sub(r"^\s*(?:Share:)?\s*", "", rest)
                    rest = re.split(r"\b(?:Add to Google Calendar|Share:|Related Pages)\b", rest)[0].strip()
                    if len(rest) >= 20:
                        desc = rest
        if not desc:
            paras = []
            for para in s.select("main p"):
                t = clean_text(para.get_text(" ", strip=True))
                if len(t) < 30:
                    continue
                if re.match(r"^(?:register|fee\b|add to calendar|share\b|tickets?\b|buy tickets?|"
                            r"members?\b|become a member|sign up|related pages|plan your visit|"
                            r"our hours|hours\b|location\b|contact\b)", t, re.I):
                    continue
                paras.append(t)
                if len(paras) >= 3:
                    break
            if paras:
                desc = " ".join(paras)
        if desc and not e.get("description"):
            e["description"] = clean_description(desc)
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img and not e.get("image"):
            e["image"] = _https_url(img)
        _store_cache(e, cache)
    return events


def scrape_naturalsciences():
    """NC Museum of Natural Sciences events page + detail pages."""
    events = []
    start_date, end_date = get_date_range()
    soup = get("https://naturalsciences.org/events/")
    seen = set()
    links = []
    for a in soup.select('a[href*="/calendar/event/"]'):
        href = urljoin("https://naturalsciences.org", a.get("href", ""))
        title = re.sub(r"\s*\(opens in new tab\)\s*$", "", a.get_text(" ", strip=True), flags=re.I)
        if not title or len(title) < 4 or href in seen:
            continue
        seen.add(href)
        links.append((title, href))

    cache = {}
    for title, href in links:
        if not _detail_budget("naturalsciences"):
            break
        try:
            s = get(href)
        except Exception:
            continue
        txt = s.get_text(" ", strip=True)
        desc = _meta(s, 'meta[name="description"]', 'meta[property="og:description"]')
        if not desc:
            paras = []
            for para in s.select("main p"):
                t = clean_text(para.get_text(" ", strip=True))
                if len(t) < 30:
                    continue
                if re.match(r"^(?:you are viewing|register|fee\b|add to calendar|share\b|"
                            r"tickets?\b|buy tickets?|members?\b|become a member|sign up|"
                            r"related pages|plan your visit|our hours|hours\b|location\b|contact\b)",
                            t, re.I):
                    continue
                paras.append(t)
                if len(paras) >= 3:
                    break
            if paras:
                desc = " ".join(paras)
        info_items = [clean_text(el.get_text(" ", strip=True)) for el in s.select(".info-content-item")]
        dm = None
        tm = None
        for item in info_items:
            if not dm:
                dm = re.search(r"(\w+day),?\s+(\w+)\s+(\d{1,2}),\s+(\d{4})", item)
            if not tm:
                tm = re.search(r"(\d{1,2}:\d{2}\s*[ap]m)(?:\s*-\s*(\d{1,2}:\d{2}\s*[ap]m))?", item, re.I)
        if not dm:
            dm = re.search(r"(\w+day),?\s+(\w+)\s+(\d{1,2}),\s+(\d{4})", txt)
        if not tm:
            tm = re.search(r"(\d{1,2}:\d{2}\s*[ap]m)(?:\s*-\s*(\d{1,2}:\d{2}\s*[ap]m))?", txt, re.I)
        if not dm:
            continue
        mon = {"january": 1, "february": 2, "march": 3, "april": 4,
               "may": 5, "june": 6, "july": 7, "august": 8,
               "september": 9, "october": 10, "november": 11,
               "december": 12}.get(dm.group(2).lower())
        if not mon:
            continue
        try:
            event_date = date(int(dm.group(4)), mon, int(dm.group(3)))
        except ValueError:
            continue
        if not _day_in_range(event_date, start_date, end_date):
            continue
        h1 = s.select_one("h1")
        title2 = h1.get_text(" ", strip=True) if h1 else title
        loc = ""
        if "Downtown Raleigh" in txt:
            loc = "Downtown Raleigh"
        else:
            lm = re.search(r"(Prairie Ridge|Whiteville|Greenville|Contentnea Creek)", txt)
            if lm:
                loc = lm.group(1)
        image = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        events.append({
            "title": title2,
            "url": href,
            "venue": "NC Museum of Natural Sciences" if loc == "Downtown Raleigh" else loc,
            "city": "Raleigh" if loc == "Downtown Raleigh" else detect_city(loc),
            "time_hint": tm.group(1) if tm else "",
            "time_end": tm.group(2) if tm and tm.group(2) else "",
            "cost": "",
            "source": "naturalsciences",
            "tags": ["museum", "science"],
            "day_hint": event_date.strftime("%a").lower()[:3],
            "date_hint": _date_hint(event_date),
            "event_date": event_date.isoformat(),
            "description": clean_description(desc),
            "image": _https_url(image),
            "ages": extract_ages(" ".join([title2, desc or ""])),
        })
    return events


NEARBY_PARKS = (
    "william b. umstead", "falls lake", "jordan lake", "raven rock",
    "eno river", "occneeechee", "harris lake", "haw river",
    "carvers creek", "weymouth woods", "singletary lake",
)


def scrape_ncparks():
    """NC State Parks events via the public DNCR Localist API."""
    events = []
    start_date, end_date = get_date_range()
    for page in range(1, 7):
        try:
            data = get_json("https://events.dncr.nc.gov/api/2/events",
                            params={"days": 90, "pp": 100, "page": page})
        except Exception:
            if page == 1:
                raise
            PARTIAL_SOURCES.add("ncparks")
            break
        if not isinstance(data, dict) or "events" not in data:
            if page == 1:
                raise RuntimeError("ncparks first page parse failed")
            PARTIAL_SOURCES.add("ncparks")
            break
        for item in data.get("events", []):
            e = item.get("event", {})
            loc = e.get("location_name") or ""
            if not any(p in loc.lower() for p in NEARBY_PARKS):
                continue
            title = clean_text(e.get("title", ""))
            if len(title) < 4:
                continue
            desc = clean_description(e.get("description_text") or e.get("description") or "")
            cost = ""
            if e.get("ticket_cost"):
                cost = clean_text(e["ticket_cost"], 80)
            elif e.get("free") or re.search(r"\bfree\b", desc, re.I):
                cost = "Free"
            image = _https_url(e.get("photo_url") or "")
            url = e.get("localist_url") or e.get("url") or ""
            address = e.get("address") or ""
            city = detect_city(address) or detect_city(loc)
            instances = e.get("event_instances") or []
            dates = []
            for inst in instances:
                ii = inst.get("event_instance", {}) if isinstance(inst, dict) else {}
                st = ii.get("start") or ""
                en = ii.get("end") or ""
                try:
                    dt = datetime.fromisoformat(st)
                    dt_end = datetime.fromisoformat(en) if en else None
                except Exception:
                    continue
                if not _day_in_range(dt.date(), start_date, end_date):
                    continue
                dates.append((dt, dt_end))
            if not dates and e.get("first_date"):
                try:
                    d0 = date.fromisoformat(e["first_date"])
                    if _day_in_range(d0, start_date, end_date):
                        dates.append((datetime(d0.year, d0.month, d0.day), None))
                except ValueError:
                    pass
            for dt, dt_end in dates:
                events.append({
                    "title": title,
                    "url": url,
                    "venue": loc,
                    "city": city,
                    "time_hint": dt.strftime("%I:%M %p").lstrip("0") if (dt.hour or dt.minute) else "All day",
                    "time_end": dt_end.strftime("%I:%M %p").lstrip("0") if dt_end and (dt_end.hour or dt_end.minute) else "",
                    "cost": cost,
                    "source": "ncparks",
                    "tags": ["state park", "nature", "outdoors"] + [t for t in (e.get("tags") or []) if isinstance(t, str)],
                    "day_hint": dt.strftime("%a").lower()[:3],
                    "date_hint": _date_hint(dt.date()),
                    "event_date": dt.date().isoformat(),
                    "description": desc,
                    "image": image,
                    "ages": extract_ages(" ".join([title, desc])),
                })
        if not data.get("page", {}).get("next_page"):
            break
    return events


def scrape_chapelhilllib(pages=3):
    """Chapel Hill Public Library upcoming events + JSON-LD detail pages."""
    events = []
    start_date, end_date = get_date_range()
    for pg in range(pages):
        try:
            soup = get(f"https://www.chapelhillpubliclibrary.org/events/upcoming?page={pg}")
        except Exception:
            if pg == 0:
                raise
            PARTIAL_SOURCES.add("chapelhilllib")
            break
        cards = soup.select(".lc-featured-event-content")
        if not cards:
            if pg == 0:
                raise RuntimeError("chapelhilllib first page parse failed")
            break
        for card in cards:
            a = card.select_one('a[href^="/event/"]')
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if len(title) < 4:
                continue
            date_el = card.select_one(".lc-featured-event-date")
            date_text = re.sub(r"\s+", " ", date_el.get_text(" ", strip=True)) if date_el else ""
            dm = re.search(r"(\w+day),?\s+(\w+)\s+(\d{1,2}),\s+(\d{4})", date_text)
            tm = re.search(r"(\d{1,2}:\d{2}\s*[ap]m)(?:\s*[-–]\s*(\d{1,2}:\d{2}\s*[ap]m))?", date_text, re.I)
            if not dm:
                continue
            mon = {"january": 1, "february": 2, "march": 3, "april": 4,
                   "may": 5, "june": 6, "july": 7, "august": 8,
                   "september": 9, "october": 10, "november": 11,
                   "december": 12}.get(dm.group(2).lower())
            if not mon:
                continue
            try:
                event_date = date(int(dm.group(4)), mon, int(dm.group(3)))
            except ValueError:
                continue
            if not _day_in_range(event_date, start_date, end_date):
                continue
            card_text = card.get_text(" ", strip=True)
            ages = ""
            am = re.search(r"Age Group:\s*(.+?)\s*(?:View Details|Register|$)", card_text)
            if am:
                ages = normalize_ages(am.group(1))
            tags = ["library", "chapel hill"]
            pm = re.search(r"Program Type:\s*(.+?)\s*Age Group:", card_text)
            if pm:
                for part in re.split(r"[,/]", pm.group(1)):
                    part = part.strip()
                    if part:
                        tags.append(part)
            events.append({
                "title": title,
                "url": urljoin("https://www.chapelhillpubliclibrary.org", a.get("href", "")),
                "venue": "Chapel Hill Public Library",
                "city": "Chapel Hill",
                "time_hint": tm.group(1) if tm else "",
                "time_end": tm.group(2) if tm and tm.group(2) else "",
                "cost": "",
                "source": "chapelhilllib",
                "tags": tags,
                "day_hint": event_date.strftime("%a").lower()[:3],
                "date_hint": _date_hint(event_date),
                "event_date": event_date.isoformat(),
                "description": "", "image": "", "ages": ages,
            })

    events = _dedupe_raw(events)
    events.sort(key=lambda e: e.get("event_date", "9999"))
    cache = {}
    for e in events:
        if _apply_cached(e, cache):
            continue
        if not _detail_budget("chapelhilllib"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        desc = _meta(s, 'meta[name="description"]', 'meta[property="og:description"]')
        if desc:
            e["description"] = clean_description(desc)
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img:
            e["image"] = _https_url(img)
        for ld in _extract_jsonld_events(s):
            if ld.get("description"):
                e["description"] = clean_description(ld["description"])
            if ld.get("image"):
                e["image"] = _https_url(ld["image"]) or e.get("image", "")
            loc = ld.get("location") or {}
            if isinstance(loc, dict):
                name = loc.get("name") or ""
                addr = loc.get("address") or {}
                if name:
                    e["venue"] = f"{name}, Chapel Hill Public Library" if name != "Chapel Hill Public Library" else name
                if isinstance(addr, dict) and addr.get("addressLocality"):
                    e["city"] = addr["addressLocality"]
            offers = ld.get("offers") or {}
            if isinstance(offers, dict) and offers.get("price") in (0, "0", 0.0):
                e["cost"] = "Free"
            if ld.get("startDate"):
                try:
                    dt = datetime.fromisoformat(ld["startDate"])
                    e["event_date"] = dt.date().isoformat()
                    e["day_hint"] = dt.strftime("%a").lower()[:3]
                    e["date_hint"] = _date_hint(dt.date())
                    e["time_hint"] = dt.strftime("%I:%M %p").lstrip("0")
                except Exception:
                    pass
            if ld.get("endDate"):
                try:
                    dt_end = datetime.fromisoformat(ld["endDate"])
                    e["time_end"] = dt_end.strftime("%I:%M %p").lstrip("0")
                except Exception:
                    pass
        if not e.get("ages"):
            ages = extract_ages(" ".join([e["title"], e.get("description", "")]))
            if ages:
                e["ages"] = ages
        _store_cache(e, cache)
    return events


def scrape_durhamlib():
    """Durham County Library iCal feed (one request, respects crawl delay)."""
    events = []
    start_date, end_date = get_date_range()
    r = _request("https://durhamcountylibrary.libcal.com/ical_subscribe.php?src=p&cid=14288")
    for ev in parse_ical(r.text):
        title = clean_text(ev.get("SUMMARY", ""))
        if len(title) < 4:
            continue
        d0, t0 = parse_ical_dt(ev.get("DTSTART", ""))
        d1, t1 = parse_ical_dt(ev.get("DTEND", ""))
        if not d0:
            continue
        if d1 and d0 < start_date and d1 >= start_date:
            d0 = start_date
            t0 = "All day"
        if not _day_in_range(d0, start_date, end_date):
            continue
        desc = clean_description(ev.get("DESCRIPTION", ""))
        loc = clean_text(ev.get("LOCATION", ""))
        cats = [c.strip() for c in re.split(r"[,;]", ev.get("CATEGORIES", "")) if c.strip()]
        cost = "Free" if re.search(r"\bfree\b", desc, re.I) and not re.search(r"\$\s*\d", desc) else ""
        events.append({
            "title": title,
            "url": ev.get("URL", ""),
            "venue": loc,
            "city": "Durham",
            "time_hint": t0,
            "time_end": t1 if t1 and t1 != "All day" else "",
            "cost": cost,
            "source": "durhamlib",
            "tags": ["library", "durham"] + cats,
            "day_hint": d0.strftime("%a").lower()[:3],
            "date_hint": _date_hint(d0),
            "event_date": d0.isoformat(),
            "description": desc,
            "image": "",
            "ages": extract_ages(" ".join([title, desc])),
        })
    return events


def scrape_dixpark():
    """Dix Park events listing + detail pages."""
    events = []
    start_date, end_date = get_date_range()
    soup = get("https://dixpark.org/events")
    for card in soup.select(".c-teaser__content"):
        a = card.select_one("h3 a[href]")
        if not a:
            continue
        title = a.get_text(" ", strip=True)
        if len(title) < 4:
            continue
        txt = card.get_text(" ", strip=True)
        dm = re.search(r"(?:(\w+day),?\s+)?(\w+)\s+(\d{1,2}),\s+(\d{4})", txt)
        tm = re.search(r"(\d{1,2}:\d{2}\s*[AP]M)(?:\s*-\s*(\d{1,2}:\d{2}\s*[AP]M))?", txt)
        if not dm:
            continue
        mon = {"january": 1, "february": 2, "march": 3, "april": 4,
               "may": 5, "june": 6, "july": 7, "august": 8,
               "september": 9, "october": 10, "november": 11,
               "december": 12}.get(dm.group(2).lower())
        if not mon:
            continue
        try:
            event_date = date(int(dm.group(4)), mon, int(dm.group(3)))
        except ValueError:
            continue
        if not _day_in_range(event_date, start_date, end_date):
            continue
        desc_el = card.select_one(".c-teaser__text")
        desc = clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
        loc = ""
        for li in card.select(".c-teaser__tags li"):
            t = re.sub(r"\s*(?:Event dates|Event times|Event location)\s*$", "", li.get_text(" ", strip=True)).strip()
            if t and not re.search(r"\d", t) and "PM" not in t.upper() and "AM" not in t.upper():
                loc = t
        events.append({
            "title": title,
            "url": urljoin("https://dixpark.org", a.get("href", "")),
            "venue": loc or "Dix Park",
            "city": "Raleigh",
            "time_hint": tm.group(1) if tm else "",
            "time_end": tm.group(2) if tm and tm.group(2) else "",
            "cost": "",
            "source": "dixpark",
            "tags": ["park", "raleigh"],
            "day_hint": event_date.strftime("%a").lower()[:3],
            "date_hint": _date_hint(event_date),
            "event_date": event_date.isoformat(),
            "description": desc, "image": "", "ages": extract_ages(" ".join([title, desc])),
        })

    events = _dedupe_raw(events)
    events.sort(key=lambda e: e.get("event_date", "9999"))
    cache = {}
    extra_events = []
    for e in events:
        if _apply_cached(e, cache):
            continue
        if not _detail_budget("dixpark"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        txt = s.get_text(" ", strip=True)
        m = re.search(r"Event Details\s+(.+?)\s+Location\s+", txt)
        if m:
            e["description"] = clean_description(m.group(1))
        elif not e.get("description"):
            desc = _meta(s, 'meta[name="description"]', 'meta[property="og:description"]')
            if desc:
                e["description"] = clean_description(desc)
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img:
            e["image"] = _https_url(img)
        if "kids & family" in txt.lower() or "family" in txt.lower():
            e["tags"].append("family")
        if not e.get("ages"):
            ages = extract_ages(" ".join([e["title"], e.get("description", "")]))
            if ages:
                e["ages"] = ages
        series = re.search(r"All Dates in this Series\s+(.+?)\s+To Top", txt)
        if series:
            for sm in re.finditer(
                    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
                    r"\s+(\d{1,2})\s+(\d{1,2}:\d{2}\s*[AP]M)\s*-\s*(\d{1,2}:\d{2}\s*[AP]M)",
                    series.group(1)):
                mon = {"january": 1, "february": 2, "march": 3, "april": 4,
                       "may": 5, "june": 6, "july": 7, "august": 8,
                       "september": 9, "october": 10, "november": 11,
                       "december": 12}[sm.group(1).lower()]
                year = int(e["event_date"][:4])
                try:
                    d = date(year, mon, int(sm.group(2)))
                except ValueError:
                    continue
                if d < start_date:
                    try:
                        d = date(year + 1, mon, int(sm.group(2)))
                    except ValueError:
                        continue
                if not _day_in_range(d, start_date, end_date):
                    continue
                if d.isoformat() == e["event_date"] and sm.group(3) == e.get("time_hint", ""):
                    continue
                extra = dict(e)
                extra["event_date"] = d.isoformat()
                extra["day_hint"] = d.strftime("%a").lower()[:3]
                extra["date_hint"] = _date_hint(d)
                extra["time_hint"] = sm.group(3)
                extra["time_end"] = sm.group(4)
                extra["tags"] = list(e.get("tags", []))
                extra_events.append(extra)
        _store_cache(e, cache)
    if extra_events:
        events.extend(extra_events)
        events = _dedupe_raw(events)
        events.sort(key=lambda e: e.get("event_date", "9999"))
    return events


def scrape_dpac():
    """DPAC events listing + detail pages (performance dates/times)."""
    events = []
    start_date, end_date = get_date_range()
    soup = get("https://www.dpacnc.com/events/all")
    seen = set()
    shows = []
    for a in soup.select('a[href*="/events/detail/"]'):
        href = urljoin("https://www.dpacnc.com", a.get("href", ""))
        title = a.get_text(" ", strip=True)
        if len(title) < 3 or href in seen:
            continue
        seen.add(href)
        shows.append((title, href))

    cache = {}
    for title, href in shows:
        if not _detail_budget("dpac"):
            break
        try:
            s = get(href)
        except Exception:
            continue
        txt = s.get_text(" ", strip=True)
        desc_el = s.select_one(".event_description")
        desc = clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
        if not desc:
            desc = _meta(s, 'meta[name="description"]', 'meta[property="og:description"]')
        image = _meta(s, 'meta[property="twitter:image"]', 'meta[property="og:image"]')
        cost = ""
        cm = re.search(r"Tickets Start at \$(\d+)", txt)
        if cm:
            cost = f"From ${cm.group(1)}"
        dpac_tags = ["theater", "performing arts"]
        if re.search(r"\bfamily\b|\bkids?\b|\ball ages\b", txt, re.I):
            dpac_tags.append("family")
        showings = re.findall(r'title="Buy Tickets for ([^"]+)"', str(s))
        if not showings:
            showings = re.findall(r'title="Buy Tickets for ([^"]+)"', txt)
        parsed = []
        for sh in showings:
            sh = re.sub(r"\s+", " ", sh).strip()
            for fmt in ("%B %d %Y at %I:%M %p", "%b %d %Y at %I:%M %p"):
                try:
                    dt = datetime.strptime(sh, fmt)
                    parsed.append(dt)
                    break
                except ValueError:
                    continue
        if not parsed:
            dm = re.search(r"(\w{3})\s+(\d{1,2}),\s+(\d{4})", _meta(s, 'meta[property="twitter:description"]'))
            if dm:
                try:
                    dt = datetime.strptime(f"{dm.group(1)} {dm.group(2)} {dm.group(3)}", "%b %d %Y")
                    parsed.append(dt)
                except ValueError:
                    pass
        for dt in parsed:
            if not _day_in_range(dt.date(), start_date, end_date):
                continue
            events.append({
                "title": title,
                "url": href,
                "venue": "DPAC",
                "city": "Durham",
                "time_hint": dt.strftime("%I:%M %p").lstrip("0") if (dt.hour or dt.minute) else "",
                "time_end": "",
                "cost": cost,
                "source": "dpac",
                "tags": dpac_tags,
                "day_hint": dt.strftime("%a").lower()[:3],
                "date_hint": _date_hint(dt.date()),
                "event_date": dt.date().isoformat(),
                "description": clean_description(desc),
                "image": _https_url(image),
                "ages": extract_ages(" ".join([title, desc])),
            })
    return events


def _rlt_show_time(show_times, d):
    wd = d.strftime("%A")
    weekdays = "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday"
    pattern = (rf"\b{wd}s?\b(?:\s*,\s*(?:and\s+)?(?:{weekdays})s?)*"
               rf"\s*(?:at\s*)?([0-9][0-9:apm\s,&]*)")
    m = re.search(pattern, show_times, re.I)
    if not m:
        return ""
    tm = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)", m.group(1), re.I)
    if not tm:
        return ""
    return _fmt_clock(tm.group(1), tm.group(2), tm.group(3))


def scrape_raleighlittletheatre():
    """Raleigh Little Theatre shows listing (one request, crawl-delay respected)."""
    events = []
    start_date, end_date = get_date_range()
    soup = get("https://raleighlittletheatre.org/shows-and-events/")
    for h3 in soup.select("h3 a[href*='/shows/']"):
        title = h3.get_text(" ", strip=True)
        if len(title) < 3:
            continue
        href = urljoin("https://raleighlittletheatre.org", h3.get("href", ""))
        content = h3.find_parent(class_="content") or h3.find_parent()
        if not content:
            continue
        txt = content.get_text(" ", strip=True)
        dm = re.search(r"(\w+)\s+(\d{1,2})\s*-\s*(\w+)\s+(\d{1,2}),\s*(\d{4})", txt)
        if not dm:
            dm = re.search(r"(\w+)\s+(\d{1,2}),\s*(\d{4})\s*-\s*(\w+)\s+(\d{1,2}),\s*(\d{4})", txt)
            if dm:
                try:
                    d0 = datetime.strptime(f"{dm.group(1)} {dm.group(2)} {dm.group(3)}", "%B %d %Y").date()
                    d1 = datetime.strptime(f"{dm.group(4)} {dm.group(5)} {dm.group(6)}", "%B %d %Y").date()
                except ValueError:
                    continue
            else:
                continue
        else:
            try:
                d0 = datetime.strptime(f"{dm.group(1)} {dm.group(2)} {dm.group(5)}", "%B %d %Y").date()
                d1 = datetime.strptime(f"{dm.group(3)} {dm.group(4)} {dm.group(5)}", "%B %d %Y").date()
            except ValueError:
                continue
        if d1 < start_date or d0 > end_date:
            continue
        event_date = max(d0, start_date)
        if not _day_in_range(event_date, start_date, end_date):
            continue
        time_hint = ""
        try:
            detail = get(href)
            detail_txt = detail.get_text(" ", strip=True)
            sm = re.search(
                r"Show Times:\s*(.+?)\s*(?:Audio Description:|Sensory-Friendly:|Single Ticket|$)",
                detail_txt)
            if sm:
                time_hint = _rlt_show_time(sm.group(1), d0)
        except Exception:
            pass
        desc = clean_text(txt)
        desc = re.sub(r"^.*?\d{1,2}\s*-\s*\w+\s+\d{1,2},\s*\d{4}\s*", "", desc)
        image = ""
        img_el = content.find_previous(class_="image") or content.find_parent().select_one(".image") if content.find_parent() else None
        if img_el and img_el.get("style"):
            m = re.search(r"url\(([^)]+)\)", img_el["style"])
            if m:
                image = _https_url(m.group(1).strip("'\""))
        events.append({
            "title": title,
            "url": href,
            "venue": "Raleigh Little Theatre",
            "city": "Raleigh",
            "time_hint": time_hint,
            "time_end": "",
            "cost": "",
            "source": "raleighlittletheatre",
            "tags": ["theater", "performing arts", "family"],
            "day_hint": event_date.strftime("%a").lower()[:3],
            "date_hint": _date_hint(event_date),
            "event_date": event_date.isoformat(),
            "description": clean_description(desc),
            "image": image,
            "ages": extract_ages(" ".join([title, desc])),
        })
    return events


def scrape_carypark():
    """Downtown Cary Park eventbrite feed + detail pages."""
    events = []
    start_date, end_date = get_date_range()
    start_iso = datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_iso = datetime(end_date.year, end_date.month, end_date.day, 23, 59, 59, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = get_json("https://downtowncarypark.com/wp-json/nmc/eventbrite/v1/fullcalendar",
                    params={"start": start_iso, "end": end_iso})
    for item in data or []:
        title = clean_text(item.get("title", ""))
        if len(title) < 3:
            continue
        try:
            dt = datetime.fromisoformat(item.get("start", "").replace("+0000", "+00:00")).astimezone(ET)
            dt_end = datetime.fromisoformat(item.get("end", "").replace("+0000", "+00:00")).astimezone(ET) if item.get("end") else None
        except Exception:
            continue
        if not _day_in_range(dt.date(), start_date, end_date):
            continue
        events.append({
            "title": title,
            "url": item.get("url", ""),
            "venue": "Downtown Cary Park",
            "city": "Cary",
            "time_hint": dt.strftime("%I:%M %p").lstrip("0"),
            "time_end": dt_end.strftime("%I:%M %p").lstrip("0") if dt_end else "",
            "cost": "",
            "source": "carypark",
            "tags": ["park", "cary"],
            "day_hint": dt.strftime("%a").lower()[:3],
            "date_hint": _date_hint(dt.date()),
            "event_date": dt.date().isoformat(),
            "description": "", "image": "", "ages": extract_ages(title),
        })

    fitness_re = re.compile(r"\b(zumba|yoga|tai chi|stretch|dancefit|sound bath|breathwork|fitness|sculpt)\b", re.I)
    events = _dedupe_raw(events)
    family = [e for e in events if not fitness_re.search(e["title"])]
    family.sort(key=lambda e: e.get("event_date", "9999"))
    cache = {}
    for e in family:
        if _apply_cached(e, cache):
            continue
        if not _detail_budget("carypark"):
            continue
        try:
            s = get(e["url"])
        except Exception:
            continue
        intro = s.select_one(".masthead_intro")
        if intro:
            e["description"] = clean_description(intro.get_text(" ", strip=True))
        img = _meta(s, 'meta[property="og:image"]', 'meta[name="twitter:image"]')
        if img:
            e["image"] = _https_url(img)
        if not e.get("ages"):
            ages = extract_ages(" ".join([e["title"], e.get("description", "")]))
            if ages:
                e["ages"] = ages
        _store_cache(e, cache)
    return events


# ============================================================================
# Source registry
# ============================================================================

CIVICPLUS_SITES = {
    "hollysprings":   ("https://www.hollyspringsnc.us", "Holly Springs"),
    "apex":           ("https://www.apexnc.org", "Apex"),
    "fuquayvarina":   ("https://www.fuquay-varina.org", "Fuquay-Varina"),
    "carrboro":       ("https://www.carrboronc.gov", "Carrboro"),
    "clayton":        ("https://www.townofclaytonnc.org", "Clayton"),
    "orangecounty":   ("https://www.orangecountync.gov", "Orange County"),
}

TEC_SITES = {
    "marbles": "https://www.marbleskidsmuseum.org",
    "morehead": "https://moreheadplanetarium.org",
    "dukegardens": "https://gardens.duke.edu",
    "ncartmuseum": "https://ncartmuseum.org",
}


def _civic(name):
    base, city = CIVICPLUS_SITES[name]
    return lambda: scrape_civicplus(name, base, city)


def _tec(name):
    base = TEC_SITES[name]
    return lambda: scrape_tec(name, base)


SOURCES = {
    # Family-focused aggregator sites
    "raleighparent": scrape_raleighparent,
    # fun4raleighkids is intentionally skipped: robots.txt disallows /calendar/
    "wakegov": scrape_wakegov,
    "raleighnc": scrape_raleigh_api,
    # Museums / planetarium / gardens / art museum
    **{name: _tec(name) for name in TEC_SITES},
    "naturalsciences": scrape_naturalsciences,
    # Libraries
    "chapelhilllib": scrape_chapelhilllib,
    "durhamlib": scrape_durhamlib,
    # Parks & performing arts
    "ncparks": scrape_ncparks,
    "dixpark": scrape_dixpark,
    "carypark": scrape_carypark,
    "dpac": scrape_dpac,
    "raleighlittletheatre": scrape_raleighlittletheatre,
    # CivicPlus town calendars
    **{name: _civic(name) for name in CIVICPLUS_SITES},
}


def load_previous_raw(path=None):
    """Load the previous raw feed, tolerating a missing or corrupt file."""
    path = path or OUT
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _source_counts(events):
    counts = {}
    for e in events or []:
        src = e.get("source") or ""
        if src:
            counts[src] = counts.get(src, 0) + 1
    return counts


def _previous_last_success(previous):
    last = dict(previous.get("source_last_success") or {})
    prev_fetched = previous.get("fetched_at") or ""
    try:
        prev_date = datetime.fromisoformat(prev_fetched).date().isoformat()
    except Exception:
        prev_date = ""
    if prev_date:
        for src in _source_counts(previous.get("raw_events", [])):
            last.setdefault(src, prev_date)
    return last


def carry_forward_previous(current_events, previous, failed, partial, skipped, today, all_sources=None,
                           unavailable=None):
    """Keep unexpired previous listings for sources that failed, were partial,
    were unavailable (missing lane module/source), or suddenly returned zero
    where they previously had many listings."""
    previous = previous if isinstance(previous, dict) else {}
    prev_events = previous.get("raw_events", []) or []
    prev_counts = _source_counts(prev_events)
    current_counts = _source_counts(current_events)
    last_success = _previous_last_success(previous)
    failed_set = set(failed or [])
    partial_set = set(partial or [])
    skipped_set = set(skipped or {})
    unavailable_set = set(unavailable or [])
    all_sources = set(all_sources or (set(prev_counts) | set(current_counts)))

    carry_sources = set()
    for src in set(prev_counts) | set(current_counts):
        if src in skipped_set:
            continue
        if src in failed_set or src in partial_set or src in unavailable_set:
            carry_sources.add(src)
        elif current_counts.get(src, 0) == 0 and prev_counts.get(src, 0) >= ZERO_RESULT_PREVIOUS_MIN:
            carry_sources.add(src)

    current_keys = {
        (e.get("source") or "", str(e.get("event_date") or "")[:10],
         norm(e.get("title", "")), _time_key(e.get("time_hint", "")), norm(e.get("venue", "")))
        for e in current_events
    }
    carried = []
    carried_sources = set()
    for e in prev_events:
        src = e.get("source") or ""
        if src not in carry_sources:
            continue
        ed = str(e.get("event_date") or "")[:10]
        if not ed:
            continue
        key = (src, ed, norm(e.get("title", "")), _time_key(e.get("time_hint", "")), norm(e.get("venue", "")))
        if key in current_keys:
            continue
        try:
            if date.fromisoformat(ed) < today:
                continue
        except ValueError:
            continue
        ls = last_success.get(src)
        if not ls:
            continue
        try:
            if (today - date.fromisoformat(str(ls)[:10])).days > CARRY_FORWARD_MAX_DAYS:
                continue
        except ValueError:
            continue
        carried.append(e)
        carried_sources.add(src)

    for src in all_sources:
        if src in skipped_set or src in failed_set or src in partial_set or src in unavailable_set:
            continue
        if current_counts.get(src, 0) == 0 and prev_counts.get(src, 0) >= ZERO_RESULT_PREVIOUS_MIN:
            continue
        last_success[src] = today.isoformat()

    merged = _dedupe_raw(list(clean_listings(list(current_events) + carried)))
    return merged, sorted(carried_sources), {k: last_success[k] for k in sorted(last_success)}


def _execute_sources(sources):
    """Run source callables concurrently; requests to one domain still
    serialize through the per-host lock in _request/_rate_limit."""
    names = list(sources)
    if len(names) <= 1:
        results = {}
        for name in names:
            try:
                results[name] = (sources[name](), None)
            except Exception as exc:
                results[name] = ([], exc)
    else:
        results = {}
        with ThreadPoolExecutor(max_workers=min(MAX_CONCURRENT_SOURCES, len(names))) as pool:
            futures = {pool.submit(sources[name]): name for name in names}
            for future, name in futures.items():
                try:
                    results[name] = (future.result(), None)
                except Exception as exc:
                    results[name] = ([], exc)
    collected, failed = [], []
    for name in names:
        found, exc = results[name]
        if exc is not None:
            print(f"{name}: FAILED ({exc})", file=sys.stderr)
            failed.append(name)
        else:
            print(f"{name}: {len(found)} listings")
            collected.extend(found)
    return collected, failed


def run_fetch(sources, previous=None, today=None, days=None, lane_failures=None):
    """Run all source scrapers and return the raw feed dict without writing."""
    global FETCH_DAYS
    today = today or today_et()
    if days is not None:
        FETCH_DAYS = days
    fri, sun = upcoming_weekend(today)
    start_date, end_date = get_date_range(today)
    range_mode = "weekend" if FETCH_DAYS <= 3 else f"{FETCH_DAYS}days"

    PARTIAL_SOURCES.clear()
    _detail_used.clear()
    collected, failed = _execute_sources(sources)

    collected = [e for e in collected if e.get("source") not in SKIPPED_SOURCES]
    collected = _dedupe_raw(list(clean_listings(collected)))
    partial = sorted(PARTIAL_SOURCES)
    if partial:
        print(f"partial sources: {', '.join(partial)}", file=sys.stderr)

    prev_events = (previous or {}).get("raw_events", []) if isinstance(previous, dict) else []
    current_names = set(sources.keys())
    unavailable = sorted(
        src for src in _source_counts(prev_events)
        if src not in current_names and src not in SKIPPED_SOURCES)

    collected, carried_sources, last_success = carry_forward_previous(
        collected, previous or {}, failed, partial, SKIPPED_SOURCES, today, sources.keys(),
        unavailable=unavailable)
    if not collected:
        raise RuntimeError("refusing to write empty raw feed")

    sat = fri + timedelta(days=1)
    feed = {
        "fetched_at": datetime.now(ET).isoformat(timespec="seconds"),
        "weekend": {"fri": fri.isoformat(), "sat": sat.isoformat(), "sun": sun.isoformat()},
        "range": {"start": start_date.isoformat(), "end": end_date.isoformat(), "mode": range_mode},
        "failed_sources": failed,
        "partial_sources": partial,
        "skipped_sources": SKIPPED_SOURCES,
        "carried_forward_sources": carried_sources,
        "source_last_success": last_success,
        "raw_events": collected,
    }
    if unavailable:
        feed["unavailable_sources"] = unavailable
    if lane_failures:
        feed["failed_lane_modules"] = lane_failures
    return feed


def all_sources(lane_failures=None):
    """Core sources plus any lane modules that load cleanly."""
    merged = dict(SOURCES)
    lane_errors = []
    lane = load_lane_sources(errors=lane_errors)
    for name, fn in lane.items():
        merged.setdefault(name, fn)
    if lane_failures is not None:
        lane_failures.extend(lane_errors)
    return merged


def main():
    parser = argparse.ArgumentParser(description="Fetch Triangle area events")
    parser.add_argument("--days", type=int, default=90,
                        help="Number of days to fetch (default: 90)")
    args = parser.parse_args()

    today = today_et()
    previous = load_previous_raw()
    lane_failures = []
    sources = all_sources(lane_failures)
    if lane_failures:
        print(f"lane module failures: {len(lane_failures)}", file=sys.stderr)
    try:
        feed = run_fetch(sources, previous=previous, today=today, days=args.days,
                         lane_failures=lane_failures)
    except RuntimeError as exc:
        raise SystemExit(str(exc))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(feed, indent=2, ensure_ascii=False), encoding="utf-8")

    from collections import Counter
    date_counts = Counter()
    collected = feed["raw_events"]
    for e in collected:
        ed = e.get("event_date", "")
        if ed:
            try:
                d = datetime.strptime(ed, "%Y-%m-%d").date()
                if d <= today + timedelta(days=7):
                    date_counts["This week"] += 1
                elif d <= today + timedelta(days=30):
                    date_counts["30 days"] += 1
                elif d <= today + timedelta(days=60):
                    date_counts["60 days"] += 1
                elif d <= today + timedelta(days=90):
                    date_counts["90 days"] += 1
            except Exception:
                pass

    print(f"\nwrote {OUT} ({len(collected)} raw listings, {len(feed['failed_sources'])} failed sources)")
    if feed["carried_forward_sources"]:
        print(f"carried forward: {', '.join(feed['carried_forward_sources'])}")
    print(f"Date distribution: {dict(date_counts)}")


if __name__ == "__main__":
    main()
