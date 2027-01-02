"""Aggregator source adapters: ticketing/listing sites, tourism calendars,
local media and parent roundups.

Each callable in ``SOURCES`` takes no arguments and returns rows in the raw
schema consumed by ``scripts/fetch_events.py``. Network access goes through
the fetch module's shared ``_request``/``get_json`` helpers so robots.txt and
per-domain rate limits stay in one place; the import happens inside each
callable to avoid a circular import with ``fetch_events``.
"""

import html
import json
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import unquote, urljoin

try:
    from scripts import event_utils as eu
except ImportError:  # running from inside scripts/
    import event_utils as eu

ET = eu.ET

MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}

FAMILY_WORD_RE = re.compile(
    r"\b(kids?|children'?s?|famil(?:y|ies)|family-friendly|all ages|toddlers?|"
    r"preschool(?:ers)?|youth|teens?|story ?time|story ?walk|puppets?|egg hunt|"
    r"santa|princess|superhero|dinosaur|lego|circus|magic show|petting zoo|"
    r"farm day|young audiences|k-5|grades? k)\b", re.I)

ADULT_WORD_RE = re.compile(
    r"\b(21\+|18\+|adults? only|adult night|bar crawl|pub crawl|wine|beer|"
    r"brewery|distillery|happy hour|trivia|karaoke|date night|speed dating|"
    r"networking|cocktail|nightclub|burlesque|drag show|poker|casino|brunch|"
    r"undie run|watch party|tasting|tribute band)\b", re.I)

BROAD_WORD_RE = re.compile(
    r"\b(kids?|children'?s?|famil(?:y|ies)|family-friendly|all ages|toddlers?|"
    r"preschool(?:ers)?|youth|teens?|story ?time|story ?walk|puppets?|egg hunt|"
    r"santa|princess|superhero|dinosaur|lego|circus|magic|petting zoo|farm day|"
    r"young audiences|science|festivals?|fair|parade|crafts?|garden|hikes?|nature|"
    r"museums?|planetarium|theat(?:re|er)|musicals?|symphony|animals?|farm|"
    r"holiday|christmas|kwanzaa|lunar new year|spring|snow|skate|movies?|films?)\b", re.I)

ADULT_TAGS = {"date-night", "nightlife", "21-plus", "a21", "a18", "night",
              "adults", "seniors", "sports, adult", "food & drink", "food & wine"}

FAMILY_TAGS = {"family", "kids", "kids & family", "children", "sports, youth"}

IMAGE_EXT_RE = re.compile(r"\.(?:jpe?g|png|webp|gif)(?:\?|$)", re.I)


def _fetch_module():
    try:
        from scripts import fetch_events as fe
    except ImportError:
        import fetch_events as fe
    return fe


def _date_hint(d):
    return f"{d.strftime('%b')} {d.day}"


def _day_hint(d):
    return d.strftime("%a").lower()[:3]


def _clock(dt):
    return dt.strftime("%I:%M %p").lstrip("0") if dt else ""


def _clean_clock(value):
    """Normalize '9:00 am' / '9:00 AM - 3:00 PM' fragments to display form."""
    text = eu.clean_text(value)
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?", text, re.I)
    if not m:
        return ""
    hour = int(m.group(1))
    minute = m.group(2) or "00"
    return f"{hour}:{minute} {m.group(3).upper()}M"


def _https(value):
    value = (value or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    return value if value.startswith("https://") else ""


def _parse_iso(value, assume_utc=False, assume_local=False):
    """Parse an ISO-8601 timestamp into an ET datetime."""
    if not value:
        return None
    v = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    if dt.tzinfo is None:
        if assume_utc:
            from zoneinfo import ZoneInfo
            dt = dt.replace(tzinfo=ZoneInfo("UTC"))
        else:
            dt = dt.replace(tzinfo=ET)
    if assume_local:
        return dt.replace(tzinfo=ET)
    return dt.astimezone(ET)


def _row(source, title, url, venue, city, event_date, time_hint="", time_end="",
         cost="", tags=None, description="", image="", ages=""):
    return {
        "title": title,
        "url": url,
        "venue": venue,
        "city": city,
        "time_hint": time_hint,
        "time_end": time_end,
        "cost": cost,
        "source": source,
        "tags": tags or [],
        "day_hint": _day_hint(event_date),
        "date_hint": _date_hint(event_date),
        "event_date": event_date.isoformat(),
        "description": description,
        "image": image,
        "ages": ages,
    }


def _family_relevant(title, description, tags=(), broad=False):
    """Broad-source filter: keep listings with family signals, drop adult ones.

    ``broad`` trades precision for recall on low-volume calendars (magazines),
    where the curator's exclusions finish the filtering.
    """
    tagset = {str(t).strip().lower() for t in tags if t}
    text = f"{title} {description}"
    if tagset & FAMILY_TAGS:
        return True
    if tagset & ADULT_TAGS:
        return False
    if ADULT_WORD_RE.search(text) and not re.search(r"\b(kids?|famil|children|all ages)\b", text, re.I):
        return False
    pattern = BROAD_WORD_RE if broad else FAMILY_WORD_RE
    return bool(pattern.search(title) or pattern.search(description))


def _tag_slug(value):
    return re.sub(r"\s+", "-", re.sub(r"[^a-z0-9]+", " ", eu.norm(value)).strip())


# ============================================================================
# Macaroni Kid (Cary edition) — Yodel list payload embedded in /events
# ============================================================================

MACARONIKID_URL = "https://cary.macaronikid.com/events"


def _parse_macaroni(page_text, start, end):
    m = re.search(r'id="mk-list-data"[^>]*>(.*?)</script>', page_text, re.S)
    if not m:
        raise RuntimeError("macaronikid: list payload missing")
    try:
        payload = json.loads(m.group(1))
    except ValueError as exc:
        raise RuntimeError(f"macaronikid: bad payload ({exc})")
    rows = []
    for ev in payload.get("events") or []:
        title = eu.clean_text(ev.get("title"))
        if len(title) < 3:
            continue
        try:
            d1 = date.fromisoformat(ev.get("from", "")[:10])
        except ValueError:
            continue
        try:
            d2 = date.fromisoformat(ev.get("to", "")[:10]) if ev.get("to") else d1
        except ValueError:
            d2 = d1
        if d2 < d1:
            d2 = d1
        cats = [eu.clean_text(c) for c in (ev.get("cats") or []) if c]
        if {c.lower() for c in cats} <= {"sports, adult", "food & drink", "retail"} and \
                not _family_relevant(title, ev.get("desc") or "", cats):
            continue
        desc = eu.clean_description(ev.get("desc") or "")
        if len(desc) > 160:
            desc = desc[:159].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
        venue = eu.clean_text(ev.get("place") or "")
        city = eu.detect_city({"venue": venue, "title": title, "description": desc})
        if venue and (eu.ADDRESS_RE.search(venue) or
                      re.fullmatch(r"[A-Za-z .'-]+,\s*(?:NC|North Carolina)(?:\s+\d{5})?", venue)):
            venue = ""
        tags = [_tag_slug(c) for c in cats]
        tags.append("family")
        if not eu.norm(ev.get("org")) == "":
            tags.append(_tag_slug(ev.get("org")))
        all_day = bool(ev.get("allDay"))
        start_time = "" if all_day else _clean_clock(ev.get("start") or "")
        end_time = "" if all_day else _clean_clock(ev.get("end") or "")
        image = _https(ev.get("image") or "")
        ages = eu.extract_ages(f"{title} {desc}")
        url = f"{MACARONIKID_URL}?yodelEventId={ev.get('id', '')}"
        day = d1
        guard = 0
        while day <= d2 and guard < 14:
            guard += 1
            if start <= day <= end:
                rows.append(_row("macaronikid", title, url, venue, city, day,
                                 start_time, end_time, "", tags, desc, image, ages))
            day += timedelta(days=1)
    return rows


def scrape_macaronikid():
    fe = _fetch_module()
    start, end = fe.get_date_range()
    text = fe._request(MACARONIKID_URL).text
    return _parse_macaroni(text, start, end)


# ============================================================================
# RDUNow — Triangle listings with per-day pages and rich event cards
# ============================================================================

RDUNOW_DAY_URL = "https://rdunow.com/day/{iso}"

RDUNOW_SKIP_AUD = {"a21 adults night", "a18 night", "night", "seniors"}
RDUNOW_SKIP_TAGS = {"date-night", "nightlife", "21-plus", "a21", "a18"}


def _parse_rdunow_day(html_text, day, start, end):
    from bs4 import BeautifulSoup

    if not (start <= day <= end):
        return []
    soup = BeautifulSoup(html_text, "html.parser")
    rows = []
    for card in soup.select("li.ev"):
        link = card.find("a", href=True)
        h3 = card.find("h3")
        if not link or not h3:
            continue
        title = eu.clean_text(h3.get_text(" ", strip=True))
        if len(title) < 3:
            continue
        tags = [t.lower() for t in (card.get("data-tags") or "").split()]
        aud = (card.get("data-aud") or "").strip().lower()
        if aud in RDUNOW_SKIP_AUD or set(tags) & RDUNOW_SKIP_TAGS:
            continue
        cat = card.select_one("span.kl")
        if cat and cat.get("data-k"):
            tags.append(cat.get("data-k").lower())
        if aud == "kids":
            tags.append("family")
        summary = ""
        s_el = card.select_one("p.s")
        if s_el:
            summary = eu.clean_description(s_el.get_text(" ", strip=True))
        if not (set(tags) & FAMILY_TAGS or aud == "kids" or FAMILY_WORD_RE.search(title)):
            continue
        if not _family_relevant(title, summary, tags):
            continue
        # Venue and city are joined by a middle dot: "The Cary" or "Venue · Cary"
        venue = city = ""
        m_el = card.select_one("p.m")
        if m_el:
            raw_venue = eu.clean_text(m_el.get_text(" ", strip=True))
            parts = [p.strip() for p in raw_venue.split("·")]
            venue = parts[0]
            if len(parts) > 1:
                city = eu.detect_city({"venue": parts[-1]}) or parts[-1]
        if not city:
            city = eu.detect_city({"venue": venue, "title": title, "description": summary})
        time_hint = time_end = ""
        try:
            start_ts = int(card.get("data-s") or 0)
            end_ts = int(card.get("data-e") or 0)
        except ValueError:
            start_ts = end_ts = 0
        if start_ts > 0:
            from datetime import timezone
            sdt = datetime.fromtimestamp(start_ts, tz=timezone.utc).astimezone(ET)
            if sdt.date() == day:
                time_hint = _clock(sdt)
            if end_ts > start_ts:
                edt = datetime.fromtimestamp(end_ts, tz=timezone.utc).astimezone(ET)
                if edt.date() == day and time_hint:
                    time_end = _clock(edt)
        if not time_hint:
            t_el = card.select_one("div.t")
            if t_el:
                time_hint = _clean_clock(t_el.get_text(" ", strip=True))
        cost = ""
        for badge in card.select("div.b span.bd"):
            text = eu.clean_text(badge.get_text(" ", strip=True))
            if text.lower() == "free" or text.startswith("$"):
                cost = text
                break
        image = ""
        img = card.find("img")
        if img and img.get("src"):
            src = img["src"]
            m_u = re.search(r"[?&]u=([^&]+)", src)
            if m_u:
                candidate = unquote(m_u.group(1))
                image = _https(candidate)
            if not image:
                image = _https(urljoin("https://rdunow.com", src))
        url = urljoin("https://rdunow.com", link["href"])
        ages = eu.extract_ages(f"{title} {summary}")
        rows.append(_row("rdunow", title, url, venue, city, day, time_hint,
                         time_end, cost, tags, summary, image, ages))
    return rows


RDUNOW_EXTRA_WEEKDAYS = {(1, 18), (2, 15)}  # MLK Day, Presidents Day


def _rdunow_target_days(start, end):
    """Weekends plus the two winter school-holiday weekdays."""
    days = []
    day = start
    while day <= end:
        if day.weekday() >= 4 or (day.month, day.day) in RDUNOW_EXTRA_WEEKDAYS:
            days.append(day)
        day += timedelta(days=1)
    return days


def scrape_rdunow():
    fe = _fetch_module()
    start, end = fe.get_date_range()
    rows = []
    seen = set()
    failures = 0
    days = _rdunow_target_days(start, end)
    for index, day in enumerate(days):
        try:
            text = fe._request(RDUNOW_DAY_URL.format(iso=day.isoformat())).text
        except Exception:
            if index == 0:
                raise
            failures += 1
            continue
        for row in _parse_rdunow_day(text, day, start, end):
            # Keep one occurrence per weekday so daily exhibits and weekly
            # storytimes collapse while weekend specials stay per date.
            key = (row["title"].lower(), row["venue"].lower(), day.weekday())
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    if failures:
        fe.PARTIAL_SOURCES.add("rdunow")
    return rows


# ============================================================================
# The Events Calendar (Tribe) REST API — Midtown Magazine, Raleigh Magazine
# ============================================================================

TRIBE_SITES = {
    "midtownmag": {"base": "https://www.midtownmag.com", "min_interval": 10.0},
    "raleighmag": {"base": "https://raleighmag.com", "min_interval": 0.0},
}


def _parse_tribe(data, source, start, end):
    if not isinstance(data, dict) or "events" not in data:
        raise RuntimeError(f"{source}: unexpected Tribe payload")
    rows = []
    for ev in data.get("events") or []:
        title = eu.clean_text(ev.get("title"))
        if len(title) < 3:
            continue
        cats = [eu.clean_text(c.get("name")) for c in (ev.get("categories") or []) if isinstance(c, dict)]
        tags = [eu.clean_text(t.get("name")) for t in (ev.get("tags") or []) if isinstance(t, dict)]
        desc = eu.clean_description(ev.get("description") or ev.get("excerpt") or "")
        if not _family_relevant(title, desc, cats + tags, broad=True):
            continue
        sd = _parse_iso(ev.get("start_date"))
        if not sd or not (start <= sd.date() <= end):
            continue
        ed = _parse_iso(ev.get("end_date"))
        all_day = bool(ev.get("all_day")) or sd.strftime("%H:%M") == "00:00"
        time_hint = "" if all_day else _clock(sd)
        time_end = ""
        if ed and not all_day and ed.date() == sd.date() and ed > sd:
            time_end = _clock(ed)
        venue_obj = ev.get("venue") if isinstance(ev.get("venue"), dict) else {}
        venue = eu.clean_text(venue_obj.get("venue") or "")
        city = eu.clean_text(venue_obj.get("city") or "") or eu.detect_city(
            {"venue": venue, "title": title, "description": desc})
        image_obj = ev.get("image")
        image = _https(image_obj.get("url") if isinstance(image_obj, dict) else image_obj or "")
        cost = eu.clean_text(ev.get("cost") or "")
        ages = eu.extract_ages(f"{title} {desc}")
        row_tags = [_tag_slug(c) for c in cats] + [_tag_slug(t) for t in tags] + ["family"]
        website = html.unescape(ev.get("website") or "").strip()
        url = website if website.startswith(("https://", "http://")) else (ev.get("url") or "")
        rows.append(_row(source, title, url, venue, city, sd.date(),
                         time_hint, time_end, cost, row_tags, desc, image, ages))
    return rows


def _scrape_tribe(source):
    fe = _fetch_module()
    start, end = fe.get_date_range()
    cfg = TRIBE_SITES[source]
    rows = []
    page = 1
    total_pages = 1
    while page <= 8 and page <= total_pages:
        if page > 1 and cfg["min_interval"]:
            time.sleep(cfg["min_interval"])
        data = fe.get_json(
            f"{cfg['base']}/wp-json/tribe/events/v1/events",
            params={"start_date": start.isoformat(), "end_date": end.isoformat(),
                    "per_page": 50, "page": page})
        total_pages = int(data.get("total_pages") or 1)
        rows.extend(_parse_tribe(data, source, start, end))
        page += 1
    return rows


def scrape_midtownmag():
    return _scrape_tribe("midtownmag")


def scrape_raleighmag():
    return _scrape_tribe("raleighmag")


# ============================================================================
# Raleigh Mom Club — events RSS feed + current-weekend picks (robots-allowed)
# ============================================================================

RMC_FEED_URL = "https://raleighmomclub.com/events/feed.xml"
RMC_WEEKEND_URL = "https://raleighmomclub.com/api/weekend-picks"

RMC_LINE_RE = re.compile(
    r"^([A-Z][a-z]{2}),\s+([A-Z][a-z]{2})\s+(\d{1,2}),\s+(\d{4})\s*\|\s*(.+)$")


def _parse_rmc_feed(xml_text, start, end):
    rows = []
    for item in re.findall(r"<item>(.*?)</item>", xml_text, re.S):
        title_m = re.search(r"<title>(.*?)</title>", item, re.S)
        link_m = re.search(r"<link>(.*?)</link>", item, re.S)
        desc_m = re.search(r"<description>(.*?)</description>", item, re.S)
        if not title_m or not link_m or not desc_m:
            continue
        title = eu.clean_text(title_m.group(1))
        if len(title) < 3:
            continue
        link = eu.clean_text(link_m.group(1))
        desc_text = html.unescape(desc_m.group(1)).replace("\r\n", "\n").replace("\r", "\n")
        lines = [re.sub(r"[ \t]+", " ", l).strip() for l in desc_text.split("\n")]
        lines = [l for l in lines if l]
        if not lines:
            continue
        head = RMC_LINE_RE.match(lines[0])
        if not head:
            continue
        mon = MONTHS.get(head.group(2).lower())
        if not mon:
            continue
        try:
            event_date = date(int(head.group(4)), mon, int(head.group(3)))
        except ValueError:
            continue
        if not (start <= event_date <= end):
            continue
        time_raw = head.group(5)
        time_hint = time_end = ""
        times = re.findall(r"\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?", time_raw, re.I)
        if times:
            time_hint = _clean_clock(times[0])
            if len(times) > 1:
                time_end = _clean_clock(times[1])
        venue = city = ""
        body_lines = lines[1:]
        if body_lines and body_lines[0].lower().startswith("at "):
            loc = body_lines[0][3:].strip()
            venue = eu.clean_text(loc.split(",")[0])
            city = eu.detect_city({"venue": loc, "title": title})
            body_lines = body_lines[1:]
        description = eu.clean_description(" ".join(body_lines))
        cats = re.findall(r"<category>(.*?)</category>", item, re.S)
        tags = [_tag_slug(c) for c in cats if eu.clean_text(c)]
        tags.append("family")
        ages = eu.extract_ages(f"{title} {description}")
        rows.append(_row("raleighmomclub", title, link, venue, city, event_date,
                         time_hint, time_end, "", tags, description, "", ages))
    return rows


def _parse_rmc_weekend(data, start, end):
    if not isinstance(data, dict):
        return []
    weekend = data.get("weekend") or {}
    friday = weekend.get("friday") or ""
    try:
        base_year = int(friday[:4])
    except ValueError:
        base_year = start.year
    rows = []
    for item in data.get("comparison") or []:
        title = eu.clean_text(item.get("title"))
        if len(title) < 3:
            continue
        dm = re.match(r"[A-Z][a-z]{2},\s+([A-Z][a-z]{2})\s+(\d{1,2})", item.get("date") or "")
        if not dm:
            continue
        mon = MONTHS.get(dm.group(1).lower())
        if not mon:
            continue
        year = base_year
        if friday and mon < int(friday[5:7]):
            year += 1
        try:
            event_date = date(year, mon, int(dm.group(2)))
        except ValueError:
            continue
        if not (start <= event_date <= end):
            continue
        time_raw = item.get("time") or ""
        times = re.findall(r"\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?", time_raw, re.I)
        time_hint = _clean_clock(times[0]) if times else ""
        time_end = _clean_clock(times[1]) if len(times) > 1 else ""
        venue = eu.clean_text(item.get("venue") or "")
        city = eu.clean_text(item.get("town") or "") or eu.detect_city({"venue": venue, "title": title})
        cost = eu.clean_text(item.get("price") or "")
        ages = eu.extract_ages(item.get("age") or "")
        rows.append(_row("raleighmomclub", title, item.get("url") or "", venue, city,
                         event_date, time_hint, time_end, cost, ["family"],
                         "", "", ages))
    return rows


def scrape_raleighmomclub():
    fe = _fetch_module()
    start, end = fe.get_date_range()
    xml_text = fe._request(RMC_FEED_URL).text
    rows = _parse_rmc_feed(xml_text, start, end)
    try:
        picks = fe.get_json(RMC_WEEKEND_URL)
    except Exception:
        picks = {}
    rows.extend(_parse_rmc_weekend(picks, start, end))
    return rows


# ============================================================================
# AllEvents.in — family listing JSON-LD plus detail-page enrichment
# ============================================================================

ALLEVENTS_URL = "https://allevents.in/raleigh/family"
ALLEVENTS_PAGES = 8
ALLEVENTS_DETAIL_CAP = 40


def _jsonld_events(html_text):
    out = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html_text, re.S):
        raw = m.group(1).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "Event":
                out.append(item)
            elif isinstance(item, dict) and isinstance(item.get("@graph"), list):
                out.extend(x for x in item["@graph"] if isinstance(x, dict) and x.get("@type") == "Event")
    return out


def _allevents_cost(ev):
    offers = ev.get("offers")
    if isinstance(offers, dict):
        offers = [offers]
    if not isinstance(offers, list):
        return ""
    for offer in offers:
        if not isinstance(offer, dict):
            continue
        price = offer.get("lowPrice") or offer.get("price")
        if price not in (None, ""):
            try:
                value = float(price)
            except (TypeError, ValueError):
                continue
            if value == 0:
                return "Free"
            return f"${value:g}"
        name = eu.clean_text(offer.get("name") or "")
        if name:
            return name
    return ""


def _allevents_location(ev):
    loc = ev.get("location")
    if not isinstance(loc, dict):
        return "", ""
    addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
    city = eu.clean_text(addr.get("addressLocality") or "")
    name = eu.clean_text(loc.get("name") or "")
    venue = name
    if name and eu.ADDRESS_RE.search(name):
        venue = ""
    if not city:
        city = eu.detect_city({"venue": name, "title": ev.get("name") or ""})
    return venue, city


def _allevents_row(ev, source_url, start, end):
    title = eu.clean_text(ev.get("name"))
    if len(title) < 3:
        return []
    sd = _parse_iso(ev.get("startDate"))
    if not sd:
        return []
    ed = _parse_iso(ev.get("endDate"))
    if not (start <= sd.date() <= end):
        return []
    desc = eu.clean_description(ev.get("description") or "")
    venue, city = _allevents_location(ev)
    image = ev.get("image") or ""
    if isinstance(image, list):
        image = image[0] if image else ""
    image = _https(image if isinstance(image, str) else "")
    has_time = "T" in str(ev.get("startDate") or "")
    time_hint = _clock(sd) if has_time else ""
    time_end = ""
    if has_time and ed and ed.date() == sd.date() and ed > sd:
        time_end = _clock(ed)
    cost = _allevents_cost(ev)
    tags = ["family", "allevents"]
    ages = eu.extract_ages(f"{title} {desc}")
    url = ev.get("url") or source_url
    rows = []
    last_day = sd.date()
    if ed and ed.date() > sd.date() and ed.date() <= end:
        last_day = ed.date()
    day = sd.date()
    guard = 0
    while day <= last_day and guard < 10:
        guard += 1
        if start <= day <= end:
            rows.append(_row("allevents", title, url, venue, city, day, time_hint,
                             time_end, cost, tags, desc, image, ages))
        day += timedelta(days=1)
    return rows


def scrape_allevents():
    fe = _fetch_module()
    start, end = fe.get_date_range()
    listing = []
    for page in range(1, ALLEVENTS_PAGES + 1):
        params = {"page": page} if page > 1 else None
        text = fe._request(ALLEVENTS_URL, params=params).text
        events = _jsonld_events(text)
        if page == 1 and not events:
            raise RuntimeError("allevents: no events on first page")
        if not events:
            break
        for ev in events:
            sd = _parse_iso(ev.get("startDate"))
            if not sd:
                continue
            ed = _parse_iso(ev.get("endDate")) or sd
            if ed.date() < start or sd.date() > end:
                continue
            listing.append(ev)
    rows = []
    detail_used = 0
    for ev in listing:
        enriched = ev
        if detail_used < ALLEVENTS_DETAIL_CAP and ev.get("url") and "T" not in str(ev.get("startDate") or ""):
            try:
                detail_text = fe._request(ev["url"]).text
                detail_used += 1
                for candidate in _jsonld_events(detail_text):
                    if eu.clean_text(candidate.get("name")).lower() == eu.clean_text(ev.get("name")).lower():
                        enriched = candidate
                        break
            except Exception:
                fe.PARTIAL_SOURCES.add("allevents")
        rows.extend(_allevents_row(enriched, ev.get("url") or "", start, end))
    return rows


# ============================================================================
# Holly Springs Daily — weekend and month roundups with official links
# ============================================================================

HSD_PAGES = (
    "https://hollyspringsdaily.com/things-to-do-this-weekend/",
    "https://hollyspringsdaily.com/things-to-do-this-month/",
)


def _parse_hsd_page(html_text, start, end):
    rows = []
    for ev in _jsonld_events(html_text):
        title = eu.clean_text(ev.get("name"))
        if len(title) < 3:
            continue
        # HSD timestamps carry a +00:00 offset but hold local wall-clock time.
        sd = _parse_iso(ev.get("startDate"), assume_local=True)
        if not sd:
            continue
        ed = _parse_iso(ev.get("endDate"), assume_local=True)
        if not (start <= sd.date() <= end):
            continue
        loc = ev.get("location") if isinstance(ev.get("location"), dict) else {}
        addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
        venue = eu.clean_text(loc.get("name") or "")
        city = eu.clean_text(addr.get("addressLocality") or "") or eu.detect_city(
            {"venue": venue, "title": title})
        official = _https(ev.get("sameAs") or "")
        url = official or ev.get("url") or ""
        image = ev.get("image") or ""
        if isinstance(image, list):
            image = image[0] if image else ""
        image = _https(image if isinstance(image, str) else "")
        desc = eu.clean_description(ev.get("description") or "")
        cost = _allevents_cost(ev)
        time_hint = _clock(sd) if "T" in str(ev.get("startDate") or "") else ""
        time_end = ""
        if ed and ed.date() == sd.date() and time_hint and ed > sd:
            time_end = _clock(ed)
        organizer = ev.get("organizer")
        tags = ["family", "holly-springs-daily"]
        if isinstance(organizer, dict) and organizer.get("name"):
            tags.append(_tag_slug(organizer["name"]))
        ages = eu.extract_ages(f"{title} {desc}")
        rows.append(_row("hollyspringsdaily", title, url, venue, city, sd.date(),
                         time_hint, time_end, cost, tags, desc, image, ages))
    return rows


def scrape_hollyspringsdaily():
    fe = _fetch_module()
    start, end = fe.get_date_range()
    rows = []
    seen = set()
    for url in HSD_PAGES:
        text = fe._request(url).text
        events = _jsonld_events(text)
        if not events:
            raise RuntimeError(f"hollyspringsdaily: no events parsed from {url}")
        for row in _parse_hsd_page(text, start, end):
            key = (row["title"].lower(), row["event_date"])
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    return rows


# ============================================================================
# Events.Raleigh.com — Triangle family calendar JSON API with official links
# ============================================================================

EVENTS_RALEIGH_URL = "https://events.raleigh.com/api/events"
EVENTS_RALEIGH_MAX_CALLS = 25

EVENTS_RALEIGH_VAGUE_PRICE = re.compile(
    r"^(see organizer|check organizer|ticketed|varies|unknown|tba)$", re.I)


def _eventsraleigh_times(text):
    text = text or ""
    m = re.search(
        r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?\s*(?:-|–|—|to)\s*"
        r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?", text, re.I)
    if m:
        return (_clean_clock(f"{m.group(1)}:{m.group(2) or '00'} {m.group(3)}M"),
                _clean_clock(f"{m.group(4)}:{m.group(5) or '00'} {m.group(6)}M"))
    m = re.search(
        r"(\d{1,2})(?::(\d{2}))?\s*(?:-|–|—|to)\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?",
        text, re.I)
    if m:
        ap = m.group(5).upper()
        return (_clean_clock(f"{m.group(1)}:{m.group(2) or '00'} {ap}M"),
                _clean_clock(f"{m.group(3)}:{m.group(4) or '00'} {ap}M"))
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?", text, re.I)
    if m:
        return _clean_clock(f"{m.group(1)}:{m.group(2) or '00'} {m.group(3)}M"), ""
    return "", ""


def _eventsraleigh_dates(rec, start, end):
    try:
        d1 = date.fromisoformat(rec.get("start") or "")
    except ValueError:
        return []
    try:
        d2 = date.fromisoformat(rec.get("end") or "") if rec.get("end") else d1
    except ValueError:
        d2 = d1
    if d2 < d1:
        d2 = d1
    if (d2 - d1).days <= 7:
        dates = [d1 + timedelta(days=i) for i in range((d2 - d1).days + 1)]
    else:
        try:
            next_date = date.fromisoformat(rec.get("nextDate") or "")
        except ValueError:
            next_date = d1
        dates = [next_date]
    return [d for d in dates if start <= d <= end]


def _parse_eventsraleigh_record(rec, start, end):
    title = eu.clean_text(rec.get("title"))
    if len(title) < 3:
        return []
    dates = _eventsraleigh_dates(rec, start, end)
    if not dates:
        return []
    time_hint, time_end = _eventsraleigh_times(rec.get("date") or "")
    raw_venue = eu.clean_text(rec.get("venue") or "")
    parts = [p.strip() for p in raw_venue.split("·")]
    venue = parts[0]
    city = eu.detect_city({"venue": parts[-1]}) if len(parts) > 1 else ""
    if not city:
        city = eu.detect_city({"venue": raw_venue, "title": title, "description": rec.get("note") or ""})
    price = eu.clean_text(rec.get("price") or "")
    cost = "" if not price or EVENTS_RALEIGH_VAGUE_PRICE.match(price) else price
    desc = eu.clean_description(rec.get("note") or "")
    url = rec.get("url") or ""
    if not str(url).startswith(("https://", "http://")):
        url = "https://events.raleigh.com" + (rec.get("pageUrl") or "")
    category = _tag_slug(rec.get("category") or "")
    tags = ["family", "eventsraleigh"] + ([category] if category else [])
    ages = eu.extract_ages(f"{title} {desc}")
    return [_row("eventsraleigh", title, url, venue, city, day, time_hint, time_end,
                 cost, tags, desc, "", ages) for day in dates]


def scrape_eventsraleigh():
    fe = _fetch_module()
    start, end = fe.get_date_range()
    rows = []
    seen = set()
    cursor = start.isoformat()
    calls = 0
    while calls < EVENTS_RALEIGH_MAX_CALLS:
        data = fe.get_json(EVENTS_RALEIGH_URL,
                           params={"category": "Family", "start": cursor})
        calls += 1
        records = data.get("records") if isinstance(data, dict) else data
        if not isinstance(records, list):
            raise RuntimeError("eventsraleigh: unexpected payload")
        if calls == 1 and not records:
            raise RuntimeError("eventsraleigh: no records on first call")
        fresh = 0
        for rec in records:
            rid = rec.get("id")
            if rid in seen:
                continue
            seen.add(rid)
            fresh += 1
            rows.extend(_parse_eventsraleigh_record(rec, start, end))
        nxt = data.get("next") if isinstance(data, dict) else None
        if not fresh or not nxt or not nxt[0] or nxt[0] <= cursor:
            break
        cursor = nxt[0]
        if cursor > end.isoformat():
            break
    return rows


SOURCES = {
    "macaronikid": scrape_macaronikid,
    "rdunow": scrape_rdunow,
    "midtownmag": scrape_midtownmag,
    "raleighmag": scrape_raleighmag,
    "raleighmomclub": scrape_raleighmomclub,
    "allevents": scrape_allevents,
    "hollyspringsdaily": scrape_hollyspringsdaily,
    "eventsraleigh": scrape_eventsraleigh,
}
