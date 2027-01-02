"""Community and parent-facing event sources for the Triangle.

Adapters in this module return rows in the raw schema consumed by
scripts/curate.py.  Each callable takes no arguments, uses the shared fetch
helpers in scripts/fetch_events.py (imported lazily to avoid a cycle), and
raises when the source cannot be read at all so the pipeline can carry
forward its previous listings.

Sources:
  visitraleigh        Visit Raleigh (public event RSS + public event pages' JSON-LD)
  visitchapelhill     Visit Chapel Hill / Orange County (public RSS + JSON-LD pages)
  fun4raleighkids     Fun 4 Raleigh Kids (JEvents month calendar + details)
  familyweekendguide  Family Weekend Guide Raleigh (JSON-LD event pages)
"""

import html
import json
import re
from datetime import date, datetime, time as dt_time, timedelta, timezone
from urllib.parse import urljoin, urlparse

try:
    from scripts.event_utils import (
        ET, clean_description, clean_text, detect_city, extract_ages, norm,
        today_et,
    )
except ImportError:  # pragma: no cover - running scripts directly
    from event_utils import (
        ET, clean_description, clean_text, detect_city, extract_ages, norm,
        today_et,
    )


VISITRALEIGH_BASE = "https://www.visitraleigh.com"
VISITCHAPELHILL_BASE = "https://www.visitchapelhill.org"
VISIT_RSS_PATH = "/event/rss/"
VISIT_PAGE_CAP = 20
VISIT_SITE_DELAY = 2.0

FUN4RALEIGHKIDS_BASE = "https://fun4raleighkids.com"
FUN4RALEIGHKIDS_DELAY = 10.0
FUN4RALEIGHKIDS_DETAIL_CAP = 8

FAMILYWEEKENDGUIDE_BASE = "https://familyweekendguide.com"
FAMILYWEEKENDGUIDE_SITEMAP = FAMILYWEEKENDGUIDE_BASE + "/sitemap.xml"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _fetch_module():
    try:
        from scripts import fetch_events as fe
    except ImportError:  # pragma: no cover - running scripts directly
        import fetch_events as fe
    return fe


def _soup(value):
    if isinstance(value, str):
        from bs4 import BeautifulSoup
        return BeautifulSoup(value, "html.parser")
    return value


def _parse_iso(value):
    if not value:
        return None
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return datetime.combine(date.fromisoformat(text), dt_time(0, 0), tzinfo=ET)
        except ValueError:
            return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _et_dt(value):
    dt = _parse_iso(value)
    return dt.astimezone(ET) if dt else None


def _et_date(value):
    dt = _et_dt(value)
    return dt.date() if dt else None


def _clock24(hour, minute, ampm):
    if hour < 1 or hour > 12 or minute < 0 or minute > 59:
        return None
    h = hour % 12
    if str(ampm).lower() == "pm":
        h += 12
    return h, minute


def _fmt_clock(hour, minute):
    ampm = "AM" if hour < 12 else "PM"
    h = hour % 12 or 12
    return f"{h}:{minute:02d} {ampm}"


def _parse_time_range(text):
    """Return (time_hint, time_end) from free-form time text."""
    if not text:
        return "", ""
    s = re.sub(r"\s+", " ", str(text)).strip()
    if not s:
        return "", ""
    s = re.sub(r"\bnoon\b", "12pm", s, flags=re.I)
    s = re.sub(r"\bmidnight\b", "12am", s, flags=re.I)
    m = re.search(
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:-|–|—|to)\s*"
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", s, re.I)
    if m:
        h1, m1, ap1, h2, m2, ap2 = m.groups()
        ap1 = (ap1 or ap2).lower()
        start = _clock24(int(h1), int(m1 or 0), ap1)
        end = _clock24(int(h2), int(m2 or 0), ap2.lower())
        if start and end:
            return _fmt_clock(*start), _fmt_clock(*end)
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", s, re.I)
    if m:
        start = _clock24(int(m.group(1)), int(m.group(2) or 0), m.group(3).lower())
        if start:
            return _fmt_clock(*start), ""
    return "", ""


def _dt_time_range(start_dt, end_dt):
    start = start_dt.astimezone(ET) if start_dt else None
    end = end_dt.astimezone(ET) if end_dt else None
    if not start:
        return "", ""
    if start.hour == 0 and start.minute == 0 and (not end or (end.hour == 0 and end.minute == 0)):
        return "", ""
    time_hint = _fmt_clock(start.hour, start.minute) if (start.hour or start.minute) else ""
    time_end = _fmt_clock(end.hour, end.minute) if end and (end.hour or end.minute) else ""
    return time_hint, time_end


_ADULT_RE = re.compile(
    r"(?<!\d)(?:18|21)\s*\+|\b(?:adults?\s+only|adult\s+night|nightlife|burlesque|"
    r"drag\s+show|strip\s+club)\b|\bages?\s+(?:18|21)\b", re.I)

_ROUTINE_RE = re.compile(
    r"\b(?:story\s?time|story\s+hour|lapsit|baby\s+(?:story|book|bounce|time|joey)|toddler\s+(?:story|time|read|open|play)|"
    r"preschool\s+(?:story|open|play|process)|open\s+(?:gym|play|studio)|drop-?in|play\s?group|"
    r"fitness|yoga|zumba|barre|pilates|bootcamp|hiit|cardio|aqua\s+fit|"
    r"swim\s+lesson|gymnastics|tumbling|dance\s+class|music\s+class|art\s+class|"
    r"pottery\s+class|sewing\s+class|class\b|classes\b|clinic\b|league\b|"
    r"practice\b|tryouts?\b|tournament\b|club\b|meeting\b|quorum|office\s+hours|"
    r"reading\s+challenge|homework|tutoring|\besl\b|english\s+conversation|"
    r"farmers?\s+market|public\s+tour|walking\s+tour|guided\s+tour|gallery\s+tour|"
    r"tasting\s+tour|history\s+tour|ghost\s+walk|exhibit(?:ion)?\b|open\s+house|"
    r"volunteer|blood\s+drive|food\s+(?:distribution|pantry)|"
    r"consignment\s+sale|yard\s+sale|garage\s+sale|book\s+sale|"
    r"trivia|karaoke|happy\s+hour|bar\s+bingo|music\s+bingo|"
    r"lecture|seminar|networking|job\s+fair|career\s+fair|"
    r"senior\s+(?:program|center|social)|caregiver|medicare|dementia|memory\s+cafe|"
    r"support\s+group|wine\s+tasting|beer\s+tasting|brewery|brewing\s+company|"
    r"imax|3d\s+film|planetarium|live\s+animal\s+feeding|"
    r"k-?5(?:th)?\s*(?:adventures|steam|science)|3rd-5th|4th-8th|"
    r"teen(?:s|ager)?\b|tween|abc\s+craft|craft\s*&?\s*learn|crafternoon|"
    r"game\s+day|nintendo|book\s+club|homeschool|home\s+school|"
    r"track[- ]?out|camp\b|eager\s+explorers|little\s+wild\s+ones|"
    r"little\s+outdoor\s+explorers|busy\s+beavers|discovery\s+days|"
    r"play\s*&?\s*learn|romp\s*n.?\s*roll|little\s+gym|"
    r"kids\s+night\s+with\s+mimi|chick-?fil-?a|sunday\s+funday|"
    r"glow\s+skate|character\s+skate|parent'?s?\s+(?:morning|night)\s+out|"
    r"skills\s*(?:&|and)\s*competition|carolina\s+one\s+triangle|"
    r"car\s+show|trunk\s+or\s+treat|office\s+hours|story\s+walk\s+at)\b", re.I)


_COVERED_VENUE_RE = re.compile(
    r"(morehead\s+planetarium|marbles\s+kids\s+museum|north\s+carolina\s+museum\s+of\s+natural\s+sciences|"
    r"nc\s+museum\s+of\s+natural\s+sciences|naturalsciences|ncmns|"
    r"north\s+carolina\s+museum\s+of\s+art|nc\s+museum\s+of\s+art|ncartmuseum|duke\s+gardens|raleigh\s+little\s+theatre|"
    r"durham\s+performing\s+arts\s+center|\bdpac\b|downtown\s+cary\s+park|holly\s+springs\s+cultural\s+center|"
    r"w\.?e\.?\s+hunt|bass\s+lake|womble\s+park|regional\s+library|community\s+library|"
    r"public\s+library|libcal|wake\.gov|orange\s+county\s+public\s+library)", re.I)


def _is_adult(title, cost="", description=""):
    blob = " ".join([title or "", cost or "", description or ""])
    return bool(_ADULT_RE.search(blob))


def _is_routine(title, description=""):
    return bool(_ROUTINE_RE.search(title or ""))


def _clean_cost(value):
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return ""
    low = text.lower().strip(" .")
    if low in {"none", "null", "n/a", "see website", "tba", "ticketed",
               "ask the organizer about admission fees", "free!"}:
        return "Free" if low == "free!" else ""
    return text[:160]


def _clean_image(value):
    value = (value or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    if value.startswith("http://"):
        value = "https://" + value[len("http://"):]
    return value if value.startswith("https://") else ""


def _city_from_address(venue):
    m = re.search(r",\s*([A-Za-z][A-Za-z .'-]*?)\s*,\s*(?:NC|North\s+Carolina)\b", venue or "", re.I)
    if m:
        return m.group(1).strip()
    return ""


def _slug_tag(text):
    text = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return text[:40]


def _row(source, title, url, venue="", city="", event_date="",
         time_hint="", time_end="", cost="", tags=None, description="",
         image="", ages=""):
    try:
        d = date.fromisoformat(event_date) if event_date else None
    except ValueError:
        d = None
    row = {
        "title": clean_text(title or "")[:200],
        "url": _clean_image(url),
        "venue": clean_text(venue or "")[:200],
        "city": city or "",
        "time_hint": time_hint or "",
        "time_end": time_end or "",
        "cost": cost or "",
        "source": source,
        "tags": tags or [],
        "day_hint": d.strftime("%a").lower()[:3] if d else "",
        "date_hint": f"{d.strftime('%b')} {d.day}" if d else "",
        "event_date": d.isoformat() if d else "",
        "image": _clean_image(image),
        "description": clean_description(description or "") if description else "",
        "ages": ages or "",
    }
    if not row["city"]:
        try:
            row["city"] = detect_city(row)
        except Exception:
            row["city"] = ""
    if not row["ages"]:
        ages_text = extract_ages(" ".join([row["title"], row["description"], row["cost"]]))
        if ages_text:
            row["ages"] = ages_text
    return row


def _dedupe(rows):
    seen, out = set(), []
    for r in rows:
        key = (r.get("source"), r.get("event_date"), norm(r.get("title", "")),
               norm(r.get("venue", "")), r.get("time_hint", ""), r.get("url", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    out.sort(key=lambda r: (r.get("event_date") or "9999", r.get("title") or ""))
    return out


def _visit_family_signal(title, desc, categories, keywords=""):
    blob = " ".join([title or "", desc or "", keywords or ""]).lower()
    cats = " ".join(categories or []).lower()
    if any(word in cats for word in ("family", "kid", "children")):
        return True
    return bool(re.search(
        r"\b(?:famil(?:y|ies)|kids?|children|youth|toddler|preschool|all\s+ages|"
        r"craft|crafts|puppet|story|egg\s+hunt|santa|lego|train|animal|farm|"
        r"nature|hike|museum|science|planetarium|theat(?:re|er)|ballet|symphony|"
        r"musical|circus|magic|festival|parade|carnival|fair|fireworks|lantern|"
        r"kite|dance|art|music|concert|exhibit|celebration|heritage|"
        r"black\s+history|women'?s\s+history|earth\s+day|spring|holiday)\b", blob))


def _visit_info_label(page_text, labels):
    for label in labels:
        m = re.search(
            r'<strong>\s*' + label + r'\s*:?\s*</strong>.*?'
            r'<span[^>]*class="[^"]*info-list-value[^"]*"[^>]*>(.*?)</span>',
            page_text, re.I | re.S)
        if m:
            value = clean_text(m.group(1))
            if value:
                return value
    return ""


def _visit_page_events(page_text):
    out = []
    for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            page_text or "", re.S):
        try:
            data = json.loads(raw)
        except Exception:
            continue

        def walk(node):
            if isinstance(node, list):
                for item in node:
                    walk(item)
            elif isinstance(node, dict):
                types = node.get("@type")
                type_list = types if isinstance(types, list) else [types]
                if any(isinstance(t, str) and t.lower() == "event" for t in type_list):
                    out.append(node)
                for key in ("@graph", "itemListElement", "subEvent"):
                    if key in node:
                        walk(node[key])

        walk(data)
    return out


def parse_visit_event_page(page_text, url, start_date, end_date, source, base):
    """Parse a public Visit event page's JSON-LD plus labelled HTML fields."""
    events = _visit_page_events(page_text)
    if not events:
        return []
    ev = events[0]
    status = str(ev.get("eventStatus") or "").lower()
    if "cancelled" in status or "postponed" in status:
        return []
    title = clean_text(ev.get("name") or "")
    if len(title) < 4:
        return []
    raw_start = str(ev.get("startDate") or "").strip()
    raw_end = str(ev.get("endDate") or "").strip()
    start_dt = _parse_iso(raw_start)
    end_dt = _parse_iso(raw_end) or start_dt
    if not start_dt:
        return []
    date_only = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_start))
    time_hint, time_end = "", ""
    if not date_only:
        time_hint, time_end = _dt_time_range(start_dt, end_dt)
    if not time_hint:
        labelled = _visit_info_label(page_text, ("Times?", "Time"))
        if labelled:
            time_hint, time_end = _parse_time_range(labelled)
    keywords = ev.get("keywords") or ""
    if isinstance(keywords, list):
        keywords = ", ".join(str(k) for k in keywords)
    cats = [clean_text(c) for c in re.split(r",", str(keywords)) if clean_text(c)]
    desc = clean_description(ev.get("description") or "")
    if _is_adult(title, "", desc) or _is_routine(title, desc):
        return []
    if not _visit_family_signal(title, desc, cats, keywords):
        return []
    loc = ev.get("location") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    if not isinstance(loc, dict):
        loc = {}
    venue = clean_text(loc.get("name") or "")
    addr = loc.get("address") or {}
    if isinstance(addr, list):
        addr = addr[0] if addr else {}
    if not isinstance(addr, dict):
        addr = {}
    city = clean_text(addr.get("addressLocality") or "")
    if not venue:
        venue = _visit_info_label(page_text, ("Location", "Venue", "Address"))
    if not city and venue:
        city = detect_city({"venue": venue, "title": title, "description": desc})
    image = ev.get("image") or ""
    if isinstance(image, dict):
        image = image.get("url") or ""
    if isinstance(image, list):
        image = image[0].get("url", "") if image and isinstance(image[0], dict) else (image[0] if image else "")
    image = _clean_image(image if isinstance(image, str) else "")
    offers = ev.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        offers = {}
    cost = ""
    price = offers.get("price")
    currency = str(offers.get("priceCurrency") or "USD").upper()
    try:
        if ev.get("isAccessibleForFree") is True or (price is not None and float(price) == 0):
            cost = "Free"
        elif price not in (None, "") and currency in ("USD", "US$", "$"):
            cost = f"${float(price):.0f}"
    except (TypeError, ValueError):
        cost = ""
    if not cost:
        labelled_price = _visit_info_label(page_text, ("Price", "Admission", "Cost", "Tickets?"))
        if labelled_price:
            cost = _clean_cost(labelled_price)
    if cost.lower().startswith("free") and "free" not in cats:
        cats.append("free")
    tags = ["family"]
    for c in cats:
        tag = _slug_tag(c)
        if tag and tag not in tags:
            tags.append(tag)
    ages = extract_ages(" ".join([title, desc, keywords, cost]))
    url = clean_text(ev.get("url") or url)
    d0 = max(start_dt.date(), start_date)
    d1 = min(end_dt.date() if end_dt else start_dt.date(), end_date)
    if d0 > d1:
        return []
    if (d1 - d0).days > 31:
        d1 = d0 + timedelta(days=31)
    rows = []
    day = d0
    while day <= d1:
        rows.append(_row(
            source, title, url, venue=venue, city=city,
            event_date=day.isoformat(), time_hint=time_hint, time_end=time_end,
            cost=cost, tags=tags, description=desc, image=image, ages=ages,
        ))
        day += timedelta(days=1)
    return rows


def _parse_visit_rss(xml_text, source, base, start_date, end_date):
    items = []
    for block in re.findall(r"<item>(.*?)</item>", xml_text or "", re.S):
        tm = re.search(r"<title>(.*?)</title>", block, re.S)
        lm = re.search(r"<link>(.*?)</link>", block, re.S)
        if not tm or not lm:
            continue
        title = clean_text(html.unescape(tm.group(1)))
        link = html.unescape(lm.group(1).strip())
        cats = [html.unescape(c.strip()) for c in re.findall(
            r"<category><!\[CDATA\[(.*?)\]\]></category>", block, re.S)]
        dm = re.search(r"<description>\s*<!\[CDATA\[(.*?)\]\]>\s*</description>", block, re.S)
        cdata = dm.group(1) if dm else ""
        image = ""
        im = re.search(r"<img[^>]+src=['\"]([^'\"]+)", cdata, re.I)
        if im:
            image = _clean_image(im.group(1))
        dates = re.findall(r"(\d{2})/(\d{2})/(\d{4})", cdata)
        start_d = end_d = None
        if dates:
            try:
                start_d = date(int(dates[0][2]), int(dates[0][0]), int(dates[0][1]))
                end_d = date(int(dates[-1][2]), int(dates[-1][0]), int(dates[-1][1]))
            except ValueError:
                start_d = end_d = None
        if not start_d:
            pm = re.search(r"<pubDate>(.*?)</pubDate>", block)
            if pm:
                try:
                    from email.utils import parsedate_to_datetime
                    start_d = end_d = parsedate_to_datetime(pm.group(1)).date()
                except Exception:
                    start_d = end_d = None
        if not start_d:
            continue
        if end_d is None or end_d < start_d:
            end_d = start_d
        text = re.sub(r"<img[^>]*>", " ", cdata)
        text = re.sub(r"\d{2}/\d{2}/\d{4}", " ", text)
        desc = clean_description(re.sub(r"<[^>]+>", " ", html.unescape(text)))
        if _is_adult(title, "", desc) or _is_routine(title, desc):
            continue
        if not _visit_family_signal(title, desc, cats):
            continue
        items.append({
            "title": title, "url": link, "categories": cats, "image": image,
            "description": desc, "start_date": start_d, "end_date": end_d,
        })
    return items


def _scrape_visit_site(source, base):
    fe = _fetch_module()
    from urllib.parse import urlparse as _urlparse
    fe.DOMAIN_DELAYS.setdefault(_urlparse(base).netloc, VISIT_SITE_DELAY)
    start_date, end_date = fe.get_date_range()
    rss_text = fe._request(base + VISIT_RSS_PATH).text
    items = _parse_visit_rss(rss_text, source, base, start_date, end_date)
    candidates = []
    for item in items:
        d0 = max(item["start_date"], start_date)
        d1 = min(item["end_date"], end_date)
        if d0 <= d1:
            candidates.append(item)
    candidates.sort(key=lambda x: x["start_date"])
    rows = []
    pages_used = 0
    for item in candidates:
        parsed = []
        if pages_used < VISIT_PAGE_CAP:
            pages_used += 1
            try:
                page = fe._request(item["url"]).text
                parsed = parse_visit_event_page(page, item["url"], start_date, end_date,
                                                source, base)
            except Exception:
                parsed = []
        if parsed:
            rows.extend(parsed)
            continue
        d0 = max(item["start_date"], start_date)
        d1 = min(item["end_date"], end_date)
        if (d1 - d0).days > 31:
            d1 = d0 + timedelta(days=31)
        tags = ["family"]
        for c in item["categories"]:
            tag = _slug_tag(c)
            if tag and tag not in tags:
                tags.append(tag)
        day = d0
        while day <= d1:
            rows.append(_row(
                source, item["title"], item["url"],
                city=detect_city({"title": item["title"], "description": item["description"]}),
                event_date=day.isoformat(), tags=tags,
                description=item["description"], image=item["image"],
                ages=extract_ages(" ".join([item["title"], item["description"]])),
            ))
            day += timedelta(days=1)
    if not rows:
        raise RuntimeError(f"{source} produced no usable rows")
    return _dedupe(rows)


def scrape_visitraleigh():
    return _scrape_visit_site("visitraleigh", VISITRALEIGH_BASE)


def scrape_visitchapelhill():
    return _scrape_visit_site("visitchapelhill", VISITCHAPELHILL_BASE)


# ---------------------------------------------------------------------------
# Fun 4 Raleigh Kids (JEvents calendar)
# ---------------------------------------------------------------------------

def _f4_slug(href):
    m = re.search(r"/eventdetail/\d+/-/([^/?#]+)", href or "")
    return m.group(1) if m else _slug_tag(href or "")


def parse_f4_month(value, year, month):
    soup = _soup(value)
    out = []
    for block in soup.select("div.jev_daywithevents"):
        cls = " ".join(block.get("class") or [])
        m = re.search(r"jevstart_(\d+)", cls)
        if not m:
            continue
        try:
            day = datetime.fromtimestamp(int(m.group(1)), ET).date()
        except Exception:
            continue
        if day.year != year or day.month != month:
            continue
        tip = block.select_one(".hasjevtip")
        tip_html = html.unescape(tip.get("title", "")) if tip else ""
        tip_desc = ""
        if tip_html:
            tsoup = _soup(tip_html)
            divs = tsoup.find_all("div")
            if len(divs) >= 2:
                tip_desc = divs[1].get_text(" ", strip=True)
        for a in block.select("a.cal_titlelink"):
            href = a.get("href") or ""
            text = a.get_text(" ", strip=True)
            tm = re.match(r"(\d{1,2}(?::\d{2})?\s*[ap]m)\s+(.*)", text, re.I)
            time_text = tm.group(1) if tm else ""
            title = tm.group(2).strip() if tm else text
            if len(title) < 4:
                continue
            url = urljoin(FUN4RALEIGHKIDS_BASE + "/", href)
            out.append({
                "date": day.isoformat(),
                "time_hint": _parse_time_range(time_text)[0],
                "title": clean_text(title),
                "url": url,
                "slug": _f4_slug(href),
                "description": clean_description(tip_desc) if tip_desc else "",
            })
    return out


def parse_f4_detail(value):
    soup = _soup(value)
    info = {"title": "", "venue": "", "cost": "", "description": "",
            "image": "", "website": "", "categories": [], "ages": "",
            "time_hint": "", "time_end": ""}
    h2 = soup.select_one(".f4us_descr h2")
    if h2:
        info["title"] = clean_text(h2.get_text(" ", strip=True))
    time_li = soup.select_one("li.f4us_time")
    if time_li:
        t = re.sub(r"^\s*When:\s*", "", time_li.get_text(" ", strip=True), flags=re.I)
        m = re.search(r"(\d{1,2}(?::\d{2})?\s*[ap]m\s*-\s*\d{1,2}(?::\d{2})?\s*[ap]m)", t, re.I)
        if m:
            info["time_hint"], info["time_end"] = _parse_time_range(m.group(1))
    loc_li = soup.select_one("li.f4usk-ev-location")
    if loc_li:
        loc_text = loc_li.get_text(" ", strip=True)
        loc_text = re.split(r"\s*(?:Cost:|When:|Category:|Website:)", loc_text, maxsplit=1, flags=re.I)[0]
        info["venue"] = clean_text(re.sub(r"^\s*Location:\s*", "", loc_text, flags=re.I))
    cost_li = soup.select_one("li.f4us_cost")
    if cost_li:
        info["cost"] = _clean_cost(re.sub(r"^\s*Cost:\s*", "", cost_li.get_text(" ", strip=True), flags=re.I))
    descr = soup.select_one(".f4us_descr")
    if descr:
        parts = []
        for p in descr.select("p"):
            if p.find_parent("ul", class_=re.compile("f4us_")):
                continue
            text = p.get_text(" ", strip=True)
            if text:
                parts.append(text)
        if parts:
            info["description"] = clean_description(" ".join(parts))
        elif descr.get_text(" ", strip=True):
            info["description"] = clean_description(descr.get_text(" ", strip=True))
        cats = [clean_text(a.get_text(" ", strip=True)) for a in descr.select(".f4us_category a")]
        info["categories"] = [c for c in cats if c]
        ages_text = descr.get_text(" ", strip=True)
        info["ages"] = extract_ages(ages_text)
        web = descr.select_one(".f4us_website a")
        if web and web.get("href"):
            info["website"] = _clean_image(web["href"])
    img = soup.select_one("img.jev_image")
    if img and img.get("src"):
        info["image"] = _clean_image(urljoin(FUN4RALEIGHKIDS_BASE + "/", img["src"]))
    return info


def scrape_fun4raleighkids():
    fe = _fetch_module()
    fe.DOMAIN_DELAYS.setdefault("fun4raleighkids.com", FUN4RALEIGHKIDS_DELAY)
    start_date, end_date = fe.get_date_range()
    occurrences = []
    cursor = date(start_date.year, start_date.month, 1)
    last = date(end_date.year, end_date.month, 1)
    first_request = True
    while cursor <= last:
        url = f"{FUN4RALEIGHKIDS_BASE}/calendar/monthcalendar/{cursor.year}/{cursor.month}/-"
        try:
            soup = fe.get(url)
        except Exception:
            if first_request:
                raise
            fe.PARTIAL_SOURCES.add("fun4raleighkids")
            break
        first_request = False
        parsed = parse_f4_month(soup, cursor.year, cursor.month)
        if not parsed and cursor == last:
            break
        occurrences.extend(parsed)
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    filtered = []
    for occ in occurrences:
        try:
            d = date.fromisoformat(occ["date"])
        except ValueError:
            continue
        if not (start_date <= d <= end_date):
            continue
        if _is_adult(occ["title"], "", occ["description"]):
            continue
        if _is_routine(occ["title"], occ["description"]):
            continue
        filtered.append(occ)
    if not filtered:
        raise RuntimeError("fun4raleighkids produced no usable rows")
    details = {}
    budget = FUN4RALEIGHKIDS_DETAIL_CAP
    seen_slugs = set()
    for occ in filtered:
        slug = occ["slug"]
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        if budget <= 0:
            break
        budget -= 1
        try:
            details[slug] = parse_f4_detail(fe.get(occ["url"]))
        except Exception:
            details[slug] = {}
    rows = []
    for occ in filtered:
        detail = details.get(occ["slug"]) or {}
        venue = detail.get("venue") or ""
        cost = detail.get("cost") or ""
        desc = detail.get("description") or occ.get("description") or ""
        tags = ["family"]
        for c in detail.get("categories") or []:
            tag = _slug_tag(c)
            if tag and tag not in tags:
                tags.append(tag)
        if cost.lower().startswith("free") and "free" not in tags:
            tags.append("free")
        rows.append(_row(
            "fun4raleighkids", detail.get("title") or occ["title"], occ["url"],
            venue=venue, city=_city_from_address(venue), event_date=occ["date"],
            time_hint=occ["time_hint"] or detail.get("time_hint") or "",
            time_end=detail.get("time_end") or "",
            cost=cost, tags=tags, description=desc,
            image=detail.get("image") or "", ages=detail.get("ages") or "",
        ))
    return _dedupe(rows)


# ---------------------------------------------------------------------------
# Family Weekend Guide Raleigh (JSON-LD event pages)
# ---------------------------------------------------------------------------

def parse_fwg_sitemap(value):
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if isinstance(value, str):
        locs = re.findall(r"<loc>([^<]+)</loc>", value)
    else:
        locs = [el.get_text(strip=True) for el in value.find_all("loc")]
    return [loc for loc in locs if "/raleigh/events/" in loc]


def parse_fwg_event(value, url=""):
    soup = _soup(value)
    event = None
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
                event = item
                break
        if event:
            break
    if not event:
        return None
    start = _parse_iso(event.get("startDate"))
    end = _parse_iso(event.get("endDate")) or start
    if not start:
        return None
    start_date = start.date()
    end_date = end.date()
    if end_date < start_date:
        end_date = start_date
    offers = event.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        offers = {}
    organizer = event.get("organizer") or {}
    if isinstance(organizer, list):
        organizer = organizer[0] if organizer else {}
    if not isinstance(organizer, dict):
        organizer = {}
    official = offers.get("url") or organizer.get("url") or url
    loc = event.get("location") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    if not isinstance(loc, dict):
        loc = {}
    addr = loc.get("address") or {}
    if isinstance(addr, list):
        addr = addr[0] if addr else {}
    if not isinstance(addr, dict):
        addr = {}
    cost = ""
    price = offers.get("price")
    try:
        if price is not None and float(price) == 0:
            cost = "Free"
    except (TypeError, ValueError):
        pass
    time_hint, time_end = _dt_time_range(start, end)
    return {
        "title": clean_text(event.get("name") or ""),
        "url": official,
        "page_url": url,
        "venue": clean_text(loc.get("name") or ""),
        "city": addr.get("addressLocality") or "",
        "start_date": start_date,
        "end_date": end_date,
        "time_hint": time_hint,
        "time_end": time_end,
        "cost": cost,
        "description": clean_description(event.get("description") or ""),
        "ages": extract_ages(event.get("description") or ""),
    }


def scrape_familyweekendguide():
    fe = _fetch_module()
    start_date, end_date = fe.get_date_range()
    urls = parse_fwg_sitemap(fe.get(FAMILYWEEKENDGUIDE_SITEMAP))
    if not urls:
        raise RuntimeError("familyweekendguide sitemap returned no Raleigh events")
    rows = []
    failures = 0
    for url in urls:
        try:
            parsed = parse_fwg_event(fe.get(url), url)
        except Exception:
            failures += 1
            continue
        if not parsed or len(parsed["title"]) < 4:
            continue
        if _is_adult(parsed["title"], parsed["cost"], parsed["description"]):
            continue
        if _is_routine(parsed["title"], parsed["description"]):
            continue
        d0 = max(parsed["start_date"], start_date)
        d1 = min(parsed["end_date"], end_date)
        if d0 > d1:
            continue
        d = d0
        while d <= d1:
            tags = ["family"]
            if parsed["cost"].lower().startswith("free"):
                tags.append("free")
            rows.append(_row(
                "familyweekendguide", parsed["title"], parsed["url"],
                venue=parsed["venue"], city=parsed["city"],
                event_date=d.isoformat(), time_hint=parsed["time_hint"],
                time_end=parsed["time_end"], cost=parsed["cost"], tags=tags,
                description=parsed["description"], ages=parsed["ages"],
            ))
            d += timedelta(days=1)
    if failures and not rows:
        raise RuntimeError("familyweekendguide detail pages all failed")
    if failures:
        fe.PARTIAL_SOURCES.add("familyweekendguide")
    if not rows:
        raise RuntimeError("familyweekendguide produced no usable rows")
    return _dedupe(rows)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

SOURCES = {
    "visitraleigh": scrape_visitraleigh,
    "visitchapelhill": scrape_visitchapelhill,
    "fun4raleighkids": scrape_fun4raleighkids,
    "familyweekendguide": scrape_familyweekendguide,
}
