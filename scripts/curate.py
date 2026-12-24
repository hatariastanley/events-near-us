#!/usr/bin/env python3
"""Deterministic curator: data/raw_events.json -> data/events.json.

FAMILY-FRIENDLY FILTERING:
This script filters events to show only those appropriate for families with
young children (ages 4-8). It excludes:
- Adult-only events (21+, bars, breweries, nightlife, wine tastings)
- Academic/campus events (lectures, seminars, thesis defenses, department events)
- Business events (networking, board meetings, professional development)
- Scary/horror events (haunted houses, terror-themed)

The filter works in two passes:
1. Hard exclusion: Events matching adult/academic keywords are removed entirely
2. Scoring: Remaining events are scored based on kid-friendliness signals

NOTE: This script ONLY writes to data/events.json. It does NOT touch
data/woodcreek_events.json, which is hand-edited for HOA community events.

Usage:  python scripts/curate.py
"""

import html
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

if __package__:
    from .clean_listings import clean_listings
else:
    from clean_listings import clean_listings

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw_events.json"
OUT = ROOT / "data" / "events.json"

NEAR_TOWNS = {"holly springs", "apex", "cary", "fuquay-varina", "morrisville",
              "new hill", "raleigh", "durham", "knightdale", "wake forest", "garner"}
CORE_TOWNS = {"holly springs", "apex", "cary", "fuquay-varina", "morrisville",
              "new hill", "wake forest", "knightdale", "garner"}
FAR_TOWNS = {"sanford", "clayton", "youngsville", "wendell", "pittsboro", "hillsborough",
             "chapel hill", "carrboro", "rolesville"}

# ============================================================================
# FAMILY-FRIENDLY FILTERING
# Events matching these patterns are EXCLUDED entirely (not just scored down)
# ============================================================================

EXCLUDE_ADULT = {
    # Alcohol/nightlife
    "21+", "21 and over", "ages 21", "must be 21", "bar", "brewery", "brewpub",
    "wine tasting", "beer tasting", "cocktail", "happy hour", "nightclub",
    "nightlife", "pub crawl", "wine pairing", "spirits", "sommelier",
    # Dating/singles
    "speed dating", "singles", "singles night", "date night adults only",
    # Adult entertainment
    "burlesque", "cabaret", "adult comedy", "r-rated", "mature audiences",
}

EXCLUDE_ACADEMIC = {
    # Lectures and academic
    "lecture", "seminar", "symposium", "colloquium", "dissertation", "thesis defense",
    "faculty meeting", "department meeting", "academic", "research presentation",
    "scholarly", "peer review", "journal club", "graduate seminar",
    # University-specific
    "alumni event", "alumni networking", "homecoming (adults)", "fraternity",
    "sorority", "student government", "faculty senate", "provost", "dean's",
    "commencement committee", "curriculum committee", "tenure",
}

EXCLUDE_BUSINESS = {
    # Professional/business
    "board meeting", "council meeting", "commission meeting", "committee meeting",
    "business networking", "chamber of commerce", "rotary club", "professional development",
    "career fair", "job fair", "recruitment event", "investor", "shareholders",
    "quarterly meeting", "annual meeting", "strategic planning", "budget hearing",
    "public hearing", "zoning", "planning commission", "city council",
    "arts commission", "parks commission", "advisory board", "town council",
}

EXCLUDE_PATTERNS = [
    r"\b21\+\b", r"\bages?\s*21\s*(?:and\s*)?(?:over|up)\b",
    r"\bgraduate\s+(?:student|seminar|lecture)\b",
    r"\bphd\s+(?:defense|dissertation)\b",
    r"\bfaculty\s+(?:meeting|senate|lunch)\b",
    r"\bdepartment(?:al)?\s+(?:meeting|seminar|colloquium)\b",
    r"\bboard\s+(?:of\s+)?(?:directors|trustees|commissioners)\b",
    r"\bpublic\s+hearing\b", r"\bzoning\s+(?:board|hearing)\b",
    r"\bclosed\b", r"\bclosure\b",
    r"\bsolid waste\b", r"\bwaste (?:collection|schedule|pickup)\b",
    r"\btrash (?:collection|schedule|pickup)\b", r"\brecycling (?:collection|schedule|pickup)\b",
    r"\bschedule delayed\b", r"\bholiday observed\b", r"\bno (?:trash|garbage|collection)\b",
]

# Keywords that boost family-friendliness score
KID_KEYWORDS = {
    "family": 4, "kid": 10, "kidz": 10, "children": 10, "storytime": 18, "story time": 18,
    "pumpkin": 8, "halloween": 6, "trick-or-treat": 14, "trunk-or-treat": 14,
    "train": 8, "farm": 8, "animal": 7, "corn maze": 10, "festival": 3,
    "museum": 6, "movie": 4, "dance": 4, "craft": 6, "scarecrow": 8,
    "toddler": 12, "preschool": 12, "baby": 10, "sensory": 12, "lego": 10,
    "puppet": 10, "young children": 15, "all ages": 10, "family-friendly": 8,
    "market": 1, "farmers market": 4, "fair": 3, "maze": 4, "skate": 3, "playground": 10,
    "santa": 10, "easter": 7, "egg hunt": 15, "holiday": 4, "christmas": 5,
    "tree lighting": 8, "parade": 8, "fireworks": 8, "picnic": 5, "nature": 2, "hike": 1,
    "zoo": 14, "aquarium": 14, "planetarium": 14, "science": 7, "dinosaur": 10,
}

PRACTICAL_KEYWORDS = {
    "stroller-friendly": 8, "stroller": 6, "rainy day": 5,
    "quiet": 4, "family restrooms": 6,
}

# Keywords that reduce score (but don't exclude)
ADULT_SCORE_PENALTY = {
    "wine", "beer", "brew", "tasting", "open mic", "dj", "nightlife",
    "lindy", "improv", "stand-up", "standup", "metal", "disco", "yoga",
    "trivia", "comedy",  # comedy can be family or adult
}

SCARY_KEYWORDS = {"haunt", "haunted", "fear", "panic", "terror", "scream", "horror"}

DAY_NAMES = {
    "fri": ("fri", "friday"), "sat": ("sat", "saturday"), "sun": ("sun", "sunday"),
}


def norm(s):
    return re.sub(r"\s+", " ", (s or "").lower())


def is_family_appropriate(e):
    """Return True if event passes family-friendly filter, False to exclude."""
    text = norm(" ".join([
        e.get("title", ""),
        e.get("venue", ""),
        " ".join(e.get("tags", [])),
        e.get("description", ""),
    ]))
    
    # Check exclusion keywords
    for kw in EXCLUDE_ADULT | EXCLUDE_ACADEMIC | EXCLUDE_BUSINESS:
        if kw in text:
            return False
    
    # Check exclusion patterns
    for pattern in EXCLUDE_PATTERNS:
        if re.search(pattern, text, re.I):
            return False
    
    return True


def fix_mojibake(t):
    t = re.sub(r"(?<=\w)�(?=\w)", "'", t)
    t = re.sub(r"\s�\s", " – ", t)
    return t.replace("�", " ").strip()


def clean_title(t):
    t = html.unescape(fix_mojibake(t))
    t = t.replace("Tornament", "Tournament")
    t = re.sub(r"\s*>+\s*$", "", t)  # "Events next weekend >>" nav-link tail
    t = re.sub(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+[A-Z][a-z]{2}\s+\d{1,2}(-\d{1,2})?,\s*", "", t)
    t = re.sub(r"^[A-Z][a-z]{2}\s+\d{1,2}(-\d{1,2})?,\s*", "", t)
    t = re.sub(r"^\d{1,2}:\d{2}\s*[AP]M(\s*-\s*\d{1,2}:\d{2}\s*[AP]M)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*\d+(\.\d+)?\s*mi away.*$", "", t, flags=re.I)
    t = re.split(r"\s[•�]\s", t)[0]
    # Strip address-stuffed tails: "…St #109, Raleigh, NC 27607", "…St. Raleigh 27601"
    t = ADDRESS_RE.sub(" ", t)
    t = re.sub(r"[,#]?\s*[\w.,'&-]{1,40},\s*[a-z]{2},?\s*\d{5}\s*$", "", t, flags=re.I)
    t = re.sub(r"[,.]?\s*[a-z .]+\s+\d{5}\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*#\s*\w+\s*$", "", t)
    # Source typos / grammar fixes
    t = re.sub(r"\bsalisbuury\b", "Salisbury", t, flags=re.I)
    t = re.sub(r"'s\s+presents\b", " presents:", t)
    t = re.sub(r"\s+", " ", t).strip(" -–•,")
    # Canonicalize "A vs. B" so reversed-source titles merge as one event.
    m = re.match(r"^(.+?)\s+vs\.?\s+(.+)$", t, flags=re.I)
    if m and m.group(2).lower() < m.group(1).lower():
        t = f"{m.group(2).strip()} vs. {m.group(1).strip()}"
    return t


MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}


def weekend_day_map(raw):
    wk = raw.get("weekend", {})
    try:
        fri, sun = date.fromisoformat(wk["fri"]), date.fromisoformat(wk["sun"])
    except Exception:
        return {}
    out = {}
    for key, off in (("fri", 0), ("sat", 1), ("sun", 2)):
        d = fri + timedelta(days=off)
        if d <= sun:
            out[(d.month, d.day)] = key
    return out


def parse_date_hint(hint):
    m = re.match(r"([A-Za-z]{3})\s+(\d{1,2})(?:\s*-\s*(\d{1,2}))?", hint or "")
    if not m:
        return []
    month = MONTHS.get(m.group(1).lower())
    if not month:
        return []
    d1, d2 = int(m.group(2)), int(m.group(3) or m.group(2))
    return [(month, d) for d in range(d1, d2 + 1)]


def resolve_dates(hint, start, end):
    """Resolve 'Nov 14' / 'Nov 14-15' to ISO dates inside [start, end]."""
    out = []
    for month, day in parse_date_hint(hint):
        for year in range(start.year - 1, end.year + 2):
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if start <= d <= end and d not in out:
                out.append(d)
    return sorted(out)


def detect_days(text):
    days = [d for d, names in DAY_NAMES.items() if any(n in text for n in names)]
    return days or ["sat"]


def detect_city(text):
    # Strip street-address spans first — "3209 Hillsborough St" is not
    # the town of Hillsborough.
    hay = ADDRESS_RE.sub(" ", norm(text))
    best = None
    for t in NEAR_TOWNS | FAR_TOWNS | {"carrboro", "pittsboro"}:
        idx = hay.find(t)
        if idx == -1:
            continue
        if best is None or idx < best[0] or (idx == best[0] and len(t) > len(best[1])):
            best = (idx, t)
    return best[1].title() if best else ""


def title_key(title):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", norm(title))).strip()


TITLE_MATCH_IGNORE = set(
    "jan january feb february mar march apr april may jun june jul july "
    "aug august sep sept september oct october nov november dec december annual".split()
)


def titles_match(a, b):
    if not a or not b or min(len(a), len(b)) < 8:
        return False
    ta, tb = a.split(), b.split()

    def contains(longer, shorter):
        n = len(shorter)
        return any(longer[i:i + n] == shorter for i in range(len(longer) - n + 1))

    if contains(tb, ta):
        shorter, longer = ta, tb
    elif contains(ta, tb):
        shorter, longer = tb, ta
    else:
        return False

    n = len(shorter)
    for i in range(len(longer) - n + 1):
        if longer[i:i + n] == shorter:
            extra = longer[:i] + longer[i + n:]
            break
    else:
        extra = []
    return all(t in TITLE_MATCH_IGNORE for t in extra)


def listing_value(value):
    value = (value or "").strip()
    return "" if value.lower() == "see listing" else value


def time_key(value):
    value = listing_value(value)
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([AP]M)", value.upper())
    if not m:
        return norm(value)
    hour = int(m.group(1)) % 12
    if m.group(3) == "PM":
        hour += 12
    return f"{hour:02d}:{m.group(2) or '00'}"


def merge_duplicate_events(events):
    """Merge cross-source duplicates without reordering the curated feed."""
    def show_key(title):
        title = re.sub(r"^.+?\s+presents\s+", "", norm(title))
        title = re.sub(r"\s+\(touring\)$", "", title)
        # Municipal calendars sometimes append a time range and room.
        title = re.sub(r",\s*\d{1,2}(?::\d\d)?[ap]?\s*[-–]\s*\d{1,2}(?::\d\d)?[ap]m?\b.*", "", title)
        return title_key(title)

    def title_similar(a, b):
        ta, tb = title_key(a), title_key(b)
        if not ta or not tb:
            return False
        if ta == tb:
            return True
        short, long = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
        return len(short) >= 12 and short in long

    edition_re = re.compile(r"^\d+(?:st|nd|rd|th)?$")

    def clean_tokens(key):
        return {t for t in key.split() if t not in TITLE_MATCH_IGNORE and not edition_re.match(t)}

    def meaningful_extra(short_key, long_key):
        return clean_tokens(long_key) - clean_tokens(short_key)

    def venue_key(e):
        """Drop a trailing venue segment that just restates the city —
        'Lenovo Center, West Raleigh' and 'Lenovo Center, Raleigh' are the
        same room."""
        v = norm(e.get("venue")).strip()
        city = norm(e.get("city")).strip()
        if city:
            parts = [p.strip() for p in v.split(",")]
            if len(parts) > 1 and (city in parts[-1] or parts[-1] in city):
                v = ",".join(parts[:-1]).strip()
        return v

    def city_key(e):
        return norm(e.get("city")).strip()

    def presenter_matches(a, b):
        # One feed supplies a street address and names the venue in the
        # title. Require the other feed to name that venue in the same city.
        if not city_key(a) or city_key(a) != city_key(b):
            return False
        if not re.match(r"^\d+\s", venue_key(a)):
            return False
        presenter, sep, _ = norm(a["title"]).partition(" presents ")
        return bool(sep and title_key(re.sub(r"['’]s$", "", presenter)) == title_key(venue_key(b)))

    def location_ok(indices, idx):
        a = events[idx]
        city, venue = city_key(a), venue_key(a)
        for j in indices:
            b = events[j]
            if city and city_key(b) not in ("", city):
                return False
            if (venue and venue_key(b) not in ("", venue)
                    and not (presenter_matches(a, b) or presenter_matches(b, a))):
                return False
        return True

    def same_show(a, b):
        if title_similar(a["title"], b["title"]):
            return True
        if a.get("source") == b.get("source") or not (venue_key(a) and venue_key(b)):
            return False
        x, y = show_key(a["title"]), show_key(b["title"])
        # Preserve edition subtitles when only one feed supplies one.
        return bool(x and y and (x == y
                    or (":" in a["title"] and show_key(a["title"].split(":", 1)[0]) == y)
                    or (":" in b["title"] and show_key(b["title"].split(":", 1)[0]) == x)))

    groups = defaultdict(list)
    for idx, e in enumerate(events):
        if e.get("date"):
            groups[(e["date"], time_key(e.get("start", "")))].append(idx)

    merged_by_index = {}
    drop_indices = set()
    for members in groups.values():
        clusters = []
        for idx in sorted(members, key=lambda i: (-events[i]["family_score"], len(events[i]["title"]))):
            for cluster in clusters:
                if location_ok(cluster, idx) and same_show(events[cluster[0]], events[idx]):
                    cluster.append(idx)
                    break
            else:
                clusters.append([idx])
        for cluster in clusters:
            if len(cluster) == 1:
                continue
            ordered = sorted(cluster, key=lambda i: (
                not events[i].get("cost"), not events[i].get("venue"),
                -events[i]["family_score"], len(events[i]["title"]), not events[i].get("end")))
            primary_idx = ordered[0]
            primary = dict(events[primary_idx])
            for donor_idx in ordered[1:]:
                donor = events[donor_idx]
                if not primary.get("end") and donor.get("end"):
                    primary["end"] = donor["end"]
                if donor.get("venue") and (not primary.get("venue") or presenter_matches(primary, donor)):
                    primary["venue"] = donor["venue"]
                if not primary.get("city") and donor.get("city"):
                    primary["city"] = donor["city"]
                tags = set(primary.get("tags", [])) | set(donor.get("tags", []))
                if tags:
                    primary["tags"] = sorted(tags)
            primary_key = show_key(primary["title"])
            detail_candidates = []
            for idx in ordered:
                raw_title = events[idx]["title"]
                if "," in raw_title or re.search(r"\b\d{5}\b", raw_title):
                    continue
                member_key = show_key(raw_title)
                if len(member_key) > len(primary_key) and meaningful_extra(primary_key, member_key):
                    detail_candidates.append(idx)
            if detail_candidates:
                detail_idx = max(detail_candidates, key=lambda i: (events[i]["family_score"], len(title_key(events[i]["title"]))))
                detail = events[detail_idx]
                primary["title"] = detail["title"]
                primary["url"] = detail.get("url", primary.get("url", ""))
                primary["source"] = detail.get("source", primary.get("source", ""))
            primary["id"] = re.sub(r"[^a-z0-9]+", "-", norm(primary["title"])).strip("-")[:60]
            merged_by_index[primary_idx] = primary
            drop_indices.update(ordered[1:])

    if not merged_by_index:
        return events
    out = []
    for idx, e in enumerate(events):
        if idx in drop_indices:
            continue
        out.append(merged_by_index.get(idx, e))
    return out


def keyword_hits(text, mapping):
    total = 0
    for k, v in mapping.items():
        if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"s?(?![a-z0-9])", text):
            total += v
    return total


def has_free_admission(e):
    """Require affirmative admission terms before awarding the free bonus."""
    cost = norm(e.get("cost")).strip()
    if not cost:
        return ("free" in {norm(tag) for tag in e.get("tags", [])}
                or bool(re.match(r"^free (?:admission|entry|(?:children['’]s |kids )?movies?)\b",
                                 norm(e.get("title")))))
    # A price or a carve-out overrides promotional text and source tags.
    if re.search(r"\$\s*(?!0+(?:\.0+)?\b)\d|\b(?:fee|paid|charge|price|members?|membership|under|paying)\b", cost):
        return False
    return bool(re.match(
        r"^(?:admission (?:is )?free|free(?: admission| entry)?)"
        r"(?:$|[.,;!]|\s*\(| (?:with (?:registration|rsvp)|for (?:all|everyone))\b)", cost))


def adult_score_limit(e, tag_set):
    title = norm(e.get("title"))
    # Aggregators label entire calendars 'family', including age-gated shows.
    cost = re.sub(r"\$\s*\d+(?:\.\d+)?\+?", "", norm(e.get("cost")))
    audience = " ".join([title, cost, *sorted(tag_set)])
    if (re.search(r"(?<![\w$.])(?:18|21|55|65)\s*\+|\b(?:18|21) (?:and|or) (?:up|older|over)\b"
                  r"|\badults?[- ]only\b", audience)
            or re.search(r"\bfor (?:adults|seniors)\b", title)):
        return 20
    if re.search(r"\b(?:family|kids?|children|youth|all ages)\b", title):
        return 100
    if ("fitness calendar" in tag_set
            or re.search(r"\b(?:sound bath|self-care|mocktails?|wellness|fit advantage)\b", title)):
        return 35
    return 100


def score(e):
    """Score event for family-friendliness (0-100)."""
    text = norm(" ".join([e.get("title", ""), e.get("venue", ""), " ".join(e.get("tags", []))]))
    text = text.replace("’", "").replace("'", "")
    s = 45.0
    tags = set()
    tag_set = {norm(t) for t in e.get("tags", [])}

    if has_free_admission(e):
        s += 12
        tags.add("free")
    if "family-friendly" in tag_set or "family" in tag_set:
        s += 12

    kid_hits = keyword_hits(text, KID_KEYWORDS)
    s += min(kid_hits, 36)
    practical_hits = keyword_hits(text, PRACTICAL_KEYWORDS)
    s += min(practical_hits, 12)
    if "indoor" in text:
        s += 4
    elif "outdoor" in text:
        s += 2
    
    if re.search(r"\bhalloween\b|pumpkin|scarecrow|trunk-or-treat|trick-or-treat", text):
        tags.add("halloween")
    if re.search(r"\bchristmas\b|santa|holiday\s+market|tree\s+lighting", text):
        tags.add("holiday")

    venue_text = e.get("venue", "") or ""
    city = norm(e.get("city", "")) or norm(detect_city(venue_text)) or norm(detect_city(text))
    if city in CORE_TOWNS:
        s += 12
    elif city in NEAR_TOWNS:
        s += 8
    elif city in FAR_TOWNS:
        s -= 4

    if any(k in text for k in SCARY_KEYWORDS):
        s -= 22
        tags.add("scary")
    adult_hits = sum(1 for k in ADULT_SCORE_PENALTY if k in text)
    s -= min(adult_hits * 6, 18)
    s = min(s, adult_score_limit(e, tag_set))

    for tag in ("outdoor", "indoor"):
        if tag in text:
            tags.add(tag)
    return max(0, min(100, round(s))), tags, city.title()


# ============================================================================
# COPY ENRICHMENT — venue/city fallbacks, indoor classification, descriptive
# tags, and the one-sentence "why" shown on each card. Wording only: nothing
# here feeds back into exclusion or scoring.
# ============================================================================

# Single-venue sources whose listings never name the venue.
SOURCE_VENUE_INFO = {
    "marbles": {"venue": "Marbles Kids Museum", "city": "Raleigh", "indoor": True},
    "morehead": {"venue": "Morehead Planetarium & Science Center", "city": "Chapel Hill", "indoor": True},
}

INDOOR_HINTS = (
    "museum", "planetarium", "library", "theatre", "theater", "cinema",
    "auditorium", "bowling", "science center", "community center",
    "recreation center", "senior center", "cultural arts", "hunt center",
    "convention center", "exposition center", "open gym", "gymnastics",
    "united skates", "books", "home depot", "lowe", "collectibles",
    "dpac", "artspace", "in-store", "lounge", "arena",
    "lenovo center", "pnc arena", "tin roof", "music hall",
    "record shop", "comedy club", "cultural center", "craft habit",
    "bear hands", "peak of the vine", "sewing",
)
# "church" alone also matches street addresses ("Good Hope Church Rd") —
# require it not be followed by an address suffix.
CHURCH_RE = re.compile(r"\bchurch\b(?!\s*(rd|road|ave|st|blvd|dr|drive|lane|area)\b)")
# Street addresses carry words that look like outdoor/indoor evidence
# ("4200 Lake Ridge Drive", "2110 Blue Ridge Road") — strip
# number+name+suffix spans before hint matching.
ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+[\w.,#/'&-]+(?:\s+[\w.,#/'&-]+){0,5}\s+"
    r"(?:rd|road|ave|avenue|st|street|blvd|boulevard|dr|drive|ln|lane|"
    r"pkwy|parkway|ct|court|cir|circle|hwy|highway|way|ter|terrace|pl|place)\b\.?",
    re.I)
OUTDOOR_HINTS = (
    " park", "hike", "trail", "lake", " farm", "parade", "garden",
    "arboretum", "amphitheatre", "amphitheater", "outdoor",
    "storywalk", "farmers market", "trolley", "playground",
)
# Activity types that are outdoors wherever they're hosted — these win
# over a venue-name indoor hint ("Farmers Market at Cultural Center").
STRONG_OUTDOOR = (
    "farmers market", "parade", "hike", "storywalk", " trail",
    "amphitheatre", "amphitheater", "first walk",
)


def detect_indoor(e, source_info):
    """True when clearly indoors, False when clearly outdoors, None when
    unknown — the Outdoors/Indoors filters only claim evidence either way."""
    if source_info.get("indoor"):
        return True
    venue = ADDRESS_RE.sub(" ", norm(e.get("venue", "")))
    text = norm(" ".join([e.get("title", ""), venue, " ".join(e.get("tags", []))]))
    # Activities that are outdoors wherever they're hosted beat a
    # venue-name indoor hint (a farmers market at a cultural center).
    strong_out = any(h in text for h in STRONG_OUTDOOR)
    if strong_out and "indoor" not in text:
        return False
    # "amphitheatre" is outdoor evidence — remove it before matching so its
    # "theatre" substring doesn't count as an indoor hint.
    text = re.sub(r"amphitheat(?:er|re)\b", " ", text)
    has_in = ("indoor" in text or any(h in text for h in INDOOR_HINTS)
              or bool(CHURCH_RE.search(text)))
    has_out = "outdoor" in text or any(h in text for h in OUTDOOR_HINTS)
    if has_in and not has_out:
        return True
    if has_out and not has_in:
        return False
    return None


# Title-keyed venue backfills for events whose source leaves venue empty
# (pattern -> (venue, city-or-empty)). Only named, known organizers.
TITLE_VENUE_INFO = {
    r"storywalk": ("Wake County Parks", ""),
}


# Descriptive tags added on top of the score-derived ones (display + future filters).
EXTRA_TAG_RULES = [
    (r"story\s?time|storywalk|story walk|storytelling|tellebration", "storytime"),
    (r"planetarium|carolina skies|\bspace\b|\bstars\b|\bmars\b|black holes", "planetarium"),
    (r"\b3d\b|movie|film|cinema|in concert", "movies"),
    (r"music|concert|symphony|band|songwriters|orchestra|choir|\bjam\b", "music"),
    (r"nutcracker|ballet|musical|(?<!amphi)theatre|(?<!amphi)theater|mamma mia|giselle|dpac|performing arts", "theater"),
    (r"hurricanes|penguins|hockey|basketball|football|canes", "sports"),
    (r"hike|first walk|trail|storywalk|garden|arboretum|parade|market\b|farm\b", "outdoor"),
    (r"craft|paint|sew|knit|clay|diy|birdhouse|nail polish|\bart\b|arts center|exhibit|studio|gallery", "arts & crafts"),
    (r"animal|feeding|zoo|reptile|butterfly", "animals"),
    (r"\bmuseum\b", "museum"),
    (r"skate|skating", "skating"),
    (r"gym|gymnastics|workshop|camp\b|class\b", "class"),
]


def extra_tags(e):
    text = norm(" ".join([e.get("title", ""), e.get("venue", ""), " ".join(e.get("tags", []))]))
    return {tag for pattern, tag in EXTRA_TAG_RULES if re.search(pattern, text)}


def fmt_time(value):
    """Normalize '2:00 pm' / '2pm' / '14:00' display strings to 'H:MM AM'."""
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp])\.?[Mm]\.?\s*$", value or "")
    if m:
        return f"{int(m.group(1))}:{m.group(2) or '00'} {m.group(3).upper()}M"
    return value


def is_all_day_span(start, end):
    """Detect 'all day' sentinel times like 4:00 AM -> 3:59 AM (a ~24h window
    where the end wraps past midnight), which otherwise render as fake
    4AM-to-4AM sessions."""
    s, en = time_key(start), time_key(end)
    if not s or not en:
        return False
    sm = int(s[:2]) * 60 + int(s[3:])
    em = int(en[:2]) * 60 + int(en[3:])
    return em <= sm and sm <= 6 * 60


def clean_cost(s):
    """Preserve full prices, including unpunctuated online and door rates."""
    raw = listing_value(s).replace("in advanced", "in advance")
    return re.sub(r"\s+", " ", raw)


def is_unconditional_free(cost):
    """True only when every attendee gets in free — "members are free" or
    "free under 3" next to a real charge is admission, not free."""
    c = norm(cost)
    if "free" not in c:
        return False
    if re.search(r"\$\s*(?!0+(?:\.0+)?\b)\d|\bfee\b|\bcharge\b|\bprice\b|\bpaid\b", c):
        return False
    if re.search(r"(members?|non-members?|infants?|babies|kids?|children|adults?|military|seniors?|lap|paying)\b[^.;:!?]*\bfree\b"
                 r"|\bfree\b[^.;:!?]*(under|members?|infants?|babies|lap|paying|with membership)", c):
        return False
    return True


def split_cost_condition(cost):
    """Separate conditional-admission carve-outs ("members are free",
    "free under 3") from the display price so the card can show a
    condition chip. Returns (display_cost, condition)."""
    c = (cost or "").strip()
    if not c or is_unconditional_free(c) or "free" not in norm(c):
        return c, ""
    conds, rest = [], []
    for part in re.split(r";\s*|,\s*|\.\s*(?!\d)", c):
        part = part.strip()
        if not part:
            continue
        (conds if "free" in norm(part) else rest).append(part)
    if not conds:
        return c, ""
    display = ", ".join(rest)
    condition = "; ".join(p[0].upper() + p[1:] for p in conds).rstrip(" .")
    return display, condition


def make_why(e):
    """One-sentence honest family sell for the card — names the real trade-off
    (cost, crowds, age fit, grown-up skew) rather than empty cheerleading.

    Matches on title + venue only: generated tags would feed patterns back in
    (e.g. an "arts & crafts" tag contains "craft")."""
    text = norm(" ".join([e.get("title", ""), e.get("venue", "")]))
    cost = norm(e.get("cost", ""))
    tag_set = {norm(t) for t in e.get("tags", [])}
    free = is_unconditional_free(e.get("cost", "")) or "free" in tag_set
    src = e.get("source", "")

    def has(*pats):
        return any(re.search(p, text) for p in pats)

    # Booking slots and non-event listings
    if has(r"events next weekend"):
        return "A roundup link to next weekend's listings — a handy fallback when this list runs thin."
    if has(r"^(mini )?birthday party"):
        return "A party-booking slot at the museum, not a drop-in event — keep scrolling unless you're planning one."
    if has(r"museum admission"):
        return f"Straight-up admission to {e.get('venue') or 'the museum'} — no special program, just hands-on exhibits all day."

    # Hard age gates in title, cost, or tags
    if "21+" in tag_set or re.search(r"(18|21)\s*\+|ages?\s*(18|21)", text) or re.search(r"(18|21)\s*\+|ages?\s*(18|21)", cost):
        return "Adults only per the listing — one for the sitter list."
    if "scary" in tag_set:
        return "Scare-forward by design — check the intensity level before bringing little kids."
    if has(r"senior|55\+|65\+|milestone moves|aging in place"):
        return "Programming aimed at older adults — not a kids' outing."
    if has(r"drag brunch|comedian|comedy|stand-?up|jonathan van ness|red grant"):
        return "An adults' show — date-night material, not a family outing."
    if has(r"sound bath|self-care|mocktails|wellness"):
        return "Grown-up recharge time, not a kids' event."
    if has(r"hiit|zumba|circuit|bootcamp|fitness|fit advantage|yoga") and not has(r"market"):
        return "An adult fitness class — a workout for parents, not a kids' outing."
    if has(r"wedding show|women's day|expo"):
        return "A grown-up expo — booths and browsing more than a kids' day out."
    if has(r"puberty|vaping|guy talk"):
        return "A parent-and-kid health workshop — useful stuff, but it's a talk, not playtime."
    if has(r"volunteer|knitted knockers"):
        return "A volunteer crafting circle — for grown-ups who knit, not a kids' class."
    if has(r"bingo|trivia|mah jongg"):
        return "Skews grown-up — teens might enjoy it; little kids will be bored."
    if has(r"pints at the playground"):
        return "A parents' hangout where kids can play — the drinks are for the grown-ups."
    if has(r"open house"):
        return "A school open house — mainly useful if you're shopping for schools."

    # Reading and storytelling
    if has(r"storywalk|story walk"):
        return "Pages posted along the path — a walk and a read-aloud rolled into one."
    if has(r"tellebration|storytelling"):
        return "A live storytelling show — quiet, captivating, and best for kids who love a good tale."
    if has(r"story\s?time"):
        return ("Free storytime built for wiggly little listeners — an easy, low-commitment outing." if free
                else "Storytime for young readers — calm, short, and made for little listeners.")

    if has(r"sensory"):
        return "A sensory-friendly session — quieter, smaller, and built for kids who need that."

    # Screen and dome
    if has(r"harry potter"):
        return "The film with its score played live by a full orchestra — a splurge that lands big for fans."
    if src == "marbles" and has(r"part (two|three)|dune"):
        return "A full-length feature film — check the rating and runtime before bringing little kids."
    if has(r"\b3d\b|imax|secrets of") or (src == "marbles" and has(r"documentary|film")):
        return "A short documentary on the museum's big screen — an easy add-on to a Marbles visit."
    if has(r"planetarium|carolina skies|space mission|black holes|mars:|we are stars|one sky|longest night|messengers of time|winter.s tale|voyage|earthquakes"):
        return "A planetarium show under the dome — a wow for space-curious kids; the dark can spook the littlest viewers."

    # The outdoors
    if has(r"first day hike|first walk"):
        return "A free New Year's Day walk in the fresh air — bundle up and expect company on the trail."
    if has(r"\bhike\b|hiking|trail"):
        return "A group hike — fresh air and movement; check the distance for little legs."
    if has(r"yeti|in the garden|arboretum"):
        return "A wander through the gardens — outdoors, unhurried, and kind to strollers."
    if has(r"lantern") and has(r"festival"):
        return "A walk-through lantern festival — gorgeous after dark; it's ticketed and it draws crowds."
    if has(r"lantern|parade"):
        return "A glowing community walk after dark — free spectacle; bundle up and arrive early."
    if has(r"illuminate|art walk"):
        return "A free downtown art walk — light installations and easy stroller strolling after dark."
    if has(r"farm.*(christmas|wonderland)|(christmas|wonderland).*farm|country christmas"):
        return "A big-ticket Christmas outing — lights, Santa, and farm fun bundled into one evening."
    if has(r"kwanzaa"):
        return ("A free community Kwanzaa celebration — music, tradition, and all ages welcome." if free
                else "A community Kwanzaa celebration — culture, music, and tradition for all ages.")
    if has(r"fairytale tea"):
        return "A fancy tea with storybook characters — sweet for little kids; mind the per-seat price."
    if has(r"princess"):
        return "A dress-up princess event — magical for fans, priced like a specialty party."
    if has(r"santa|christmas|holiday|festibull|tree lighting|lights"):
        return "A holiday-season outing — festive and family-friendly; check the listing for what's included."
    if has(r"farmers market"):
        return "The weekend farmers market — low-key browsing, snacks, and room for strollers."
    if has(r"really really free market|free market"):
        return "A community giveaway market — everything's free, and the best finds go early."
    if has(r"dungeons|d&d"):
        return "Dice-and-imagination gaming in the park — great for kids who like make-believe."
    if has(r"wild ones|nature|farm\b"):
        return "Outdoor nature programming for kids — check the listing for ages and weather plans."
    if has(r"trolley|tour\b|freedom"):
        return "A guided local-history tour — best for kids old enough to enjoy the stories."

    # Active play
    if has(r"skate the square"):
        return "Outdoor skating on the square — festive but chilly; check whether rentals are included."
    if has(r"kidz bop"):
        return "Kid-pop on the rink — loud, fast fun for confident skaters."
    if has(r"character skate"):
        return "Skating with costumed characters — the rink plus a photo op."
    if has(r"united skates|skating|skate|roller"):
        return "A roller-rink session — loud, fast fun; newer skaters do best at the family sessions."
    if has(r"open gym|gymnastics|mini mites"):
        return "Open-gym time on real equipment — a great energy burn; check the age window."
    if has(r"air hockey|arcade"):
        return "An air-hockey tournament at a retro arcade — casual competitive fun; check age rules."
    if has(r"parents?.? night out"):
        return "Drop-off kids' fun — games and supervision while parents get a night off; register ahead."
    if has(r"day camp|camp\b"):
        return "A school-break day camp — drop-off coverage with activities; registration required."
    if has(r"robot"):
        return "A hands-on robotics session — great for builders; check the age range and registration."
    if has(r"feeding|animal|zoo|reptile"):
        return "Animals up close — short, free, and reliably a hit." if free else "Animals up close — reliably a hit with the 5–10 crowd."

    # Stage, screen, and crowds — music before theater so venue names like
    # "theatre" don't re-label a concert as a play.
    if has(r"hip hop nutcracker"):
        return "The Nutcracker remixed as a hip-hop show — big energy, friendlier to wigglier kids than the ballet."
    if has(r"circle and square|children.s theatre|children's theater"):
        return "A kids' stage show — sized for young audiences and shorter attention spans."
    if has(r"motown|pops"):
        return "A pops concert — recognizable tunes, more fun for kids than a straight classical night."
    if has(r"symphony|orchestra|chamber"):
        return "Live orchestra — a culture outing for kids who can sit through a concert."
    if has(r"pinecone"):
        return "A traditional-music concert — calm, seated, and lovely for music kids."
    if has(r"songwriters|band|concert|\bjam\b|music|strays|buffalo|performance|live\b|evening with"):
        return "A live-music outing — grown-up-leaning; fine for kids who enjoy shows."
    if has(r"nutcracker|ballet|giselle|mamma mia|musical|theatre|theater|dpac|performing arts|play\b"):
        return "A real stage production — plan-ahead tickets and a sit-still runtime; best for theater-age kids."
    if has(r"hurricanes|penguins"):
        return "NHL hockey — big crowd energy; mind ticket prices and game length for little fans."
    if has(r"skills|clinic|competition"):
        return "A skills clinic for kids who play — instruction more than spectacle."
    if has(r"basketball|football|play4kay|game\b"):
        return "A live game — crowd energy on a budget; check the start time for school nights."

    # Make-and-take and indoor browsing
    if has(r"home depot|lowe.?s"):
        return "A free kids' building workshop — real tools and a take-home project; spots fill, so register."
    if has(r"magic"):
        return "A free morning magic show inside a toy shop — short, silly, and great for under-10s."
    if has(r"craft|paint|sew|clay|knit|nail polish|birdhouse|art classes|diy"):
        return "Hands-on make-and-take — kids leave with something they made; check for a supply fee or signup."
    if has(r"fire museum"):
        return "A small free museum of firefighting history — a quick, easy visit."
    if has(r"family friendly tour|family-friendly tour"):
        return "A guided family tour of the art museum — calm, free, and sized for kids."
    if has(r"science"):
        return "Hands-on science — indoor learning that doesn't feel like school."
    if has(r"\barts?\b|exhibit|gallery|open studio|reception"):
        return "Art browsing — free and pretty; best for kids who like to look and wander." if free else \
            "Art browsing — best for kids who like to look and wander; check admission on the listing."
    if has(r"museum"):
        return "A museum visit — indoor, hands-on, and easy to stretch or shorten."
    if has(r"workshop|class"):
        return "A practical workshop — check whether it's hands-on and which ages it suits."
    if has(r"benefit bash|fundraiser|party|brunch|dinner|bash"):
        return "A grown-up gathering — fine for tag-along kids, built for adults."
    if has(r"market|show\b"):
        return "Mostly a browsing event — fine for a stroll, thin on kid programming."

    # Source catch-alls — every Marbles/Morehead listing is at the venue even
    # when the scraper leaves venue blank.
    if src == "morehead":
        return "A planetarium show under the dome — a wow for space-curious kids; the dark can spook the littlest viewers."
    if src == "marbles":
        return "Indoor, hands-on programming at Marbles — check the listing for what this session covers."

    # Fallbacks — honest about the gaps
    if e.get("family_score", 0) < 50:
        return "Details are thin — check the listing before you commit the crew."
    if free:
        return "Free and family-forward — an easy yes if the timing works."
    return "Worth a look if it fits your crew — details and pricing are on the listing."


def get_week_key(event_date_str, today):
    """Return week number (0 = this week, 1 = next week, etc.) for quota distribution."""
    if not event_date_str:
        return 0
    try:
        d = date.fromisoformat(event_date_str)
        days_diff = (d - today).days
        return max(0, days_diff // 7)
    except:
        return 0


def distribute_by_week(events, today, max_total=400):
    """Select events with per-week quotas to spread across the 90-day window.
    
    Strategy:
    - Week 0-1 (this week + next): up to 60 events each (most relevant)
    - Week 2-3: up to 40 events each
    - Week 4-7: up to 25 events each
    - Week 8-12: up to 15 events each
    
    Within each week, take highest-scored events first.
    """
    WEEK_QUOTAS = {
        0: 50, 1: 50,  # This week and next
        2: 35, 3: 35,  # 2-3 weeks out
        4: 30, 5: 30, 6: 30, 7: 30,  # Month 2
        8: 25, 9: 25, 10: 25, 11: 25, 12: 25,  # Month 3
    }
    DEFAULT_QUOTA = 20  # For weeks beyond 12
    
    def occurrence_key(e):
        when = e.get("date") or ",".join(e.get("days") or [])
        return (norm(e.get("title", ""))[:80], when)

    # Group events by week
    by_week = defaultdict(list)
    for e in events:
        week = get_week_key(e.get("date", ""), today)
        by_week[week].append(e)

    # Select event occurrences respecting quotas; keep every session in a chosen occurrence.
    selected = []
    for week in sorted(by_week.keys()):
        quota = WEEK_QUOTAS.get(week, DEFAULT_QUOTA)
        groups = defaultdict(list)
        for e in by_week[week]:
            groups[occurrence_key(e)].append(e)
        ordered = sorted(groups.values(), key=lambda g: -max(x["family_score"] for x in g))
        week_groups = 0
        for group in ordered:
            if week_groups >= quota:
                break
            if len(selected) + len(group) > max_total:
                continue
            selected.extend(group)
            week_groups += 1
        if len(selected) >= max_total:
            break

    # Sort final list by date, then score
    selected.sort(key=lambda e: (e.get("date", "9999-99-99"), -e["family_score"]))
    return selected[:max_total]


def main():
    if not RAW.exists():
        raise SystemExit("run scripts/fetch_events.py first — no raw_events.json")
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    seen, events = set(), []
    wkmap = weekend_day_map(raw)
    today = date.today()
    range_info = raw.get("range", {})
    try:
        range_start = date.fromisoformat(range_info["start"]) if range_info.get("start") else today
        range_end = date.fromisoformat(range_info["end"]) if range_info.get("end") else today + timedelta(days=90)
    except Exception:
        range_start, range_end = today, today + timedelta(days=90)
    
    excluded_count = 0
    
    for e in clean_listings(raw.get("raw_events", [])):
        # FAMILY FILTER: Skip non-family events
        if not is_family_appropriate(e):
            excluded_count += 1
            continue
        
        raw_title = e.get("title", "")
        event_date = e.get("event_date", "")
        
        head = re.search(
            r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*([A-Za-z]{3}\s+\d{1,2}(-\d{1,2})?)",
            raw_title[:70])
        date_hint = e.get("date_hint")
        if not date_hint:
            m2 = head or re.match(
                r"([A-Za-z]{3}\s+\d{1,2}(-\d{1,2})?)", raw_title)
            date_hint = m2.group(2) if head else (m2.group(1) if m2 else None)
        day_hint = e.get("day_hint") or (head.group(1).lower() if head else None)

        title = clean_title(raw_title)
        if len(title) < 5:
            continue

        candidates = []  # (date_obj|None, days[]|None, date_iso)
        event_date = str(event_date or "")[:10]
        if event_date:
            try:
                d0 = date.fromisoformat(event_date)
            except ValueError:
                d0 = None
            if d0 and range_start <= d0 <= range_end and d0.weekday() in (4, 5, 6):
                md = (d0.month, d0.day)
                candidates.append((d0, [wkmap[md]] if md in wkmap else [], d0.isoformat()))
        elif date_hint:
            for d0 in resolve_dates(date_hint, range_start, range_end):
                if d0.weekday() not in (4, 5, 6):
                    continue
                md = (d0.month, d0.day)
                candidates.append((d0, [wkmap[md]] if md in wkmap else [], d0.isoformat()))
            if not candidates:
                continue  # dated listing outside the fetch range
        elif day_hint in ("fri", "sat", "sun"):
            candidates.append((None, [day_hint], ""))
        else:
            candidates.append((None, None, ""))

        text = norm(" ".join([title, e.get("venue", "")]))
        s, tags, city = score(e)

        for _, days, date_iso in candidates:
            day_list = days if days is not None else detect_days(text)
            key = (norm(title), date_iso or tuple(day_list), norm(e.get("venue")).strip(),
                   norm(e.get("city") or city).strip(), time_key(e.get("time_hint")),
                   e.get("source") if date_iso else None)
            if key in seen:
                continue
            seen.add(key)
            info = SOURCE_VENUE_INFO.get(e.get("source", ""), {})
            start = fmt_time(e.get("time_hint", ""))
            end = fmt_time(e.get("time_end", ""))
            if is_all_day_span(start, end):
                start, end = "All day", ""  # sentinel window, not a real 4AM session
            cost = clean_cost(e.get("cost", "")) or ("Free" if "free" in tags else "")
            cost, cost_condition = split_cost_condition(cost)
            evt = {
                "id": re.sub(r"[^a-z0-9]+", "-", norm(title)).strip("-")[:60],
                "title": title,
                "days": day_list,
                "date": date_iso,
                "start": start or "Time TBA",
                "end": end,
                "venue": e.get("venue", "") or info.get("venue", ""),
                "city": e.get("city") or city or info.get("city", ""),
                "cost": cost,
                "cost_condition": cost_condition,
                "url": e.get("url", ""),
                "source": e.get("source", ""),
                "indoor": False,
                "family_score": s,
                "why": "",
                "tags": sorted(tags),
            }
            if not evt["venue"]:
                for pat, (v, c) in TITLE_VENUE_INFO.items():
                    if re.search(pat, norm(title)):
                        evt["venue"], evt["city"] = v, evt["city"] or c
                        break
            evt["tags"] = sorted(set(evt["tags"]) | extra_tags(evt))
            if "free" in evt["tags"] and not is_unconditional_free(evt["cost"]):
                evt["tags"] = sorted(set(evt["tags"]) - {"free"})
            evt["indoor"] = detect_indoor(evt, info)
            if evt["indoor"]:
                evt["tags"] = sorted(set(evt["tags"]) | {"indoor"})
            evt["why"] = make_why(evt)
            events.append(evt)

    events = merge_duplicate_events(events)

    feed_dates = set()
    wk = raw.get("weekend", {})
    try:
        feed_fri = date.fromisoformat(wk["fri"])
        feed_dates = {(feed_fri + timedelta(days=i)).isoformat() for i in range(3)}
    except Exception:
        feed_dates = set()
    if feed_dates:
        dated_keys = [title_key(e["title"]) for e in events if e.get("date") in feed_dates]
        if dated_keys:
            kept = []
            for e in events:
                if not e.get("date") and any(titles_match(title_key(e["title"]), dk) for dk in dated_keys):
                    continue
                kept.append(e)
            events = kept

    # Apply week-based distribution for extended ranges
    range_info = raw.get("range", {})
    if "days" in range_info.get("mode", ""):
        events = distribute_by_week(events, today, max_total=400)
    else:
        events.sort(key=lambda e: -e["family_score"])
        events = events[:100]
    
    OUT.write_text(json.dumps({
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "weekend": raw.get("weekend", {}),
        "range": raw.get("range", {}),
        "events": events,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    
    # Print statistics
    print(f"wrote {OUT} ({len(events)} family-friendly events)")
    print(f"Excluded {excluded_count} non-family events (adult/academic/business)")


if __name__ == "__main__":
    main()
