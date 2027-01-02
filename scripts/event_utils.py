"""Shared, dependency-free helpers for the events pipeline.

Kept stdlib-only so both the scraper and the curator (and the unit tests) can
import it without pulling in requests/BeautifulSoup.
"""

import html
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}

TOWN_ALIASES = {
    "holly springs": "Holly Springs",
    "apex": "Apex",
    "cary": "Cary",
    "fuquay-varina": "Fuquay-Varina",
    "fuquay varina": "Fuquay-Varina",
    "morrisville": "Morrisville",
    "new hill": "New Hill",
    "raleigh": "Raleigh",
    "durham": "Durham",
    "wake forest": "Wake Forest",
    "knightdale": "Knightdale",
    "garner": "Garner",
    "chapel hill": "Chapel Hill",
    "carrboro": "Carrboro",
    "hillsborough": "Hillsborough",
    "pittsboro": "Pittsboro",
    "clayton": "Clayton",
    "sanford": "Sanford",
    "wendell": "Wendell",
    "rolesville": "Rolesville",
    "youngsville": "Youngsville",
    "southern pines": "Southern Pines",
    "lillington": "Lillington",
    "efland": "Efland",
    "burlington": "Burlington",
    "spring lake": "Spring Lake",
    "smithfield": "Smithfield",
    "angier": "Angier",
    "kelly": "Kelly",
    "greensboro": "Greensboro",
}

# Approximate road miles from Holly Springs, NC (used to keep the feed local).
TOWN_DISTANCE_MILES = {
    "Holly Springs": 0, "Apex": 10, "Cary": 12, "Fuquay-Varina": 8,
    "Morrisville": 15, "New Hill": 10, "Raleigh": 18, "Garner": 15,
    "Durham": 28, "Chapel Hill": 28, "Carrboro": 30, "Pittsboro": 30,
    "Wake Forest": 30, "Wendell": 30, "Rolesville": 32, "Knightdale": 25,
    "Clayton": 25, "Angier": 20, "Lillington": 35, "Sanford": 35,
    "Smithfield": 35, "Hillsborough": 38, "Youngsville": 38,
    "Southern Pines": 55, "Spring Lake": 48, "Burlington": 50,
    "Pinehurst": 55, "Aberdeen": 55, "Carthage": 45, "Fayetteville": 55,
    "Goldsboro": 50, "Wilson": 45, "Rocky Mount": 60, "Oxford": 45,
    "Henderson": 50, "Roxboro": 45, "Mebane": 40, "Graham": 40,
    "Asheboro": 50, "Seagrove": 50, "Dunn": 40, "Erwin": 40,
    "Buies Creek": 30, "Coats": 25, "Benson": 25, "Four Oaks": 25,
    "Selma": 30, "Zebulon": 35, "Louisburg": 35, "Franklinton": 35,
    "Butner": 35, "Creedmoor": 40, "Stem": 35, "Efland": 35,
    "Saxapahaw": 35, "Snow Camp": 35, "Liberty": 40, "Ramseur": 45,
    "Bear Creek": 35, "Moncure": 30, "Broadway": 25, "Cameron": 35,
    "Vass": 45, "Whispering Pines": 50, "Seven Lakes": 55, "West End": 50,
    "Pinebluff": 55, "Raeford": 55, "Hope Mills": 60, "Fort Liberty": 55,
    "Mount Olive": 45, "Warsaw": 50, "Clinton": 50, "Newton Grove": 35,
    "Mamers": 30,
    "Efland": 35,
    "Kelly": 90,
    "Greensboro": 70,
}

COUNTY_NAMES = {
    "orange county", "wake county", "durham county", "chatham county",
    "johnston county", "harnett county", "lee county", "granville county",
    "franklin county", "person county", "alamance county", "cumberland county",
    "moore county",
}


def distance_from_home(city):
    """Approximate miles from Holly Springs; None when the town is unknown."""
    if not city:
        return None
    canonical = TOWN_ALIASES.get(norm(city), city)
    return TOWN_DISTANCE_MILES.get(canonical)


# Venue names that reliably identify a town even when the listing omits it.
VENUE_CITY = {
    "marbles kids museum": "Raleigh",
    "morehead planetarium": "Chapel Hill",
    "duke gardens": "Durham",
    "sarah p. duke gardens": "Durham",
    "jc raulston arboretum": "Raleigh",
    "j c raulston arboretum": "Raleigh",
    "north carolina museum of art": "Raleigh",
    "nc museum of art": "Raleigh",
    "n c museum of art": "Raleigh",
    "north carolina museum of natural sciences": "Raleigh",
    "nc museum of natural sciences": "Raleigh",
    "n c museum of natural sciences": "Raleigh",
    "pullen park": "Raleigh",
    "dix park": "Raleigh",
    "dorothea dix park": "Raleigh",
    "raleigh little theatre": "Raleigh",
    "artspace": "Raleigh",
    "lenovo center": "Raleigh",
    "pnc arena": "Raleigh",
    "carter-finley stadium": "Raleigh",
    "nc state fairgrounds": "Raleigh",
    "north carolina state fairgrounds": "Raleigh",
    "dpac": "Durham",
    "durham performing arts center": "Durham",
    "durham bulls athletic park": "Durham",
    "dbap": "Durham",
    "koka booth amphitheatre": "Cary",
    "booth amphitheatre": "Cary",
    "downtown cary park": "Cary",
    "cary arts center": "Cary",
    "the cary theater": "Cary",
    "fenton": "Cary",
    "holly springs cultural center": "Holly Springs",
    "w.e. hunt center": "Holly Springs",
    "we hunt center": "Holly Springs",
    "holly springs farmers market": "Holly Springs",
    "apex community center": "Apex",
    "apex nature park": "Apex",
    "jordan lake": "Apex",
    "harris lake": "New Hill",
    "william b. umstead state park": "Raleigh",
    "falls lake": "Raleigh",
    "eno river state park": "Durham",
    "occneeechee": "Hillsborough",
    "occneeechee speedway": "Hillsborough",
    "raven rock state park": "Lillington",
    "athens drive community library": "Raleigh",
    "whitted human services building": "Hillsborough",
    "southern human services center": "Chapel Hill",
    "efland cheeks community park": "Efland",
    "chapel hill public library": "Chapel Hill",
    "durham county library": "Durham",
    "north regional library": "Raleigh",
    "south regional library": "Durham",
    "east regional library": "Raleigh",
    "west regional library": "Cary",
    "cary regional library": "Cary",
    "morrisville community library": "Morrisville",
    "wake forest community library": "Wake Forest",
    "fuquay-varina community library": "Fuquay-Varina",
    "holly springs community library": "Holly Springs",
    "apex community library": "Apex",
    "garner library": "Garner",
    "knightdale library": "Knightdale",
    "cary parkway pedestrian bridge": "Cary",
    "north cary park": "Cary",
    "pope house museum": "Raleigh",
    "pullen arts center": "Raleigh",
    "martin marietta center": "Raleigh",
    "lincoln theatre": "Raleigh",
    "the rialto theatre": "Raleigh",
    "carolina theatre": "Durham",
    "page-walker": "Cary",
    "weymouth woods": "Southern Pines",
    "carvers creek": "Spring Lake",
    "dorton arena": "Raleigh",
    "halle cultural arts center": "Apex",
    "the halle": "Apex",
    "witherspoon campus cinema": "Raleigh",
    "southwest regional library": "Durham",
    "richard b. harrison community library": "Raleigh",
    "duraleigh road community library": "Raleigh",
    "eva perry regional library": "Apex",
    "oberlin regional library": "Raleigh",
    "middle creek community library": "Apex",
    "house of hops": "Raleigh",
    "haw river state park": "Greensboro",
    "singletary lake state park": "Kelly",
}

ADDRESS_RE = re.compile(
    r"\b(?!\d{4}\s+\d)\d{1,6}\s+[\w.,#/'&-]+(?:\s+[\w.,#/'&-]+){0,5}\s+"
    r"(?:rd|road|ave|avenue|st|street|blvd|boulevard|dr|drive|ln|lane|"
    r"pkwy|parkway|ct|court|cir|circle|hwy|highway|way|ter|terrace|pl|place)\b\.?",
    re.I)

TITLE_MATCH_IGNORE = set(
    "jan january feb february mar march apr april may jun june jul july "
    "aug august sep sept september oct october nov november dec december "
    "annual the a an of at in on for with and".split()
)


def today_et():
    """Today's date in America/New_York (the audience's timezone)."""
    return datetime.now(ET).date()


def norm(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def clean_text(value, max_len=None):
    """Strip HTML/entities and collapse whitespace; optionally cap length."""
    if value is None:
        return ""
    t = html.unescape(str(value))
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("\xa0", " ").replace("\u2019", "’")
    t = re.sub(r"\s+", " ", t).strip()
    if max_len and len(t) > max_len:
        cut = t[:max_len]
        m = re.search(r"^(.*[.!?])\s", cut)
        if m and len(m.group(1)) >= max_len * 0.55:
            t = m.group(1)
        else:
            t = cut[:max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return t


def clean_description(value):
    t = clean_text(value, 600)
    if t.startswith("/ Events / Overview"):
        t = re.sub(r"^/\s*Events\s*/\s*Overview\s*", "", t)
        t = re.sub(r"^.*?\bShare:\s*", "", t).strip()
        if len(t) < 20:
            return ""
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?])([A-Z])", r"\1 \2", t)
    t = re.sub(r"([,;:])([A-Za-z])", r"\1 \2", t)
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", t)
    t = re.sub(r"(?<=[A-Za-z])\?(?=[a-z])", "’", t)
    t = re.sub(r"(?<=[A-Za-z])\?(?=\s+[a-z])", "", t)
    t = re.sub(r"\?([A-Z][A-Za-z]{1,12})\?", r"\1", t)
    t = t.replace("Contact for pricing", "").strip()
    t = re.sub(r"^[\s\"'“”‘’…\.\-–—:]+", "", t)
    t = re.sub(r"[\s\"'“”‘’]+$", "", t)
    if t.count('"') % 2:
        t = t.replace('"', "")
    if t.count("“") != t.count("”"):
        t = t.replace("“", "").replace("”", "")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def clean_title(t):
    t = html.unescape(t or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s*>+\s*$", "", t)
    t = re.sub(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+[A-Z][a-z]{2}\s+\d{1,2}(-\d{1,2})?,\s*", "", t)
    t = re.sub(r"^[A-Z][a-z]{2}\s+\d{1,2}(-\d{1,2})?,\s*", "", t)
    t = re.sub(r"^\d{1,2}:\d{2}\s*[AP]M(\s*-\s*\d{1,2}:\d{2}\s*[AP]M)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*\d+(\.\d+)?\s*mi away.*$", "", t, flags=re.I)
    t = re.split(r"\s[•�]\s", t)[0]
    t = re.sub(r",\s*(?:NC|North Carolina),?\s*\d{5}\s+\d\s*,?\s*$", "", t, flags=re.I)
    t = re.sub(r"\s+\d{4}\s+\d\s*,?\s*$", lambda m: m.group(0).rstrip(", ")[:-2].rstrip(), t)
    t = re.sub(r"([!,?.])\s+\d\s*,?\s*$", r"\1", t)
    t = re.sub(r"\s+\d\s*,\s*$", "", t)
    t = ADDRESS_RE.sub(" ", t)
    t = re.sub(r",\s*[A-Za-z .'-]+,\s*(?:NC|North Carolina),?\s*\d{5}\s*\d?\s*,?\s*$", "", t, flags=re.I)
    t = re.sub(r"[,#]?\s*[\w.,'&-]{1,40},\s*[a-z]{2},?\s*\d{5}\s*$", "", t, flags=re.I)
    t = re.sub(r"[,.]?\s*[a-z .]+\s+\d{5}\s*$", "", t, flags=re.I)
    towns = sorted(set(TOWN_ALIASES.values()), key=len, reverse=True)
    t = re.sub(r",\s*(?:" + "|".join(re.escape(x) for x in towns) + r")\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*#\s*\w+\s*$", "", t)
    t = re.sub(r"\s*\|\s*(?:registration\s+(?:required|needed)|register(?:\s+now)?|drop[- ]?in|free)\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*[!|]\s*(?:free\s+(?:admission|event)|tickets?\s+(?:on\s+sale|available)|register\s+(?:now|today)|spend\s+an?\b).*$", "", t, flags=re.I)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(
        r"\s*[-–—|:]\s*\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?\s*"
        r"(?:to|until|-|–|—)\s*(?:\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?|noon|midnight)\s*$",
        "", t, flags=re.I)
    t = re.sub(
        r"\s*[-–—|:]\s*\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\s*$",
        "", t, flags=re.I)
    t = re.sub(r"\s*\((?:tm|r|c)\)\s*", " ", t, flags=re.I)
    t = re.sub(r"\bsalisbuury\b", "Salisbury", t, flags=re.I)
    t = re.sub(r"'s\s+presents\b", " presents:", t)
    t = re.sub(r"\s+", " ", t).strip(" -–•,")
    m = re.match(r"^(.+?)\s+vs\.?\s+(.+)$", t, flags=re.I)
    if m and m.group(2).lower() < m.group(1).lower():
        t = f"{m.group(2).strip()} vs. {m.group(1).strip()}"
    return t


def is_good_image_url(url):
    """True for an https event image URL; rejects site logos/placeholders/icons."""
    if not url or not url.startswith("https://"):
        return False
    low = url.lower()
    path = low.split("?", 1)[0]
    if path.endswith((".svg", ".ico")):
        return False
    if re.search(r"(?:^|/)(?:logos?|favicon|icons?|sprites?|placeholders?)(?:/|[-_.]|$)", path):
        return False
    filename = path.rsplit("/", 1)[-1]
    if any(word in filename for word in ("logo", "favicon", "placeholder")):
        return False
    if re.search(r"(?:^|[-_.])(?:sprite|icon|og-default|default-og|site-icon)(?:[-_.]|$)", filename):
        return False
    return True


def clean_venue(value):
    """Normalize venue text: strip HTML, stray listing-count artifacts, and
    empty comma segments while preserving the venue name."""
    t = html.unescape(value or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+\d\s*,?\s*$", "", t)
    t = re.sub(r"\s*,\s*\d\s*,?\s*$", "", t)
    t = re.sub(r",\s*,+", ",", t)
    t = re.sub(r"\s+", " ", t).strip(" ,-–•")
    return t


def title_key(title):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", norm(title))).strip()


def base_title(title):
    """Normalized show/event name with presenter prefixes and edition
    subtitles removed, for cross-source dedupe and recurring detection."""
    t = clean_title(title)
    t = re.sub(r"^.+?\s+presents\s*:?\s*", "", t, flags=re.I)
    t = re.sub(r"\s+\(touring\)$", "", t, flags=re.I)
    t = re.sub(r",\s*\d{1,2}(?::\d\d)?\s*[ap]?m?\s*[-–]\s*\d{1,2}(?::\d\d)?\s*[ap]?m?\b.*", "", t, flags=re.I)
    t = re.sub(r"\s+at\s+[^,]+$", "", t, flags=re.I)
    t = re.sub(r"\s+presented\s+by\b.*$", "", t, flags=re.I)
    t = re.sub(r"\s+hosted\s+by\b.*$", "", t, flags=re.I)
    key = title_key(t)
    if ":" in t:
        head = title_key(t.split(":", 1)[0])
        if len(head) >= 10 and head not in {"notes on view"}:
            return head
    return key


TITLE_STOPWORDS = set(
    "the a an of and with in at to for on by presents featuring feat".split())
TITLE_SERIES_GENERIC = set(
    "north carolina symphony music concert series band orchestra ensemble choir chorus "
    "performing arts center theatre theater museum gallery park library school church "
    "community festival fest fair market parade show live night day weekend annual free "
    "family kids children storytime story time event events program class workshop camp "
    "party special edition valentine halloween christmas holiday encore touring anniversary "
    "raleigh durham cary apex holly springs chapel hill wake forest garner morrisville "
    "fuquay varina pittsboro hillsborough clayton smithfield angier lillington sanford "
    "southern pines spring lake burlington youngsville wendell rolesville knightdale new".split())


def _title_tokens(title):
    t = clean_title(title)
    t = re.sub(r"^.+?\s+presents\s*:?\s*", "", t, flags=re.I)
    t = t.lower()
    t = re.sub(r"\bn\.?c\.?\b", "north carolina", t)
    t = t.replace("&", " and ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return {tok for tok in t.split() if tok and tok not in TITLE_STOPWORDS and tok not in TITLE_SERIES_GENERIC}


def titles_similar(a, b):
    ta, tb = base_title(a), base_title(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    short, long = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(short) >= 8 and short in long:
        extra = long.replace(short, " ", 1).split()
        if all(tok in TITLE_MATCH_IGNORE or re.fullmatch(r"\d{4}", tok) for tok in extra):
            return True
    sa, sb = _title_tokens(a), _title_tokens(b)
    if not sa or not sb:
        return False
    shared = sa & sb
    if len(shared) >= 2:
        jaccard = len(shared) / len(sa | sb)
        if jaccard >= 0.6:
            return True
    return False


def _town_pattern(town):
    return re.compile(r"(?<![a-z0-9])" + re.escape(town) + r"(?![a-z0-9])")


def _find_town(text, prefer_last=False):
    hay = ADDRESS_RE.sub(" ", norm(text))
    best = None
    for alias, canonical in TOWN_ALIASES.items():
        for m in _town_pattern(alias).finditer(hay):
            pos = m.start()
            if best is None:
                best = (pos, alias, canonical)
            elif prefer_last and pos >= best[0]:
                best = (pos, alias, canonical)
            elif not prefer_last and (pos < best[0] or (pos == best[0] and len(alias) > len(best[1]))):
                best = (pos, alias, canonical)
    return best[2] if best else ""


def detect_city(event_or_text):
    """Best-effort town detection. Accepts an event dict or a plain string.

    Order: explicit city -> venue last comma segment -> known venue -> title ->
    description. Street addresses are stripped first so 'Hillsborough St'
    never becomes Hillsborough.
    """
    if isinstance(event_or_text, dict):
        e = event_or_text
        explicit = norm(e.get("city"))
        if explicit in COUNTY_NAMES:
            explicit = ""
        if explicit in TOWN_ALIASES:
            return TOWN_ALIASES[explicit]
        venue = e.get("venue") or ""
        title = e.get("title") or ""
        desc = e.get("description") or ""
    else:
        venue = title = str(event_or_text or "")
        desc = ""

    venue_clean = ADDRESS_RE.sub(" ", norm(venue))
    for part in reversed([p.strip() for p in venue_clean.split(",") if p.strip()]):
        if part in TOWN_ALIASES:
            return TOWN_ALIASES[part]
    for key, city in VENUE_CITY.items():
        if key in venue_clean or key in norm(title):
            return city
    for part in reversed([p.strip() for p in venue_clean.split(",") if p.strip()]):
        found = _find_town(part, prefer_last=True)
        if found:
            return found
    found = _find_town(title, prefer_last=True)
    if found:
        return found
    if desc:
        # Only trust a description when it explicitly says "in <Town>".
        for alias, canonical in TOWN_ALIASES.items():
            if re.search(r"\b(?:in|at|to)\s+" + re.escape(alias) + r"(?![a-z0-9])", norm(desc)):
                return canonical
    return ""


def extract_ages(text):
    """Extract an explicit age label from source text; '' when not stated."""
    t = norm(text)
    if not t:
        return ""
    if re.search(r"\ball[- ]ages\b", t):
        return "All ages"
    m = re.search(r"\bages?\s*(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\b", t)
    if m:
        return f"{int(m.group(1))}-{int(m.group(2))}"
    m = re.search(r"\bages?\s*(\d{1,2})\s*\+", t)
    if m:
        return f"{int(m.group(1))}+"
    m = re.search(r"\b(\d{1,2})\s*\+\s*(?:years?|yrs?|age|ages)\b", t)
    if m:
        return f"{int(m.group(1))}+"
    m = re.fullmatch(r"(\d{1,2})\s*\+", t.strip())
    if m:
        return f"{int(m.group(1))}+"
    m = re.search(r"\b(?:recommended for|for)\s+(?:ages?\s*)?(\d{1,2})\s*\+", t)
    if m:
        return f"{int(m.group(1))}+"
    if re.search(r"\bpreschool(?:ers?)?\b", t):
        return "Preschool"
    if re.search(r"\btoddlers?\b", t):
        return "Toddlers"
    if re.search(r"\bteens?\b", t):
        return "Teens"
    if re.search(r"\b(?:for\s+kids|kids\s+of\s+all\s+ages|children'?s\b|kids['’](?=\s|$))", t):
        return "Kids"
    if re.search(r"\b(?:adults?\s+only|for\s+adults|adult\s+program)\b", t):
        return "Adults"
    return ""


def normalize_ages(raw):
    """Normalize a source-provided audience label without inventing one."""
    if not raw:
        return ""
    t = norm(raw)
    if "all ages" in t or ("kids" in t and "adults" in t):
        return "All ages"
    if "young children" in t or "school-age" in t or "school age" in t:
        return "Kids"
    if "preschool" in t:
        return "Preschool"
    if "toddler" in t:
        return "Toddlers"
    if "teen" in t:
        return "Teens"
    if "kid" in t or "children" in t or "youth" in t:
        return "Kids"
    if "adult" in t or "senior" in t:
        return "Adults"
    return extract_ages(raw)


def parse_cost_min(cost):
    """Return the lowest dollar amount mentioned, or None."""
    c = (cost or "").replace(",", "")
    amounts = [float(x) for x in re.findall(r"\$\s*(\d+(?:\.\d+)?)", c)]
    if amounts:
        return min(amounts)
    if re.search(r"\bfree\b", norm(c)):
        return 0.0
    return None


def is_unconditional_free(cost):
    c = norm(cost)
    if "free" not in c:
        return False
    if re.search(r"\$\s*(?!0+(?:\.0+)?\b)\d|\bfee\b|\bcharge\b|\bprice\b|\bpaid\b", c):
        return False
    if re.search(r"(members?|non-members?|infants?|babies|kids?|children|adults?|military|seniors?|lap|paying)\b[^.;:!?]*\bfree\b"
                 r"|\bfree\b[^.;:!?]*(under|members?|infants?|babies|lap|paying|with membership)", c):
        return False
    return True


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


def upcoming_weekend(today=None):
    """Return (fri, sun) for the current weekend on Fri/Sat/Sun, else the
    coming weekend."""
    today = today or today_et()
    if today.weekday() >= 4:
        fri = today - timedelta(days=today.weekday() - 4)
    else:
        fri = today + timedelta(days=4 - today.weekday())
    return fri, fri + timedelta(days=2)


def parse_ical(text):
    """Parse a minimal iCalendar feed into a list of VEVENT dicts."""
    events = []
    current = None
    last_key = None
    for raw in (text or "").splitlines():
        line = raw.rstrip("\r")
        if line.startswith((" ", "\t")) and current is not None and last_key:
            prev = current[last_key]
            cont = line[1:]
            if prev and not prev.endswith((" ", "\t")) and cont and not cont.startswith((" ", "\t")):
                prev += " "
            current[last_key] = prev + cont
            continue
        if line == "BEGIN:VEVENT":
            current = {}
            last_key = None
            continue
        if line == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
            last_key = None
            continue
        if current is None or ":" not in line:
            continue
        key_part, value = line.split(":", 1)
        key = key_part.split(";", 1)[0].upper()
        current[key] = value
        last_key = key
    for ev in events:
        for k in ("SUMMARY", "DESCRIPTION", "LOCATION", "URL", "CATEGORIES"):
            if k in ev:
                v = ev[k]
                v = v.replace("\\n", "\n").replace("\\N", "\n")
                v = v.replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
                ev[k] = v
    return events


def parse_ical_dt(value):
    """Parse an iCalendar DTSTART/DTEND value into (date, time_str)."""
    if not value:
        return None, ""
    v = value.strip()
    if re.fullmatch(r"\d{8}", v):
        try:
            d = datetime.strptime(v, "%Y%m%d").date()
            return d, "All day"
        except ValueError:
            return None, ""
    m = re.fullmatch(r"(\d{8})T(\d{2})(\d{2})(\d{2})?(Z?)", v)
    if not m:
        return None, ""
    try:
        dt = datetime.strptime(m.group(1) + m.group(2) + m.group(3), "%Y%m%d%H%M")
    except ValueError:
        return None, ""
    if m.group(5) == "Z":
        dt = dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(ET)
    return dt.date(), dt.strftime("%I:%M %p").lstrip("0")
