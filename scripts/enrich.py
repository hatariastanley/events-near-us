#!/usr/bin/env python3
"""Polite, cached event-page enrichment for events that survive selection.

Fills only missing description, image, price, ages, and end time from the
event page's JSON-LD, Open Graph/meta tags, and clearly labelled page text.
Never invents a value: unknown stays "".

Stdlib-only so the curator and unit tests can import it without requests/bs4.
"""

import html
import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

if __package__:
    from .event_utils import (
        ET, clean_description, clean_text, extract_ages, is_good_image_url, norm,
    )
else:
    from event_utils import (
        ET, clean_description, clean_text, extract_ages, is_good_image_url, norm,
    )

ENRICH_CAP = 80
CACHE_TTL_DAYS = 30
EMPTY_CACHE_TTL_DAYS = 7
FETCH_TIMEOUT = 12
MAX_BYTES = 400_000
HOST_DELAY = 0.5
MAX_CACHE_ENTRIES = 1200
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
AGGREGATOR_HOSTS = (
    "macaronikid.com", "raleighparent.com", "kidsoutandabout.com",
    "fun4raleighkids.com", "allevents.in", "events.raleigh.com",
    "visitraleigh.com", "visitchapelhill.org", "familyweekendguide.com",
    "rdunow.com", "midtownmag.com", "raleighmag.com", "raleighmomclub.com",
    "reddit.com", "hollyspringsdaily.com",
)
NONOFFICIAL_HOSTS = (
    "facebook.com", "instagram.com", "twitter.com", "x.com", "tiktok.com",
    "youtube.com", "google.com", "calendar.google.com", "outlook.live.com",
    "maps.google.com", "eventbrite.com", "privacy.cptn.co", "yodel.today",
    "joinmacaronikid.com", "certifikid.com", "national.macaronikid.com",
)
OFFICIAL_LINK_CUES = re.compile(
    r"\b(?:official|organizer|event details|more details|details|website|"
    r"event page|register|registration|tickets?|buy tickets|learn more)\b", re.I)

CLOCK_RE = re.compile(r"^\d{1,2}:\d{2}\s*[AP]M$")
BOILERPLATE_DESC_RE = re.compile(
    r"^(?:the\s+)?official\b.*\b(?:schedule|site|website|store)\b", re.I)
GENERIC_TITLE_WORDS = {
    "the", "and", "with", "from", "this", "that", "family", "kids", "children",
    "event", "events", "annual", "free", "night", "day", "weekend", "live", "show",
    "north", "carolina", "raleigh", "durham", "cary", "apex", "holly", "springs",
    "chapel", "hill", "museum", "park", "library", "center", "theatre", "theater",
}
EVENT_CUE_RE = re.compile(
    r"\b(?:join|event|program|storytime|concert|festival|workshop|class|show|hike|"
    r"tour|play|craft|family|kids|children|celebrate|explore|learn|performance|"
    r"exhibit|party|day)\b", re.I)


def _good_image(url):
    return is_good_image_url(url)


def _sanitize_fields(fields):
    out = dict(fields or {})
    if "image" in out and not _good_image(out["image"]):
        out.pop("image")
    if "description" in out and BOILERPLATE_DESC_RE.match(out["description"] or ""):
        out.pop("description")
    return out


def _description_ok(desc, title, from_jsonld=False):
    if len(desc) < 30 or BOILERPLATE_DESC_RE.match(desc):
        return False
    if from_jsonld:
        return True
    title_tokens = {
        t for t in re.findall(r"[a-z0-9]+", norm(title))
        if len(t) >= 4 and t not in GENERIC_TITLE_WORDS
    }
    desc_tokens = set(re.findall(r"[a-z0-9]+", norm(desc)))
    if title_tokens & desc_tokens:
        return True
    return bool(EVENT_CUE_RE.search(desc))


def fmt_time(value):
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp])\.?[Mm]\.?\s*$", value or "")
    if m:
        return f"{int(m.group(1))}:{m.group(2) or '00'} {m.group(3).upper()}M"
    return (value or "").strip()


def time_key(value):
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([AP]M)", (value or "").upper().strip())
    if not m:
        return ""
    hour = int(m.group(1)) % 12
    if m.group(3) == "PM":
        hour += 12
    return f"{hour:02d}:{m.group(2) or '00'}"


def _clean_url(value, base=""):
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        value = "https:" + value
    elif value.startswith("/") and base:
        parsed = urlparse(base)
        value = f"{parsed.scheme}://{parsed.netloc}{value}"
    if value.startswith("http://"):
        value = "https://" + value[len("http://"):]
    return value if value.startswith("https://") else ""


def _iter_jsonld_events(node, out):
    if isinstance(node, list):
        for item in node:
            _iter_jsonld_events(item, out)
    elif isinstance(node, dict):
        types = node.get("@type")
        type_list = types if isinstance(types, list) else [types]
        if any(isinstance(t, str) and t.lower() == "event" for t in type_list):
            out.append(node)
        for key in ("@graph", "itemListElement", "subEvent"):
            if key in node:
                _iter_jsonld_events(node[key], out)


def extract_jsonld_events(html_text):
    out = []
    for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text, flags=re.I | re.S):
        raw = raw.strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        _iter_jsonld_events(data, out)
    return out


def extract_meta(html_text):
    meta = {}
    for tag in re.findall(r"<meta\b[^>]*>", html_text, flags=re.I):
        attrs = dict(
            (k.lower(), html.unescape(v))
            for k, v in re.findall(r'([a-zA-Z:_-]+)\s*=\s*["\']([^"\']*)["\']', tag))
        key = (attrs.get("property") or attrs.get("name") or "").strip().lower()
        content = (attrs.get("content") or "").strip()
        if key and content and key not in meta:
            meta[key] = content
    return meta


def _parse_end_time(value, event_date):
    """Return a clock end time only when the ISO datetime is on the event date."""
    if not value or not event_date:
        return ""
    raw = str(value).strip()
    if not re.search(r"[T ]\d{2}:\d{2}", raw):
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if dt.tzinfo is not None:
        dt = dt.astimezone(ET)
    if dt.date().isoformat() != event_date[:10]:
        return ""
    suffix = "AM" if dt.hour < 12 else "PM"
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {suffix}"

def _cost_from_price(value, currency):
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if currency and str(currency).upper() not in ("USD", "US$", "$"):
        return ""
    if re.fullmatch(r"0+(?:\.0+)?", text):
        return "Free"
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        num = float(text)
        if num == 0:
            return "Free"
        pretty = f"{num:.2f}".rstrip("0").rstrip(".")
        return f"${pretty}"
    if re.search(r"\bfree\b", text, re.I):
        return "Free"
    if text.startswith("$"):
        return text
    return ""


def _offers_cost(offers):
    if isinstance(offers, list):
        values = [_offers_cost(o) for o in offers]
        values = [v for v in values if v]
        if not values:
            return ""
        free = [v for v in values if norm(v) == "free"]
        return free[0] if free else values[0]
    if not isinstance(offers, dict):
        return ""
    currency = offers.get("priceCurrency", "")
    for key in ("price", "lowPrice"):
        if key in offers:
            cost = _cost_from_price(offers.get(key), currency)
            if cost:
                return cost
    return ""


def _page_text(html_text):
    text = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", html_text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text)


def _valid_end_time(start, end):
    sk, ek = time_key(start), time_key(end)
    if not sk or not ek or sk == ek:
        return False
    sm = int(sk[:2]) * 60 + int(sk[3:])
    em = int(ek[:2]) * 60 + int(ek[3:])
    if em > sm:
        return em - sm <= 12 * 60
    return em <= 3 * 60


def _is_aggregator_url(url):
    host = (urlparse(url).netloc or "").lower()
    return any(host == d or host.endswith("." + d) for d in AGGREGATOR_HOSTS)


def _official_candidate(url, base_url=""):
    url = _clean_url(url, base_url)
    if not url.startswith("https://"):
        return ""
    host = (urlparse(url).netloc or "").lower().replace("www.", "")
    if any(host == d or host.endswith("." + d) for d in AGGREGATOR_HOSTS + NONOFFICIAL_HOSTS):
        return ""
    if base_url:
        base_host = (urlparse(base_url).netloc or "").lower().replace("www.", "")
        if host == base_host:
            return ""
    return url


def extract_official_url(html_text, base_url="", title=""):
    """Find an organizer/official event link from an aggregator page."""
    events = extract_jsonld_events(html_text)
    for item in events:
        organizer = item.get("organizer")
        orgs = organizer if isinstance(organizer, list) else [organizer]
        for org in orgs:
            if isinstance(org, dict):
                cand = _official_candidate(org.get("url", ""), base_url)
                if cand:
                    return cand
    scored = []
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html_text, flags=re.I | re.S):
        href = html.unescape(m.group(1))
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).split())
        cand = _official_candidate(href, base_url)
        if not cand:
            continue
        score = 0
        if OFFICIAL_LINK_CUES.search(text):
            score += 3
        if re.search(r"\b(?:organizer|event details|more details|official)\b", text, re.I):
            score += 2
        if title:
            toks = [t for t in re.findall(r"[a-z0-9]+", norm(title)) if len(t) >= 4]
            if any(t in norm(cand) or t in norm(text) for t in toks):
                score += 1
        if score:
            scored.append((score, cand))
    if scored:
        scored.sort(key=lambda x: -x[0])
        return scored[0][1]
    return ""


def extract_fields(html_text, event):
    """Extract only values present on the page for fields the event lacks."""
    fields = {}
    title = event.get("title", "")
    event_date = str(event.get("event_date") or event.get("date") or "")[:10]
    start = event.get("start", "") or event.get("time_hint", "")
    meta = extract_meta(html_text)
    events = extract_jsonld_events(html_text)

    # Description: JSON-LD Event first, then Open Graph / meta description.
    for item in events:
        desc = item.get("description")
        if isinstance(desc, list):
            desc = " ".join(str(x) for x in desc)
        if isinstance(desc, str) and len(clean_text(desc)) >= 30:
            cleaned = clean_description(desc)
            if _description_ok(cleaned, title, from_jsonld=True):
                fields["description"] = cleaned
                break
    if "description" not in fields:
        for key in ("og:description", "twitter:description", "description"):
            value = meta.get(key, "")
            if len(clean_text(value)) >= 30:
                cleaned = clean_description(value)
                if _description_ok(cleaned, title):
                    fields["description"] = cleaned
                    break

    # Image: JSON-LD image, then og:image / twitter:image.
    for item in events:
        image = item.get("image")
        if isinstance(image, dict):
            image = image.get("url") or image.get("contentUrl")
        if isinstance(image, list):
            image = next((x for x in image if isinstance(x, str)), "")
        url = _clean_url(image if isinstance(image, str) else "", event.get("url", ""))
        if _good_image(url):
            fields["image"] = url
            break
    if "image" not in fields:
        for key in ("og:image", "og:image:secure_url", "twitter:image", "image"):
            url = _clean_url(meta.get(key, ""), event.get("url", ""))
            if _good_image(url):
                fields["image"] = url
                break

    # Price: JSON-LD offers, then labelled page text.
    for item in events:
        cost = _offers_cost(item.get("offers"))
        if cost:
            fields["cost"] = cost
            break
    text = _page_text(html_text)
    if "cost" not in fields:
        m = re.search(
            r"\b(?:admission|price|cost|tickets?)\s*:?\s*"
            r"(free(?:\s+admission)?|\$\s*\d+(?:\.\d+)?(?:\s*[-–]\s*\$?\s*\d+(?:\.\d+)?)?)",
            text, flags=re.I)
        if m:
            value = re.sub(r"\s+", " ", m.group(1)).strip()
            fields["cost"] = "Free" if value.lower().startswith("free") else value

    # Ages: JSON-LD typicalAgeRange, then labelled page text.
    for item in events:
        ages = item.get("typicalAgeRange") or item.get("ageRange")
        if isinstance(ages, str) and ages.strip():
            raw = ages.strip()
            parsed = extract_ages(f"ages {raw}") or extract_ages(raw)
            if parsed:
                fields["ages"] = parsed
                break
            if re.fullmatch(r"\d{1,2}\s*[-–]\s*\d{1,2}", raw):
                fields["ages"] = re.sub(r"\s+", "", raw).replace("–", "-")
                break
    if "ages" not in fields:
        m = re.search(
            r"\b(?:ages?|recommended\s+for|best\s+for|audience)\s*:?\s*"
            r"((?:all\s+ages)|(?:\d{1,2}\s*[-–]\s*\d{1,2})|(?:\d{1,2}\s*\+)|"
            r"(?:preschool(?:ers)?|toddlers?|kids|children|teens?))",
            text, flags=re.I)
        if m:
            raw = m.group(1).strip()
            parsed = extract_ages(f"ages {raw}") or extract_ages(raw)
            if parsed:
                fields["ages"] = parsed
            elif re.fullmatch(r"\d{1,2}\s*[-–]\s*\d{1,2}", raw):
                fields["ages"] = re.sub(r"\s+", "", raw).replace("–", "-")

    # End time: JSON-LD endDate on the event date, or a labelled time range
    # whose start matches this event's confirmed start.
    for item in events:
        end = _parse_end_time(item.get("endDate"), event_date)
        if end and _valid_end_time(start, end):
            fields["end"] = end
            break
    if "end" not in fields and time_key(start):
        sk = time_key(start)
        for m in re.finditer(
                r"\b(?:time|when|hours?)\s*:?\s*"
                r"(\d{1,2}:\d{2}\s*[AP]M)\s*(?:[-–—]|to|until)\s*"
                r"(\d{1,2}:\d{2}\s*[AP]M)", text, flags=re.I):
            range_start, range_end = fmt_time(m.group(1)), fmt_time(m.group(2))
            if time_key(range_start) == sk and _valid_end_time(range_start, range_end):
                fields["end"] = range_end
                break
    fields["official_url"] = extract_official_url(
        html_text, event.get("url", ""), title)
    return fields


def _entry_fresh(entry, today):
    if not isinstance(entry, dict):
        return False
    try:
        fetched = date.fromisoformat(str(entry.get("fetched_at", ""))[:10])
    except Exception:
        return False
    fields = entry.get("fields") or {}
    ttl = CACHE_TTL_DAYS if any(fields.values()) else EMPTY_CACHE_TTL_DAYS
    return (today - fetched).days <= ttl


def load_cache(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, dict):
        return {}
    cleaned = {}
    for url, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        cleaned[url] = {
            "fetched_at": entry.get("fetched_at", ""),
            "fields": _sanitize_fields(entry.get("fields")),
        }
    return cleaned


def save_cache(path, cache):
    ordered = sorted(
        cache.items(),
        key=lambda kv: str((kv[1] or {}).get("fetched_at", "")), reverse=True)[:MAX_CACHE_ENTRIES]
    payload = {"version": 1, "entries": dict(ordered)}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")


class PoliteFetcher:
    """Respects robots.txt, rate-limits per host, and caps response bytes."""

    def __init__(self, timeout=FETCH_TIMEOUT, delay=HOST_DELAY):
        self.timeout = timeout
        self.delay = delay
        self._robots = {}
        self._last_hit = {}

    def _allowed(self, url):
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots:
            rp = None
            try:
                req = Request(origin + "/robots.txt", headers={"User-Agent": USER_AGENT})
                with urlopen(req, timeout=self.timeout) as resp:
                    if getattr(resp, "status", 200) == 200:
                        body = resp.read(200_000).decode("utf-8", errors="replace")
                        rp = RobotFileParser()
                        rp.parse(body.splitlines())
            except Exception:
                rp = None
            self._robots[origin] = rp
        rp = self._robots[origin]
        if rp is None:
            return True
        return rp.can_fetch(USER_AGENT, url)

    def __call__(self, url):
        if not self._allowed(url):
            return None
        host = urlparse(url).netloc.lower()
        last = self._last_hit.get(host)
        now = time.monotonic()
        if last is not None and now - last < self.delay:
            time.sleep(self.delay - (now - last))
        self._last_hit[host] = time.monotonic()
        try:
            req = Request(url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            })
            with urlopen(req, timeout=self.timeout) as resp:
                ctype = resp.headers.get_content_charset() if hasattr(resp.headers, "get_content_charset") else None
                raw = resp.read(MAX_BYTES)
            return raw.decode(ctype or "utf-8", errors="replace")
        except Exception:
            return None


def _missing_fields(e):
    missing = []
    if len(e.get("description") or "") < 20:
        missing.append("description")
    if not (e.get("image") or "").startswith("https://"):
        missing.append("image")
    if not (e.get("cost") or e.get("cost_condition")):
        missing.append("cost")
    if not e.get("ages"):
        missing.append("ages")
    start = (e.get("start") or "").strip()
    if not e.get("end") and start and start not in ("All day", "Time TBA"):
        missing.append("end")
    url = (e.get("url") or "").strip()
    if not url.startswith("https://") or _is_aggregator_url(url):
        missing.append("url")
    return missing


def _apply_fields(event, fields):
    applied = 0
    if fields.get("description") and len(event.get("description") or "") < 20:
        event["description"] = fields["description"]
        applied += 1
    if fields.get("image") and _good_image(fields["image"]) and not is_good_image_url(event.get("image", "")):
        event["image"] = fields["image"]
        applied += 1
    if fields.get("cost") and not (event.get("cost") or event.get("cost_condition")):
        event["cost"] = fields["cost"]
        applied += 1
    if fields.get("ages") and not event.get("ages"):
        event["ages"] = fields["ages"]
        applied += 1
    if fields.get("end") and not event.get("end"):
        event["end"] = fields["end"]
        if isinstance(event.get("showtimes"), list):
            for session in event["showtimes"]:
                if isinstance(session, dict) and not session.get("end"):
                    session["end"] = fields["end"]
                    break
        applied += 1
    official_url = fields.get("official_url", "")
    current_url = (event.get("url") or "").strip()
    if (official_url and not _is_aggregator_url(official_url)
            and (not current_url.startswith("https://") or _is_aggregator_url(current_url))):
        event["url"] = official_url
        applied += 1
    return applied


def enrich_events(events, cache_path=None, today=None, fetcher=None, cap=ENRICH_CAP,
                  save=True):
    """Fill missing fields for selected events from their event pages.

    Returns a stats dict: fetched, cache_hits, filled, failed.
    """
    today = today or date.today()
    stats = {"fetched": 0, "cache_hits": 0, "filled": 0, "failed": 0}
    if cap <= 0:
        return stats
    cache = load_cache(cache_path) if cache_path else {}
    fetcher = fetcher or PoliteFetcher()
    candidates = []
    for e in events:
        url = (e.get("url") or "").strip()
        if not url.startswith("https://") or "macaronikid.com" in url:
            continue
        missing = _missing_fields(e)
        if not missing:
            continue
        priority = (
            (5 if "url" in missing else 0)
            + (4 if "description" in missing else 0)
            + (3 if "image" in missing else 0)
            + (3 if "cost" in missing else 0)
            + (1 if "ages" in missing else 0)
            + (1 if "end" in missing else 0))
        candidates.append((priority, e.get("date", ""), e.get("title", ""), e, url))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    cache_changed = False
    fetched = 0
    for _priority, _date, _title, event, url in candidates:
        entry = cache.get(url)
        entry_fields = (entry or {}).get("fields") or {}
        needs_url_check = _is_aggregator_url(url) and "official_url" not in entry_fields
        if _entry_fresh(entry, today) and not needs_url_check:
            stats["cache_hits"] += 1
            stats["filled"] += _apply_fields(event, entry_fields)
            continue
        if fetched >= cap:
            continue
        fetched += 1
        stats["fetched"] += 1
        html_text = None
        try:
            html_text = fetcher(url)
        except Exception:
            html_text = None
        if html_text is None:
            stats["failed"] += 1
            continue
        fields = extract_fields(html_text, event)
        fields = {k: v for k, v in fields.items() if v or k == "official_url"}
        cache[url] = {"fetched_at": today.isoformat(), "fields": fields}
        cache_changed = True
        stats["filled"] += _apply_fields(event, fields)
    if cache_path and save and cache_changed:
        save_cache(cache_path, cache)
    return stats
