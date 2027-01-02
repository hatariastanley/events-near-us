"""Western Wake sources: Apex, Cary, Holly Springs, Fuquay-Varina, Morrisville,
Garner, New Hill, Angier, Pittsboro.

Each entry in SOURCES takes no arguments and returns raw rows in the schema
scripts/fetch_events.py writes to data/raw_events.json. The fetch helpers
(get/get_json/_request, robots + rate limits, detail budgets, the CivicPlus and
The Events Calendar scrapers) live in fetch_events and are imported inside the
callables so importing this module never imports fetch_events.
"""

import json
import re
import sys
from datetime import date, datetime, timedelta

try:
    from scripts import event_utils as eu
except ImportError:  # pragma: no cover - when scripts/ is on sys.path directly
    import event_utils as eu


def _fe():
    try:
        from scripts import fetch_events as fe
    except ImportError:  # pragma: no cover
        import fetch_events as fe
    return fe


def _browser_headers(fe):
    """fe.UA plus the navigation hints Akamai needs on the town sites."""
    headers = dict(fe.UA)
    headers.update({
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
    })
    return headers


def _soup(html):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html, "html.parser")


def _row(source, title, url, venue, city, event_date, time_hint="", time_end="",
         cost="", tags=None, description="", image="", ages=""):
    d = date.fromisoformat(event_date)
    return {
        "title": title,
        "url": url,
        "venue": venue,
        "city": city,
        "time_hint": time_hint,
        "time_end": time_end,
        "cost": cost,
        "source": source,
        "tags": list(tags or []),
        "day_hint": d.strftime("%a").lower()[:3],
        "date_hint": f"{d.strftime('%b')} {d.day}",
        "event_date": event_date,
        "image": image,
        "description": description,
        "ages": ages,
    }


def _clock(dt):
    """'2:00 PM' from a datetime — matches the rest of the pipeline."""
    return dt.strftime("%I:%M %p").lstrip("0")


# ---------------------------------------------------------------------------
# events.raleigh.com — Raleigh.com Events city pages (JSON-LD per detail page)
# ---------------------------------------------------------------------------

FAMILY_RE = re.compile(
    r"kid|child|family|toddler|preschool|story|puppet|festival|fair\b|circus|magic|"
    r"lego|block|train|animal|zoo|farm|egg|hunt|science|craft|art\b|paint|dance|"
    r"music|concert|movie|film|theat|play\b|show|hike|nature|garden|santa|easter|"
    r"halloween|kwanza|lantern|book|comic|game|sport|skate|swim|storytime|junior|"
    r"teen|youth|camp|workshop|class for|sing|pajama|party", re.I)

NOT_FAMILY_RE = re.compile(
    r"league|adults?\b|21\+|18\+|happy hour|trivia|dating|networking|"
    r"business|entrepreneur|real estate|investment|wine tasting|brewery tour|"
    r"book club|senior|genealog|memoir|estate plan|medicare|mahjong", re.I)

STRONG_FAMILY_RE = re.compile(
    r"kids?\b|children|child|family|families|toddler|preschool|story ?time|"
    r"stories|storyteller|puppet|youth|junior|teens?\b|camp\b|festival|"
    r"fair\b|circus|magic|egg hunt|fun run|parade|carnival|lego|train|animals?|"
    r"zoo\b|petting|farm|parent[-\u2013]child|craft|arts? cart|hike|nature|"
    r"movie night|science", re.I)

ADULT_VENUE_RE = re.compile(r"senior|adult|21\+|bar\b|brewery|winery|taproom",
                            re.I)


def _events_raleigh_detail(html, url, fallback_city=""):
    """One raw row from an events.raleigh.com detail page, or None."""
    soup = _soup(html)
    data = None
    for sc in soup.select('script[type="application/ld+json"]'):
        raw = sc.string or sc.get_text() or ""
        if '"Event"' not in raw:
            continue
        try:
            blob = json.loads(raw)
        except Exception:
            continue
        items = blob if isinstance(blob, list) else blob.get("@graph", [blob])
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "Event":
                data = item
                break
        if data:
            break
    if not data:
        return None
    name = eu.clean_title(data.get("name") or "")
    start = data.get("startDate") or ""
    if not name or not start:
        return None
    try:
        start_dt = datetime.fromisoformat(start)
    except ValueError:
        return None
    end_dt = None
    if data.get("endDate"):
        try:
            end_dt = datetime.fromisoformat(data["endDate"])
        except ValueError:
            end_dt = None
    place = data.get("location") or {}
    if not isinstance(place, dict):
        place = {}
    address = place.get("address")
    if not isinstance(address, dict):
        address = {}
    venue = eu.clean_text(place.get("name") or "")
    city = eu.clean_text(address.get("addressLocality") or "") or fallback_city
    offers = data.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    price = offers.get("price")
    cost = ""
    if data.get("isAccessibleForFree") is True or price in (0, "0", 0.0):
        cost = "Free"
    elif price not in (None, ""):
        try:
            cost = f"${float(price):.0f}"
        except (TypeError, ValueError):
            cost = eu.clean_text(str(price))
    link = eu.clean_text(offers.get("url") or "") or url
    description = eu.clean_description(data.get("description") or "")
    image = ""  # the site serves one shared og:image, not a per-event photo
    all_day = (start_dt.hour, start_dt.minute) == (0, 0) and (
        end_dt is None or (end_dt.hour, end_dt.minute) == (0, 0))
    row = _row(
        "eventsraleigh", name, link, venue, city, start_dt.date().isoformat(),
        time_hint="" if all_day else _clock(start_dt),
        time_end="" if all_day or end_dt is None else _clock(end_dt),
        cost=cost, tags=["eventsraleigh"], description=description, image=image,
        ages=eu.extract_ages(f"{name} {description}"),
    )
    if ADULT_VENUE_RE.search(venue) or NOT_FAMILY_RE.search(name):
        return None
    if not STRONG_FAMILY_RE.search(f"{name} {description}"):
        return None
    if row.get("ages") in ("Adults", "18+"):
        return None
    return row


RALEIGHCOM_CITIES = ("apex", "cary", "fuquay-varina", "garner", "holly-springs",
                     "morrisville", "pittsboro")
RALEIGHCOM_DETAIL_CAP = 90
DETAIL_LINK_RE = re.compile(r"/events/[^/\"']+/[^/\"']+/\d{4}-\d{2}-\d{2}")


def _events_raleigh_list(html):
    """Event detail URLs on one city listing page, plus the next-page link."""
    soup = _soup(html)
    urls, seen = [], set()
    for a in soup.select("a[href]"):
        href = a["href"]
        if DETAIL_LINK_RE.fullmatch(href) and href not in seen:
            seen.add(href)
            urls.append(href)
    nxt = soup.select_one('link[rel="next"]') or soup.select_one('a[rel="next"]')
    next_href = nxt.get("href") if nxt else ""
    return urls, next_href


def _events_raleigh():
    """Raleigh.com Events: city listing pages -> JSON-LD detail pages."""
    fe = _fe()
    start_date, end_date = fe.get_date_range()
    origin = "https://events.raleigh.com"
    rows, seen_rows = [], set()
    per_city = {}
    for city_slug in RALEIGHCOM_CITIES:
        per_city[city_slug] = []
        path = f"/events/{city_slug}"
        page_href = path
        for _ in range(4):
            if not page_href:
                break
            try:
                soup = fe.get(origin + page_href)
                html = str(soup)
            except Exception:
                if page_href == path and not per_city[city_slug]:
                    continue
                fe.PARTIAL_SOURCES.add("eventsraleigh")
                break
            links, nxt = _events_raleigh_list(html)
            for href in links:
                mon_day = href.rsplit("/", 1)[1]
                try:
                    d = date.fromisoformat(mon_day)
                except ValueError:
                    continue
                if not (start_date <= d <= end_date):
                    continue
                slug = href.split("/")[2]
                if NOT_FAMILY_RE.search(slug) or not FAMILY_RE.search(slug):
                    continue
                per_city[city_slug].append(
                    (origin + href, city_slug.replace("-", " ").title()))
            page_href = nxt.replace(origin, "") if nxt else ""
    queues = [list(per_city[c]) for c in RALEIGHCOM_CITIES]
    detail_used = 0
    while any(queues):
        for queue in queues:
            while queue:
                url, city = queue.pop(0)
                if url not in seen_rows:
                    break
            else:
                continue
            if detail_used >= RALEIGHCOM_DETAIL_CAP:
                fe.PARTIAL_SOURCES.add("eventsraleigh")
                queues = []
                break
            seen_rows.add(url)
            detail_used += 1
            try:
                html = fe._request(url).text
            except Exception:
                continue
            row = _events_raleigh_detail(html, url, city)
            if row:
                rows.append(row)
    if not rows:
        raise RuntimeError("events.raleigh.com returned no family events")
    return rows


# ---------------------------------------------------------------------------
# Town of Cary and Town of Garner — Vision Internet month grids
# ---------------------------------------------------------------------------

VISION_MEETING_RE = re.compile(
    r"council|commission|board|meeting|session|hearing|committee|task force|"
    r"advisory|budget|workshop for|training|interview|notice|election|"
    r"closed|holiday|closure|closed", re.I)
VISION_FAMILY_RE = re.compile(
    r"kid|child|family|toddler|preschool|story|puppet|festival|fest\b|fair\b|"
    r"circus|magic|lego|train|animal|zoo|farm|egg|hunt|science|craft|art\b|"
    r"paint|dance|music|concert|movie|film|theat|show|hike|nature|garden|"
    r"lantern|book|comic|game|sport|skate|swim|junior|youth|teen|"
    r"celebration|parade|fun|play\b|explore|adventure|star|astronom|bird|"
    r"wildlife|tree|plant|trail|walks?\b", re.I)
VISION_DATE_RE = re.compile(
    r"Scheduled events?,\s*(?:\w+day,\s*)?([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})")


def _vision_month_rows(html, source, origin, city, venue_hint, start_date, end_date):
    soup = _soup(html)
    rows = []
    for td in soup.select("td.calendar_day"):
        label = td.get("aria-label") or ""
        m = VISION_DATE_RE.search(label)
        if not m:
            continue
        try:
            d = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date()
        except ValueError:
            continue
        if not (start_date <= d <= end_date):
            continue
        for item in td.select(".calendar_item"):
            a = item.select_one("a.calendar_eventlink")
            if not a:
                continue
            title = eu.clean_title(a.get("title") or a.get_text(" ", strip=True))
            if len(title) < 4 or VISION_MEETING_RE.search(title):
                continue
            if not VISION_FAMILY_RE.search(title):
                continue
            t_el = item.select_one(".calendar_eventtime")
            t_text = eu.clean_text(t_el.get_text(" ", strip=True)) if t_el else ""
            time_hint = t_text.upper().replace(".", "") if t_text else ""
            href = a.get("href") or ""
            rows.append(_row(
                source, title, origin + href if href.startswith("/") else href,
                venue_hint, city, d.isoformat(), time_hint=time_hint,
                cost="", tags=[source], ages=eu.extract_ages(title),
            ))
    return rows


def _vision_calendar(source, origin, base_path, city, venue_hint):
    fe = _fe()
    start_date, end_date = fe.get_date_range()
    months = []
    cur = start_date.replace(day=1)
    while cur <= end_date:
        months.append((cur.month, cur.year))
        cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    rows, failed = [], 0
    for month, year in months:
        url = f"{origin}/{base_path}/-curm-{month}/-cury-{year}"
        try:
            html = fe._request(url, headers=_browser_headers(fe)).text
        except Exception:
            failed += 1
            continue
        rows.extend(_vision_month_rows(html, source, origin, city, venue_hint,
                                       start_date, end_date))
    if failed and failed < len(months):
        fe.PARTIAL_SOURCES.add(source)
    if not rows and failed == len(months):
        raise RuntimeError(f"{source} calendar months all failed")
    return rows


# ---------------------------------------------------------------------------
# Wake County parks — public program pages on wake.gov
# ---------------------------------------------------------------------------

WAKEPARKS = (
    ("Harris Lake County Park", "New Hill",
     "harris-lake-county-park/harris-lake-programs-events/harris-lake-public-programs"),
    ("Crowder County Park", "Apex",
     "crowder-county-park/crowder-programs-and-events/crowder-public-programs"),
    ("Historic Yates Mill County Park", "Raleigh",
     "historic-yates-mill-county-park/historic-yates-mill-programs-events/"
     "historic-yates-mill-public-programs"),
)
WAKEPARKS_BASE = ("https://www.wake.gov/departments-government/"
                  "parks-recreation-open-space/all-parks-trails/")

PARK_DATE_RE = re.compile(
    r"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s*)?"
    r"([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+"
    r"(\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?\s*[\u2013\u2014-]\s*"
    r"(?:\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?|noon|midnight))",
    re.I)
TIME_SPEC_RE = re.compile(
    r"(?P<start>\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?)\s*[\u2013\u2014-]\s*"
    r"(?P<end>\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?|noon|midnight)", re.I)


def _park_time(spec):
    """('1:00 PM', '2:00 PM') from '1-2 p.m.'; ('', '') when unreadable."""
    m = TIME_SPEC_RE.search(spec)
    if not m:
        return "", ""
    start_raw, end_raw = m.group("start").strip(), m.group("end").strip()
    end_low = end_raw.lower()
    if "p.m" in end_low or "pm" in end_low or end_low == "noon":
        meridiem = "PM"
    elif "a.m" in end_low or "am" in end_low or end_low == "midnight":
        meridiem = "AM"
    else:
        meridiem = ""

    def fmt(raw, mer):
        raw = raw.lower().replace(".", "").replace(" ", "")
        ampm = ""
        if raw.endswith("am") or raw.endswith("pm"):
            ampm, raw = raw[-2:].upper(), raw[:-2]
        ampm = ampm or mer
        if ":" in raw:
            h, mi = raw.split(":", 1)
        else:
            h, mi = raw, "00"
        if not ampm or not h.isdigit():
            return ""
        hour = int(h) % 12
        if ampm == "PM":
            hour += 12
        try:
            return datetime(2000, 1, 1, hour, int(mi)).strftime("%I:%M %p").lstrip("0")
        except ValueError:
            return ""

    start = fmt(start_raw, meridiem)
    if end_low in ("noon", "midnight"):
        end = "12:00 PM" if end_low == "noon" else "12:00 AM"
    else:
        end = fmt(end_raw, meridiem)
    return start, end


def _park_dates(text, start_date):
    """[(date, time_spec, date_text)] for every dated line in a block."""
    out = []
    for m in PARK_DATE_RE.finditer(eu.clean_text(text)):
        mon = eu.MONTHS.get(m.group(1)[:3].lower())
        if not mon:
            continue
        day = int(m.group(2))
        d = None
        for year in (start_date.year - 1, start_date.year, start_date.year + 1):
            try:
                cand = date(year, mon, day)
            except ValueError:
                continue
            if cand >= start_date - timedelta(days=30):
                d = cand
                break
        if d:
            out.append((d, m.group(3), m.group(0)))
    return out


def _park_link(links, d):
    """Registration link whose label names this date, else the first link."""
    month = d.strftime("%b")
    for label, href in links:
        if label and month.lower() in label.lower() and str(d.day) in label:
            return href
    return links[0][1] if links else ""


def _wakeparks_page(html, page_url, venue, city, start_date, end_date):
    """Program blocks on one wake.gov public-programs page."""
    soup = _soup(html)
    main = soup.select_one("#main-content") or soup
    programs, current, last_h4 = [], None, ""

    def new_program(title, subtitle=""):
        prog = {"title": title, "subtitle": subtitle, "dates": [], "desc": [],
                "links": [], "lines": [], "inline_dates": [], "closed": False}
        programs.append(prog)
        return prog

    for el in main.find_all(["h4", "h5", "p", "a"]):
        if el.name == "h4":
            parts = [eu.clean_text(p) for p in
                     re.split(r"<br[^>]*>", el.decode_contents())]
            parts = [p for p in parts if p]
            if not parts:
                continue
            last_h4 = parts[0]
            current = new_program(last_h4)
            for extra in parts[1:]:
                current["inline_dates"].extend(_park_dates(extra, start_date))
                current["lines"].append(extra)
            continue
        if current is None:
            continue
        text = eu.clean_text(el.get_text(" ", strip=True))
        if el.name == "h5":
            if not text:
                continue
            if current["dates"] or current["subtitle"]:
                current = new_program(last_h4, text)
            else:
                current["subtitle"] = text
            continue
        if el.name == "a":
            href = el.get("href") or ""
            if "Activity_Search" in href or "activity/search/detail" in href:
                current["links"].append((text, href))
                current["closed"] = True
            continue
        if not text or current["closed"]:
            continue
        current["lines"].append(text)
        found = _park_dates(text, start_date)
        if found:
            current["dates"].extend(found)
        elif len(text) > 40 and "Register for" not in text:
            current["desc"].append(text)

    rows = []
    for prog in programs:
        dates = prog["dates"] or prog["inline_dates"]
        if not dates:
            continue
        title = prog["title"]
        if prog["subtitle"]:
            title = f"{title}: {prog['subtitle']}"
        body = " ".join(prog["lines"])
        ages = eu.extract_ages(body)
        cost = ""
        if re.search(r"\bfree\b", body, re.I):
            cost = "Free"
        else:
            price = re.search(r"\$\s*\d+(?:\.\d{2})?", body)
            if price:
                cost = price.group(0).replace(" ", "")
        description = eu.clean_description(" ".join(prog["desc"][:2]))
        tags = ["Parks", "Nature"] if venue != "Historic Yates Mill County Park" \
            else ["Parks", "History"]
        for d, spec, _ in dates:
            if not (start_date <= d <= end_date):
                continue
            start_time, end_time = _park_time(spec)
            url = _park_link(prog["links"], d) or page_url
            if url.startswith("http://"):
                url = "https://" + url.split("://", 1)[1]
            rows.append(_row(
                "wakeparks", title, url, venue, city, d.isoformat(),
                time_hint=start_time, time_end=end_time, cost=cost, tags=tags,
                description=description, ages=ages,
            ))
    return rows


def _wakeparks():
    fe = _fe()
    start_date, end_date = fe.get_date_range()
    rows = []
    for venue, city, path in WAKEPARKS:
        url = WAKEPARKS_BASE + path
        try:
            html = fe._request(url).text
        except Exception as exc:
            print(f"wakeparks: {venue} failed ({exc})", file=sys.stderr)
            continue
        rows.extend(_wakeparks_page(html, url, venue, city, start_date, end_date))
    if not rows:
        raise RuntimeError("wakeparks returned no programs")
    return rows


# ---------------------------------------------------------------------------
# Town of Morrisville — OpenCities Events-directory listings
# ---------------------------------------------------------------------------

MORRISVILLE_LISTINGS = (
    "https://www.morrisvillenc.gov/Events-directory",
    "https://www.morrisvillenc.gov/Events-directory?dlv_OC+CL+Town+Events+Listing="
    "%28dd_OC+Event+Categories%3DKids+%26+family%29%28dd_OC+Composite+Date%3D0d%29",
)
MORRISVILLE_KEEP_TAGS = ("kids & family", "special events",
                         "exhibitions & festivals", "community events & fundraisers",
                         "youth events", "sports")
MORRISVILLE_DROP_TAGS = ("meetings", "seniors")
MORRISVILLE_NOISE_RE = re.compile(
    r"garbage|recycl|registration|workforce|closure|closed|holiday schedule|"
    r"trash|yard waste|program guide", re.I)
MORRISVILLE_DETAIL_CAP = 24
MORRISVILLE_DETAIL_RE = re.compile(
    r"Next date:\s*[A-Z][a-z]+,\s*[A-Z][a-z]+\s+\d{1,2},\s*\d{4}\s*\|\s*"
    r"(\d{1,2}:\d{2}\s*[AP]M)\s*(?:to|-|\u2013)\s*(\d{1,2}:\d{2}\s*[AP]M)?")


def _morrisville_list(html):
    """(title, url, date, description, address, tags) from a listing page."""
    soup = _soup(html)
    out = []
    for art in soup.select("div.list-item-container article, article"):
        a = art.select_one("a[href]")
        h2 = art.select_one(".list-item-title")
        if not (a and h2):
            continue
        title = eu.clean_title(h2.get_text(" ", strip=True))
        url = a.get("href", "")
        date_el = art.select_one(".list-item-block-date")
        if not date_el:
            continue
        day = (date_el.select_one(".part-date") or date_el).get_text(strip=True)
        mon = (date_el.select_one(".part-month") or date_el).get_text(strip=True)
        year = (date_el.select_one(".part-year") or date_el).get_text(strip=True)
        try:
            d = datetime.strptime(f"{mon} {day} {year}", "%b %d %Y").date()
        except ValueError:
            continue
        desc_el = art.select_one(".list-item-block-desc")
        addr_el = art.select_one(".list-item-address")
        tags = [t.strip(" ,&\xa0") for t in
                (art.select_one(".tagged-as-list").get_text("|", strip=True).split("|")
                 if art.select_one(".tagged-as-list") else [])]
        tags = [t for t in tags if t and t.lower().rstrip(":") != "tagged as"]
        out.append({
            "title": title, "url": url, "date": d,
            "description": eu.clean_description(
                desc_el.get_text(" ", strip=True) if desc_el else ""),
            "address": eu.clean_text(addr_el.get_text(" ", strip=True) if addr_el else ""),
            "tags": tags,
        })
    return out


def _morrisville_detail(html):
    """(time_hint, time_end, cost) from a Morrisville event page."""
    text = eu.clean_text(_soup(html).get_text(" ", strip=True))
    start = end = cost = ""
    m = MORRISVILLE_DETAIL_RE.search(text)
    if m:
        start = m.group(1).upper().replace(".", "")
        end = (m.group(2) or "").upper().replace(".", "")
    cm = re.search(r"Event Snapshot\s*Cost\s*(Free|\$\s*\d+(?:\.\d{2})?)", text)
    if cm:
        cost = cm.group(1).replace(" ", "")
    return start, end, cost


def _morrisville():
    """Morrisville town events (all + Kids & family views)."""
    fe = _fe()
    start_date, end_date = fe.get_date_range()
    headers = _browser_headers(fe)
    seen, items = set(), []
    for url in MORRISVILLE_LISTINGS:
        try:
            html = fe._request(url, headers=headers).text
        except Exception:
            continue
        for item in _morrisville_list(html):
            if item["url"] in seen:
                continue
            seen.add(item["url"])
            tags = {t.lower() for t in item["tags"]}
            if tags & set(MORRISVILLE_DROP_TAGS):
                continue
            if not (tags & set(MORRISVILLE_KEEP_TAGS)):
                continue
            if not (start_date <= item["date"] <= end_date):
                continue
            if MORRISVILLE_NOISE_RE.search(item["title"]):
                continue
            items.append(item)
    if not items:
        raise RuntimeError("morrisville listing returned no family events")
    items.sort(key=lambda i: i["date"])
    rows = []
    for n, item in enumerate(items):
        start = end = cost = ""
        if n < MORRISVILLE_DETAIL_CAP:
            try:
                html = fe._request(item["url"], headers=headers).text
                start, end, cost = _morrisville_detail(html)
            except Exception:
                pass
        address = item["address"]
        venue = address.split(",")[0].strip() if address else "Morrisville"
        rows.append(_row(
            "morrisville", item["title"], item["url"], venue, "Morrisville",
            item["date"].isoformat(), time_hint=start, time_end=end, cost=cost,
            tags=item["tags"] or ["morrisville"], description=item["description"],
            ages=eu.extract_ages(f"{item['title']} {item['description']}"),
        ))
    return rows


# ---------------------------------------------------------------------------
# Reused scrapers: CivicPlus town, The Events Calendar sites
# ---------------------------------------------------------------------------

MEETING_RE = re.compile(
    r"\bmeeting\b|\bboard\b|commission|\bcouncil\b|committee|hearing|"
    r"task force|advisory|agenda|work session|retreat|closed", re.I)


def _pittsboro():
    """Pittsboro town calendar: family listings only, meetings dropped."""
    fe = _fe()
    rows = fe.scrape_civicplus("pittsboro", "https://www.pittsboronc.gov", "Pittsboro")
    return [r for r in rows if not MEETING_RE.search(r.get("title", ""))]


def _triangleland():
    fe = _fe()
    rows = fe.scrape_tec("triangleland", "https://www.triangleland.org")
    keep = []
    for row in rows:
        text = f"{row.get('title', '')} {row.get('description', '')}"
        if FAMILY_RE.search(text) or "hike" in text.lower() or "walk" in text.lower():
            keep.append(row)
    if not keep:
        raise RuntimeError("triangleland returned no family events")
    return keep


SOURCES = {
    "eventsraleigh": _events_raleigh,
    "cary": lambda: _vision_calendar(
        "cary", "https://www.carync.gov", "connect-engage/calendar", "Cary", "Cary, NC"),
    "garner": lambda: _vision_calendar(
        "garner", "https://www.garnernc.gov", "about-us/calendar", "Garner", "Garner, NC"),
    "wakeparks": _wakeparks,
    "morrisville": _morrisville,
    "pittsboro": _pittsboro,
    "triangleland": _triangleland,
}
