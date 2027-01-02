#!/usr/bin/env python3
"""Weekend quality report and regression gate for data/events.json.

Prints, for each of the next 12 weekends: distinct outings, how many are worth
planning around, recurring share, field completeness, duplicate counts, and
source variety, plus an overall summary.

--check fails on regressions versus the committed baseline, on exact or near
duplicates, and on impossible dates.

Usage:
    python scripts/quality_report.py
    python scripts/quality_report.py --check
    python scripts/quality_report.py --update-baseline
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

if __package__:
    from .event_utils import (
        clean_title, detect_city, distance_from_home, norm, title_key, titles_similar,
        today_et,
    )
else:
    from event_utils import (
        clean_title, detect_city, distance_from_home, norm, title_key, titles_similar,
        today_et,
    )

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "data" / "events.json"
BASELINE = ROOT / "data" / "quality_baseline.json"

REPORT_WEEKENDS = 12
WORTH_MIN_DESC = 40
WORTH_MAX_MILES = 45
CONFIRMED_TIME_RE = re.compile(r"^\d{1,2}:\d{2}\s*[AP]M$")

# Regression tolerances for --check against the committed baseline.
TOLERANCE_WORTH_TOTAL = 0
TOLERANCE_RECURRING_SHARE = 0.05
TOLERANCE_COMPLETENESS = 0.03
TOLERANCE_SOURCE_VARIETY_FRACTION = 0.25
TOLERANCE_TOP_SOURCE_SHARE = 0.10
TOLERANCE_WEEKEND_COMPLETENESS = 0.15

SPECIAL_REASONS = {"one weekend only", "last chance"}
SPECIAL_TAGS = {"holiday", "seasonal", "special", "festival", "marquee", "scary"}
ROUTINE_PROGRAMME_RE = re.compile(
    r"\b(?:craft\s+and\s+learn|ready,?\s*set,?\s*school|baby\s+(?:move|time|story|class)|"
    r"toddler\s+(?:time|story|class)|preschool\s+(?:story|class|time)|"
    r"open\s+gym|open\s+studio|farmers\s+market|storywalk|story\s?time|"
    r"public\s+tour|art\s+on\s+the\s+dot)\b")
SPECIAL_TITLE_RE = re.compile(
    r"\b(?:festival|fest|fair|parade|celebration|carnival|circus|special|holiday|"
    r"valentine|easter|spring|black\s+history|mlk|kwanzaa|lunar|new\s+year|anniversary|"
    r"encore|tournament|exhibit|showcase|recital|concert|show|performance|"
    r"storytelling|storyteller|puppet|magic|science|train|model|lego)\b", re.I)

ADULT_WORTH_RE = re.compile(
    r"\b(?:bar|tavern|grill|brewery|brewing|taproom|winery|wine|cocktail|"
    r"nightclub|nightlife|jam\s+band|comedy|trivia|lecture|seminar|panel|"
    r"member\s+meetup|clinic|consignment|tcg|trading\s+cards?|"
    r"kings|tin\s+roof|peak\s+of\s+the\s+vine|abbey\s+road)\b")

COMPLETENESS_FIELDS = ("description", "time", "cost", "image", "venue", "city", "url", "ages")
WORTH_REQUIRED_FIELDS = ("description", "time", "cost", "image", "venue", "url")
VS_RE = re.compile(r"\b(.+?)\s+vs\.?\s+(.+)$", re.I)


def confirmed_time(e):
    values = [e.get("start", "")]
    for session in e.get("showtimes") or []:
        if isinstance(session, dict):
            values.append(session.get("start", ""))
        elif isinstance(session, str):
            values.append(session)
    return any(CONFIRMED_TIME_RE.match((v or "").strip()) for v in values)


def has_cost_info(e):
    if e.get("cost") or e.get("cost_condition"):
        return True
    return "free" in {norm(t) for t in e.get("tags") or []}


def is_close(e):
    city = e.get("city") or detect_city(e)
    dist = distance_from_home(city)
    return dist is not None and dist <= WORTH_MAX_MILES


def is_special(e):
    if e.get("editor_pick"):
        return True
    if ROUTINE_PROGRAMME_RE.search(norm(e.get("title", ""))):
        return False
    if not e.get("recurring"):
        return True
    reasons = {norm(r) for r in e.get("rank_reasons") or []}
    if reasons & SPECIAL_REASONS:
        return True
    if e.get("category") in {"festivals", "shows", "sports"}:
        return True
    tags = {norm(t) for t in e.get("tags") or []}
    if tags & SPECIAL_TAGS:
        return True
    return bool(SPECIAL_TITLE_RE.search(norm(e.get("title", ""))))


def field_present(e, field):
    if field == "description":
        return len(e.get("description") or "") >= WORTH_MIN_DESC
    if field == "time":
        return confirmed_time(e)
    if field == "cost":
        return has_cost_info(e)
    if field == "image":
        return (e.get("image") or "").startswith("https://")
    if field == "url":
        return (e.get("url") or "").startswith("https://")
    return bool((e.get(field) or "").strip())


def is_family_friendly(e):
    text = norm(" ".join([e.get("title", ""), e.get("venue", "")]))
    if re.search(r"\b(?:family|kids?|children|toddler|preschool|all\s+ages)\b", norm(e.get("title", ""))):
        return True
    return not ADULT_WORTH_RE.search(text)


def is_worth_planning(e):
    return (
        is_special(e)
        and is_close(e)
        and is_family_friendly(e)
        and all(field_present(e, field) for field in WORTH_REQUIRED_FIELDS)
    )


def time_key(value):
    m = re.search(r"(\d{1,2}):(\d{2})\s*([AP]M)", (value or "").upper())
    if not m:
        return ""
    hour = int(m.group(1)) % 12
    if m.group(3) == "PM":
        hour += 12
    return f"{hour:02d}:{m.group(2)}"


def _times_compatible(a, b):
    ta, tb = time_key(a.get("start", "")), time_key(b.get("start", ""))
    return not ta or not tb or ta == tb


def _sports_conflict(a, b):
    ma, mb = VS_RE.search(clean_title(a.get("title", ""))), VS_RE.search(clean_title(b.get("title", "")))
    if not (ma and mb):
        return False
    oa = {t for t in re.findall(r"[a-z0-9]+", norm(ma.group(2))) if len(t) >= 3}
    ob = {t for t in re.findall(r"[a-z0-9]+", norm(mb.group(2))) if len(t) >= 3}
    return bool(oa and ob and oa != ob)


def _locations_overlap(a, b):
    ca, cb = norm(a.get("city")), norm(b.get("city"))
    if ca and cb and ca != cb:
        return False
    va, vb = norm(a.get("venue")), norm(b.get("venue"))
    if not va or not vb:
        return True
    if va == vb or va in vb or vb in va:
        return True
    generic = {
        "the", "and", "center", "museum", "library", "regional", "community", "park",
        "theatre", "theater", "school", "church", "arts", "recreation", "north",
        "carolina", "south", "east", "west", "downtown", "public", "state", "street",
        "road", "drive", "county", "city", "town", "main", "gallery", "hall", "room",
    }
    ta = {t for t in re.findall(r"[a-z0-9]+", va) if len(t) > 4 and t not in generic}
    tb = {t for t in re.findall(r"[a-z0-9]+", vb) if len(t) > 4 and t not in generic}
    return bool(ta & tb) or ca == cb


def find_duplicates(events):
    """Return (exact, near) duplicate groups; each group is a list of events."""
    exact, near = [], []
    by_date = defaultdict(list)
    for e in events:
        if e.get("date"):
            by_date[e["date"]].append(e)
    for _date, rows in sorted(by_date.items()):
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, b = rows[i], rows[j]
                same_title = title_key(a.get("title", "")) == title_key(b.get("title", ""))
                similar = same_title or titles_similar(a.get("title", ""), b.get("title", ""))
                if not similar:
                    continue
                if not _times_compatible(a, b) or _sports_conflict(a, b):
                    continue
                if not _locations_overlap(a, b):
                    continue
                same_place = (
                    norm(a.get("venue")) == norm(b.get("venue"))
                    and norm(a.get("city")) == norm(b.get("city"))
                )
                same_time = time_key(a.get("start", "")) == time_key(b.get("start", ""))
                if same_title and same_place and same_time:
                    exact.append([a, b])
                else:
                    near.append([a, b])
    return exact, near


def earliest_allowed_date(today):
    """Today, or the Friday of the current weekend while that weekend is live."""
    if today.weekday() >= 4:
        return today - timedelta(days=today.weekday() - 4)
    return today


def impossible_dates(events, today, range_end=None):
    out = []
    earliest = earliest_allowed_date(today)
    for e in events:
        raw = str(e.get("date") or "")
        if not raw:
            out.append({"title": e.get("title", ""), "date": raw, "reason": "missing date"})
            continue
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            out.append({"title": e.get("title", ""), "date": raw, "reason": "invalid calendar date"})
            continue
        if d < earliest:
            out.append({"title": e.get("title", ""), "date": raw, "reason": "date before current weekend"})
        elif range_end and d > range_end:
            out.append({"title": e.get("title", ""), "date": raw, "reason": "date beyond feed range"})
        for day in e.get("days") or []:
            if day not in ("fri", "sat", "sun"):
                out.append({"title": e.get("title", ""), "date": raw, "reason": f"invalid days value {day!r}"})
    return out


def weekend_fridays(today, count=REPORT_WEEKENDS):
    if today.weekday() >= 4:
        fri = today - timedelta(days=today.weekday() - 4)
    else:
        fri = today + timedelta(days=4 - today.weekday())
    return [fri + timedelta(days=7 * i) for i in range(count)]


def _share(count, total):
    return round(count / total, 3) if total else 0.0


def build_report(data, today=None, count=REPORT_WEEKENDS):
    today = today or today_et()
    events = data.get("events", []) if isinstance(data, dict) else data
    range_info = data.get("range", {}) if isinstance(data, dict) else {}
    range_end = None
    if range_info.get("end"):
        try:
            range_end = date.fromisoformat(range_info["end"])
        except ValueError:
            range_end = None

    exact, near = find_duplicates(events)
    dup_dates = defaultdict(lambda: {"exact": 0, "near": 0})
    for group in exact:
        dup_dates[group[0].get("date", "")]["exact"] += 1
    for group in near:
        dup_dates[group[0].get("date", "")]["near"] += 1

    weekends = {}
    all_rows = []
    today_iso = today.isoformat()
    for fri in weekend_fridays(today, count):
        dates = [(fri + timedelta(days=i)).isoformat() for i in range(3)]
        rows = [e for e in events if e.get("date") in dates and e.get("date") >= today_iso]
        all_rows.extend(rows)
        titles = {title_key(e.get("title", "")) for e in rows}
        worth = {title_key(e.get("title", "")) for e in rows if is_worth_planning(e)}
        recurring = sum(1 for e in rows if e.get("recurring"))
        completeness = {
            field: _share(sum(1 for e in rows if field_present(e, field)), len(rows))
            for field in COMPLETENESS_FIELDS
        }
        complete_all = _share(
            sum(1 for e in rows if all(field_present(e, f) for f in WORTH_REQUIRED_FIELDS)),
            len(rows))
        sources = Counter(e.get("source") or "unknown" for e in rows)
        distinct_sources = len(sources)
        top_share = round(max(sources.values()) / len(rows), 3) if rows else 0.0
        weekends[fri.isoformat()] = {
            "rows": len(rows),
            "distinct_outings": len(titles),
            "worth_planning": len(worth),
            "recurring_share": _share(recurring, len(rows)),
            "completeness": completeness,
            "complete_share": complete_all,
            "duplicates": {
                "exact": sum(dup_dates[d]["exact"] for d in dates),
                "near": sum(dup_dates[d]["near"] for d in dates),
            },
            "source_variety": {
                "distinct_sources": distinct_sources,
                "top_source": sources.most_common(1)[0][0] if sources else "",
                "top_source_share": top_share,
            },
        }

    overall_sources = Counter(e.get("source") or "unknown" for e in all_rows)
    overall = {
        "weekends": count,
        "rows": len(all_rows),
        "distinct_outings": len({title_key(e.get("title", "")) for e in all_rows}),
        "worth_planning": sum(w["worth_planning"] for w in weekends.values()),
        "recurring_share": _share(
            sum(1 for e in all_rows if e.get("recurring")), len(all_rows)),
        "completeness": {
            field: _share(sum(1 for e in all_rows if field_present(e, field)), len(all_rows))
            for field in COMPLETENESS_FIELDS
        },
        "complete_share": _share(
            sum(1 for e in all_rows if all(field_present(e, f) for f in WORTH_REQUIRED_FIELDS)),
            len(all_rows)),
        "duplicates": {"exact": len(exact), "near": len(near)},
        "source_variety": {
            "distinct_sources": len(overall_sources),
            "top_source": overall_sources.most_common(1)[0][0] if overall_sources else "",
            "top_source_share": round(
                max(overall_sources.values()) / len(all_rows), 3) if all_rows else 0.0,
        },
        "weakest_weekends": sorted(
            ({"weekend": k, "worth_planning": v["worth_planning"],
              "distinct_outings": v["distinct_outings"]} for k, v in weekends.items()),
            key=lambda x: (x["worth_planning"], x["distinct_outings"]))[:3],
    }
    return {
        "generated_for": today.isoformat(),
        "weekends": weekends,
        "overall": overall,
        "duplicate_details": [
            {"kind": kind, "date": g[0].get("date", ""),
             "titles": [x.get("title", "") for x in g]}
            for kind, groups in (("exact", exact), ("near", near)) for g in groups
        ],
        "impossible_dates": impossible_dates(events, today, range_end),
    }


def check_report(report, baseline):
    """Return list of regression/failure messages (empty means pass)."""
    failures = []
    for item in report["duplicate_details"]:
        failures.append(
            f"{item['kind']} duplicate on {item['date']}: {' / '.join(item['titles'])}")
    for item in report["impossible_dates"]:
        failures.append(f"impossible date: {item['title']} ({item['date']}): {item['reason']}")
    if not baseline:
        return failures
    base_weekends = baseline.get("weekends") or {}
    cur_weekends = report["weekends"]
    shared = [k for k in sorted(base_weekends) if k in cur_weekends]
    for key in sorted(base_weekends):
        if key not in cur_weekends:
            continue
        b, c = base_weekends[key], cur_weekends[key]
        if c["worth_planning"] < b["worth_planning"]:
            failures.append(
                f"regression {key}: worth_planning {b['worth_planning']} -> {c['worth_planning']}")
        if c["recurring_share"] > b["recurring_share"] + TOLERANCE_RECURRING_SHARE:
            failures.append(
                f"regression {key}: recurring_share {b['recurring_share']} -> {c['recurring_share']}")
        if b.get("rows", 0) >= 10 and c.get("rows", 0) >= 10:
            for field in COMPLETENESS_FIELDS:
                bv = b.get("completeness", {}).get(field, 0.0)
                cv = c.get("completeness", {}).get(field, 0.0)
                if cv < bv - TOLERANCE_WEEKEND_COMPLETENESS:
                    failures.append(f"regression {key}: {field} completeness {bv} -> {cv}")
    if shared:
        b_over = baseline.get("overall", {})
        base_worth = sum(base_weekends[k]["worth_planning"] for k in shared)
        cur_worth = sum(cur_weekends[k]["worth_planning"] for k in shared)
        if cur_worth < base_worth - TOLERANCE_WORTH_TOTAL:
            failures.append(
                f"regression overall: worth_planning {base_worth} -> {cur_worth} on shared weekends")
        for field in COMPLETENESS_FIELDS:
            base_rows = sum(base_weekends[k]["rows"] for k in shared)
            cur_rows = sum(cur_weekends[k]["rows"] for k in shared)
            base_share = (sum(base_weekends[k]["completeness"][field] * base_weekends[k]["rows"]
                              for k in shared) / base_rows) if base_rows else 0.0
            cur_share = (sum(cur_weekends[k]["completeness"][field] * cur_weekends[k]["rows"]
                             for k in shared) / cur_rows) if cur_rows else 0.0
            if cur_share < base_share - TOLERANCE_COMPLETENESS:
                failures.append(
                    f"regression overall: {field} completeness {base_share:.3f} -> {cur_share:.3f}")
        base_sources = b_over.get("source_variety", {}).get("distinct_sources", 0)
        cur_sources = report["overall"]["source_variety"]["distinct_sources"]
        if cur_sources < base_sources * (1 - TOLERANCE_SOURCE_VARIETY_FRACTION):
            failures.append(
                f"regression overall: distinct sources {base_sources} -> {cur_sources}")
        base_top = b_over.get("source_variety", {}).get("top_source_share", 0.0)
        cur_top = report["overall"]["source_variety"]["top_source_share"]
        if cur_top > base_top + TOLERANCE_TOP_SOURCE_SHARE:
            failures.append(
                f"regression overall: top source share {base_top} -> {cur_top}")
    return failures


def format_report(report):
    lines = []
    lines.append(f"Quality report for {report['generated_for']} "
                 f"(next {report['overall']['weekends']} weekends)")
    header = ("weekend      rows outings worth  rec%  desc  time  cost  img   city  srcs top%")
    lines.append(header)
    lines.append("-" * len(header))
    for fri, w in report["weekends"].items():
        comp = w["completeness"]
        lines.append(
            f"{fri}  {w['rows']:>4} {w['distinct_outings']:>7} {w['worth_planning']:>5} "
            f"{int(round(w['recurring_share'] * 100)):>4}% "
            f"{int(round(comp['description'] * 100)):>5}% "
            f"{int(round(comp['time'] * 100)):>5}% "
            f"{int(round(comp['cost'] * 100)):>5}% "
            f"{int(round(comp['image'] * 100)):>5}% "
            f"{int(round(comp['city'] * 100)):>5}% "
            f"{w['source_variety']['distinct_sources']:>4} "
            f"{int(round(w['source_variety']['top_source_share'] * 100)):>4}%")
    o = report["overall"]
    lines.append("")
    lines.append(
        f"Overall: {o['rows']} rows, {o['distinct_outings']} distinct outings, "
        f"{o['worth_planning']} worth planning, recurring {int(round(o['recurring_share'] * 100))}%, "
        f"complete {int(round(o['complete_share'] * 100))}%")
    lines.append(
        "Completeness: " + ", ".join(
            f"{field} {int(round(share * 100))}%" for field, share in o["completeness"].items()))
    lines.append(
        f"Duplicates: {o['duplicates']['exact']} exact, {o['duplicates']['near']} near; "
        f"sources: {o['source_variety']['distinct_sources']} "
        f"(top {o['source_variety']['top_source']} {int(round(o['source_variety']['top_source_share'] * 100))}%)")
    weak = ", ".join(f"{w['weekend']} ({w['worth_planning']})" for w in o["weakest_weekends"])
    lines.append(f"Weakest weekends: {weak}")
    if report["impossible_dates"]:
        lines.append(f"Impossible dates: {len(report['impossible_dates'])}")
        for item in report["impossible_dates"][:10]:
            lines.append(f"  - {item['title']} ({item['date']}): {item['reason']}")
    return "\n".join(lines)


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Weekend event quality report")
    parser.add_argument("--events", default=str(EVENTS))
    parser.add_argument("--baseline", default=str(BASELINE))
    parser.add_argument("--today", default="", help="Override today (YYYY-MM-DD)")
    parser.add_argument("--check", action="store_true",
                        help="Fail on baseline regressions, duplicates, or impossible dates")
    parser.add_argument("--update-baseline", action="store_true",
                        help="Write the current report to the baseline file")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a table")
    args = parser.parse_args(argv)

    today = date.fromisoformat(args.today) if args.today else today_et()
    data = load_json(args.events)
    if data is None:
        print(f"cannot read {args.events}", file=sys.stderr)
        return 2
    report = build_report(data, today=today)
    baseline = load_json(args.baseline) if not args.update_baseline else None

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_report(report))

    if args.update_baseline:
        Path(args.baseline).write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote baseline {args.baseline}")
        return 0

    if args.check:
        if baseline is None:
            print("note: no baseline file; checked duplicates and impossible dates only")
        failures = check_report(report, baseline)
        if failures:
            print("\nQUALITY CHECK FAILED:")
            for failure in failures:
                print(f"  - {failure}")
            return 1
        print("\nQUALITY CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
