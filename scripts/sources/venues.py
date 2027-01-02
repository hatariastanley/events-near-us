"""Venue, museum, performing-arts, sports and expo sources for the Triangle.

Each source exposes a zero-argument callable returning raw event rows in the
same schema used by scripts/fetch_events.py. Network access goes through the
fetch module's shared helpers (robots.txt, rate limits, retries) which are
imported inside the callables to avoid a circular import.
"""

import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

try:
    from scripts import event_utils as eu
except ImportError:  # pragma: no cover - direct script execution
    import event_utils as eu


MONTHS = eu.MONTHS


def _fetch():
    try:
        from scripts import fetch_events as fe
    except ImportError:  # pragma: no cover - direct script execution
        import fetch_events as fe
    return fe


def _clean(value):
    return eu.clean_text(value or "")


def _month_index(name):
    return MONTHS.get((name or "").strip().rstrip(".").lower()[:3])


def _date_range():
    return _fetch().get_date_range()


def _fmt_clock(hour, minute, ampm):
    h = int(hour) % 12
    if h == 0:
        h = 12
    return f"{h}:{minute or '00'} {ampm.upper()}"


def _norm_time(value):
    """Normalize a schedule clock string like '1 PM', '7:30 p.m.' or 'Noon'."""
    t = (value or "").strip()
    if not t:
        return ""
    if re.fullmatch(r"(?i)noon", t):
        return "12:00 PM"
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", t, re.I)
    if not m:
        return ""
    return _fmt_clock(m.group(1), m.group(2), m.group(3).upper() + "M")


def _utc_to_et(value):
    """Convert an ISO-8601 UTC timestamp to (ET date, 'H:MM AM/PM')."""
    if not value:
        return None, ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None, ""
    if dt.tzinfo is None:
        from zoneinfo import ZoneInfo
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    local = dt.astimezone(eu.ET)
    return local.date(), local.strftime("%I:%M %p").lstrip("0")


def _row(source, title, url, venue, city, event_date, time_hint="", time_end="",
         cost="", tags=None, description="", image="", ages=""):
    d = event_date if isinstance(event_date, date) else date.fromisoformat(str(event_date)[:10])
    img = (image or "").strip()
    if img.startswith("//"):
        img = "https:" + img
    if not img.startswith("https://"):
        img = ""
    return {
        "title": _clean(title),
        "url": url or "",
        "venue": _clean(venue),
        "city": city or "",
        "time_hint": time_hint or "",
        "time_end": time_end or "",
        "cost": _clean(cost),
        "source": source,
        "tags": sorted({t for t in (tags or []) if t}),
        "day_hint": d.strftime("%a").lower()[:3],
        "date_hint": f"{d.strftime('%b')} {d.day}",
        "event_date": d.isoformat(),
        "description": eu.clean_description(description or ""),
        "image": img,
        "ages": ages or "",
    }


def _in_range(d, start, end):
    return d is not None and start <= d <= end


# ============================================================================
# NC State Fairgrounds event calendar (expos, festivals, shows)
# ============================================================================

FAIRGROUNDS_URL = "https://www.ncagr.gov/divisions/ncstatefair/events"
FAIRGROUNDS_EXCLUDE_RE = re.compile(
    r"\b(?:wedding|bridal|gun\b|guns\b|knife|firearms?|farm\s+show|powerlifting|"
    r"water\s*fowl|body\s+mind\s+spirit|holistic|vintage\s+bazaar|home\s+show)\b", re.I)

_FAIR_TIME_RE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*[-–—]\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)", re.I)


def _fairgrounds_years(soup):
    """Map month name -> year from the calendar's month tabs."""
    years = {}
    year = None
    last_month = None
    for btn in soup.select("button.tab-button"):
        txt = re.sub(r"\s+", " ", btn.get_text(" ", strip=True))
        m = re.search(r"([A-Z][a-z]+)(?:\s+(\d{4}))?", txt)
        if not m:
            continue
        mi = _month_index(m.group(1))
        if mi is None:
            continue
        if m.group(2):
            year = int(m.group(2))
        elif year is not None and last_month is not None and mi < last_month:
            year += 1
        if year is None:
            continue
        years[m.group(1).lower()] = year
        last_month = mi
    return years


def _fairgrounds_time(text, weekday):
    label = re.search(r"(?:Event\s*Time|Event\s*Hours(?:\s*/\s*Admission)?|Hours|Time)\s*[:\-–]?\s*(.+)", text, re.I)
    if not label:
        return "", ""
    tail = re.split(r"\b(?:Admission|Doors\b|Tickets?\b|For more)\b", label.group(1), maxsplit=1, flags=re.I)[0]
    segments = [s.strip() for s in re.split(r"[/;]", tail) if s.strip()]
    wd = (weekday or "").lower()[:3]
    chosen = ""
    for seg in segments:
        if wd and wd in seg.lower():
            chosen = seg
            break
    if not chosen:
        chosen = segments[0] if segments else ""
    m = _FAIR_TIME_RE.search(chosen)
    if not m:
        return "", ""
    start_ampm = m.group(3) or m.group(6)
    end_ampm = m.group(6) or m.group(3)
    return (_fmt_clock(m.group(1), m.group(2), start_ampm.upper()),
            _fmt_clock(m.group(4), m.group(5), end_ampm.upper()))


def _fairgrounds_cost(text):
    best = ""
    best_score = -1
    for m in re.finditer(r"Admission\b", text, re.I):
        tail = text[m.end():].lstrip(" :/-")
        head = tail[:60].lower()
        score = 0
        if "$" in head:
            score += 3
        if "free" in head:
            score += 2
        if "adults" in head or "children" in head or "kids" in head:
            score += 1
        if score > best_score:
            best, best_score = tail, score
    if not best:
        return ""
    cut = re.search(r"\b(?:Cash|Credit|Card|Online payments?|Tickets? available|www\.|http|"
                    r"For more|Advanced tickets?|Buy advanced|Visa|Mastercard|Event Time)\b", best, re.I)
    if cut:
        best = best[:cut.start()]
    best = re.sub(r"\s+", " ", best).strip(" ,;:-")
    if not best:
        return ""
    if re.fullmatch(r"(?i)free\.?", best):
        return "Free"
    return best[:160]


def parse_fairgrounds(html, start, end, source="fairgrounds"):
    """Parse the NC State Fairgrounds calendar tabs into per-day rows."""
    soup = BeautifulSoup(html, "html.parser")
    years = _fairgrounds_years(soup)
    rows = []
    for pane in soup.select("div.tab-pane"):
        m = re.search(r"Tab-([A-Za-z]+)-", pane.get("id", ""))
        if not m:
            continue
        month = _month_index(m.group(1))
        year = years.get(m.group(1).lower())
        if not month or not year:
            continue
        for tr in pane.select("tr"):
            tds = tr.select("td")
            if len(tds) < 3:
                continue
            date_txt = re.sub(r"\s+", " ", tds[0].get_text(" ", strip=True)).strip()
            dm = re.fullmatch(r"(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?", date_txt)
            if not dm:
                continue
            day1 = int(dm.group(1))
            day2 = int(dm.group(2) or day1)
            cell = tds[1]
            strong = cell.select_one("strong")
            title = _clean(strong.get_text(" ", strip=True)) if strong else ""
            if not title:
                para = cell.select_one("p")
                title = _clean(para.get_text(" ", strip=True)) if para else ""
            if len(title) < 4:
                continue
            if FAIRGROUNDS_EXCLUDE_RE.search(title):
                continue
            full_text = _clean(cell.get_text(" ", strip=True))
            rest = full_text[len(title):].strip() if full_text.startswith(title) else full_text
            desc_cut = re.search(r"\b(?:Event\s*Time|Event\s*Hours|Admission|Doors\b)\b", rest, re.I)
            description = rest[:desc_cut.start()].strip() if desc_cut else rest
            building = _clean(tds[2].get_text(" ", strip=True))
            venue = f"{building}, NC State Fairgrounds" if building else "NC State Fairgrounds"
            cost = _fairgrounds_cost(full_text)
            tags = ["fairgrounds", "fair"]
            lowered = f"{title} {rest}".lower()
            if "festival" in lowered:
                tags.append("festival")
            if re.search(r"\breptile|exotic animal|\bcat show|\bpet", lowered):
                tags.append("animals")
            if re.search(r"\btrain|lego|pokémon|pokemon|toy", lowered):
                tags.append("toys")
            for day in range(day1, day2 + 1):
                try:
                    d = date(year, month, day)
                except ValueError:
                    continue
                if not _in_range(d, start, end):
                    continue
                time_hint, time_end = _fairgrounds_time(full_text, d.strftime("%A"))
                rows.append(_row(
                    source, title, FAIRGROUNDS_URL, venue, "Raleigh", d,
                    time_hint=time_hint, time_end=time_end, cost=cost, tags=tags,
                    description=description))
    return rows


def scrape_fairgrounds():
    fe = _fetch()
    start, end = fe.get_date_range()
    soup = fe.get(FAIRGROUNDS_URL)
    rows = parse_fairgrounds(str(soup), start, end)
    if not soup.select("div.tab-pane"):
        raise RuntimeError("fairgrounds calendar markup missing")
    return rows


# ============================================================================
# WordPress 'The Events Calendar' museums and gardens
# ============================================================================

FAMILY_RE = re.compile(
    r"\b(?:family|families|kids?|children|child|youth|toddler|preschool|"
    r"all\s+ages|story\s*time|camp|open\s+studio|second\s+sunday|"
    r"school'?s\s+out|fiddleheads)\b", re.I)


def _tribe_times(ev):
    start = ev.get("start_date", "")
    end_str = ev.get("end_date", "")
    time_hint = time_end = ""
    d = None
    try:
        dt = datetime.fromisoformat(str(start).replace(" ", "T"))
        d = dt.date()
        time_hint = dt.strftime("%I:%M %p").lstrip("0") if (dt.hour or dt.minute) else ""
    except ValueError:
        pass
    try:
        dt_end = datetime.fromisoformat(str(end_str).replace(" ", "T"))
        time_end = dt_end.strftime("%I:%M %p").lstrip("0") if (dt_end.hour or dt_end.minute) else ""
    except ValueError:
        pass
    return d, time_hint, time_end


def parse_tribe_events(events, source, default_venue, default_city, start, end,
                       family_only=True, family_words=None):
    """Convert Tribe API event dicts into raw rows."""
    rows = []
    words = family_words or FAMILY_RE
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        title = _clean(ev.get("title", ""))
        if not title:
            continue
        cats = [c.get("name", "") for c in ev.get("categories", []) if isinstance(c, dict)]
        tags = [t.get("name", "") for t in ev.get("tags", []) if isinstance(t, dict)]
        joined = " ".join(cats + tags)
        if family_only and not words.search(f"{title} {joined}"):
            continue
        d, time_hint, time_end = _tribe_times(ev)
        if not _in_range(d, start, end):
            continue
        venue = ev.get("venue") if isinstance(ev.get("venue"), dict) else {}
        cost = ev.get("cost", "") or ""
        if isinstance(cost, list):
            cost = " ".join(str(c) for c in cost if c)
        image = ""
        img = ev.get("image")
        if isinstance(img, dict):
            image = img.get("url", "")
        elif isinstance(img, str):
            image = img
        desc = _clean(ev.get("description") or "")
        rows.append(_row(
            source, title, ev.get("url", ""),
            venue.get("venue") or default_venue,
            venue.get("city") or default_city,
            d, time_hint=time_hint, time_end=time_end, cost=str(cost),
            tags=["museum", "family"] + [c for c in cats + tags if c],
            description=desc, image=image,
            ages=eu.extract_ages(f"{title} {desc} {joined}")))
    return rows


def _tribe_request(url, start, end):
    fe = _fetch()
    payload = fe.get_json(url, params={
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "per_page": 50, "status": "publish",
    })
    if not isinstance(payload, dict) or "events" not in payload:
        raise RuntimeError(f"Tribe response missing events for {url}")
    return payload["events"]


def _detail_meta(fe, url, source_key, cap=12):
    """Fetch an event detail page for meta description/image within a cap."""
    if not url:
        return "", ""
    caps = fe.DETAIL_CAPS
    caps.setdefault(source_key, cap)
    if not fe._detail_budget(source_key):
        return "", ""
    try:
        soup = fe.get(url)
    except Exception:
        return "", ""
    desc = ""
    for sel in ('meta[name="description"]', 'meta[property="og:description"]'):
        el = soup.select_one(sel)
        if el and el.get("content"):
            desc = el.get("content").strip()
            break
    image = ""
    for sel in ('meta[property="og:image"]', 'meta[name="twitter:image"]'):
        el = soup.select_one(sel)
        if el and el.get("content"):
            image = el.get("content").strip()
            break
    return desc, image


def scrape_nasher():
    fe = _fetch()
    start, end = fe.get_date_range()
    events = _tribe_request("https://nasher.duke.edu/wp-json/tribe/events/v1/events", start, end)
    rows = parse_tribe_events(
        events, "nasher", "Nasher Museum of Art at Duke University", "Durham", start, end)
    for row in rows:
        if not row["description"] or not row["image"]:
            desc, image = _detail_meta(fe, row["url"], "nasher")
            if desc and not row["description"]:
                row["description"] = eu.clean_description(desc)
            if image and not row["image"] and image.startswith("https://"):
                row["image"] = image
        if not row["ages"]:
            row["ages"] = eu.extract_ages(row["description"])
    return rows


# ============================================================================
# NC Museum of History events page (Drupal sections)
# ============================================================================

NCMH_URL = "https://www.ncmuseumofhistory.org/events-and-programs"
NCMH_DATE_RE = re.compile(
    r"([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})\s*[—–-]\s*(.+)$")
NCMH_FAMILY_RE = re.compile(
    r"\b(?:family|families|kids?|children|youth|grades?\s+[kK0-9]|all\s+ages|"
    r"festival|celebration|hands-on)\b", re.I)
NCMH_BODY_DATE_RE = re.compile(
    r"((?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+"
    r"[A-Z][a-z]+\s+\d{1,2},\s+\d{4},\s*\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?"
    r"\s*[–\-—]\s*\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?)", re.I)


def _ncmh_title(body, fallback):
    m = re.search(
        r"(?:Add To Calendar|More Information|Register Here|Registration details coming soon\.?)\s*"
        r"(.*?)\s+(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),",
        body)
    if m and len(m.group(1)) > 3:
        return m.group(1).strip()
    return fallback


def parse_ncmh(html, start, end, source="ncmuseumofhistory"):
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for sec in soup.select("div.paragraph--type--section"):
        head_el = sec.select_one("h2.section-title")
        if not head_el:
            continue
        head = _clean(head_el.get_text(" ", strip=True))
        m = NCMH_DATE_RE.match(head)
        if not m:
            continue
        month = _month_index(m.group(1))
        if not month:
            continue
        try:
            d = date(int(m.group(3)), month, int(m.group(2)))
        except ValueError:
            continue
        if not _in_range(d, start, end):
            continue
        body = _clean(sec.get_text(" ", strip=True))
        if body.startswith(head):
            body = body[len(head):].strip()
        title = _ncmh_title(body, _clean(m.group(4)))
        if len(title) < 4:
            continue
        loc_m = re.search(
            r"Location:\s*(.+?)(?=\s+(?:Grades?|Ages?|Cost:|\$|FREE\b|Free\b|Register|Registration|Presented|"
            r"Join\b|The\s+North\s+Carolina|Best\s+of)|$)", body)
        location = loc_m.group(1).strip(" ,") if loc_m else ""
        if re.match(r"(?i)^virtual\b", location):
            continue
        if not NCMH_FAMILY_RE.search(f"{title} {body}"):
            continue
        time_hint = time_end = ""
        tm = re.search(
            r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?\s*[–\-—]\s*"
            r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", body, re.I)
        if tm:
            time_hint = _fmt_clock(tm.group(1), tm.group(2), tm.group(3).upper() + "M")
            time_end = _fmt_clock(tm.group(4), tm.group(5), tm.group(6).upper() + "M")
        cost = ""
        if re.search(r"\bFREE\b|\bFree\b", body):
            cost = "Free"
        else:
            cm = re.search(r"Cost:\s*(\$\d+(?:\.\d+)?(?:\s*[–-]\s*\$\d+)?)", body)
            if cm:
                cost = cm.group(1)
        venue = location.split(",")[0].strip() if location else ""
        city = eu.detect_city(location) if location else ""
        link = ""
        for a in sec.select("a[href]"):
            href = a.get("href", "")
            if not href or href.startswith("#") or "eventbrite" in href:
                continue
            link = href
            break
        if not link:
            for a in sec.select("a[href]"):
                href = a.get("href", "")
                if href and not href.startswith("#"):
                    link = href
                    break
        link = urljoin("https://www.ncmuseumofhistory.org/", link) if link.startswith("/") else link
        img_el = sec.select_one("img[src]")
        image = img_el.get("src", "") if img_el else ""
        date_m = NCMH_BODY_DATE_RE.search(body)
        if loc_m:
            desc = body[loc_m.end():]
        elif date_m:
            desc = body[date_m.end():]
        else:
            desc = body
        desc = desc.strip()
        desc = re.sub(r"^(?:Grades?|Ages?)\s*[Kk0-9]+(?:\s*[-–]\s*[Kk0-9]+)?,?\s*", "", desc).strip()
        desc = re.sub(r"^(?:FREE|Free|Cost:\s*\$\d+(?:\.\d+)?)\s*", "", desc).strip()
        desc = re.sub(r"^Speaker:\s*[^.]{0,80}?(?=[A-Z][a-z]+\s+[a-z]+|[A-Z]{2,})", "", desc).strip()
        rows.append(_row(
            source, title, link or NCMH_URL, venue, city, d,
            time_hint=time_hint, time_end=time_end, cost=cost,
            tags=["museum", "history", "family"], description=desc, image=image,
            ages=eu.extract_ages(body)))
    return rows


def scrape_ncmuseumofhistory():
    fe = _fetch()
    start, end = fe.get_date_range()
    soup = fe.get(NCMH_URL)
    if not soup.select("div.paragraph--type--section"):
        raise RuntimeError("ncmuseumofhistory markup missing")
    return parse_ncmh(str(soup), start, end)


# ============================================================================
# Museum of Life and Science events page
# ============================================================================

LIFEANDSSCIENCE_URL = "https://www.lifeandscience.org/explore/events/"
_LIFE_DATE_RE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan\.?|Feb\.?|Mar\.?|Apr\.?|May\.?|Jun\.?|Jul\.?|Aug\.?|Sep\.?|Oct\.?|Nov\.?|Dec\.?)\s+(\d{1,2})\b")
_LIFE_SKIP_RE = re.compile(r"\b(?:adult\s+workshops?|teen\s+science|workshops?)\b", re.I)


def parse_lifeandscience(html, start, end, source="lifeandscience"):
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for art in soup.select("article.explore-post"):
        link_el = art.select_one("a.explore-post__link")
        url = link_el.get("href", "") if link_el else ""
        title_el = art.select_one(".explore-post__title")
        title = _clean(title_el.get_text(" ", strip=True)) if title_el else ""
        if len(title) < 4 or not url:
            continue
        if _LIFE_SKIP_RE.search(title):
            continue
        desc_el = art.select_one(".explore-post__description")
        if not desc_el:
            continue
        date_text = _clean(desc_el.select_one("strong").get_text(" ", strip=True)) if desc_el.select_one("strong") else ""
        price_el = desc_el.select_one("em")
        cost = _clean(price_el.get_text(" ", strip=True)) if price_el else ""
        full = _clean(desc_el.get_text(" ", strip=True))
        description = full
        for part in (date_text, cost):
            if part:
                description = description.replace(part, " ", 1)
        description = re.sub(r"\s+", " ", description).strip(" ,;:-")
        found = _LIFE_DATE_RE.findall(date_text or full)
        dates = []
        for mon, day in found:
            hint = f"{mon.rstrip('.')[:3]} {int(day)}"
            for d in eu.resolve_dates(hint, start, end):
                if d not in dates:
                    dates.append(d)
        if not dates:
            continue
        tm = re.search(
            r"(\d{1,2})(?::(\d{2}))?\s*[–\-—]\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)", full, re.I)
        time_hint = time_end = ""
        if tm:
            ampm = tm.group(5).upper()
            time_hint = _fmt_clock(tm.group(1), tm.group(2), ampm)
            time_end = _fmt_clock(tm.group(3), tm.group(4), ampm)
        img_el = art.select_one("img[src]")
        image = img_el.get("src", "") if img_el else ""
        for d in sorted(dates):
            rows.append(_row(
                source, title, url, "Museum of Life and Science", "Durham", d,
                time_hint=time_hint, time_end=time_end, cost=cost,
                tags=["museum", "science", "family"], description=description,
                image=image, ages=eu.extract_ages(f"{title} {description}")))
    return rows


def scrape_lifeandscience():
    fe = _fetch()
    start, end = fe.get_date_range()
    soup = fe.get(LIFEANDSSCIENCE_URL)
    if not soup.select("article.explore-post"):
        raise RuntimeError("lifeandscience events markup missing")
    return parse_lifeandscience(str(soup), start, end)


# ============================================================================
# College athletics (Sidearm Sports schedule pages + NCCU JSON-LD)
# ============================================================================

COLLEGE_SCHOOLS = (
    ("https://gopack.com", "NC State", "Raleigh"),
    ("https://goheels.com", "UNC", "Chapel Hill"),
    ("https://goduke.com", "Duke", "Durham"),
)
COLLEGE_SPORTS = (
    ("mens-basketball", "Men's Basketball", "basketball", False),
    ("womens-basketball", "Women's Basketball", "basketball", False),
    ("womens-gymnastics", "Gymnastics", "gymnastics", False),
    ("baseball", "Baseball", "baseball", True),
    ("softball", "Softball", "softball", True),
    ("mens-lacrosse", "Men's Lacrosse", "lacrosse", False),
    ("womens-lacrosse", "Women's Lacrosse", "lacrosse", False),
)
NCCU_SPORTS = (
    ("mens-basketball", "Men's Basketball", "basketball", False),
    ("womens-basketball", "Women's Basketball", "basketball", False),
    ("baseball", "Baseball", "baseball", True),
    ("softball", "Softball", "softball", True),
)
NCCU_SITE = "https://nccueaglepride.com"


def _resolve_scalar(arr, value, depth=0):
    while isinstance(value, int) and 0 <= value < len(arr) and depth < 6:
        value = arr[value]
        depth += 1
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return None


def _resolve_title(arr, value, depth=0):
    while isinstance(value, int) and 0 <= value < len(arr) and depth < 6:
        value = arr[value]
        depth += 1
    if isinstance(value, dict):
        title = _resolve_scalar(arr, value.get("title"))
        if isinstance(title, str):
            return title.strip()
    return ""


def parse_sidearm_payload(arr):
    """Extract game dicts from a Sidearm Nuxt SSR payload array."""
    games = []
    for item in arr or []:
        if not (isinstance(item, dict) and "date" in item and "location_indicator" in item
                and "at_vs" in item):
            continue
        game = {
            "date": _resolve_scalar(arr, item.get("date")),
            "time": _resolve_scalar(arr, item.get("time")),
            "location": _resolve_scalar(arr, item.get("location")),
            "home_away": _resolve_scalar(arr, item.get("location_indicator")),
            "at_vs": _resolve_scalar(arr, item.get("at_vs")),
            "opponent": _resolve_title(arr, item.get("opponent")),
            "facility": _resolve_title(arr, item.get("facility")),
            "image": _resolve_scalar(arr, item.get("event_image")),
            "game_center_link": _resolve_scalar(arr, item.get("game_center_link")),
        }
        if isinstance(game["date"], str) and re.match(r"^\d{4}-\d{2}-\d{2}", game["date"]):
            games.append(game)
    return games


def _nuxt_payload(soup):
    script = soup.find("script", id="__NUXT_DATA__")
    if not script or not script.string:
        return None
    try:
        return json.loads(script.string)
    except ValueError:
        return None


def parse_nccu_jsonld(payload):
    """Convert NCCU's SportsEvent JSON-LD into the shared college game shape."""
    games = []
    items = payload if isinstance(payload, list) else [payload]
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        m = re.search(r"\s(?:Vs|At)\s+(.+)$", name)
        if not m or " Vs " not in name:
            continue
        try:
            dt = datetime.fromisoformat(str(item.get("startDate") or ""))
        except ValueError:
            continue
        loc = item.get("location") if isinstance(item.get("location"), dict) else {}
        games.append({
            "date": dt.date().isoformat(),
            "time": dt.strftime("%I:%M %p").lstrip("0") if (dt.hour or dt.minute) else "",
            "opponent": m.group(1).strip(),
            "facility": loc.get("name") or "",
            "image": "",
            "game_center_link": "",
        })
    return games


def _is_event_title(opponent):
    return bool(re.search(
        r"\b(?:debut|invite|invitational|classic|meet|showcase|championship|quad|tri|open)\b",
        opponent or "", re.I))


def _college_game_rows(school, city, sport_label, sport_tag, opener_only, games,
                       schedule_url, start, end, source="collegesports"):
    home = [g for g in games if g.get("opponent") and g.get("date")]
    if not home:
        return []
    if opener_only:
        first = date.fromisoformat(min(g["date"][:10] for g in home))
        home = [g for g in home
                if first <= date.fromisoformat(g["date"][:10]) <= first + timedelta(days=3)]
    slots = {}
    order = []
    for g in home:
        try:
            d = date.fromisoformat(g["date"][:10])
        except ValueError:
            continue
        if not _in_range(d, start, end):
            continue
        if not opener_only and d.weekday() not in (4, 5, 6):
            continue
        time_hint = g.get("time") if re.search(r"[ap]\.?\s*m", g.get("time") or "", re.I) else _norm_time(g.get("time"))
        key = (d, time_hint, g.get("facility") or "")
        if key not in slots:
            slots[key] = {"date": d, "time": time_hint, "venue": g.get("facility") or "",
                          "opponents": [], "url": g.get("url") or schedule_url,
                          "image": g.get("image") or ""}
            order.append(key)
        if g["opponent"] not in slots[key]["opponents"]:
            slots[key]["opponents"].append(g["opponent"])
    rows = []
    for key in order:
        slot = slots[key]
        opps = slot["opponents"]
        if len(opps) > 1 or _is_event_title(opps[0]):
            title = f"{school} {sport_label}: {', '.join(opps)}"
        else:
            title = f"{school} {sport_label} vs. {opps[0]}"
        description = f"{school} hosts {', '.join(opps)} in {sport_label.lower()}"
        description += f" at {slot['venue']}." if slot["venue"] else "."
        rows.append(_row(
            source, title, slot["url"], slot["venue"], city, slot["date"],
            time_hint=slot["time"], cost="", tags=["sports", "college", sport_tag],
            description=description, image=slot["image"]))
    return rows


def _college_rows(site, school, city, sport_label, sport_tag, opener_only,
                  payload, schedule_url, start, end, source="collegesports"):
    games = []
    for g in parse_sidearm_payload(payload):
        if g.get("home_away") != "H":
            continue
        link = g.get("game_center_link") or ""
        games.append({
            "date": g["date"][:10],
            "time": _norm_time(g.get("time")),
            "opponent": g.get("opponent") or "",
            "facility": g.get("facility") or "",
            "image": g.get("image") or "",
            "url": urljoin(site + "/", link.lstrip("/")) if link else schedule_url,
        })
    return _college_game_rows(school, city, sport_label, sport_tag, opener_only, games,
                              schedule_url, start, end, source)


def scrape_collegesports():
    fe = _fetch()
    start, end = fe.get_date_range()
    rows = []
    errors = 0
    attempts = 0
    for site, school, city in COLLEGE_SCHOOLS:
        for slug, label, tag, opener_only in COLLEGE_SPORTS:
            schedule_url = f"{site}/sports/{slug}/schedule"
            attempts += 1
            try:
                soup = fe.get(schedule_url)
            except Exception:
                errors += 1
                continue
            payload = _nuxt_payload(soup)
            if payload is None:
                errors += 1
                continue
            rows.extend(_college_rows(site, school, city, label, tag, opener_only,
                                      payload, schedule_url, start, end))
    for slug, label, tag, opener_only in NCCU_SPORTS:
        schedule_url = f"{NCCU_SITE}/sports/{slug}/schedule"
        attempts += 1
        try:
            soup = fe.get(schedule_url)
        except Exception:
            errors += 1
            continue
        scripts = soup.select('script[type="application/ld+json"]')
        games = []
        for sc in scripts:
            raw = sc.string or ""
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            games.extend(parse_nccu_jsonld(data))
        if not games:
            errors += 1
            continue
        rows.extend(_college_game_rows("NCCU", "Durham", label, tag, opener_only, games,
                                       schedule_url, start, end))
    if not rows and errors == attempts:
        raise RuntimeError("all college schedule pages failed")
    seen, out = set(), []
    for r in rows:
        key = (r["venue"], r["event_date"], r["time_hint"], r["title"])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


# ============================================================================
# Minor-league baseball (MLB Stats API): Durham Bulls, Wilson Warbirds
# ============================================================================

MILB_TEAMS = (
    {"team_id": 234, "sport_id": 11, "name": "Durham Bulls", "city": "Durham",
     "venue": "Durham Bulls Athletic Park", "url": "https://www.milb.com/durham"},
    {"team_id": 249, "sport_id": 14, "name": "Wilson Warbirds", "city": "Wilson",
     "venue": "Wilson Ballpark", "url": "https://www.milb.com/wilson"},
)


def parse_mlb_schedule(payload, team, start, end, source="milb"):
    rows = []
    for day in (payload or {}).get("dates", []) or []:
        for g in day.get("games", []) or []:
            teams = g.get("teams", {}) or {}
            home = teams.get("home", {}).get("team", {}) or {}
            away = teams.get("away", {}).get("team", {}) or {}
            if home.get("id") != team["team_id"]:
                continue
            d, time_hint = _utc_to_et(g.get("gameDate", ""))
            if d is None:
                try:
                    d = date.fromisoformat(str(g.get("officialDate", ""))[:10])
                except ValueError:
                    continue
            if not _in_range(d, start, end):
                continue
            venue = (g.get("venue") or {}).get("name") or team["venue"]
            away_name = away.get("name", "")
            if not away_name:
                continue
            rows.append(_row(
                source, f"{team['name']} vs. {away_name}", team["url"], venue, team["city"], d,
                time_hint=time_hint, cost="", tags=["sports", "baseball"],
                description=f"The {team['name']} host the {away_name} at {venue}."))
    return rows


def scrape_milb():
    fe = _fetch()
    start, end = fe.get_date_range()
    rows = []
    failures = 0
    for team in MILB_TEAMS:
        try:
            payload = fe.get_json(
                "https://statsapi.mlb.com/api/v1/schedule",
                params={"sportId": team["sport_id"], "teamId": team["team_id"],
                        "startDate": start.isoformat(), "endDate": end.isoformat(),
                        "hydrate": "venue,team"})
        except Exception:
            failures += 1
            continue
        rows.extend(parse_mlb_schedule(payload, team, start, end))
    if failures == len(MILB_TEAMS):
        raise RuntimeError("MLB Stats API schedule failed for all teams")
    return rows


# ============================================================================
# Carolina Hurricanes (NHL API)
# ============================================================================

NHL_SCHEDULE_URL = "https://api-web.nhle.com/v1/club-schedule-season/CAR/20262027"
NHL_TEAM_PAGE = "https://www.nhl.com/hurricanes/tickets/"


def parse_nhl_schedule(payload, start, end, source="nhl_canes"):
    rows = []
    for g in (payload or {}).get("games", []) or []:
        home = g.get("homeTeam") or {}
        away = g.get("awayTeam") or {}
        if home.get("abbrev") != "CAR":
            continue
        try:
            d = date.fromisoformat(str(g.get("gameDate", ""))[:10])
        except ValueError:
            continue
        if not _in_range(d, start, end):
            continue
        _, time_hint = _utc_to_et(g.get("startTimeUTC", ""))
        away_name = " ".join(
            p for p in ((away.get("placeName") or {}).get("default", ""),
                        (away.get("commonName") or {}).get("default", "")) if p)
        if not away_name:
            continue
        venue = (g.get("venue") or {}).get("default") or "Lenovo Center"
        url = g.get("ticketsLink") or NHL_TEAM_PAGE
        if not url.startswith("https://"):
            url = NHL_TEAM_PAGE
        rows.append(_row(
            source, f"Carolina Hurricanes vs. {away_name}", url, venue, "Raleigh", d,
            time_hint=time_hint, cost="", tags=["sports", "hockey", "nhl"],
            description=f"The Carolina Hurricanes host the {away_name} at {venue}."))
    return rows


def scrape_nhl_canes():
    fe = _fetch()
    start, end = fe.get_date_range()
    payload = fe.get_json(NHL_SCHEDULE_URL)
    if not isinstance(payload, dict) or "games" not in payload:
        raise RuntimeError("NHL schedule response missing games")
    return parse_nhl_schedule(payload, start, end)


SOURCES = {
    "fairgrounds": scrape_fairgrounds,
    "nasher": scrape_nasher,
    "ncmuseumofhistory": scrape_ncmuseumofhistory,
    "lifeandscience": scrape_lifeandscience,
    "collegesports": scrape_collegesports,
    "milb": scrape_milb,
    "nhl_canes": scrape_nhl_canes,
}
