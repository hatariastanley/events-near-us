#!/usr/bin/env python3
"""Deterministic curator: data/raw_events.json -> data/events.json.

Pipeline:
1. Normalize + filter raw listings (drop non-events, adult-only, senior
   programming, adult fitness, business hours, parent workshops, etc.).
2. Dedupe cross-source and differently titled copies of the same show.
3. Merge hand-verified data/curated_events.json when present (curated values
   win; past dates expire; missing file is tolerated).
4. Score family fit (rubric in docs/brainstorms), specialness, popularity,
   listing quality, and editor picks into rank_score (0-100, THE sort key).
5. Write data/events.json with the shared contract fields.

Usage:  python scripts/curate.py
"""

import argparse
import json
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

if __package__:
    from .clean_listings import clean_listings
    from .enrich import ENRICH_CAP, enrich_events
    from .event_utils import (
        COUNTY_NAMES, ET, TOWN_ALIASES, VENUE_CITY, base_title, clean_description,
        clean_text, clean_title, clean_venue, detect_city, distance_from_home,
        extract_ages, is_good_image_url, is_unconditional_free, norm, normalize_ages,
        parse_cost_min, resolve_dates, title_key, titles_similar, today_et,
    )
else:
    from clean_listings import clean_listings
    from enrich import ENRICH_CAP, enrich_events
    from event_utils import (
        COUNTY_NAMES, ET, TOWN_ALIASES, VENUE_CITY, base_title, clean_description,
        clean_text, clean_title, clean_venue, detect_city, distance_from_home,
        extract_ages, is_good_image_url, is_unconditional_free, norm, normalize_ages,
        parse_cost_min, resolve_dates, title_key, titles_similar, today_et,
    )

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw_events.json"
OUT = ROOT / "data" / "events.json"
CURATED = ROOT / "data" / "curated_events.json"
CURATED_DIR = ROOT / "data" / "curated"
ENRICH_CACHE = ROOT / "data" / "enrich_cache.json"

CORE_TOWNS = {"Holly Springs", "Apex", "Cary", "Fuquay-Varina", "Morrisville", "New Hill"}
NEAR_TOWNS = {"Raleigh", "Durham", "Wake Forest", "Knightdale", "Garner"}
FAR_TOWNS = {"Chapel Hill", "Carrboro", "Hillsborough", "Pittsboro", "Clayton",
             "Sanford", "Wendell", "Rolesville", "Youngsville", "Southern Pines",
             "Lillington", "Burlington", "Spring Lake", "Smithfield", "Angier"}

# ============================================================================
# Ranking constants — readable, named, and easy to tune.
# ============================================================================

# Family-fit rubric from docs/brainstorms (sums to 100).
FAMILY_KID_WEIGHT = 35
FAMILY_WHOLE_WEIGHT = 20
FAMILY_COST_WEIGHT = 15
FAMILY_EASE_WEIGHT = 15
FAMILY_PROXIMITY_WEIGHT = 15

# rank_score = weighted blend + editor bonus - penalties (clamped 0-100).
RANK_FAMILY_WEIGHT = 0.45
RANK_SPECIAL_WEIGHT = 0.20
RANK_POPULARITY_WEIGHT = 0.15
RANK_QUALITY_WEIGHT = 0.10
RANK_EDITOR_BONUS = 10

PENALTY_ENROLLMENT = 8
PENALTY_ADULT_LEAN = 12
PENALTY_SCARY = 10
PENALTY_NO_DATE = 8
PENALTY_WEEKDAY = 4
PENALTY_THIN_COMMUNITY = 3
PENALTY_DINING_PROMO = 15
PENALTY_ADULT_TOUR = 10
PENALTY_CLASSICAL = 8
PENALTY_ADULT_WORKSHOP = 8
PENALTY_ADULT_MUSIC = 16
PENALTY_ARENA_CONCERT = 12
PENALTY_ROUTINE = 12
PENALTY_DISTANCE_BAND = 12
PENALTY_GENERAL_CONCERT = 20
LARGE_CONCERT_VENUES = (
    "lenovo center", "pnc arena", "red hat amphitheater", "koka booth amphitheatre",
    "walnut creek amphitheatre", "coastal credit union music park",
)

MIN_RANK_SCORE = 30
MAX_EVENTS = 520

# Selection by value: routine programmes get one row per weekend, below
# specials, and never fill a weekend beyond the routine cap.
MAX_ROUTINE_PER_WEEKEND = 5
MAX_ROUTINE_SHARE_OF_QUOTA = 0.25
MAX_SPORTS_PER_WEEKEND = 2
RANK_NEAR_HOME_LIFT = 4
RANK_MID_HOME_LIFT = 2
RANK_OFFICIAL_LINK_BONUS = 3
PENALTY_AGGREGATOR_LINK = 6
PENALTY_TODDLER_ONLY = 14
ROUTINE_WEEKEND_DAY_ORDER = {"sat": 0, "sun": 1, "fri": 2}
# Ranking quality guards: a row without copy or a confirmed clock time cannot
# outrank a complete row in the same weekend (so never reaches the top five).
PENALTY_NO_DESCRIPTION = 15
PENALTY_NO_CONFIRMED_TIME = 12
CONFIRMED_CLOCK_RE = re.compile(r"^\d{1,2}:\d{2}\s*[AP]M$")

CATEGORY_KID_BASE = {
    "storytime": 22, "play": 20, "museums": 18, "festivals": 18,
    "nature": 16, "shows": 14, "arts": 14, "sports": 12,
    "food": 10, "community": 8,
}
CATEGORY_WHOLE_BASE = {
    "festivals": 8, "museums": 7, "nature": 7, "shows": 7,
    "arts": 6, "sports": 6, "food": 6, "play": 5,
    "storytime": 4, "community": 4,
}

# ============================================================================
# Exclusion rules — drop non-events and clearly adult listings.
# ============================================================================

ADULT_AGE_RE = re.compile(
    r"(?<![\w$.])(?:18|21)\s*\+|\bages?\s*(?:18|21)\b|"
    r"\b(?:18|21)\s*(?:and|or)\s*(?:over|up|older)\b|"
    r"\badults?\s+only\b|\bfor\s+adults\b|\bmature\s+audiences?\b|\br-rated\b|"
    r"\bpg-?13\b|,\s*r\b(?=\s+[a-z])")
SENIOR_RE = re.compile(
    r"\bsenior(?:s|\s+programming)?\b|\b55\s*\+|\b65\s*\+|\b50\s*\+|\bover\s+50\b|\bages?\s+50\b|\baarp\b|"
    r"\bolder\s+adults?\b|\bmah\s*jongg?\b|\bmahjong\b|\bchair[- ](?:yoga|based)\b|"
    r"\bmilestone\s+moves\b|\baging\s+in\s+place\b")
FITNESS_RE = re.compile(
    r"\b(?:bootcamp|power\s+circuit|circuit\s+training|hiit|zumba|"
    r"yoga\s+with\s+weights|yoga|tai\s+chi|stretch\s+and\s+refresh|dancefit|"
    r"sculpt|sound\s+bath|breathwork|meditation|forest\s+bathing|"
    r"women\+?\s+disc\s+golf|disc\s+golf\s+(?:clinic|meetup)|"
    r"fido\s+foundations|dog\s+obedience|learn\s+to\s+fix\s+your\s+bike|wellness)\b")
ALCOHOL_RE = re.compile(
    r"\b(?:bar|brewery|brewing|brewpub|winery|wine\s+tasting|beer\s+tasting|"
    r"cocktail|happy\s+hour|nightclub|nightlife|pub\s+crawl|wine\s+pairing|"
    r"spirits|sommelier|wine\s*&\s*design|sip\s*n['’]?\s*stroll|pints|"
    r"glass\s+jug|tap\s+room|mocktail|tipsy|craft\s+(?:beverages?|beer|cocktails?)|"
    r"neptunes\s+parlour|killjoy|martini|lincoln\s+theatre|slims|pour\s+house|"
    r"trophy\s+brewing|raleigh\s+brewing|crank\s+arm|boxcar|motorco|cat'?s\s+cradle|"
    r"local\s+506|the\s+cave|nightlight|wicked\s+witch|ruby\s+deluxe|"
    r"berkeley\s+cafe|irregardless|the\s+station|fullsteam|ponysaurus|"
    r"tin\s+roof|peak\s+of\s+the\s+vine|abbey\s+road|kings\s+(?:raleigh|nightclub)|tavern|grill\b|"
    r"durham\s+distillery|the\s+haymaker|circa\s+1888|house\s+of\s+hops)\b")
ADULT_SHOW_RE = re.compile(
    r"\b(?:drag\s+(?:brunch|show)|burlesque|cabaret|adult\s+comedy|"
    r"comedy\s+club|raleigh\s+improv|improv|stand[- ]?up|emo\s+night|"
    r"gun\s*&\s*knife|gun\s+show|comedian|emo\s+nite|"
    r"jonathan\s+van\s+ness|tig\s+notaro|deon\s+cole|jay\s+leno|red\s+grant|"
    r"drag\s+queen|paint\s+and\s+sip|sip\s+and\s+paint|ruth\s+bader\s+ginsburg|"
    r"all\s+things\s+equal)\b")
ADULT_LEAN_RE = re.compile(
    r"\b(?:comedy|trivia|bingo|open\s+mic|\bdj\b|lindy|disco|poker|"
    r"book\s+club|book\s+discussion|date\s+night|girls\s+night|ladies\s+night|"
    r"men['’]?s\s+night|adult\s+night|adult\s+program|adult\s+class|"
    r"adult\s+workshop|adult\s+book|adult\s+movie|wine|beer|brew|tasting|"
    r"cocktail|late\s+night|dance\s+party)\b")
ADULT_MUSIC_RE = re.compile(
    r"\b(?:roots\s+rock|bluegrass|singer[- ]songwriter|listening\s+room|"
    r"acoustic\s+(?:duo|trio|band|performance|concert)|americana|"
    r"folk\s+(?:music|band|concert)|blues\s+(?:band|music|concert)|"
    r"jazz\s+(?:band|music|concert|quartet|trio)|indie\s+rock|"
    r"rock\s+band|tribute\s+band|country\s+music|hip[- ]hop|rap\s+artist|"
    r"punk\s+band|metal\s+band|dj\s+set|songwriter|piedmont\s+blues|"
    r"chamber\s+music|string\s+quartet|piano\s+trio|recital)\b")
NOT_EVENT_RE = re.compile(
    r"\bis\s+open\b|\bnow\s+open\b|\bopen\s+(?:christmas|new\s+year|holiday|today|tomorrow|late|early)\b|"
    r"\bholiday\s+hours\b|\bstore\s+hours\b|\boffice\s+closed\b|\bclosed\b|\bclosure\b|"
    r"\bcanceled\b|\bcancelled\b|\bno\s+classes\b|\bno\s+school\b|"
    r"\bbirthday\s+party\b|\bprivate\s+event\b|\brentals?\b|\bhost\s+your\s+event\b|"
    r"\bevents\s+next\s+weekend\b|\bsee\s+listing\b|\bview\s+all\s+events\b|"
    r"\bmember\s+exclusive\b|\bmembers\s+only\b|\bsummer\s+camp\b|"
    r"\b(?:school'?s?\s+out|teacher\s+workday|track[- ]?out|winter|spring|fall|holiday|day)\s+camp\b|\bcamp\b|"
    r"\bcamp\s+day\b|\bchild\s*care\b|\bparents?'?\s+(?:night|day)\s+out\b|\bkids?\s+night\s+out\b|\bno\s+school\s+hangout\b|"
    r"\bschool\s+open\s+house\b|\breal\s+estate\s+open\s+house\b|"
    r"\bholiday\s*\(observed\)|\bholiday\s+observed\b|\bchristmas\s+holiday\b|"
    r"\bnew\s+year'?s?\s+day\s+holiday\b|\bgarbage\b|\brecycling\b|"
    r"\byard\s+waste\b|\btrash\b|\btown\s+holiday\b|"
    r"\bprogram(?:ming)?\s+break\b|\bmuseum\s+admission\b|"
    r"\bncma\s+to\s+go\b|\bart\s+kits?\b|"
    r"\b(?:holiday|winter|spring|summer|school)\s+(?:break|closure|closing)\b|"
    r"\bsolid\s+waste\b|\bschedule\s+delayed\b|\bcollection\s+delayed\b|"
    r"\bclosing\s+at\b|\bclosing\s+early\b|\bclosed\s+through\b|"
    r"^(?:new\s+year'?s?\s+day|martin\s+luther\s+king,?\s+jr\.?\s+birthday|"
    r"christmas\s+day|thanksgiving\s+day|independence\s+day|memorial\s+day|"
    r"labor\s+day|veterans\s+day|good\s+friday)$")
HARD_EXCLUDE_RE = re.compile(
    r"\b(?:wedding\s+show|bridal\s+show|wedding\s+expo|bridal\s+expo|"
    r"home\s+show|women['’]?s\s+expo|health\s+expo|vaping|puberty|guy\s+talk|"
    r"parenting|parent\s+workshop|caregiver|dementia|alzheimer|memory\s+community|memory\s+care|grief|"
    r"support\s+group|blood\s+drive|vaccine|flu\s+shot|health\s+screening|"
    r"medicare|social\s+security|\btax(?:es)?\b|job\s+fair|career\s+fair|"
    r"networking|chamber\s+of\s+commerce|rotary\s+club|board\s+meeting|"
    r"council\s+meeting|commission\s+meeting|committee\s+meeting|"
    r"public\s+hearing|zoning|town\s+council|planning\s+commission|"
    r"advisory\s+board|advisory\s+committee|land\s+use|quorum|"
    r"annual\s+meeting|budget\s+hearing|"
    r"lecture|seminar|symposium|colloquium|dissertation|thesis\s+defense|"
    r"faculty\s+meeting|department\s+meeting|research\s+presentation|"
    r"journal\s+club|graduate\s+seminar|alumni|fraternity|sorority|"
    r"student\s+government|provost|dean['’]?s|tenure|"
    r"commencement\s+committee|curriculum\s+committee|"
    r"science\s+cafe|campus\s+collaborations|partnerships|educator|"
    r"adult\s+programming|workday|"
    r"knitted\s+knockers|donation\s+drive|fundraiser|"
    r"benefit\s+dinner|gala|auction|worship|church\s+service|sunday\s+service|"
    r"bible\s+study|prayer|\bmass\b|virtual|online|zoom|webinar|livestream|"
    r"english\s+conversation|advanced\s+english|conversation\s+and\s+culture|"
    r"blood\s+on\s+the\s+clock\s+tower|perfume\s+blending|ikebana|"
    r"christmas\s+day\s+dinner|holiday\s+dinner|easter\s+brunch|"
    r"thanksgiving\s+dinner|new\s+year['’]?s?\s+eve\s+dinner|"
    r"genealogical|historical\s+society|\bmeeting\b|valentine['’]?s?\s+dinner|"
    r"(?:tree\s+pruning|pruning|gardening|landscaping|composting|beekeeping)\s+workshop)\b")
LOW_VALUE_RE = re.compile(
    r"\b(?:clinics?|consignment(?:\s+sale)?|members?\s+(?:meetup|meeting|mixer|social|preview)|"
    r"trading[- ]cards?|tcg|sports\s+cards?|card\s+show|"
    r"(?:boat|deer|hunting|fishing|sportsman|outdoor|rv|trailer)\s+(?:show|expo|exposition)|deer\s+classic|undie\s+run|"
    r"(?:teen|adult|youth|horror|anime|gaming)\s+con(?:vention)?|"
    r"registration\s+(?:is\s+)?(?:now\s+)?(?:open|opens|closes|deadline|begins)|"
    r"register\s+(?:now|today|by)|sign[- ]?ups?\s+open|"
    r"bocc|board\s+of\s+county\s+commissioners|strategic\s+plan(?:\s+engagement)?|"
    r"engagement\s+session|input\s+session|listening\s+session|\bretreat\b|"
    r"rabies|vaccination|"
    r"panel\s+discussion|fireside\s+chat|author\s+talk|book\s+talk|"
    r"member\s+preview|members?\s+only|"
    r"day\s+schedule|holiday\s+schedule|hours\s+schedule)\b")
KID_SIGNAL_RE = re.compile(
    r"\b(?:family|kids?|child|children|youth|toddler|preschool|all\s+ages|"
    r"young\s+children|school[- ]age)\b")
ADULT_AUDIENCE_RE = re.compile(
    r"\b(?:adults?\s+only|for\s+adults|adult\s+(?:program|programs|class|classes|"
    r"workshop|workshops|crafts?|audience|social|education)|grown[- ]?ups?|"
    r"memory\s+community|memory\s+care)\b")
AGE_RANGE_RE = re.compile(r"\bages?\s*(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\b", re.I)
AGE_PLUS_RE = re.compile(
    r"\b(?:ages?|recommended\s+for\s+ages?|for\s+ages?)\s*(\d{1,2})\s*"
    r"(?:\+|and\s+(?:up|older)|or\s+(?:older|more)|plus)\b", re.I)
AGE_PLUS_YEARS_RE = re.compile(r"\b(\d{1,2})\s*\+\s*(?:years?|yrs?|age|ages)\b", re.I)
MIN_AGE_RE = re.compile(r"\b(?:minimum\s+age|must\s+be)\s*(\d{1,2})\b", re.I)
GRADE_RANGE_RE = re.compile(r"\bgrades?\s*([kK]|\d{1,2})\s*(?:-|–|to)\s*(?:[kK]|\d{1,2})\b", re.I)


BOILERPLATE_DESC_RE = re.compile(
    r"^(?:all guests|tickets?\b|no re-entry|doors open|all sales final|"
    r"must be \d+|age \d+ and older|everyone (?:must|needs)|children under \d+|"
    r"all attendees|please note:? tickets?\b)")
LEADING_PRICE_RE = re.compile(
    r"^(?:\s*\$\s*\d+(?:\.\d+)?(?:\s*(?:members?|students?|seniors?|children?|child|"
    r"adult|military|non-?members?|general admission|fellow-level members and above))?)+",
    re.I)


PROMO_SENTENCE_RE = re.compile(
    r"\b(?:tickets?\s+(?:are\s+)?on\s+sale|buy\s+tickets?|get\s+tickets?|"
    r"don['’]?t\s+miss|limited\s+time|act\s+now|hurry|book\s+now|"
    r"reserve\s+your|grab\s+your|tickets?\s+available)\b", re.I)
DATE_RESTATE_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday),?\s+"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2},?\s+\d{4}", re.I)


def _drop_boilerplate_sentences(text, title="", venue=""):
    parts = re.split(r"(?<=[.!?])\s+", text)
    kept = []
    title_tokens = {t for t in re.findall(r"[a-z0-9]+", norm(title)) if len(t) > 3}
    venue_tokens = {t for t in re.findall(r"[a-z0-9]+", norm(venue)) if len(t) > 3}
    for sentence in parts:
        s = sentence.strip()
        if not s:
            continue
        ns = norm(s)
        if PROMO_SENTENCE_RE.search(ns):
            continue
        if DATE_RESTATE_RE.search(ns) and (
                "live at" in ns or " at " in ns or " in " in ns):
            toks = set(re.findall(r"[a-z0-9]+", ns))
            if (title_tokens and len(toks & title_tokens) >= 2) or (
                    venue_tokens and len(toks & venue_tokens) >= 2):
                continue
        if re.search(r"\blive at\b", ns) and DATE_RESTATE_RE.search(ns):
            continue
        kept.append(s)
    return " ".join(kept).strip()


def clean_event_description(value, title="", venue=""):
    raw_text = clean_text(value)
    if "add to calendar" in norm(raw_text) and len(raw_text) < 220:
        return ""
    title_text = clean_title(title) if title else ""
    if title_text and len(title_text) >= 8 and norm(raw_text).startswith(norm(title_text)):
        raw_text = raw_text[len(title_text):].lstrip(" -–:.,")
    raw_text = re.sub(r"(\d)\s+(st|nd|rd|th)\b", r"\1\2", raw_text)
    raw_text = re.sub(r"\bwww\.\s+", "www.", raw_text)
    d = clean_description(raw_text)
    if not d:
        return ""
    d = LEADING_PRICE_RE.sub("", d).strip()
    d = re.sub(r"\s*(?:Share:|Add to Google Calendar)\s*$", "", d, flags=re.I).strip()
    d = re.sub(r"\s*Photo:\s*[^.]{1,80}$", "", d, flags=re.I).strip()
    d = re.sub(r"\s*Want to be part of .*?Sign up to volunteer!.*$", "", d, flags=re.I).strip()
    d = _drop_boilerplate_sentences(d, title, venue)
    d = re.sub(r"\s*(?:Add to calendar|Google Calendar|i Calendar|Outlook 365|Outlook Live).*$", "", d, flags=re.I).strip()
    if venue:
        d = re.sub(r"\s+" + re.escape(venue) + r"\s*$", "", d, flags=re.I).strip()
    d = re.sub(r"^[@•·\-–—:\s]+", "", d)
    d = re.sub(r"\s+", " ", d).strip()
    if norm(d) in {norm(title), norm(venue)}:
        return ""
    if re.match(
            r"^(?:january|february|march|april|may|june|july|august|september|october|november|december)"
            r"\s+location\s*:|^(?:location|date|time|address|venue)\s*:", norm(d)):
        return ""
    if len(d) < 20:
        return ""
    if len(d) < 180 and BOILERPLATE_DESC_RE.search(norm(d)):
        return ""
    return d


def min_age_from_text(text):
    """Return the minimum stated age (or grade-equivalent age), else None."""
    if not text:
        return None
    m = AGE_RANGE_RE.search(text)
    if m:
        return int(m.group(1))
    m = AGE_PLUS_RE.search(text)
    if m:
        return int(m.group(1))
    m = AGE_PLUS_YEARS_RE.search(text)
    if m:
        return int(m.group(1))
    m = MIN_AGE_RE.search(text)
    if m:
        return int(m.group(1))
    m = GRADE_RANGE_RE.search(text)
    if m:
        first = m.group(1)
        if first.lower() == "k":
            return 5
        return int(first) + 5
    return None


def exclusion_reason(e):
    """Return a short reason when a listing is not a family outing, else None."""
    title = norm(e.get("title"))
    venue = norm(e.get("venue"))
    tags = " ".join(norm(t) for t in e.get("tags", []))
    cost = norm(e.get("cost"))
    desc = norm(e.get("description"))
    title_tags = " ".join([title, tags])
    all_text = " ".join([title, venue, tags, cost, desc])
    # Aggregators tag every listing "family"; only the title is reliable
    # evidence that a listing is actually aimed at kids.
    kid_signal = bool(KID_SIGNAL_RE.search(title))

    if len(title) < 5:
        return "too short"
    if LOW_VALUE_RE.search(title):
        return "low-value filler"
    if re.search(r"\b(?:trading\s+cards?|tcg|sports\s+cards?)\b", desc) and not kid_signal:
        return "trading-card listing"
    if ADULT_AGE_RE.search(all_text):
        return "adult age gate"
    ages = normalize_ages(e.get("ages", ""))
    if ages == "Adults" or ADULT_AUDIENCE_RE.search(title + " " + desc):
        return "adult audience"
    toddler_age = ages == "Toddlers" or (
        re.fullmatch(r"\d+\s*-\s*\d+", ages or "") and int(ages.split("-")[1]) < 4)
    if toddler_age:
        if re.search(r"\b(?:toddler|baby|babies|lapsit|lap\s+sit|story\s?time|storytime|playgroup|wee\s+ones|waddler|infant)\b", title) or not KID_SIGNAL_RE.search(title + " " + desc):
            return "toddler-only"
    min_age = min_age_from_text(" ".join([title, desc, cost, norm(e.get("cost_condition", "")), ages]))
    if min_age is not None and min_age > 10:
        return "min age over 10"
    if SENIOR_RE.search(title_tags) or "senior programming" in tags:
        return "senior programming"
    if "fitness calendar" in tags:
        return "adult fitness calendar"
    if FITNESS_RE.search(title_tags) and not kid_signal:
        return "adult fitness"
    if ALCOHOL_RE.search(title_tags + " " + venue) and not kid_signal:
        return "alcohol/nightlife"
    if re.search(r"\bdance\s+party\b", title) and not kid_signal:
        return "adult nightlife"
    start_key = time_key(e.get("start", ""))
    end_key = time_key(e.get("end", ""))
    start_is_time = bool(re.fullmatch(r"\d{2}:\d{2}", start_key))
    end_is_time = bool(re.fullmatch(r"\d{2}:\d{2}", end_key))
    all_day = is_all_day_span(e.get("start", ""), e.get("end", ""))
    if not kid_signal and not all_day and start_is_time and start_key >= "21:00":
        return "late-night adult event"
    if not kid_signal and not all_day and start_is_time and end_is_time and end_key < start_key:
        return "late-night adult event"
    if ADULT_SHOW_RE.search(title_tags + " " + desc) and not kid_signal:
        return "adult show"
    if "imax feature" in tags:
        return "adult film"
    if ADULT_MUSIC_RE.search(title + " " + desc) and not kid_signal:
        return "adult music"
    if NOT_EVENT_RE.search(title):
        return "not an event"
    dist = distance_from_home(e.get("city", ""))
    if dist is not None and dist > 45 and not e.get("editor_pick"):
        return "too far"
    if HARD_EXCLUDE_RE.search(title_tags):
        return "adult/business listing"
    if re.search(r"\bvolunteer\b", title_tags) and not kid_signal:
        return "volunteer listing"
    if re.search(r"\b(?:summit|expo)\b", title_tags) and not kid_signal:
        return "professional expo/summit"
    if "adult programs" in tags and not kid_signal:
        return "adult program"
    if "adults" in tags and not kid_signal:
        return "adults-only audience"
    if re.search(r"\badults?\b", title) and not kid_signal and not re.search(r"\badult\s+supervision\b", title):
        return "adult audience"
    if re.search(r"\b(?:teens?|teenagers?)\b", title_tags) and not kid_signal:
        return "teen-only audience"
    if re.search(r"\b(?:book\s+club|book\s+discussion|trivia|bingo|open\s+mic)\b", title_tags) and not kid_signal:
        return "adult-leaning program"
    if re.search(r"\b(?:comedy|wine|beer|brew|tasting|cocktail)\b", title_tags) and not kid_signal:
        return "adult-leaning"
    if re.search(r"\b(?:christmas\s+day\s+dinner|holiday\s+dinner|easter\s+brunch)\b", title) and not re.search(r"\bfree\b|\bcommunity\b|\bkids?\b|\bfamily\b", all_text):
        return "restaurant/hotel dining promo"
    return None


# ============================================================================
# Keyword maps
# ============================================================================

KID_KEYWORDS = {
    "family": 4, "kid": 10, "kids": 10, "kidz": 10, "children": 10, "children's": 10,
    "storytime": 18, "story time": 18, "storywalk": 14, "story walk": 14,
    "pumpkin": 8, "halloween": 6, "trick-or-treat": 14, "trunk-or-treat": 14,
    "train": 8, "farm": 8, "animal": 7, "animals": 7, "corn maze": 10,
    "festival": 3, "museum": 6, "movie": 4, "dance": 4, "craft": 6, "crafts": 6,
    "scarecrow": 8, "toddler": 12, "toddlers": 12, "preschool": 12, "baby": 10,
    "sensory": 12, "lego": 10, "puppet": 10, "young children": 15,
    "all ages": 10, "family-friendly": 8, "market": 1, "farmers market": 8,
    "fair": 3, "maze": 4, "skate": 3, "skating": 3, "playground": 10,
    "santa": 10, "easter": 7, "egg hunt": 15, "holiday": 4, "christmas": 5,
    "tree lighting": 8, "parade": 8, "fireworks": 8, "picnic": 5, "nature": 2,
    "hike": 1, "zoo": 14, "aquarium": 14, "planetarium": 14, "science": 7,
    "dinosaur": 10, "play": 6, "open gym": 10, "gymnastics": 8, "story": 4,
    "reading": 4, "book": 2, "art": 4, "music": 4, "concert": 3, "theater": 4,
    "theatre": 4, "magic": 6, "robot": 8, "robotics": 8, "dungeons": 6,
    "puzzle": 6, "scavenger hunt": 8, "bird": 4, "butterfly": 8, "reptile": 8,
    "lobster": 6, "ocean": 4, "space": 6, "stars": 4, "astronomy": 6,
    "new year": 6, "kwanzaa": 6, "hanukkah": 6, "diwali": 6, "valentine": 4,
}
FAMILY_KEYWORDS = {
    "family": 5, "all ages": 5, "kids": 4, "children": 4, "parents": 3,
    "grandparents": 3, "stroller": 3, "picnic": 2, "outdoor": 2, "indoor": 2,
    "free": 3, "hands-on": 4, "interactive": 3, "live music": 2, "story": 2,
    "craft": 2, "play": 2, "explore": 2, "discover": 2, "learn": 1,
    "create": 2, "build": 2, "celebrate": 2, "tradition": 2, "community": 2,
}
MARQUEE_KEYWORDS = {
    "festival": 10, "parade": 10, "fireworks": 10, "nutcracker": 8,
    "holiday": 5, "christmas": 5, "new year": 8, "lantern": 8, "fair": 6,
    "carnival": 6, "symphony": 6, "ballet": 6, "musical": 6,
    "championship": 8, "tournament": 6, "art walk": 6, "tree lighting": 8,
    "winterfest": 8, "spring fest": 8, "cherry blossom": 8, "dragon boat": 8,
    "expo": 4, "concert": 4, "show": 3, "movie": 3, "storytime": 2,
    "farmers market": 2, "state fair": 10, "college cup": 10, "ncaa": 8,
    "hurricanes": 8, "durham bulls": 8, "astronomy days": 8,
    "first day hike": 8, "polar express": 8, "holiday express": 8,
    "winterfaire": 8, "candlelight": 6, "light show": 6, "block party": 6,
}
POPULAR_KEYWORDS = {
    "chinese lantern": 16, "lantern festival": 16, "lantern walk": 10,
    "hurricanes": 16, "durham bulls": 14, "college cup": 14, "ncaa": 12,
    "championship": 12, "parade": 14, "winterfaire": 14, "holiday express": 14,
    "nutcracker": 14, "fireworks": 14, "festival": 12, "tree lighting": 12,
    "holiday pops": 12, "symphony": 10, "ballet": 10, "light show": 10,
    "candlelight tour": 10, "art walk": 10, "holiday market": 10,
    "block party": 10, "winterfest": 10, "expo": 10, "concert": 8,
    "musical": 8, "cinderella": 8, "farmers market": 8, "craft market": 8,
    "caroling": 8, "fair": 8, "christmas": 6, "santa": 6, "lights": 6,
    "trolley": 6, "market": 5, "zoo": 8, "planetarium": 6, "museum": 6,
    "astronomy days": 10, "first day hike": 8, "mamma mia": 10,
    "finding nemo": 8, "charlotte's web": 8, "come from away": 8,
}
NICHE_RECURRING = {
    "storytime", "story time", "book club", "mahjong", "knitting",
    "playgroup", "baby time", "toddler time", "homework help",
    "english conversation", "open studio",
}
MAJOR_VENUES = {
    "lenovo center", "pnc arena", "dpac", "durham performing arts",
    "martin marietta", "meymandi", "fletcher opera", "raleigh memorial auditorium",
    "koka booth", "state fairgrounds", "dorton arena", "red hat amphitheater",
    "coastal credit union music park", "durham bulls athletic park", "dbap",
    "wakemed soccer park", "kenan memorial stadium", "carter-finley",
    "museum of art", "museum of natural sciences", "marbles kids museum",
    "pullen park", "dix park", "moore square", "downtown cary park",
    "morehead planetarium", "duke gardens", "museum of life and science", "nc zoo",
    "raleigh little theatre", "cary arts center", "the cary theater",
    "theatre raleigh", "fenton", "city plaza", "raleigh iron works",
    "durham central park", "mordecai historic park", "bond metro park",
    "halle cultural arts", "fuquay-varina arts center", "garner performing arts",
    "artspace", "historic oakwood", "hill ridge farms", "boyette family farms",
    "downtown raleigh", "downtown cary", "downtown durham", "downtown apex",
    "downtown holly springs", "carrboro town hall", "duke university chapel",
}
NOTABLE_VENUES = {
    "chapel hill public library", "durham county library", "nc state parks",
    "william b. umstead", "falls lake", "jordan lake", "raven rock",
    "eno river", "occneeechee", "harris lake", "haw river", "carvers creek",
    "weymouth woods", "singletary lake", "north regional library",
    "south regional library", "east regional library", "west regional library",
    "cary regional library", "morrisville community library",
    "wake forest community library", "fuquay-varina community library",
    "holly springs community library", "apex community library",
}

SCARY_KEYWORDS = {"haunt", "haunted", "fear", "panic", "terror", "scream", "horror"}
HOLIDAY_RE = re.compile(
    r"\b(?:christmas|holiday|santa|new\s+year|hanukkah|kwanzaa|diwali|"
    r"valentine|easter|halloween|thanksgiving|tree\s+lighting|lantern)\b")

# ============================================================================
# Copy / classification helpers
# ============================================================================

SOURCE_VENUE_INFO = {
    "marbles": {"venue": "Marbles Kids Museum", "city": "Raleigh", "indoor": True},
    "morehead": {"venue": "Morehead Planetarium & Science Center", "city": "Chapel Hill", "indoor": True},
    "dukegardens": {"venue": "Sarah P. Duke Gardens", "city": "Durham", "indoor": False},
    "ncartmuseum": {"venue": "North Carolina Museum of Art", "city": "Raleigh", "indoor": True},
    "naturalsciences": {"venue": "NC Museum of Natural Sciences", "city": "Raleigh", "indoor": True},
    "chapelhilllib": {"venue": "Chapel Hill Public Library", "city": "Chapel Hill", "indoor": True},
    "durhamlib": {"venue": "Durham County Library", "city": "Durham", "indoor": True},
    "dpac": {"venue": "DPAC", "city": "Durham", "indoor": True},
    "raleighlittletheatre": {"venue": "Raleigh Little Theatre", "city": "Raleigh", "indoor": True},
    "carypark": {"venue": "Downtown Cary Park", "city": "Cary", "indoor": False},
    "dixpark": {"venue": "Dix Park", "city": "Raleigh", "indoor": False},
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
CHURCH_RE = re.compile(r"\bchurch\b(?!\s*(rd|road|ave|st|blvd|dr|drive|lane|area)\b)")
ADDRESS_RE = re.compile(
    r"\b(?!\d{4}\s+\d)\d{1,6}\s+[\w.,#/'&-]+(?:\s+[\w.,#/'&-]+){0,5}\s+"
    r"(?:rd|road|ave|avenue|st|street|blvd|boulevard|dr|drive|ln|lane|"
    r"pkwy|parkway|ct|court|cir|circle|hwy|highway|way|ter|terrace|pl|place)\b\.?",
    re.I)
OUTDOOR_HINTS = (
    " park", "hike", "trail", "lake", " farm", "parade", "garden",
    "arboretum", "amphitheatre", "amphitheater", "outdoor",
    "storywalk", "farmers market", "trolley", "playground",
)
STRONG_OUTDOOR = (
    "farmers market", "parade", "hike", "storywalk", " trail",
    "amphitheatre", "amphitheater", "first walk", "state park",
)

EXTRA_TAG_RULES = [
    (r"story\s?time|storywalk|story walk|storytelling|tellebration", "storytime"),
    (r"planetarium|carolina skies|\bspace\b|\bstars\b|\bmars\b|black holes", "planetarium"),
    (r"\b3d\b|movie|film|cinema|in concert", "movies"),
    (r"music|concert|symphony|band|songwriters|orchestra|choir|\bjam\b", "music"),
    (r"nutcracker|ballet|musical|(?<!amphi)theatre|(?<!amphi)theater|mamma mia|giselle|dpac|performing arts", "theater"),
    (r"hurricanes|penguins|hockey|basketball|football|canes", "sports"),
    (r"hike|first walk|trail|storywalk|garden|arboretum|parade|market\b|farm\b", "outdoor"),
    (r"craft|crafts|paint|painting|pottery|sew|sewing|knit|knitting|diy|birdhouse|nail polish|\bart\b|arts center|exhibit|studio|gallery", "arts & crafts"),
    (r"animal|feeding|zoo|reptile|butterfly", "animals"),
    (r"\bmuseum\b", "museum"),
    (r"skate|skating", "skating"),
    (r"gym|gymnastics|workshop|camp\b|class\b", "class"),
]

CATEGORY_RULES = [
    ("storytime", r"story\s?time|storywalk|story walk|storytelling|tellebration|toddler time|preschool story|book babies|baby time"),
    ("festivals", r"\b(?:festivals?|fairs?|parades?|celebrations?|holiday markets?|tree lighting|lanterns?|fireworks|carnivals?|fests?|block part(?:y|ies)|winterfest|spring fest|fall fest|harvest|new year'?s? eve|new year|kwanzaa|diwali|hanukkah|christmas market)\b"),
    ("shows", r"\b(?:theat(?:er|re)s?|musicals?|concerts?|symphon(?:y|ies)|orchestras?|ballets?|dances?|movies?|films?|cinemas?|imax|magic shows?|puppets?|pops|live music|music|performances?|stages?|broadway|operas?|shows?)\b"),
    ("sports", r"\b(?:hockey|basketball|football|soccer|baseball|sports?|games?|skates?|skating|roller|gymnastics|clinics?|tournaments?|championships?|hurricanes|bulls|canes|play4kay|open gym)\b"),
    ("food", r"\b(?:food|farmers market|market|tasting|cooking|dinner|brunch|breakfast|lunch|pizza|ice cream|cupcake|chocolate|tea|coffee|bakery|bbq|barbecue|food truck|muffin)\b"),
    ("nature", r"\b(?:hike|hiking|trail|nature|farm|farms|garden|arboretum|animal|animals|wildlife|bird|birds|state park|lake|river|forest|outdoor|scavenger hunt|first day hike|first walk|earth)\b"),
    ("museums", r"\b(?:museum|planetarium|science center|observatory|exhibit|gallery|aquarium|zoo|science|astronomy|tours?)\b"),
    ("arts", r"\b(?:art|arts|artists?|craft|crafts|paint|painting|clay|pottery|sew|sewing|knit|knitting|diy|drawing|watercolor|studio|workshop|make|build|robotics)\b"),
    ("play", r"\b(?:play|playground|playdates?|open gym|lego|arcade|bounce|trampoline|kids|children|toddler|preschool|family fun|game|dungeons|d&d|puzzl(?:e|ing)|parents'? night out)\b"),
    ("community", r"\b(?:library|community|cultural|heritage|history|volunteer|civic|town|neighborhood|church|school|story|reading|book|celebration)\b"),
]
TAG_CATEGORY_ORDER = ["storytime", "shows", "sports", "museums", "festivals",
                      "arts", "play", "food", "nature", "community"]
CATEGORY_PATTERNS = dict(CATEGORY_RULES)
TITLE_CATEGORY_RULES = [
    ("storytime", r"story\s?time|storywalk|story walk|storytelling|tellebration|toddler time|preschool story|book babies|baby time"),
    ("festivals", r"\b(?:festivals?|fairs?|parades?|celebrations?|holiday markets?|tree lighting|lanterns?|fireworks|carnivals?|fests?|block part(?:y|ies)|winterfest|spring fest|fall fest|harvest|new year'?s? eve|new year|kwanzaa|diwali|hanukkah|christmas market)\b"),
    ("shows", r"\b(?:theat(?:er|re)s?|musicals?|concerts?|symphon(?:y|ies)|orchestras?|ballets?|dances?|movies?|films?|cinemas?|imax|magic shows?|puppets?|pops|live music|music|performances?|stages?|broadway|operas?|shows?)\b"),
    ("sports", r"\b(?:hockey|basketball|football|soccer|baseball|sports?|games?|skates?|skating|roller|gymnastics|clinics?|tournaments?|championships?|hurricanes|bulls|canes|play4kay|open gym)\b"),
    ("food", r"\b(?:food|farmers market|market|tasting|cooking|dinner|brunch|breakfast|lunch|pizza|ice cream|cupcake|chocolate|tea|coffee|bakery|bbq|barbecue|food truck|muffin)\b"),
    ("nature", r"\b(?:hike|hiking|trail|nature|farm|farms|garden|arboretum|animal|animals|wildlife|bird|birds|state park|lake|river|forest|outdoor|scavenger hunt|first day hike|first walk|earth)\b"),
    ("museums", r"\b(?:museum|planetarium|science center|observatory|exhibit|gallery|aquarium|zoo|science|astronomy|tours?)\b"),
    ("arts", r"\b(?:art|arts|artists?|craft|crafts|paint|painting|pottery|sew|sewing|knit|knitting|diy|drawing|watercolor|studio|workshop|robotics|reception)\b"),
    ("play", r"\b(?:playground|playdates?|open gym|lego|arcade|bounce|trampoline|toddler|preschool|family fun|dungeons|d&d|puzzl(?:e|ing)|kids?|children|parents'? night out)\b"),
    ("community", r"\b(?:library|community|cultural|heritage|history|volunteer|civic|town|neighborhood|church|school|reading|book)\b"),
]
TITLE_CATEGORY_PATTERNS = dict(TITLE_CATEGORY_RULES)


def _match_category(hay, order=None):
    if not hay:
        return ""
    order = order or [c for c, _ in CATEGORY_RULES]
    for cat in order:
        if re.search(CATEGORY_PATTERNS[cat], hay):
            return cat
    return ""


def classify_category(e):
    title = norm(e.get("title", ""))
    tags = norm(" ".join(e.get("tags", [])))
    venue = norm(e.get("venue", ""))
    desc = norm(e.get("description", ""))
    if title:
        for cat, pattern in TITLE_CATEGORY_RULES:
            if re.search(pattern, title):
                return cat
    for hay, order in ((tags, TAG_CATEGORY_ORDER), (venue, None), (desc, None)):
        cat = _match_category(hay, order)
        if cat:
            return cat
    if re.search(r"\bpark\b", title):
        return "nature"
    return "community"


def detect_indoor(e, source_info):
    if source_info.get("indoor") is not None:
        return source_info["indoor"]
    venue = ADDRESS_RE.sub(" ", norm(e.get("venue", "")))
    text = norm(" ".join([e.get("title", ""), venue, " ".join(e.get("tags", []))]))
    strong_out = any(h in text for h in STRONG_OUTDOOR)
    if strong_out and "indoor" not in text:
        return False
    text = re.sub(r"amphitheat(?:er|re)\b", " ", text)
    has_in = ("indoor" in text or any(h in text for h in INDOOR_HINTS)
              or bool(CHURCH_RE.search(text)))
    has_out = "outdoor" in text or any(h in text for h in OUTDOOR_HINTS)
    if has_in and not has_out:
        return True
    if has_out and not has_in:
        return False
    return None


def extra_tags(e):
    text = norm(" ".join([e.get("title", ""), " ".join(e.get("tags", []))]))
    return {tag for pattern, tag in EXTRA_TAG_RULES if re.search(pattern, text)}


def fmt_time(value):
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp])\.?[Mm]\.?\s*$", value or "")
    if m:
        return f"{int(m.group(1))}:{m.group(2) or '00'} {m.group(3).upper()}M"
    return value


def is_all_day_span(start, end):
    s, en = time_key(start), time_key(end)
    if not re.fullmatch(r"\d{2}:\d{2}", s) or not re.fullmatch(r"\d{2}:\d{2}", en):
        return False
    sm = int(s[:2]) * 60 + int(s[3:])
    em = int(en[:2]) * 60 + int(en[3:])
    return em <= sm and sm <= 6 * 60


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


def clean_cost(s):
    raw = listing_value(s).replace("in advanced", "in advance")
    raw = re.sub(r"\s+", " ", raw).strip()
    if norm(raw) in {
        "contact for pricing", "contact venue", "contact for price", "call for pricing",
        "see listing", "see website", "tba", "tbd", "varies", "price varies",
    }:
        return ""
    return raw


def split_cost_details(cost):
    """Split prose/age conditions out of a price field."""
    c = clean_cost(cost)
    if not c:
        return "", ""
    m = re.match(r"^(\$\s*\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?)\s*,\s*(.+)$", c)
    if m and re.search(
            r"\b(?:ages?|years?\s+of\s+age|bring|we\s+have|must|minimum|class|"
            r"participant|registration|required|includes?|free\s+for|under)\b",
            m.group(2), re.I):
        return m.group(1).strip(), m.group(2).strip()
    if not c.startswith("$") and re.search(r"\$\s*\d", c) and re.search(
            r"\b(?:must|minimum|raise|participant|required|bring|we\s+have)\b", c, re.I):
        m = re.search(r"\$\s*\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?", c)
        if m:
            return m.group(0).strip(), c.strip()
    return c, ""


def split_cost_condition(cost):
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


def keyword_hits(text, mapping):
    total = 0
    for k, v in mapping.items():
        if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"s?(?![a-z0-9])", text):
            total += v
    return total


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


# ============================================================================
# Scoring
# ============================================================================

ROUTINE_RE = re.compile(
    r"\b(?:imax|3d|planetarium|public tour|art on the dot|family-friendly tours|"
    r"museum admission|storytime|story time|farmers market|open gym|open studio|storywalk)\b")


ROUTINE_PROGRAMME_RE = re.compile(
    r"\b(?:craft\s+and\s+learn|ready,?\s*set,?\s*school|baby\s+(?:move|time|story|class)|"
    r"toddler\s+(?:time|story|class)|preschool\s+(?:story|class|time)|"
    r"open\s+gym|open\s+studio|farmers\s+market|storywalk|story\s?time)\b")


def routine_strength(e):
    """0 = not routine, 0.5 = mild recurring programme, 1 = routine daily film/tour."""
    title_tags = norm(" ".join([e.get("title", ""), " ".join(e.get("tags", []))]))
    if re.search(r"\b(?:imax|3d|public tour|art on the dot|museum admission)\b", title_tags):
        return 1.0
    if e.get("recurring") and re.search(r"\bplanetarium\b", title_tags):
        return 1.0
    if ROUTINE_PROGRAMME_RE.search(title_tags):
        return 0.5
    if e.get("recurring") and re.search(
            r"\b(?:family-friendly tours|storytime|story time|farmers market|open gym|open studio|storywalk)\b", title_tags):
        return 0.5
    return 0.0


def has_confirmed_time(e):
    """True when the row carries a real clock start time (not TBA/All day)."""
    values = [e.get("start", "")]
    for session in e.get("showtimes") or []:
        if isinstance(session, dict):
            values.append(session.get("start", ""))
        elif isinstance(session, str):
            values.append(session)
    return any(CONFIRMED_CLOCK_RE.match((v or "").strip()) for v in values)


def is_routine_event(e):
    """Routine recurring programme (planetarium/museum films, daily tours,
    open studios, farmers markets, baby classes) vs a dated special."""
    if e.get("editor_pick"):
        return False
    if routine_strength(e) > 0:
        return True
    if not e.get("recurring"):
        return False
    if e.get("category") in {"festivals", "shows", "sports"}:
        return False
    if any(norm(r) in {"one weekend only", "last chance"} for r in e.get("rank_reasons") or []):
        return False
    tags = {norm(t) for t in e.get("tags") or []}
    if tags & {"holiday", "seasonal", "special", "festival", "marquee", "scary"}:
        return False
    return True


def is_sports_event(e):
    """College/pro sports listings (never more than two per weekend)."""
    if e.get("category") == "sports":
        return True
    tags = {norm(t) for t in e.get("tags") or []}
    if tags & {"sports", "college sports", "basketball", "baseball", "football",
               "soccer", "hockey", "softball", "volleyball", "wrestling", "lacrosse"}:
        return True
    title = clean_title(e.get("title", ""))
    if VS_RE.search(title):
        return True
    return bool(re.search(
        r"\b(?:basketball|baseball|football|soccer|hockey|volleyball|softball|wrestling|"
        r"lacrosse|gymnastics\s+meet|swimming\s+meet|track\s+and\s+field|tennis\s+match)\b",
        norm(title)) and re.search(
        r"\b(?:unc|nc\s+state|duke|wake\s+forest|east\s+carolina|ecu|app\s+state|"
        r"campbell|elon|nc\s+central|shaw|saint\s+augustine|methodist|william\s+peace|"
        r"greensboro|high\s+point|clemson|virginia|louisville|syracuse|pittsburgh|"
        r"notre\s+dame|florida\s+state|miami|boston\s+college|georgia\s+tech|"
        r"virginia\s+tech|north\s+carolina)\b", norm(title)))


def has_core_facts(e):
    """A top-ten row needs copy, a clock time, a place, and an https link."""
    if len(clean_text(e.get("description", ""))) < 20:
        return False
    if not has_confirmed_time(e):
        return False
    if not (clean_venue(e.get("venue", "")) or e.get("city")):
        return False
    return (e.get("url") or "").strip().startswith("https://")


def routine_programme_key(e):
    return base_title(e.get("title", "")) or title_key(e.get("title", ""))


def _weekend_friday(d):
    if d.weekday() >= 4:
        return d - timedelta(days=d.weekday() - 4)
    return d + timedelta(days=4 - d.weekday())


def _weekend_day_rank(date_iso):
    try:
        d = date.fromisoformat(date_iso)
    except Exception:
        return 3
    key = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[d.weekday()]
    return ROUTINE_WEEKEND_DAY_ORDER.get(key, 3)


def enforce_weekend_ranking(events):
    """Order each weekend by tier so incomplete rows never reach the top five,
    routine rows sit below specials, sports sit below routine and never lead,
    and the top ten keeps a sensible spread of outings, categories, and towns."""
    by_week = defaultdict(list)
    for e in events:
        key = ""
        if e.get("date"):
            try:
                d = date.fromisoformat(e["date"])
                fri = _weekend_friday(d).isoformat()
                key = ("we:" if d.weekday() >= 4 else "wd:") + fri
            except Exception:
                key = ""
        by_week[key].append(e)
    for rows in by_week.values():
        def tier(e):
            if not has_core_facts(e):
                return 3
            if is_routine_event(e):
                return 1
            if is_sports_event(e):
                return 2
            return 0
        higher_min = None
        for t in (0, 1, 2, 3):
            tier_rows = [e for e in rows if tier(e) == t]
            if not tier_rows:
                continue
            if higher_min is not None:
                cap = max(0, higher_min - 1)
                for e in tier_rows:
                    if e.get("rank_score", 0) > cap:
                        e["rank_score"] = cap
            tier_min = min(e.get("rank_score", 0) for e in tier_rows)
            higher_min = tier_min if higher_min is None else min(higher_min, tier_min)
        def top_ten_ok(e):
            return has_core_facts(e) and not _is_aggregator_url(e.get("url", ""))
        top_candidates = [e for e in rows if top_ten_ok(e)]
        if top_candidates:
            ordered = sorted(rows, key=lambda e: (
                -e.get("rank_score", 0), e.get("date", ""), e.get("start", ""), e.get("title", "")))
            picked = []
            picked_ids = set()
            seen_groups = set()
            cat_counts = defaultdict(int)
            city_counts = defaultdict(int)
            for e in ordered:
                if len(picked) >= 10:
                    break
                if not top_ten_ok(e):
                    continue
                group = (title_key(e.get("title", "")), _venue_key(e), norm(e.get("city", "")))
                if group in seen_groups:
                    continue
                cat = e.get("category") or "community"
                city = norm(e.get("city", ""))
                if cat_counts[cat] >= 4:
                    continue
                if city and city_counts[city] >= 4:
                    continue
                picked.append(e)
                picked_ids.add(id(e))
                seen_groups.add(group)
                cat_counts[cat] += 1
                if city:
                    city_counts[city] += 1
            for e in ordered:
                if len(picked) >= 10:
                    break
                if id(e) in picked_ids or not top_ten_ok(e):
                    continue
                group = (title_key(e.get("title", "")), _venue_key(e), norm(e.get("city", "")))
                if group in seen_groups:
                    continue
                picked.append(e)
                picked_ids.add(id(e))
                seen_groups.add(group)
            for e in ordered:
                if len(picked) >= 10:
                    break
                if id(e) in picked_ids or not top_ten_ok(e):
                    continue
                picked.append(e)
                picked_ids.add(id(e))
            if picked:
                threshold = min(e.get("rank_score", 0) for e in picked)
                demote_to = threshold - 1
                for e in rows:
                    if id(e) in picked_ids:
                        continue
                    if e.get("rank_score", 0) >= threshold:
                        e["rank_score"] = demote_to
    return events

def score_family(e):
    """Family-fit score 0-100 using the brainstorm rubric weights."""
    title = e.get("title", "")
    venue = e.get("venue", "")
    tags = e.get("tags", [])
    desc = e.get("description", "")
    text = norm(" ".join([title, venue, " ".join(tags), desc]))
    title_tags = norm(" ".join([title, " ".join(tags)]))
    tag_set = {norm(t) for t in tags}
    category = e.get("category") or "community"
    ages = e.get("ages", "")
    cost = e.get("cost", "")
    free = is_unconditional_free(cost) or ("free" in tag_set and not cost)
    city = e.get("city") or detect_city(e)
    adult_lean = bool(ADULT_LEAN_RE.search(title_tags)) and not KID_SIGNAL_RE.search(title_tags)
    adult_music = bool(ADULT_MUSIC_RE.search(text)) and not KID_SIGNAL_RE.search(norm(title))
    routine = routine_strength(e)

    # Kid appeal (0-35)
    kid = 4.0 + CATEGORY_KID_BASE.get(category, 8) * 0.9
    kid += min(keyword_hits(text, KID_KEYWORDS), 12)
    if ages == "All ages":
        kid += 3
    elif ages in ("Kids", "Preschool", "Toddlers"):
        kid += 4
    elif ages and re.match(r"\d", ages):
        kid += 5
    elif ages == "Teens":
        kid += 1
    elif ages == "Adults":
        kid -= 12
    if re.search(r"\bfamily[- ]friendly\b", norm(title)):
        kid += 3
    if "scary" in tag_set:
        kid -= 8
    if adult_lean:
        kid -= 10
    if adult_music:
        kid -= 8
    kid -= 8 * routine
    kid = clamp(kid, 0, FAMILY_KID_WEIGHT)

    # Whole-family appeal (0-20)
    whole = 3.0 + CATEGORY_WHOLE_BASE.get(category, 4) * 0.9
    whole += min(keyword_hits(text, FAMILY_KEYWORDS), 5)
    if any(v in text for v in MAJOR_VENUES):
        whole += 2
    elif any(v in text for v in NOTABLE_VENUES):
        whole += 1
    if re.search(r"\bfamily\b|\ball ages\b|\bkids\b|\bchildren\b", text):
        whole += 2
    if adult_lean:
        whole -= 8
    if adult_music:
        whole -= 6
    whole -= 4 * routine
    whole = clamp(whole, 0, FAMILY_WHOLE_WEIGHT)

    # Cost (0-15)
    if free:
        cost_score = FAMILY_COST_WEIGHT
    elif "free" in norm(cost):
        cost_score = 8
    else:
        min_price = parse_cost_min(cost)
        if min_price is None:
            cost_score = 5
        elif min_price <= 10:
            cost_score = 13
        elif min_price <= 20:
            cost_score = 10
        elif min_price <= 40:
            cost_score = 6
        else:
            cost_score = 3
    cost_score = clamp(cost_score, 0, FAMILY_COST_WEIGHT)

    # Ease (0-15)
    ease = 10.0
    if re.search(r"drop[- ]?in|no registration|walk[- ]?up|come and go|self-guided|open gym|open studio|all day", text):
        ease += 4
    if re.search(r"registration required|register (?:in advance|now|online)|pre-?registration|enroll|enrol|sign up|signup|reservation required|advance tickets", text):
        ease -= 5
    if re.search(r"\bclass\b|\bcamp\b|\bworkshop\b|\bseries\b|\bsession\b", title_tags):
        ease -= 3
    if e.get("start") and e.get("start") != "Time TBA":
        ease += 1
    if e.get("_weekday"):
        ease -= 2
    if "scary" in tag_set:
        ease -= 2
    ease -= 2 * routine
    ease = clamp(ease, 0, FAMILY_EASE_WEIGHT)

    # Proximity (0-15) — distance from Holly Springs.
    dist = distance_from_home(city)
    if dist is None:
        prox = 8
    elif dist <= 15:
        prox = FAMILY_PROXIMITY_WEIGHT
    elif dist < 30:
        prox = 11
    elif dist <= 45:
        prox = 5
    else:
        prox = 0
    prox = clamp(prox, 0, FAMILY_PROXIMITY_WEIGHT)

    return int(round(clamp(kid + whole + cost_score + ease + prox, 0, 100)))

def compute_specialness(e, date_counts):
    s = 45.0
    if e.get("recurring"):
        s -= 15
    else:
        s += 15
    text = norm(" ".join([e.get("title", ""), e.get("description", ""), " ".join(e.get("tags", []))]))
    s += min(keyword_hits(text, MARQUEE_KEYWORDS), 20)
    count = date_counts.get(base_title(e.get("title", "")), 1)
    if count >= 2:
        s += 10
    if count == 1 and not e.get("recurring"):
        s += 10
    if e.get("_weekday_notable"):
        s += 5
    if e.get("editor_pick"):
        s += 10
    return clamp(s, 0, 100)


def compute_popularity(e, date_counts):
    p = 20.0
    sources = e.get("_sources") or ([e["source"]] if e.get("source") else [])
    extra = max(0, len(set(sources)) - 1)
    p += min(extra * 12, 36)
    text = norm(" ".join([e.get("title", ""), e.get("venue", ""), e.get("city", ""), " ".join(e.get("tags", []))]))
    if any(v in text for v in MAJOR_VENUES):
        p += 18
    elif any(v in text for v in NOTABLE_VENUES):
        p += 10
    p += min(keyword_hits(text, POPULAR_KEYWORDS), 20)
    if "reddit_raleigh" in sources or "reddit" in {norm(t) for t in e.get("tags", [])}:
        p += 10
        rank = e.get("_reddit_rank")
        if isinstance(rank, int):
            if rank <= 10:
                p += 10
            elif rank <= 25:
                p += 6
            elif rank <= 45:
                p += 3
        if (e.get("_reddit_score") or 0) >= 30:
            p += 2
    count = date_counts.get(base_title(e.get("title", "")), 1)
    if count >= 2:
        p += 6
    if "free" in {norm(t) for t in e.get("tags", [])}:
        p += 4
    if e.get("editor_pick"):
        p += 8
    if any(k in text for k in NICHE_RECURRING):
        p -= 8
    return clamp(p, 0, 100)


def listing_quality(e):
    q = 0
    if e.get("start") and e.get("start") != "Time TBA":
        q += 15
    if e.get("end"):
        q += 5
    if e.get("venue"):
        q += 15
    if e.get("city"):
        q += 10
    if len(e.get("description") or "") >= 40:
        q += 20
    if e.get("url"):
        q += 10
    if e.get("image"):
        q += 10
    if e.get("cost"):
        q += 5
    if e.get("ages"):
        q += 5
    if e.get("date"):
        q += 5
    return min(q, 100)


ONE_WEEKEND_MARQUEE_RE = re.compile(
    r"\b(?:festival|fest|parade|fair|carnival|fireworks|lantern|tree\s+lighting|"
    r"holiday|christmas|new\s+year|year'?s?\s+eve|first\s+night|easter|egg\s+hunt|"
    r"eggstravaganza|bunny\s+hop|halloween|valentine|kwanzaa|hanukkah|diwali|"
    r"lunar\s+new\s+year|tet|winterfest|spring\s+fest|spring\s+fling|"
    r"cherry\s+blossom|dragon\s+boat|state\s+fair|college\s+cup|ncaa|"
    r"championship|tournament|polar\s+plunge|first\s+day\s+hike|first\s+walk|"
    r"astronomy\s+days|korea\s*fest|india\s+fest|dreamfest|"
    r"african\s+american\s+cultural\s+celebration|paw\s+patrol|wild\s+kratts|"
    r"bluey|harry\s+potter|narnia|symphony|ballet|musical|broadway|cirque|"
    r"monster\s+truck|rodeo|regatta|marathon|5k|race|festibull|lights|"
    r"daddy[- ]daughter|sweetheart\s+dance)\b")
ONE_WEEKEND_EXCLUDE_RE = re.compile(
    r"\b(?:class|classes|storytime|story\s+time|exhibit|exhibition|game|games|"
    r"vs\.?|league|open\s+gym|workshop|lesson|practice|club|meeting|tour|tours|"
    r"market|farmers\s+market|art\s+on\s+the\s+dot|public\s+tour)\b")
ONE_WEEKEND_ONGOING_RE = re.compile(
    r"\b(?:on\s+display|on\s+view|through\s+the\s+(?:spring|summer|fall|winter)|"
    r"continues\s+through|runs\s+through|through\s+(?:january|february|march|april|"
    r"may|june|july|august|september|october|november|december))\b")


def is_one_weekend_marquee(e, count):
    if count != 1 or e.get("recurring"):
        return False
    title = norm(e.get("title", ""))
    desc = norm(e.get("description", ""))
    if ONE_WEEKEND_EXCLUDE_RE.search(title):
        return False
    if ONE_WEEKEND_ONGOING_RE.search(desc):
        return False
    return bool(ONE_WEEKEND_MARQUEE_RE.search(title))


def make_rank_reasons(e, date_counts, feed_dates):
    reasons = []

    def add(reason):
        if reason not in reasons and len(reasons) < 3:
            reasons.append(reason)

    tag_set = {norm(t) for t in e.get("tags", [])}
    reason_text = norm(" ".join([e.get("title", ""), e.get("description", "")]))
    city = e.get("city", "")
    count = date_counts.get(base_title(e.get("title", "")), 1)
    if "free" in tag_set or is_unconditional_free(e.get("cost", "")):
        add("Free")
    if city in CORE_TOWNS:
        add("Close to Holly Springs")
    if is_one_weekend_marquee(e, count):
        add("One weekend only")
    if e.get("_last_chance"):
        add("Last chance")
    if re.search(r"\bhands-on\b|\bcrafts?\b(?!\s+(?:beer|beverage|beverages|cocktail|cocktails|coffee|tea|spirits|wine))|\bbuild\b|\blego\b|\bscience\b|\bdiy\b|\bmake-and-take\b|\bworkshop\b|\binteractive\b", reason_text):
        add("Hands-on")
    if re.search(r"\banimal|zoo|reptile|butterfly|bird|farm\b", reason_text):
        add("Animals")
    if re.search(r"no registration|drop[- ]?in|walk[- ]?in|walk[- ]?up|no sign[- ]?up|just show up|registration not required|not required", reason_text):
        add("No signup needed")
    return reasons[:3]

def make_why(e):
    if e.get("_curated_why") is not None:
        return e["_curated_why"]
    desc = clean_event_description(
        e.get("description", ""), e.get("title", ""), e.get("venue", ""))
    if len(desc) < 20:
        return ""
    protected = re.sub(
        r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Dr|Mr|Mrs|Ms|St|Mt|vs|etc)\.",
        r"\1<DOT>", desc)
    sentences = re.split(r"(?<=[.!?])\s+", protected)
    sentences = [x.replace("<DOT>", ".").strip() for x in sentences if x.strip()]
    title_n = norm(e.get("title", ""))
    venue_n = norm(e.get("venue", ""))
    location_label_re = re.compile(
        r"^(?:january|february|march|april|may|june|july|august|september|october|november|december)"
        r"\s+location\s*:|^(?:location|date|time|address|venue)\s*:", re.I)
    orphan_pronoun_re = re.compile(r"^(?:they|it|he|she|her|his|their|its|them)\b", re.I)
    filtered = []
    for sentence in sentences:
        ns = norm(sentence)
        if not ns or ns in {title_n, venue_n}:
            continue
        if location_label_re.match(ns) or orphan_pronoun_re.match(ns):
            continue
        filtered.append(sentence)
    sentences = filtered
    if not sentences:
        return ""
    def sentence_score(sentence):
        ns = norm(sentence)
        score = min(len(sentence), 120) / 10.0
        if re.search(r"\b(?:free|hands-on|craft|animal|animals|music|story|hike|play|build|explore|learn|create|discover|meet|see|join|watch|make|paint|dance|sing|listen|taste|climb|run|walk|ride|fish|camp|garden|science|rocket|puppet|magic|train|farm|zoo|museum|planetarium|theater|theatre|concert|festival|parade|lantern|holiday|new year|christmas|halloween|easter|valentine)\b", ns):
            score += 3
        if re.search(r"\b(?:join us|come|experience|celebrate|enjoy|welcome)\b", ns):
            score += 1
        if len(sentence) < 25:
            score -= 2
        if re.search(r"\b(?:tickets?|registration|fee|price|members?|students?)\b", ns):
            score -= 1
        return score
    ranked = sorted(range(len(sentences)), key=lambda i: (-sentence_score(sentences[i]), i))
    out = sentences[ranked[0]]
    if len(out) < 30 and len(ranked) > 1:
        out = out + " " + sentences[ranked[1]]
    if len(out) > 220:
        out = out[:219].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return out

def compute_rank(e, date_counts, feed_dates):
    family = e["family_score"]
    special = compute_specialness(e, date_counts)
    pop = compute_popularity(e, date_counts)
    quality = listing_quality(e)
    raw = (RANK_FAMILY_WEIGHT * family
           + RANK_SPECIAL_WEIGHT * special
           + RANK_POPULARITY_WEIGHT * pop
           + RANK_QUALITY_WEIGHT * quality)
    if e.get("editor_pick"):
        raw += RANK_EDITOR_BONUS
    text = norm(" ".join([e.get("title", ""), e.get("description", ""), " ".join(e.get("tags", []))]))
    title_desc = norm(" ".join([e.get("title", ""), e.get("description", "")]))
    kid_title = bool(KID_SIGNAL_RE.search(norm(e.get("title", ""))))
    if re.search(r"registration required|register|enroll|sign[- ]?up(?!\s+to\s+volunteer)|signup|reservation", text):
        raw -= PENALTY_ENROLLMENT
    if ADULT_LEAN_RE.search(title_desc) and not KID_SIGNAL_RE.search(title_desc):
        raw -= PENALTY_ADULT_LEAN
    if ADULT_MUSIC_RE.search(title_desc) and not KID_SIGNAL_RE.search(title_desc):
        raw -= PENALTY_ADULT_MUSIC
    routine = routine_strength(e)
    if routine:
        raw -= PENALTY_ROUTINE * routine
    if not e.get("description"):
        raw -= PENALTY_NO_DESCRIPTION
    if not has_confirmed_time(e):
        raw -= PENALTY_NO_CONFIRMED_TIME
    dist = distance_from_home(e.get("city", ""))
    if dist is not None:
        if dist <= 15:
            raw += RANK_NEAR_HOME_LIFT
        elif dist < 30:
            raw += RANK_MID_HOME_LIFT
        elif dist <= 45:
            raw -= PENALTY_DISTANCE_BAND
    url = (e.get("url") or "").strip()
    if url.startswith("https://"):
        if _is_aggregator_url(url):
            raw -= PENALTY_AGGREGATOR_LINK
        else:
            raw += RANK_OFFICIAL_LINK_BONUS
    is_movie = bool(re.search(r"\b(?:3d|imax|film|movie|documentary|cinema)\b", title_desc))
    is_planetarium = "planetarium" in norm(e.get("venue", "")) or "planetarium" in norm(" ".join(e.get("tags", [])))
    if (e.get("category") == "shows" and not e.get("editor_pick")
            and not KID_SIGNAL_RE.search(title_desc) and not is_movie and not is_planetarium):
        raw -= PENALTY_GENERAL_CONCERT
    if (e.get("category") == "shows" and not kid_title
            and any(v in norm(e.get("venue", "")) for v in LARGE_CONCERT_VENUES)):
        raw -= PENALTY_ARENA_CONCERT
    if "scary" in {norm(t) for t in e.get("tags", [])}:
        raw -= PENALTY_SCARY
    if not e.get("date"):
        raw -= PENALTY_NO_DATE
    if e.get("_weekday") and not e.get("_weekday_notable"):
        raw -= PENALTY_WEEKDAY
    if e.get("category") == "community" and not e.get("description"):
        raw -= PENALTY_THIN_COMMUNITY
    kid_any = bool(KID_SIGNAL_RE.search(title_desc))
    if (re.search(r"\b(?:brunch|dinner|dining\s+event|restaurant|supper)\b", title_desc)
            and not kid_title):
        raw -= PENALTY_DINING_PROMO
    if re.search(r"\btours?\b", norm(e.get("title", ""))) and not kid_title:
        raw -= PENALTY_ADULT_TOUR
    if re.search(r"\b(?:chamber\s+music|piano\s+trio|string\s+quartet|recital|classical)\b", title_desc) and not kid_any:
        raw -= PENALTY_CLASSICAL
    if (re.search(r"\b(?:workshop|class|painting|watercolor|beaded|adornments)\b", title_desc)
            and not kid_any and (parse_cost_min(e.get("cost", "")) or 0) >= 40):
        raw -= PENALTY_ADULT_WORKSHOP
    e["popularity_score"] = int(round(clamp(pop, 0, 100)))
    e["rank_score"] = int(round(clamp(raw, 0, 100)))
    e["rank_reasons"] = make_rank_reasons(e, date_counts, feed_dates)


# ============================================================================
# Date helpers
# ============================================================================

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


def notable_weekday_dates(year):
    dates = set()
    for y in (year - 1, year, year + 1):
        for day in range(28, 32):
            try:
                dates.add(date(y, 12, day))
            except ValueError:
                pass
        dates.add(date(y, 1, 1))
        jan1 = date(y, 1, 1)
        first_mon = jan1 + timedelta(days=(0 - jan1.weekday()) % 7)
        dates.add(first_mon + timedelta(days=14))  # MLK Day
        feb1 = date(y, 2, 1)
        first_mon_feb = feb1 + timedelta(days=(0 - feb1.weekday()) % 7)
        dates.add(first_mon_feb + timedelta(days=14))  # Presidents Day
    return dates


NOTABLE_WEEKDAY_RE = re.compile(
    r"\b(?:new\s+year'?s?\s+eve|new\s+year'?s?\s+day|mlk|martin\s+luther\s+king|"
    r"presidents?\s+day|school\s+holiday|winter\s+break|spring\s+break|"
    r"teacher\s+workday|holiday\s+break|no\s+school|first\s+day\s+hike)\b")


def is_notable_weekday(d, e, notable_dates):
    if d.weekday() in (4, 5, 6):
        return True
    if d in notable_dates:
        return True
    text = norm(" ".join([e.get("title", ""), e.get("description", "")]))
    return bool(NOTABLE_WEEKDAY_RE.search(text))


# ============================================================================
# Dedupe
# ============================================================================

def _venue_key(e):
    v = norm(e.get("venue")).strip()
    v = re.sub(r"\bn\.?\s*c\.?\b", "north carolina", v)
    v = re.sub(r"\s+", " ", v)
    city = norm(e.get("city")).strip()
    if city:
        parts = [p.strip() for p in v.split(",")]
        kept = []
        for part in parts:
            if part == city:
                continue
            if re.fullmatch(r"(?:downtown|west|east|north|south|midtown|uptown)\s+" + re.escape(city), part):
                continue
            if re.fullmatch(r"(?:north carolina|nc)?\s*\d{5}", part):
                continue
            kept.append(part)
        v = ",".join(kept).strip()
    return v


def _presenter_matches(a, b):
    if not a.get("city") or not b.get("city") or norm(a["city"]) != norm(b["city"]):
        return False
    va = _venue_key(a)
    if not re.match(r"^\d+\s", va):
        return False
    parts = re.split(r"\s+presents\s*:?\s*", norm(a.get("title", "")), maxsplit=1)
    if len(parts) < 2:
        return False
    presenter = re.sub(r"['’]s$", "", parts[0])
    return bool(title_key(presenter) == title_key(_venue_key(b)))


def _venue_compatible(a, b):
    va, vb = _venue_key(a), _venue_key(b)
    if not va or not vb:
        return True
    if va == vb:
        return True
    if va in vb or vb in va:
        return True
    sa = re.sub(r"^the\s+", "", va)
    sb = re.sub(r"^the\s+", "", vb)
    if sa and sb and (sa in sb or sb in sa):
        return True
    if ("regency park" in va and "koka booth" in vb) or ("regency park" in vb and "koka booth" in va):
        return True
    if _presenter_matches(a, b) or _presenter_matches(b, a):
        return True
    # Shared significant venue token (e.g. "Morehead Planetarium" variants).
    generic = {
        "the", "and", "center", "museum", "library", "regional", "community",
        "park", "theatre", "theater", "school", "church", "arts", "recreation",
        "north", "carolina", "south", "east", "west", "downtown", "public",
        "state", "trail", "river", "lake", "area", "nature", "preserve", "branch",
        "building", "gallery", "auditorium", "room", "hall", "campus", "street",
        "road", "drive", "county", "city", "town", "main", "upper", "lower",
        "level", "floor", "studio", "studios", "lobby", "entrance", "visitor",
        "welcome", "garden", "gardens", "farm", "market", "square", "commons",
        "playground", "shelter", "pavilion", "amphitheater", "science", "history",
        "children", "kids", "family", "college", "university", "station", "depot",
        "house", "home", "club", "association", "society", "foundation", "trust",
        "friends", "group", "team", "program", "event", "events", "series",
        "festival", "fest", "show", "concert", "tour", "class", "workshop", "camp",
        "access", "central", "midtown", "uptown", "village", "district",
    }
    ta = {t for t in re.findall(r"[a-z0-9]+", va) if len(t) > 4 and t not in generic}
    tb = {t for t in re.findall(r"[a-z0-9]+", vb) if len(t) > 4 and t not in generic}
    if ta & tb:
        return True
    return any(a in b or b in a for a in ta for b in tb if len(a) >= 5 and len(b) >= 5)


def _location_compatible(a, b):
    ca, cb = norm(a.get("city")), norm(b.get("city"))
    if ca and cb and ca != cb:
        return False
    return _venue_compatible(a, b)


def _time_compatible(a, b):
    ta, tb = time_key(a.get("start", "")), time_key(b.get("start", ""))
    if not ta or not tb:
        return True
    return ta == tb


def _show_title(title):
    t = clean_title(title)
    t = re.sub(r"^.+?\s+presents\s*:?\s*", "", t, flags=re.I)
    return title_key(t)


TITLE_GENERIC = {
    "the", "and", "with", "from", "this", "that", "family", "kids", "children",
    "storytime", "story", "time", "event", "events", "annual", "free", "night",
    "day", "weekend", "live", "show", "concert", "series", "presents", "edition",
    "special", "program", "programs", "class", "workshop", "camp", "party",
    "notes", "view",
    "north", "carolina", "symphony", "music", "dancing", "street", "motown",
    "band", "orchestra", "ensemble", "choir", "chorus", "performing", "arts",
    "center", "theatre", "theater", "museum", "gallery", "park", "library",
    "school", "church", "community", "festival", "fest", "fair", "market",
    "parade", "raleigh", "durham", "cary", "apex", "holly", "springs", "chapel",
    "hill", "wake", "forest", "garner", "morrisville", "fuquay", "varina",
    "pittsboro", "hillsborough", "clayton", "smithfield", "angier", "lillington",
    "sanford", "southern", "pines", "spring", "lake", "burlington", "youngsville",
    "wendell", "rolesville", "knightdale", "new",
}


def _significant_title_tokens(title):
    text = re.sub(r"\bn\.?\s*c\.?\b", "north carolina", norm(title))
    toks = set(re.findall(r"[a-z0-9]+", text))
    return {t for t in toks if len(t) >= 4 and t not in TITLE_GENERIC}


def _title_conflict(a, b):
    """True when both titles carry distinct significant words (e.g. Toddler vs Preschool)."""
    ta = _significant_title_tokens(a.get("title", ""))
    tb = _significant_title_tokens(b.get("title", ""))
    venue_tokens = set(re.findall(r"[a-z0-9]+", norm(a.get("venue", "")))) | set(
        re.findall(r"[a-z0-9]+", norm(b.get("venue", ""))))
    ta -= venue_tokens
    tb -= venue_tokens
    return bool(ta - tb) and bool(tb - ta)


VS_RE = re.compile(r"\b(.+?)\s+vs\.?\s+(.+)$", re.I)


def _sports_conflict(a, b):
    ma, mb = VS_RE.search(clean_title(a)), VS_RE.search(clean_title(b))
    if not (ma and mb):
        return False
    oa = {t for t in re.findall(r"[a-z0-9]+", norm(ma.group(2))) if len(t) >= 3}
    ob = {t for t in re.findall(r"[a-z0-9]+", norm(mb.group(2))) if len(t) >= 3}
    return bool(oa and ob and oa != ob)


def _shared_title_tokens(a, b):
    ta = _significant_title_tokens(a.get("title", ""))
    tb = _significant_title_tokens(b.get("title", ""))
    venue_tokens = set(re.findall(r"[a-z0-9]+", norm(a.get("venue", "")))) | set(
        re.findall(r"[a-z0-9]+", norm(b.get("venue", ""))))
    return (ta & tb) - venue_tokens


def _same_event(a, b):
    if title_key(a.get("title", "")) == title_key(b.get("title", "")) and _time_compatible(a, b):
        ca, cb = norm(a.get("city")), norm(b.get("city"))
        if ca and ca == cb:
            return True
    if not _location_compatible(a, b):
        return False
    if a.get("url") and b.get("url") and a["url"] == b["url"]:
        return True
    if _show_title(a.get("title", "")) == _show_title(b.get("title", "")):
        return True
    if _title_conflict(a, b):
        return False
    if titles_similar(a.get("title", ""), b.get("title", "")):
        return _time_compatible(a, b)
    if _sports_conflict(a.get("title", ""), b.get("title", "")):
        return False
    shared = _shared_title_tokens(a, b)
    if len(shared) >= 2:
        return True
    return False


def _title_quality(title):
    t = title or ""
    score = 0.0
    if "presents" in norm(t):
        score -= 10
    if re.search(r"\b\d{5}\b|,.*,", t):
        score -= 10
    if ":" in t:
        score += 3
    if len(t) > 80:
        score -= 5
    score -= len(t) * 0.02
    return score


def _completeness(e):
    score = 0
    for field in ("start", "end", "venue", "city", "cost", "url", "description", "image", "ages"):
        if e.get(field):
            score += 1
    if e.get("description"):
        score += min(len(e["description"]) // 80, 3)
    return score


def _session_minutes(value):
    k = time_key(value)
    if not re.fullmatch(r"\d{2}:\d{2}", k):
        return None
    return int(k[:2]) * 60 + int(k[3:])


def _clean_session_end(start, end):
    """Return end only when it is a valid same-day/overnight session end."""
    if not end:
        return ""
    if norm(start) == "all day" or norm(end) == "all day":
        return end if norm(start) == "all day" else ""
    sm, em = _session_minutes(start), _session_minutes(end)
    if sm is None or em is None:
        return end
    if em == sm:
        return ""
    if em > sm:
        duration = em - sm
    else:
        if em > 3 * 60:
            return ""
        duration = em + 24 * 60 - sm
    if duration > 12 * 60:
        return ""
    return end


def _normalize_showtimes(showtimes):
    out = []
    for item in showtimes or []:
        if isinstance(item, str):
            start, end, url = item, "", ""
        elif isinstance(item, dict):
            start = item.get("start", "") or ""
            end = item.get("end", "") or ""
            url = item.get("url", "") or ""
        else:
            continue
        start = fmt_time(start) if start else ""
        end = fmt_time(end) if end else ""
        if not start or start == "Time TBA":
            continue
        end = _clean_session_end(start, end)
        out.append({"start": start, "end": end, "url": url})
    out.sort(key=lambda s: (time_key(s["start"]), s["start"]))
    return out


def _sessions_from_event(e):
    sessions = []
    if isinstance(e.get("showtimes"), list):
        for item in e["showtimes"]:
            if isinstance(item, dict):
                sessions.append({
                    "start": item.get("start", "") or "",
                    "end": item.get("end", "") or "",
                    "url": item.get("url", "") or "",
                })
            elif isinstance(item, str):
                sessions.append({"start": item, "end": "", "url": ""})
    start = e.get("start", "") or ""
    if start and start != "Time TBA":
        sessions.append({"start": start, "end": e.get("end", "") or "", "url": e.get("url", "") or ""})
    elif not sessions:
        sessions.append({"start": start, "end": e.get("end", "") or "", "url": e.get("url", "") or ""})
    return sessions


def _merge_sessions(session_rows):
    real = [s for s in session_rows if s.get("start") and s.get("start") != "Time TBA"]
    if not real:
        return []
    groups = {}
    order = []
    for s in real:
        key = time_key(s["start"])
        if key not in groups:
            groups[key] = {"start": fmt_time(s["start"]), "end": "", "url": ""}
            order.append(key)
        g = groups[key]
        end = _clean_session_end(g["start"], s.get("end", ""))
        if not g["end"] and end:
            g["end"] = end
        if not g["url"] and s.get("url"):
            g["url"] = s["url"]
    sessions = [groups[k] for k in order]
    sessions.sort(key=lambda s: (time_key(s["start"]), s["start"]))
    return sessions


def _apply_sessions(primary, sessions):
    sessions = _normalize_showtimes(sessions)
    if len(sessions) >= 2:
        primary["showtimes"] = sessions
        primary["start"] = sessions[0]["start"]
        primary["end"] = sessions[0]["end"]
        if sessions[0].get("url"):
            primary["url"] = sessions[0]["url"]
    else:
        primary.pop("showtimes", None)
        if sessions:
            primary["start"] = sessions[0]["start"]
            primary["end"] = sessions[0]["end"]
            if sessions[0].get("url"):
                primary["url"] = sessions[0]["url"]


def _pick_cluster_time(ordered):
    by_trust = defaultdict(list)
    for e in ordered:
        by_trust[_source_trust(e)].append(e)
    for trust in sorted(by_trust):
        rows = by_trust[trust]
        starts = {}
        for e in rows:
            k = time_key(e.get("start", ""))
            if re.fullmatch(r"\d{2}:\d{2}", k or ""):
                starts.setdefault(k, e)
        if not starts:
            continue
        if len(starts) == 1:
            key = next(iter(starts))
            return {"mode": "single", "row": starts[key], "key": key}
        if trust <= 1:
            return {"mode": "sessions", "rows": [starts[k] for k in sorted(starts)]}
        return {"mode": "conflict"}
    for e in ordered:
        if e.get("showtimes"):
            return {"mode": "showtimes", "showtimes": _normalize_showtimes(e["showtimes"])}
    return {"mode": "none"}


def _merge_cluster(cluster):
    ordered = sorted(cluster, key=lambda e: (
        -bool(e.get("editor_pick")), -bool(e.get("_curated_fields")),
        -_completeness(e), -e.get("family_score", 0), -_title_quality(e.get("title", ""))))
    primary = dict(ordered[0])
    sources = set(primary.get("_sources") or ([primary["source"]] if primary.get("source") else []))
    reddit_rank = primary.get("_reddit_rank")
    reddit_score = primary.get("_reddit_score", 0)
    best_title = primary.get("title", "")
    for donor in ordered[1:]:
        if donor.get("source"):
            sources.add(donor["source"])
        sources.update(donor.get("_sources") or [])
        if donor.get("_reddit_rank") is not None:
            if reddit_rank is None or donor["_reddit_rank"] < reddit_rank:
                reddit_rank = donor["_reddit_rank"]
        reddit_score = max(reddit_score, donor.get("_reddit_score", 0))
        if _title_quality(donor.get("title", "")) > _title_quality(best_title):
            best_title = donor.get("title", "")
        for field in ("category", "image", "indoor"):
            if not primary.get(field) and donor.get(field):
                primary[field] = donor[field]
        if donor.get("description") and len(donor["description"]) > len(primary.get("description") or ""):
            primary["description"] = donor["description"]
        tags = set(primary.get("tags", [])) | set(donor.get("tags", []))
        if tags:
            primary["tags"] = sorted(tags)
        if donor.get("indoor") is not None and primary.get("indoor") is None:
            primary["indoor"] = donor["indoor"]
    # Official/curated values win for place and price facts; richest copy wins.
    for field in ("venue", "city", "cost", "ages"):
        chosen_val = None
        for idx, member in enumerate(ordered):
            val = member.get(field)
            if val:
                chosen_val = val
                break
        # ordered is preference-sorted; for facts use lowest trust tier first.
        candidates = [( _source_trust(m), idx, m.get(field)) for idx, m in enumerate(ordered) if m.get(field)]
        if candidates:
            primary[field] = sorted(candidates, key=lambda x: (x[0], x[1]))[0][2]
    url_candidates = []
    for idx, member in enumerate(ordered):
        u = (member.get("url") or "").strip()
        if u.startswith("https://"):
            url_candidates.append((_source_trust(member), 1 if _is_aggregator_url(u) else 0, idx, u))
    if url_candidates:
        primary["url"] = sorted(url_candidates, key=lambda x: (x[0], x[1], x[2]))[0][3]
    primary["title"] = best_title

    curated_showtimes = None
    for member in ordered:
        if "showtimes" in (member.get("_curated_fields") or set()) and member.get("showtimes"):
            curated_showtimes = _normalize_showtimes(member.get("showtimes"))
            break
    if curated_showtimes:
        _apply_sessions(primary, curated_showtimes)
    else:
        time_info = _pick_cluster_time(ordered)
        if time_info["mode"] == "single":
            chosen = time_info["row"]
            chosen_key = time_info["key"]
            session_rows = list(_sessions_from_event(chosen))
            for member in ordered:
                if member is chosen:
                    continue
                mk = time_key(member.get("start", ""))
                if mk == chosen_key or not mk:
                    session_rows.extend(_sessions_from_event(member))
            _apply_sessions(primary, _merge_sessions(session_rows))
            if chosen.get("start"):
                primary["start"] = chosen["start"]
            if chosen.get("end"):
                primary["end"] = chosen["end"]
        elif time_info["mode"] == "sessions":
            session_rows = []
            for member in time_info["rows"]:
                session_rows.extend(_sessions_from_event(member))
            _apply_sessions(primary, _merge_sessions(session_rows))
        elif time_info["mode"] == "showtimes":
            _apply_sessions(primary, time_info["showtimes"])
        elif time_info["mode"] == "conflict":
            primary.pop("showtimes", None)
            primary["start"] = "Time TBA"
            primary["end"] = ""
        else:
            session_rows = []
            for member in ordered:
                session_rows.extend(_sessions_from_event(member))
            _apply_sessions(primary, _merge_sessions(session_rows))
    # Keep the chosen official/curated URL after session merging.
    if url_candidates:
        primary["url"] = sorted(url_candidates, key=lambda x: (x[0], x[1], x[2]))[0][3]
    primary["_sources"] = sorted(s for s in sources if s)
    if reddit_rank is not None:
        primary["_reddit_rank"] = reddit_rank
    if reddit_score:
        primary["_reddit_score"] = reddit_score
    primary["id"] = re.sub(r"[^a-z0-9]+", "-", norm(primary["title"])).strip("-")[:60]
    return primary


def resolve_fact_conflicts(events):
    """Resolve cross-date conflicts before duplicate merging.

    An official/curated date wins over aggregator-only dates (donating copy
    and image to the surviving row). With no official source, two nearby
    dates from different sources sharing one confirmed start time are
    disputed and dropped rather than shown as two events.
    """
    groups = defaultdict(list)
    for e in events:
        if e.get("date"):
            groups[title_key(e.get("title", ""))].append(e)
    drop_ids = set()
    for rows in groups.values():
        clusters = []
        for e in rows:
            for cluster in clusters:
                if any(_location_compatible(e, rep) for rep in cluster):
                    cluster.append(e)
                    break
            else:
                clusters.append([e])
        for cluster in clusters:
            official = [e for e in cluster if _source_trust(e) <= 1]
            official_dates = {e["date"] for e in official if e.get("date")}
            if official_dates:
                for e in cluster:
                    if e.get("date") in official_dates:
                        continue
                    if _source_trust(e) <= 1:
                        continue
                    try:
                        ed = date.fromisoformat(e["date"])
                    except Exception:
                        drop_ids.add(id(e))
                        continue
                    target = None
                    for o in official:
                        if not o.get("date"):
                            continue
                        try:
                            od = date.fromisoformat(o["date"])
                        except Exception:
                            continue
                        if abs((od - ed).days) <= 2 and _location_compatible(o, e):
                            target = o
                            break
                    if target:
                        for field in ("description", "image", "cost", "ages"):
                            if not target.get(field) and e.get(field):
                                target[field] = e[field]
                    drop_ids.add(id(e))
            else:
                dates = sorted({e["date"] for e in cluster})
                if len(dates) == 2:
                    try:
                        gap = abs((date.fromisoformat(dates[1]) - date.fromisoformat(dates[0])).days)
                    except Exception:
                        gap = 99
                    starts = {time_key(e.get("start", "")) for e in cluster}
                    confirmed = {k for k in starts if re.fullmatch(r"\d{2}:\d{2}", k or "")}
                    sources_by_date = defaultdict(set)
                    for e in cluster:
                        sources_by_date[e["date"]].add(norm(e.get("source", "")))
                    all_sources = set().union(*sources_by_date.values())
                    source_lists_both = any(
                        s in sources_by_date[dates[0]] and s in sources_by_date[dates[1]]
                        for s in all_sources)
                    if gap in (1, 2) and len(confirmed) == 1 and not source_lists_both:
                        for e in cluster:
                            drop_ids.add(id(e))
    return [e for e in events if id(e) not in drop_ids]


def merge_duplicate_events(events):
    """Merge cross-source and differently titled copies of the same event."""
    groups = defaultdict(list)
    for e in events:
        if e.get("date"):
            groups[("date", e["date"])].append(e)
        else:
            groups[("days", tuple(e.get("days") or []))].append(e)

    out = []
    for members in groups.values():
        clusters = []
        for e in sorted(members, key=lambda x: (-_completeness(x), -x.get("family_score", 0))):
            for cluster in clusters:
                if any(_same_event(e, rep) for rep in cluster):
                    cluster.append(e)
                    break
            else:
                clusters.append([e])
        for cluster in clusters:
            out.append(cluster[0] if len(cluster) == 1 else _merge_cluster(cluster))
    return out


# ============================================================================
# Curated merge
# ============================================================================

CURATED_FIELDS = (
    "id", "title", "date", "start", "end", "venue", "city", "cost",
    "cost_condition", "url", "indoor", "tags", "description", "image",
    "category", "ages", "why", "showtimes",
)


def load_curated_events(path, today):
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    items = data.get("events", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            d = date.fromisoformat(str(item.get("date", ""))[:10])
        except Exception:
            continue
        if d < today:
            continue
        if CURATED_DROP_RE.search(clean_title(item.get("title", ""))):
            continue
        out.append(item)
    return out


def curated_paths(directory=None, primary=None):
    """Lane curated files plus the primary curated_events.json (primary last)."""
    directory = CURATED_DIR if directory is None else directory
    primary = CURATED if primary is None else primary
    paths = sorted(directory.glob("*.json")) if directory.exists() else []
    if primary.exists() and primary not in paths:
        paths.append(primary)
    return paths


def _merge_curated_item(base, extra):
    merged = dict(base)
    for key, value in extra.items():
        if value not in ("", None, [], {}) or key not in merged:
            merged[key] = value
    return merged


def load_curated_sources(today, paths=None):
    """Load every curated file and collapse same-date near-duplicate items.

    Later files (primary curated_events.json last) win on conflicting fields;
    earlier items fill fields the later one leaves empty.
    """
    items = []
    for path in (curated_paths() if paths is None else paths):
        for item in load_curated_events(path, today):
            match_idx = None
            for idx, existing in enumerate(items):
                if str(existing.get("date", ""))[:10] != str(item.get("date", ""))[:10]:
                    continue
                same_title = title_key(existing.get("title", "")) == title_key(item.get("title", ""))
                similar = titles_similar(existing.get("title", ""), item.get("title", ""))
                shared = _shared_title_tokens(existing, item)
                same_url = bool(existing.get("url") and item.get("url")
                                and existing["url"] == item["url"])
                if (same_url and same_title) or (_location_compatible(existing, item) and (
                        same_title
                        or (similar and not _title_conflict(existing, item))
                        or (shared and not _title_conflict(existing, item)))):
                    match_idx = idx
                    break
            if match_idx is None:
                items.append(dict(item))
            else:
                items[match_idx] = _merge_curated_item(items[match_idx], item)
    return items


def _curated_match_score(curated, e):
    score = 0
    if curated.get("url") and e.get("url") and curated["url"] == e["url"]:
        score += 10
    if not _location_compatible(curated, e):
        return score
    if titles_similar(curated.get("title", ""), e.get("title", "")):
        score += 6
    elif title_key(curated.get("title", "")) == title_key(e.get("title", "")):
        score += 6
    else:
        if not _sports_conflict(curated.get("title", ""), e.get("title", "")):
            shared = _shared_title_tokens(curated, e)
            if len(shared) >= 2 or any(len(t) >= 8 for t in shared):
                score += 6
    if curated.get("venue") and e.get("venue") and _venue_compatible(curated, e):
        score += 3
    if curated.get("start") and e.get("start") and time_key(curated["start"]) == time_key(e["start"]):
        score += 2
    return score


def merge_curated(events, curated, wkmap, today):
    """Apply curated overrides; curated values win and past dates expire."""
    by_date = defaultdict(list)
    for idx, e in enumerate(events):
        if e.get("date"):
            by_date[e["date"]].append(idx)
    used = set()
    removed = set()
    added = []
    for item in curated:
        date_str = str(item.get("date", ""))[:10]
        try:
            d = date.fromisoformat(date_str)
        except Exception:
            continue
        if d < today:
            continue
        scored = []
        for idx in by_date.get(date_str, []):
            if idx in used or idx in removed:
                continue
            score = _curated_match_score(item, events[idx])
            if score >= 6:
                scored.append((score, idx))
        scored.sort(key=lambda x: (-x[0], x[1]))
        if scored:
            best_idx = scored[0][1]
            merged = dict(events[best_idx])
            curated_fields = set(merged.get("_curated_fields") or [])
            for field in CURATED_FIELDS:
                if field not in item:
                    continue
                value = item[field]
                if field == "why":
                    merged[field] = value
                    curated_fields.add(field)
                    continue
                if field == "showtimes":
                    normalized = _normalize_showtimes(value)
                    if normalized:
                        merged["showtimes"] = normalized
                        curated_fields.add("showtimes")
                    continue
                if value in ("", None, []) and merged.get(field) not in ("", None, []):
                    continue
                merged[field] = value
                curated_fields.add(field)
            merged["editor_pick"] = True
            merged["_curated_fields"] = curated_fields
            if "why" in item:
                merged["_curated_why"] = item["why"]
            sources = set(merged.get("_sources") or []) | {"curated"}
            for score, idx in scored[1:]:
                donor = events[idx]
                sources.update(donor.get("_sources") or [])
                for field in ("start", "end", "venue", "city", "cost", "cost_condition",
                              "url", "image", "ages", "category", "indoor", "tags"):
                    if not merged.get(field) and donor.get(field):
                        merged[field] = donor[field]
                if not merged.get("showtimes") and donor.get("showtimes"):
                    merged["showtimes"] = _normalize_showtimes(donor["showtimes"])
                if donor.get("description") and len(donor["description"]) > len(merged.get("description") or ""):
                    merged["description"] = donor["description"]
                removed.add(idx)
            if merged.get("showtimes"):
                first = merged["showtimes"][0]
                if "showtimes" not in curated_fields and time_key(merged.get("start", "")) == time_key(first["start"]):
                    if merged.get("end"):
                        first["end"] = _clean_session_end(first["start"], merged["end"])
                    if merged.get("url"):
                        first["url"] = merged["url"]
                merged["start"] = first["start"]
                merged["end"] = first["end"]
                merged["url"] = first["url"]
            merged["_sources"] = sorted(s for s in sources if s)
            events[best_idx] = merged
            used.add(best_idx)
        else:
            ev = {
                "id": item.get("id") or re.sub(r"[^a-z0-9]+", "-", norm(item.get("title", ""))).strip("-")[:60],
                "title": item.get("title", ""),
                "days": [wkmap[(d.month, d.day)]] if (d.month, d.day) in wkmap else [],
                "date": date_str,
                "start": item.get("start", "") or "Time TBA",
                "end": item.get("end", ""),
                "venue": item.get("venue", ""),
                "city": item.get("city", ""),
                "cost": item.get("cost", ""),
                "cost_condition": item.get("cost_condition", ""),
                "url": item.get("url", ""),
                "source": "curated",
                "indoor": item.get("indoor", None),
                "family_score": 0,
                "why": item.get("why", ""),
                "tags": list(item.get("tags", []) or []),
                "description": item.get("description", ""),
                "image": item.get("image", ""),
                "category": item.get("category", ""),
                "ages": item.get("ages", ""),
                "popularity_score": 0,
                "rank_score": 0,
                "rank_reasons": [],
                "recurring": False,
                "editor_pick": True,
                "_sources": ["curated"],
                "_curated_fields": {f for f in CURATED_FIELDS if f in item},
            }
            if "why" in item:
                ev["_curated_why"] = item["why"]
            if item.get("showtimes"):
                normalized = _normalize_showtimes(item.get("showtimes"))
                if normalized:
                    ev["showtimes"] = normalized
                    ev["start"] = normalized[0]["start"]
                    ev["end"] = normalized[0]["end"]
                    ev["url"] = normalized[0]["url"]
            added.append(ev)
    return [e for i, e in enumerate(events) if i not in removed] + added

KNOWN_VENUE_TITLE_RE = sorted(VENUE_CITY, key=len, reverse=True)


def split_title_venue(title, venue, city):
    """Move a trailing known venue out of a title when the venue field is empty."""
    if venue or not title:
        return title, venue, city
    for key in KNOWN_VENUE_TITLE_RE:
        pattern = (r"[,:\-–—]?\s*" + re.escape(key) +
                   r"(?:\s*,\s*[A-Za-z .'-]{2,25})?\s*$")
        m = re.search(pattern, title, flags=re.I)
        if m and m.start() >= 10:
            found = title[m.start():].strip(" ,:-–—")
            new_title = title[:m.start()].rstrip(" ,:-–—")
            if (len(new_title) >= 8
                    and not re.search(r"\b(?:at|in|on|to|of|for|with|and|&|the|a|an)\s*$", new_title, re.I)):
                return new_title, found, city or VENUE_CITY[key]
    return title, venue, city


AGGREGATOR_SOURCES = {
    "raleighparent", "kidsoutandabout", "macaronikid", "reddit", "reddit_raleigh",
    "fun4raleighkids", "familyweekendguide", "rdunow", "midtownmag", "raleighmag",
    "raleighmomclub", "allevents", "hollyspringsdaily", "eventsraleigh",
    "eventsraleigh_html", "visitraleigh", "visitchapelhill",
}
CURATED_DROP_RE = re.compile(
    r"\b(?:sports?\s+cards?|card\s+show|tcg|trading[- ]cards?|collector'?s?\s+roadshow|"
    r"consignment(?:\s+sale)?|boat\s+show|deer\s+(?:classic|expo)|hunting\s+(?:show|expo)|"
    r"gun\s+show|school'?s?\s+out\s+camp|no\s+school\s+hangout|kids?\s+night\s+out|"
    r"parents?'?\s+night\s+out|camp)\b", re.I)
AGGREGATOR_DATE_SOURCES = AGGREGATOR_SOURCES
AGGREGATOR_DOMAINS = (
    "macaronikid.com", "raleighparent.com", "kidsoutandabout.com",
    "fun4raleighkids.com", "allevents.in", "events.raleigh.com",
    "visitraleigh.com", "visitchapelhill.org", "familyweekendguide.com",
    "rdunow.com", "midtownmag.com", "raleighmag.com", "raleighmomclub.com",
    "reddit.com", "hollyspringsdaily.com", "eventbrite.com",
)


def _is_aggregator_source(source):
    src = norm(source)
    return src in AGGREGATOR_SOURCES or "aggregator" in src or "reddit" in src


def _is_aggregator_url(url):
    u = norm(url)
    return any(dom in u for dom in AGGREGATOR_DOMAINS)


def _source_trust(e):
    if e.get("editor_pick") or norm(e.get("source", "")) == "curated":
        return 0
    return 2 if _is_aggregator_source(e.get("source", "")) else 1


def drop_curated_date_conflicts(events, curated):
    """Drop an unverified aggregator row when a verified curated event with
    the same title, place, and confirmed start time sits one day away (a known
    aggregator date error), donating its image/copy to the curated event
    first. Official venue rows and curated dates are left alone."""
    verified = []
    for c in curated or []:
        if not (c.get("verified_at") or c.get("source_urls") or c.get("url")):
            continue
        try:
            cd = date.fromisoformat(str(c.get("date", ""))[:10])
        except Exception:
            continue
        ck = time_key(c.get("start", ""))
        if not re.fullmatch(r"\d{2}:\d{2}", ck or ""):
            continue
        verified.append((c, cd, ck))
    if not verified:
        return events
    kept = []
    for e in events:
        if e.get("editor_pick") or not e.get("date") or not _is_aggregator_source(e.get("source", "")):
            kept.append(e)
            continue
        try:
            ed = date.fromisoformat(e["date"])
        except Exception:
            kept.append(e)
            continue
        ek = time_key(e.get("start", ""))
        if not re.fullmatch(r"\d{2}:\d{2}", ek or ""):
            kept.append(e)
            continue
        drop = False
        for c, cd, ck in verified:
            if abs((ed - cd).days) != 1 or ck != ek:
                continue
            if not _location_compatible(c, e):
                continue
            if (titles_similar(c.get("title", ""), e.get("title", ""))
                    or _show_title(c.get("title", "")) == _show_title(e.get("title", ""))):
                for field in ("description", "image", "cost", "ages"):
                    if not c.get(field) and e.get(field):
                        c[field] = e[field]
                    for merged in events:
                        if (merged.get("editor_pick") and merged.get("date") == str(c.get("date", ""))[:10]
                                and _location_compatible(merged, c)
                                and (titles_similar(merged.get("title", ""), c.get("title", ""))
                                     or _show_title(merged.get("title", "")) == _show_title(c.get("title", "")))):
                            if not merged.get(field) and e.get(field):
                                merged[field] = e[field]
                drop = True
                break
        if not drop:
            kept.append(e)
    return kept


def normalize_event(e, wkmap, feed_dates, today, notable_dates, range_start, range_end):
    """Normalize one raw/curated event; returns a list of event dicts."""
    raw_title = e.get("title", "")
    title = clean_title(raw_title)
    source = e.get("source", "")
    if source == "raleighparent":
        title = re.sub(r"\s+\d$", "", title).strip()
    if len(title) < 5:
        return []

    event_date = str(e.get("event_date") or "")[:10]
    date_hint = e.get("date_hint")
    day_hint = e.get("day_hint")
    candidates = []
    if event_date:
        try:
            d0 = date.fromisoformat(event_date)
        except ValueError:
            d0 = None
        if d0 and range_start <= d0 <= range_end:
            if is_notable_weekday(d0, e, notable_dates):
                md = (d0.month, d0.day)
                candidates.append((d0, [wkmap[md]] if md in wkmap else [], d0.isoformat()))
    elif date_hint:
        for d0 in resolve_dates(date_hint, range_start, range_end):
            if is_notable_weekday(d0, e, notable_dates):
                md = (d0.month, d0.day)
                candidates.append((d0, [wkmap[md]] if md in wkmap else [], d0.isoformat()))
    elif day_hint in ("fri", "sat", "sun"):
        candidates.append((None, [day_hint], ""))
    if not candidates:
        return []

    info = SOURCE_VENUE_INFO.get(source, {})
    venue = clean_venue(e.get("venue") or info.get("venue", ""))
    city = e.get("city") or ""
    if norm(city) in COUNTY_NAMES:
        city = ""
    if not city:
        city = detect_city({"city": "", "venue": venue, "title": title, "description": e.get("description", "")}) or info.get("city", "")
    else:
        city = TOWN_ALIASES.get(norm(city), city)
    if not city:
        city = info.get("city", "")
    title, venue, city = split_title_venue(title, venue, city)
    if city and venue:
        venue = re.sub(
            r",\s*(?:(?:downtown|west|east|north|south|midtown|uptown)\s+)?"
            + re.escape(city) + r"\s*$", "", venue, flags=re.I).strip() or venue

    desc = clean_event_description(e.get("description", ""), title, venue)
    image = e.get("image", "") or ""
    if not is_good_image_url(image):
        image = ""
    raw_cost = e.get("cost", "")
    ages = normalize_ages(e.get("ages", "")) or extract_ages(
        " ".join([title, desc, " ".join(e.get("tags", [])), raw_cost]))
    cost, cost_condition = split_cost_details(raw_cost)
    if not cost and "free" in {norm(t) for t in e.get("tags", [])}:
        cost = "Free"
    cost, free_cond = split_cost_condition(cost)
    if free_cond:
        cost_condition = "; ".join(x for x in [cost_condition, free_cond] if x)
    start = fmt_time(e.get("time_hint", ""))
    end = fmt_time(e.get("time_end", ""))
    if start == "12:00 AM" and (
            re.search(r"\btimes?\s*:?\s*(?:tbd|tba)\b", norm(desc))
            or (not e.get("editor_pick") and not end
                and not re.search(r"\b(?:midnight|new\s+year'?s?\s+eve|ball\s+drop|fireworks)\b",
                                  norm(title + " " + desc)))):
        start = "Time TBA"
    if is_all_day_span(start, end):
        start, end = "All day", ""
    if not start:
        start = "Time TBA"

    base_tags = [norm(t) for t in (e.get("tags") or []) if isinstance(t, str) and t.strip()]
    evt = {
        "id": e.get("id") or re.sub(r"[^a-z0-9]+", "-", norm(title)).strip("-")[:60],
        "title": title,
        "days": [],
        "date": "",
        "start": start,
        "end": end,
        "venue": venue,
        "city": city,
        "cost": cost,
        "cost_condition": cost_condition,
        "url": e.get("url", ""),
        "source": source,
        "indoor": None,
        "family_score": 0,
        "why": "",
        "tags": sorted(set(base_tags)),
        "description": desc,
        "image": image,
        "category": "",
        "ages": ages,
        "popularity_score": 0,
        "rank_score": 0,
        "rank_reasons": [],
        "recurring": False,
        "editor_pick": bool(e.get("editor_pick")),
        "_sources": [source] if source else [],
        "_reddit_rank": e.get("reddit_rank"),
        "_reddit_score": e.get("reddit_score", 0),
        "_curated_fields": set(e.get("_curated_fields") or []),
    }
    if "why" in e:
        evt["_curated_why"] = e.get("why")

    # Derived fields (curated values win when present).
    if "category" not in evt["_curated_fields"]:
        evt["category"] = classify_category(evt)
    else:
        evt["category"] = e.get("category", "") or classify_category(evt)
    if "indoor" not in evt["_curated_fields"]:
        evt["indoor"] = detect_indoor(evt, info)
    else:
        evt["indoor"] = e.get("indoor", None)
    if "ages" not in evt["_curated_fields"]:
        evt["ages"] = ages
    if "description" not in evt["_curated_fields"]:
        evt["description"] = desc
    if "image" not in evt["_curated_fields"]:
        evt["image"] = image
    if "tags" not in evt["_curated_fields"]:
        tag_set = set(evt["tags"])
        if is_unconditional_free(evt["cost"]):
            tag_set.add("free")
        elif evt["cost"]:
            tag_set = {t for t in tag_set if norm(t) != "free"}
        if any(k in norm(" ".join([evt["title"], evt["venue"], evt["description"]])) for k in SCARY_KEYWORDS):
            tag_set.add("scary")
        if HOLIDAY_RE.search(norm(" ".join([evt["title"], evt["description"], " ".join(evt["tags"])]))):
            tag_set.add("holiday")
        if evt["indoor"] is True:
            tag_set.add("indoor")
        elif evt["indoor"] is False:
            tag_set.add("outdoor")
        tag_set |= extra_tags(evt)
        if evt["source"] == "reddit_raleigh":
            tag_set.add("reddit")
        evt["tags"] = sorted(tag_set)
    if "why" not in evt["_curated_fields"]:
        evt["why"] = ""

    out = []
    for d0, days, date_iso in candidates:
        item = dict(evt)
        item["days"] = days
        item["date"] = date_iso
        item["_weekday"] = bool(d0 and d0.weekday() < 4)
        item["_weekday_notable"] = bool(d0 and d0.weekday() < 4 and is_notable_weekday(d0, e, notable_dates))
        if d0 and d0.weekday() < 4:
            item["days"] = []
        out.append(item)
    return out


DATE_SPECIFIC_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday),?\s+"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2},?\s+\d{4}|"
    r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2},?\s+\d{4}\b", re.I)
EDITION_TOKENS = {"valentine", "halloween", "christmas", "holiday", "edition", "encore",
                  "touring", "anniversary", "special"}


def is_single_date_specific(text):
    if not text or not DATE_SPECIFIC_RE.search(text):
        return False
    if re.search(r"\b(?:through|until|continues|runs\s+through|ends|closing)\b", norm(text)):
        return False
    return True


def _edition_conflict(a, b):
    ta = set(re.findall(r"[a-z0-9]+", norm(a)))
    tb = set(re.findall(r"[a-z0-9]+", norm(b)))
    return bool((ta ^ tb) & EDITION_TOKENS)


def _run_match(a, b):
    if not _location_compatible(a, b):
        return False
    if _edition_conflict(a.get("title", ""), b.get("title", "")):
        return False
    if _title_conflict(a, b):
        return False
    if titles_similar(a.get("title", ""), b.get("title", "")):
        return True
    if _show_title(a.get("title", "")) == _show_title(b.get("title", "")):
        return True
    if _sports_conflict(a.get("title", ""), b.get("title", "")):
        return False
    shared = _shared_title_tokens(a, b)
    return len(shared) >= 2 or any(len(t) >= 8 for t in shared)


def propagate_run_fields(events):
    """Group multi-date runs, merge same-date duplicates, and share run copy."""
    clusters = []
    for e in events:
        for cluster in clusters:
            if any(_run_match(e, rep) for rep in cluster):
                cluster.append(e)
                break
        else:
            clusters.append([e])

    out = []
    for cluster in clusters:
        # Merge any same-date duplicates first.
        by_date = defaultdict(list)
        for e in cluster:
            by_date[e.get("date") or ""].append(e)
        merged_cluster = []
        for date_key, group in by_date.items():
            if len(group) == 1:
                merged_cluster.append(group[0])
            else:
                merged_cluster.append(_merge_cluster(group))
        cluster = merged_cluster

        curated_members = [e for e in cluster if e.get("editor_pick")]
        canonical = None
        if curated_members:
            canonical = sorted(curated_members, key=lambda e: (
                -_completeness(e), -_title_quality(e.get("title", ""))))[0]
        else:
            canonical = sorted(cluster, key=lambda e: (
                -_completeness(e), -_title_quality(e.get("title", ""))))[0]

        best_desc = ""
        best_image = ""
        best_why = ""
        if canonical.get("description") and not is_single_date_specific(canonical["description"]):
            best_desc = canonical["description"]
        if canonical.get("image"):
            best_image = canonical["image"]
        if canonical.get("why"):
            best_why = canonical["why"]
        for e in sorted(cluster, key=lambda x: -_completeness(x)):
            if not best_desc and e.get("description") and not is_single_date_specific(e["description"]):
                best_desc = e["description"]
            if not best_image and e.get("image"):
                best_image = e["image"]
            if not best_why and e.get("why"):
                best_why = e["why"]

        url_candidates = []
        for idx, e in enumerate(cluster):
            u = (e.get("url") or "").strip()
            if u.startswith("https://"):
                url_candidates.append((_source_trust(e), 1 if _is_aggregator_url(u) else 0, idx, u))
        best_url = sorted(url_candidates, key=lambda x: (x[0], x[1], x[2]))[0][3] if url_candidates else ""
        canonical_title = canonical.get("title", "")
        canonical_venue = canonical.get("venue", "")
        canonical_start_key = time_key(canonical.get("start", ""))
        curated_end = ""
        if "end" in (canonical.get("_curated_fields") or set()):
            curated_end = canonical.get("end", "") or ""
        canonical_date = str(canonical.get("date") or "")[:10]
        for e in cluster:
            if best_url:
                target_url = best_url
                event_date = str(e.get("date") or "")[:10]
                if (canonical_date and event_date and canonical_date != event_date
                        and canonical_date in best_url):
                    target_url = best_url.replace(canonical_date, event_date)
                existing_url = (e.get("url") or "").strip()
                if (not existing_url.startswith("https://")
                        or (_is_aggregator_url(existing_url) and not _is_aggregator_url(target_url))):
                    e["url"] = target_url
            if canonical_title:
                e["title"] = canonical_title
            if canonical_venue:
                e["venue"] = canonical_venue
            if best_desc and (not e.get("description") or is_single_date_specific(e.get("description", ""))):
                e["description"] = best_desc
            if best_image and not e.get("image"):
                e["image"] = best_image
            if best_why and not e.get("why"):
                e["why"] = best_why
            if curated_members:
                e["editor_pick"] = True
                fields = set(e.get("_curated_fields") or [])
                for field in ("title", "venue", "description", "image", "why",
                              "cost", "cost_condition", "category", "ages", "tags", "indoor"):
                    if canonical.get(field) not in ("", None, []):
                        e[field] = canonical[field]
                        fields.add(field)
                if curated_end and canonical_start_key:
                    if e.get("showtimes"):
                        for session in e["showtimes"]:
                            if time_key(session.get("start", "")) == canonical_start_key:
                                if not session.get("end"):
                                    session["end"] = curated_end
                                    fields.add("end")
                                break
                    elif not e.get("end") and time_key(e.get("start", "")) == canonical_start_key:
                        e["end"] = curated_end
                        fields.add("end")
                e["_curated_fields"] = fields
                if canonical.get("_curated_why") is not None:
                    e["_curated_why"] = canonical["_curated_why"]
            if e.get("showtimes"):
                _apply_sessions(e, e["showtimes"])
            out.append(e)
    return out


def finalize_events(events, feed_dates, today, strip_internal=True):
    """Recompute derived fields, recurring, scores, reasons, and why."""
    # Expire past dates.
    kept = []
    for e in events:
        if e.get("date"):
            try:
                if date.fromisoformat(e["date"]) < today:
                    continue
            except ValueError:
                pass
        kept.append(e)
    events = kept

    # Repair city / indoor / category / ages / tags / cost / times.
    for e in events:
        curated = e.get("_curated_fields") or set()
        info = SOURCE_VENUE_INFO.get(e.get("source", ""), {})
        if "title" not in curated:
            e["title"] = clean_title(e.get("title", ""))
        if "city" not in curated:
            city = e.get("city") or ""
            if norm(city) in COUNTY_NAMES:
                city = ""
            city = TOWN_ALIASES.get(norm(city), city)
            if not city:
                city = detect_city(e)
            e["city"] = city or info.get("city", "")
        if "venue" not in curated:
            venue = clean_venue(e.get("venue", "")) or info.get("venue", "")
            title, venue, city = split_title_venue(e.get("title", ""), venue, e.get("city", ""))
            if title and title != e.get("title", ""):
                e["title"] = title
            e["venue"] = venue
            if city and not e.get("city"):
                e["city"] = city
        if "description" not in curated:
            e["description"] = clean_event_description(
                e.get("description", ""), e.get("title", ""), e.get("venue", ""))
        if "image" not in curated:
            img = e.get("image", "") or ""
            e["image"] = img if is_good_image_url(img) else ""
        if "cost" not in curated:
            cost, cond = split_cost_details(e.get("cost", ""))
            cost, free_cond = split_cost_condition(cost)
            if free_cond:
                cond = "; ".join(x for x in [cond, free_cond] if x)
            e["cost"] = cost
            if "cost_condition" not in curated:
                e["cost_condition"] = cond
        if "start" not in curated:
            start = fmt_time(e.get("start", ""))
            end = fmt_time(e.get("end", ""))
            if is_all_day_span(start, end):
                start, end = "All day", ""
            e["start"] = start or "Time TBA"
            e["end"] = end
        if e.get("showtimes"):
            sessions = _normalize_showtimes(e.get("showtimes"))
            if len(sessions) >= 2:
                e["showtimes"] = sessions
                e["start"] = sessions[0]["start"]
                e["end"] = sessions[0]["end"]
                e["url"] = sessions[0]["url"]
            else:
                e.pop("showtimes", None)
                if sessions:
                    e["start"] = sessions[0]["start"]
                    e["end"] = sessions[0]["end"]
                    e["url"] = sessions[0]["url"]
        if "ages" not in curated:
            e["ages"] = normalize_ages(e.get("ages", "")) or extract_ages(
                " ".join([e.get("title", ""), e.get("description", ""),
                          " ".join(e.get("tags", [])), e.get("cost", ""), e.get("cost_condition", "")]))
        if "category" not in curated:
            e["category"] = classify_category(e)
        if "indoor" not in curated:
            e["indoor"] = detect_indoor(e, info)
        if "tags" not in curated:
            tag_set = {norm(t) for t in e.get("tags", []) if isinstance(t, str) and t.strip()}
            if is_unconditional_free(e.get("cost", "")):
                tag_set.add("free")
            elif e.get("cost"):
                tag_set = {t for t in tag_set if t != "free"}
            if any(k in norm(" ".join([e.get("title", ""), e.get("venue", ""), e.get("description", "")])) for k in SCARY_KEYWORDS):
                tag_set.add("scary")
            if HOLIDAY_RE.search(norm(" ".join([e.get("title", ""), e.get("description", ""), " ".join(e.get("tags", []))]))):
                tag_set.add("holiday")
            if e.get("indoor") is True:
                tag_set.add("indoor")
            elif e.get("indoor") is False:
                tag_set.add("outdoor")
            tag_set |= extra_tags(e)
            if e.get("source") == "reddit_raleigh":
                tag_set.add("reddit")
            e["tags"] = sorted(tag_set)
        if not e.get("id"):
            e["id"] = re.sub(r"[^a-z0-9]+", "-", norm(e.get("title", ""))).strip("-")[:60]

    # Date counts/spans per base title for recurring + multi-day detection.
    dates_by_title = defaultdict(set)
    for e in events:
        if e.get("date"):
            dates_by_title[base_title(e.get("title", ""))].add(e["date"])
    date_counts = {k: len(v) for k, v in dates_by_title.items()}
    date_spans = {}
    weekend_counts = {}
    for k, v in dates_by_title.items():
        ds = sorted(date.fromisoformat(x) for x in v)
        date_spans[k] = (ds[-1] - ds[0]).days if len(ds) >= 2 else 0
        weekend_counts[k] = len({(d.isocalendar()[0], d.isocalendar()[1]) for d in ds})

    recurring_title_re = re.compile(
        r"story\s?time|story\s+time|toddler\s+time|preschool\s+story|"
        r"open\s+studio|open\s+gym|farmers\s+market|storywalk")
    recurring_desc_re = re.compile(
        r"\bweekly\b|\bevery\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
        r"\bongoing\b|runs\s+through|select\s+saturdays|first\s+saturday|third\s+thursday")
    for e in events:
        key = base_title(e.get("title", ""))
        count = date_counts.get(key, 1)
        span = date_spans.get(key, 0)
        weekends = weekend_counts.get(key, 1)
        title_text = norm(e.get("title", ""))
        desc_text = norm(e.get("description", ""))
        e["recurring"] = bool(
            (count >= 2 and span >= 14)
            or (count >= 3 and span >= 7)
            or weekends >= 3
            or recurring_title_re.search(title_text)
            or recurring_desc_re.search(desc_text)
        )
        e["_last_chance"] = False
        if count >= 2 and not e["recurring"] and e.get("date"):
            max_date = max(dates_by_title.get(key, {e["date"]}))
            text = norm(" ".join([e.get("title", ""), e.get("description", "")]))
            explicit = None
            m = re.search(
                r"\b(?:through|until|ends|final\s+(?:night|day)|last\s+(?:night|day)|closing)\s+"
                r"(?:on\s+)?(january|february|march|april|may|june|july|august|september|october|november|december)"
                r"\s+(\d{1,2})(?:,\s*(\d{4}))?", text)
            if m:
                mon = {"january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
                       "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
                       "november": 11, "december": 12}[m.group(1)]
                year = int(m.group(3) or e["date"][:4])
                try:
                    explicit = date(year, mon, int(m.group(2))).isoformat()
                except ValueError:
                    explicit = None
            if explicit is None:
                m = re.search(
                    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)"
                    r"\s+(\d{1,2})(?:,\s*(\d{4}))?\s+is\s+the\s+(?:final|last)\s+(?:night|day)", text)
                if m:
                    mon = {"january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
                           "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
                           "november": 11, "december": 12}[m.group(1)]
                    year = int(m.group(3) or e["date"][:4])
                    try:
                        explicit = date(year, mon, int(m.group(2))).isoformat()
                    except ValueError:
                        explicit = None
            if explicit and e["date"] == explicit:
                e["_last_chance"] = True
            elif explicit is None and e["date"] == max_date and re.search(
                    r"\b(?:final\s+(?:night|day)|last\s+chance|closing\s+day|ends\s+(?:today|tomorrow|this\s+weekend))\b", text):
                e["_last_chance"] = True
        e["family_score"] = score_family(e)
        compute_rank(e, date_counts, feed_dates)
        if "why" not in (e.get("_curated_fields") or set()):
            e["why"] = make_why(e)

    # Clean internal fields before serialization.
    if strip_internal:
        for e in events:
            for k in list(e.keys()):
                if k.startswith("_"):
                    e.pop(k, None)
    return events, date_counts


def distribute_by_week(events, today, max_total=MAX_EVENTS):
    """Select events by weekend, highest value first.

    - Weekend buckets align to Fri-Sun, not rolling 7-day windows.
    - A routine programme gets at most one row per weekend (Saturday first,
      then Sunday, then Friday) and sits below specials.
    - Routine rows are capped per weekend and never fill a weekend as filler.
    - Curated/editor-pick events always survive quotas, score floors, and limits.
    """
    WEEK_QUOTAS = {
        0: 90, 1: 60, 2: 45, 3: 45,
        4: 35, 5: 35, 6: 35, 7: 35,
        8: 25, 9: 25, 10: 25, 11: 25, 12: 25,
    }
    DEFAULT_QUOTA = 20
    current_fri = _weekend_friday(today)

    def week_key(e):
        if not e.get("date"):
            return 0
        try:
            d = date.fromisoformat(e["date"])
        except Exception:
            return 0
        return max(0, (_weekend_friday(d) - current_fri).days // 7)

    def occurrence_key(e):
        when = e.get("date") or ",".join(e.get("days") or [])
        return (base_title(e.get("title", ""))[:80], when)

    curated_all = [e for e in events if e.get("editor_pick")]
    non_curated = [e for e in events if not e.get("editor_pick")]
    curated = []
    curated_sports_by_week = defaultdict(list)
    for e in curated_all:
        if is_sports_event(e):
            curated_sports_by_week[week_key(e)].append(e)
        else:
            curated.append(e)
    for wk, sports_rows in curated_sports_by_week.items():
        sports_rows.sort(key=lambda x: (
            -x.get("rank_score", 0), x.get("date", ""), x.get("title", "")))
        curated.extend(sports_rows[:MAX_SPORTS_PER_WEEKEND])
    selected = list(curated)

    by_week = defaultdict(list)
    for e in non_curated:
        if e.get("rank_score", 0) < MIN_RANK_SCORE:
            continue
        by_week[week_key(e)].append(e)

    for week in sorted(by_week.keys()):
        quota = WEEK_QUOTAS.get(week, DEFAULT_QUOTA)
        special_groups = defaultdict(list)
        sports_groups = defaultdict(list)
        routine_groups = defaultdict(list)
        for e in by_week[week]:
            if not has_core_facts(e):
                continue
            if is_routine_event(e):
                routine_groups[routine_programme_key(e)].append(e)
            elif is_sports_event(e):
                sports_groups[occurrence_key(e)].append(e)
            else:
                special_groups[occurrence_key(e)].append(e)

        routine_reps = []
        for group in routine_groups.values():
            rep = sorted(group, key=lambda x: (
                -x.get("rank_score", 0), _weekend_day_rank(x.get("date", "")),
                x.get("date", ""), x.get("title", "")))[0]
            routine_reps.append(rep)
        routine_reps.sort(key=lambda x: (-x.get("rank_score", 0), x.get("date", ""),
                                         x.get("title", "")))
        routine_cap = 0
        if routine_reps:
            routine_cap = min(
                MAX_ROUTINE_PER_WEEKEND,
                max(1, int(quota * MAX_ROUTINE_SHARE_OF_QUOTA)))

        week_groups = 0
        ordered_specials = sorted(
            special_groups.values(),
            key=lambda g: -max(x.get("rank_score", 0) for x in g))
        for group in ordered_specials:
            if week_groups >= quota:
                break
            if len(selected) + len(group) > max_total:
                continue
            selected.extend(group)
            week_groups += 1

        sports_added = sum(1 for e in selected if e.get("editor_pick") and is_sports_event(e)
                           and week_key(e) == week)
        ordered_sports = sorted(
            sports_groups.values(),
            key=lambda g: -max(x.get("rank_score", 0) for x in g))
        for group in ordered_sports:
            if sports_added >= MAX_SPORTS_PER_WEEKEND or week_groups >= quota:
                break
            if len(selected) + len(group) > max_total:
                continue
            selected.extend(group)
            week_groups += 1
            sports_added += 1

        added_routine = 0
        for e in routine_reps:
            if added_routine >= routine_cap or week_groups >= quota:
                break
            if len(selected) + 1 > max_total:
                break
            selected.append(e)
            added_routine += 1
            week_groups += 1
        if len(selected) >= max_total:
            break

    selected.sort(key=lambda e: (e.get("date", "9999-99-99"), -e.get("rank_score", 0)))
    return selected

def select_events(events, today, range_info):
    if "days" in range_info.get("mode", ""):
        return distribute_by_week(events, today, max_total=MAX_EVENTS)
    curated_events = [e for e in events if e.get("editor_pick")]
    others = sorted([e for e in events if not e.get("editor_pick")],
                    key=lambda e: -e.get("rank_score", 0))
    selected = curated_events + others[:max(0, 100 - len(curated_events))]
    selected.sort(key=lambda e: (e.get("date", "9999-99-99"), -e.get("rank_score", 0)))
    return selected


def strip_internal_fields(events):
    for e in events:
        for k in list(e.keys()):
            if k.startswith("_"):
                e.pop(k, None)
    return events


def main(argv=None):
    parser = argparse.ArgumentParser(description="Curate and rank events into events.json")
    parser.add_argument("--no-enrich", action="store_true",
                        help="Skip event-page enrichment fetches")
    parser.add_argument("--enrich-cap", type=int, default=None,
                        help="Maximum event pages fetched this run")
    parser.add_argument("--today", default="", help="Override today (YYYY-MM-DD)")
    args = parser.parse_args(argv)

    if not RAW.exists():
        raise SystemExit("run scripts/fetch_events.py first — no raw_events.json")
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    today = date.fromisoformat(args.today) if args.today else today_et()
    wkmap = weekend_day_map(raw)
    feed_dates = set()
    wk = raw.get("weekend", {})
    try:
        feed_fri = date.fromisoformat(wk["fri"])
        feed_dates = {(feed_fri + timedelta(days=i)).isoformat() for i in range(3)}
    except Exception:
        feed_dates = set()
    range_info = raw.get("range", {})
    try:
        range_start = date.fromisoformat(range_info["start"]) if range_info.get("start") else today
        range_end = date.fromisoformat(range_info["end"]) if range_info.get("end") else today + timedelta(days=90)
    except Exception:
        range_start, range_end = today, today + timedelta(days=90)
    notable_dates = notable_weekday_dates(today.year)

    events = []
    excluded_count = 0
    seen = set()
    for e in clean_listings(raw.get("raw_events", [])):
        for evt in normalize_event(e, wkmap, feed_dates, today, notable_dates, range_start, range_end):
            reason = exclusion_reason(evt)
            if reason:
                excluded_count += 1
                continue
            key = (norm(evt["title"]), evt["date"], norm(evt["venue"]), norm(evt["city"]),
                   time_key(evt["start"]), evt["source"] if evt["date"] else None)
            if key in seen:
                continue
            seen.add(key)
            evt["family_score"] = score_family(evt)
            events.append(evt)

    events = resolve_fact_conflicts(events)
    events = merge_duplicate_events(events)

    curated = load_curated_sources(today)
    if curated:
        events = merge_curated(events, curated, wkmap, today)
        events = drop_curated_date_conflicts(events, curated)
    events = propagate_run_fields(events)

    events, _ = finalize_events(events, feed_dates, today, strip_internal=False)
    enforce_weekend_ranking(events)

    # Extend range if curated events reach beyond the scraped window.
    max_date = max((e["date"] for e in events if e.get("date")), default="")
    if max_date:
        try:
            dmax = date.fromisoformat(max_date)
            if dmax > range_end:
                range_end = dmax
        except ValueError:
            pass

    selected = select_events(events, today, range_info)

    enrich_cap = args.enrich_cap
    if enrich_cap is None:
        try:
            enrich_cap = int(os.environ.get("ENRICH_CAP", ENRICH_CAP))
        except ValueError:
            enrich_cap = ENRICH_CAP
    enrich_disabled = args.no_enrich or os.environ.get("ENRICH", "1") == "0"
    enrich_stats = None
    if not enrich_disabled and enrich_cap > 0:
        enrich_stats = enrich_events(selected, cache_path=ENRICH_CACHE, today=today,
                                     cap=enrich_cap)
        if enrich_stats.get("filled"):
            events, _ = finalize_events(events, feed_dates, today, strip_internal=False)
            enforce_weekend_ranking(events)
            selected = select_events(events, today, range_info)

    selected = strip_internal_fields(selected)

    OUT.write_text(json.dumps({
        "generated_at": datetime.now(ET).isoformat(timespec="seconds"),
        "weekend": raw.get("weekend", {}),
        "range": {"start": range_start.isoformat(), "end": range_end.isoformat(),
                  "mode": range_info.get("mode", "90days")},
        "events": selected,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"wrote {OUT} ({len(selected)} family-friendly events)")
    print(f"Excluded {excluded_count} non-family/non-event listings")
    if curated:
        print(f"Merged {len(curated)} curated event(s)")
    if enrich_stats is not None:
        print(f"Enrichment: fetched {enrich_stats['fetched']}, cache hits {enrich_stats['cache_hits']}, "
              f"filled {enrich_stats['filled']}, failed {enrich_stats['failed']}")


if __name__ == "__main__":
    main()
