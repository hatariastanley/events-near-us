/* Triangle Family Weekend — renders data/events.json as a calm weekend guide.
 * Contract: data/events.json is the ONLY interface with the refresh pipeline
 * (plus data/places.json and data/woodcreek_events.json). Every new field is
 * optional — this file degrades gracefully when one is absent. */

"use strict";

const NEAR_TOWNS = ["Holly Springs", "Apex", "Cary", "Fuquay-Varina", "Morrisville", "New Hill"];

const TOWN_COORDS = {
  "Holly Springs": [35.651, -78.834], "Apex": [35.733, -78.851], "Cary": [35.791, -78.781],
  "Fuquay-Varina": [35.584, -78.800], "Morrisville": [35.823, -78.825], "New Hill": [35.678, -78.940],
  "Wake Forest": [35.980, -78.510], "Knightdale": [35.788, -78.480], "Garner": [35.711, -78.614],
  "Raleigh": [35.780, -78.639], "Durham": [35.994, -78.899], "Chapel Hill": [35.913, -79.056],
  "Carrboro": [35.910, -79.075], "Hillsborough": [36.075, -79.100], "Wendell": [35.781, -78.370],
  "Clayton": [35.650, -78.456], "Youngsville": [36.025, -78.474], "Pittsboro": [35.720, -79.177],
  "Sanford": [35.480, -79.180], "Zebulon": [35.824, -78.315],
};
const HOME_TOWN = TOWN_COORDS["Holly Springs"];

const CATEGORY_LABELS = {
  shows: "Shows", museums: "Museums", nature: "Nature", festivals: "Festivals",
  arts: "Arts", sports: "Sports", storytime: "Storytime",
  play: "Play", food: "Food", community: "Community",
};
const CATEGORIES = Object.keys(CATEGORY_LABELS);

/* Hosts that refuse cross-origin embedding (hotlink / CORP blocking). */
const BLOCKED_IMAGE_HOSTS = new Set(["raleighparent.com", "marbleskidsmuseum.org", "media.d3.nhle.com"]);

/* Flat category illustrations (inline SVG, no emoji). Main shapes use
 * currentColor so they follow the theme ink; accents use the palette. */
const CAT_ICONS = {
  shows: '<path d="M10.6 2.8 13 8.2l5.8.6-4.3 3.9 1.2 5.7-5.1-2.9-5.1 2.9 1.2-5.7L2.4 8.8 8.2 8.2z" fill="currentColor"/><path d="M19 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z" fill="#FFC93C"/>',
  museums: '<path d="M12 2.6 22 8.4v1.8H2V8.4z" fill="currentColor"/><rect x="4.2" y="11.4" width="2.8" height="7" fill="currentColor"/><rect x="8.8" y="11.4" width="2.8" height="7" fill="currentColor"/><rect x="12.4" y="11.4" width="2.8" height="7" fill="currentColor"/><rect x="17" y="11.4" width="2.8" height="7" fill="currentColor"/><rect x="2.4" y="19.2" width="19.2" height="2.2" rx="0.6" fill="currentColor"/>',
  nature: '<path d="M10.5 2.4 5 9.6h2.6L4 15.6h4.4v3.6h4.2v-3.6H17l-3.6-6h2.6z" fill="currentColor"/><circle cx="18.6" cy="5.2" r="2.6" fill="#FFC93C"/><path d="M15.8 19.2h6V21h-6z" fill="currentColor"/>',
  festivals: '<path d="M2.4 5.2q9.6 4.6 19.2 0" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M4.4 6.6 7.8 6.9 5.7 12.2z" fill="#FFC93C"/><path d="M8.6 6.8l3.4.2-1.9 5.4z" fill="#B6402C"/><path d="M12.8 6.9l3.4-.1-1.7 5.3z" fill="#7BB5E0"/><path d="M17 6.7l3.2-.5-1.3 5.4z" fill="#FFC93C"/>',
  arts: '<path d="M12 3.2C6.7 3.2 2.8 6.8 2.8 11.4c0 4.7 3.8 7.6 7.5 7.6 1.9 0 2.4-.9 2.4-1.9 0-1.5-1.5-1.6-1.5-3 0-1 .8-1.7 1.9-1.7h3c2.3 0 4.5-1.8 4.5-4.4 0-2.9-3.4-4.8-8.6-4.8zm-4.5 4.6a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zm4.4-1.4a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zm4.8 1.4a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3z" fill="currentColor"/><circle cx="18.8" cy="18.8" r="2.4" fill="#FFC93C"/>',
  sports: '<circle cx="12" cy="12" r="9.2" fill="currentColor"/><path d="M12 7.8l4 2.9-1.5 4.7h-5L8 10.7z" fill="#FFC93C"/>',
  storytime: '<path d="M12 6.4C9.9 4.8 7.4 4.1 4.6 4.1v14.6c2.8 0 5.3.7 7.4 2.2 2.1-1.5 4.6-2.2 7.4-2.2V4.1c-2.8 0-5.3.7-7.4 2.3zm-1 11.4c-1.5-.8-3.3-1.2-5.2-1.3V6.2c1.9.1 3.7.5 5.2 1.4zm7.4-1.3c-1.9.1-3.7.5-5.2 1.3V7.6c1.5-.9 3.3-1.3 5.2-1.4z" fill="currentColor"/>',
  play: '<rect x="2.8" y="12.4" width="8.2" height="8.2" rx="1.6" fill="currentColor"/><rect x="13" y="12.4" width="8.2" height="8.2" rx="1.6" fill="#7BB5E0"/><rect x="7.9" y="3.4" width="8.2" height="8.2" rx="1.6" fill="#FFC93C"/>',
  food: '<path d="M12 7.2c-4.2 0-6.8 2.8-6.8 6.8 0 4.1 2.7 7.2 6.8 7.2s6.8-3.1 6.8-7.2c0-4-2.6-6.8-6.8-6.8z" fill="currentColor"/><path d="M12.4 2.6c.2 1.7-.9 3.2-2.8 3.4 0-1.8 1.1-3.1 2.8-3.4z" fill="#3E7A44"/><path d="M12 6.8c.5-1.9 1.7-2.9 3.4-3.1" stroke="#3E7A44" stroke-width="1.8" fill="none" stroke-linecap="round"/>',
  community: '<path d="M2.6 11.2 8.4 6.4l5.8 4.8v9.4H2.6zM14.2 11.4l6.8-5.2V20.6h-6.8z" fill="currentColor"/><rect x="5.8" y="13.4" width="3" height="3" fill="#FFC93C"/>',
};
const DEFAULT_ICON = CAT_ICONS.community;

/* ---------- small helpers ---------- */

const $ = (id) => document.getElementById(id);

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const escapeAttr = escapeHtml;

function safeUrl(u) {
  const s = String(u || "").trim();
  return /^https:\/\//i.test(s) ? s : (/^http:\/\//i.test(s) ? s : "");
}

const ET_ZONE = "America/New_York";
const _etDateFmt = new Intl.DateTimeFormat("en-CA", { timeZone: ET_ZONE, year: "numeric", month: "2-digit", day: "2-digit" });
const _etTimeFmt = new Intl.DateTimeFormat("en-GB", { timeZone: ET_ZONE, hour: "2-digit", minute: "2-digit", hour12: false });

function todayISO() {
  return _etDateFmt.format(new Date());
}

function nowMinutesET() {
  const parts = _etTimeFmt.formatToParts(new Date());
  const h = Number(parts.find((x) => x.type === "hour")?.value || 0);
  const m = Number(parts.find((x) => x.type === "minute")?.value || 0);
  return h * 60 + m;
}

function addDaysISO(iso, days) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function monthDay(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function weekdayShort(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { weekday: "short" });
}

function weekdayLong(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { weekday: "long" });
}

function parseTime(timeStr) {
  if (!timeStr) return null;
  const m = String(timeStr).match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)?/i);
  if (!m) return null;
  let h = parseInt(m[1], 10);
  const min = m[2] ? parseInt(m[2], 10) : 0;
  const ampm = (m[3] || "").toLowerCase();
  if (ampm === "pm" && h < 12) h += 12;
  if (ampm === "am" && h === 12) h = 0;
  return { h, min };
}

const rankScore = (e) => (typeof e.rank_score === "number" ? e.rank_score : (typeof e.family_score === "number" ? e.family_score : 0));

function eventDistanceMi(e) {
  const origin = home ? [home.lat, home.lng] : HOME_TOWN;
  let coords = TOWN_COORDS[e.city];
  if (!coords) {
    const hay = `${e.city || ""} ${e.venue || ""} ${e.title || ""}`.toLowerCase();
    for (const [town, c] of Object.entries(TOWN_COORDS)) {
      if (hay.includes(town.toLowerCase())) { coords = c; break; }
    }
  }
  if (!coords) return null;
  const R = 3958.8, rad = (d) => (d * Math.PI) / 180;
  const dLat = rad(coords[0] - origin[0]), dLng = rad(coords[1] - origin[1]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(origin[0])) * Math.cos(rad(coords[0])) * Math.sin(dLng / 2) ** 2;
  return Math.round(2 * R * Math.asin(Math.sqrt(h)));
}

async function geocodeZip(zip) {
  const res = await fetch(`https://api.zippopotam.us/us/${zip}`);
  if (!res.ok) throw new Error("ZIP not found");
  const data = await res.json();
  const place = data.places?.[0];
  if (!place) throw new Error("ZIP not found");
  return { zip, lat: parseFloat(place.latitude), lng: parseFloat(place.longitude) };
}

/* ---------- text cleanup for cards ---------- */

const CITY_NAMES = new Set(["durham", "raleigh", "cary", "apex", "holly springs", "chapel hill", "garner",
  "morrisville", "wake forest", "fuquay-varina", "carrboro", "pittsboro", "sanford", "hillsborough",
  "zebulon", "clayton", "knightdale", "wendell", "youngsville", "new hill", "research triangle park", "rtp"]);

function shortVenue(e) {
  let v = String(e.venue || "").replace(/\s*\([^)]*\)/g, " ").replace(/\s+/g, " ").trim();
  if (!v) return "";
  const parts = v.split(/\s*,\s*/).filter(Boolean);
  for (let i = parts.length - 1; i >= 0; i--) {
    const p = parts[i].trim();
    if (!p) continue;
    if (/^\d/.test(p) || CITY_NAMES.has(p.toLowerCase()) || /^nc\s*\d{5}$/i.test(p)) continue;
    v = p;
    break;
  }
  v = v.replace(/\s+[-–]\s+(children'?s|room|area|meeting|program|story)\b.*$/i, "").trim();
  v = v.replace(/\s+\d{2,}\s+\S.*$/, "").trim();
  return v || String(e.venue || "");
}

function normalizeTitle(t) {
  return String(t || "").toLowerCase().replace(/\s+/g, " ").trim();
}

function groupKeyOf(e) {
  return `${normalizeTitle(e.title)}|${shortVenue(e).toLowerCase()}`;
}

/* Showtime contract: `showtimes` is a sorted array of {start, end, url}
 * (2+ sessions, each end and url its own, "" when unknown); top-level
 * start/end/url mirror the first session. Old string entries are tolerated. */
function timeSlots(e) {
  let raw;
  if (Array.isArray(e.showtimes) && e.showtimes.length) {
    raw = e.showtimes.filter(Boolean).map((s) => (typeof s === "string"
      ? { start: s, end: "", url: e.url || "" }
      : { start: s.start || "", end: s.end || "", url: s.url || "" }));
  } else if (Array.isArray(e._showtimes) && e._showtimes.length) {
    raw = e._showtimes.map((s) => ({ start: s.start || "", end: s.end || "", url: s.url || "" }));
  } else if (e.start) {
    raw = [{ start: e.start, end: e.end || "", url: e.url || "" }];
  } else {
    return [];
  }
  return raw
    .map((slot) => ({ start: slot.start || "", end: slot.end || "", url: slot.url || "" }))
    .sort((a, b) => {
      const ma = minutesOf(a.start), mb = minutesOf(b.start);
      return (ma === null ? 9999 : ma) - (mb === null ? 9999 : mb);
    });
}

const slotsFor = timeSlots;

function minutesOf(t) {
  const p = parseTime(t || "");
  return p ? p.h * 60 + p.min : null;
}

/* "timed", "all-day" ("All day"), or "unknown" (empty / "Time TBA"). */
function startKind(s) {
  const t = String(s || "").trim();
  if (/^all\s*day$/i.test(t)) return "all-day";
  return minutesOf(t) !== null ? "timed" : "unknown";
}

function minutesLabel(mins) {
  const m = ((mins % 1440) + 1440) % 1440;
  let h = Math.floor(m / 60);
  const mi = m % 60;
  const ap = h >= 12 ? "PM" : "AM";
  h = h % 12 || 12;
  return `${h}:${String(mi).padStart(2, "0")} ${ap}`;
}

/* A session's own end in minutes from midnight. Unknown when there is no end
 * or when the end is at/before the start but later than 3 AM; an end at or
 * before the start is overnight only when it falls by 3 AM. */
function slotEndMinutes(slot) {
  const st = minutesOf(slot.start);
  if (st === null) return null;
  const raw = minutesOf(slot.end || "");
  if (raw === null) return null;
  if (raw > st) return raw;
  if (raw <= 180) return raw + 1440;
  return null;
}

/* Hiding only: an unknown end is estimated at 3 hours (never displayed/exported). */
function slotBounds(e, slot) {
  const st = minutesOf(slot.start);
  if (st === null) return null;
  const en = slotEndMinutes(slot);
  return { start: st, end: en === null ? st + 180 : en };
}

/* Calendar export: the session's own end; unknown -> 1 hour + note. */
function calendarSlotBounds(slots, index) {
  const slot = slots && slots[index];
  if (!slot) return null;
  const st = minutesOf(slot.start);
  if (st === null) return null;
  const en = slotEndMinutes(slot);
  return en === null ? { start: st, end: st + 60, missing: true } : { start: st, end: en, missing: false };
}

function timeLabel(e, compact = false) {
  const slots = timeSlots(e);
  if (!slots.length) return "Time TBA";
  if (slots.length > 1) {
    const starts = slots.map((slot) => String(slot.start || "").trim()).filter(Boolean);
    if (!starts.length) return "Time TBA";
    return compact ? `${starts[0]} +${starts.length - 1}` : starts.join(", ");
  }
  const s = String(slots[0].start || "").trim();
  const en = String(slots[0].end || "").trim();
  if (!s || /^time tba$/i.test(s)) return "Time TBA";
  if (/^all\s*day$/i.test(s)) return "All day";
  return en && en !== s ? `${s}–${en}` : s;
}

function rangeLabel(dates) {
  const ds = [...new Set(dates)].sort();
  if (!ds.length) return "";
  if (ds.length === 1) return weekdayShort(ds[0]);
  return `${weekdayShort(ds[0])}–${weekdayShort(ds[ds.length - 1])}`;
}

/* ---------- data loading ---------- */

let allEvents = [];
let places = null;
let woodcreekData = null;
let feedWeekend = {};
let home = null;
const EVT_BY_KEY = {};
const EVT_BY_ID = new Map();

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

function eventKey(e, dateStr) {
  const base = [e.id || "", e.title || "", dateStr || "", e.source || "", e.venue || "", e.url || ""].join("|");
  let h = 5381;
  for (let i = 0; i < base.length; i++) h = ((h << 5) + h + base.charCodeAt(i)) >>> 0;
  return `${(e.id || "event").replace(/[^a-z0-9-]/gi, "") || "event"}-${dateStr || "nodate"}-${h.toString(36)}`;
}

/* A shareable occurrence token: id | date | start (start disambiguates
 * same-day showings). Older links carry the id only. */
function occToken(e, dateStr) {
  const date = dateStr || e.date || "";
  const id = e.id || normalizeTitle(e.title);
  return [id, date, e.start || ""].join("|");
}

function parseOccToken(token) {
  const parts = String(token || "").split("|");
  return { id: parts[0] || "", date: parts[1] || "", start: parts[2] || "" };
}

/* Navigation/category stubs scraped as "events" carry no details at all. */
function isStubLink(e) {
  const noTime = !e.start || e.start === "Time TBA";
  return !e.date && noTime && !e.venue && !e.city && !e.cost;
}

/* An event is over when every slot has ended by slotBounds(); all-day or
 * timeless events last the whole day; past dates are always over. */
function isOver(e) {
  const t0 = todayISO();
  if (e.date && e.date < t0) return true;
  if (!e.date || e.date > t0) return false;
  const now = nowMinutesET();
  const slots = timeSlots(e);
  if (!slots.length) return false;
  let anyOpen = false;
  for (const slot of slots) {
    const b = slotBounds(e, slot);
    if (!b) { anyOpen = true; continue; }
    if (now < b.end) anyOpen = true;
  }
  return !anyOpen;
}

/* ---------- state & URL ---------- */

const state = { weekend: 0, day: "all", free: false, ind: "", cat: "", sort: "best", q: "", event: null, place: null };
let dialogPushed = false;
let lastStripWeekend = -1;
let controlsBound = false;

function serializeState() {
  const p = new URLSearchParams();
  if (state.weekend) p.set("w", state.weekend);
  if (state.day !== "all") p.set("day", state.day);
  if (state.free) p.set("free", "1");
  if (state.ind) p.set("in", state.ind);
  if (state.cat) p.set("cat", state.cat);
  if (state.sort !== "best") p.set("sort", state.sort);
  if (state.q) p.set("q", state.q);
  if (state.event) p.set("e", state.event);
  if (state.place) p.set("p", state.place);
  const s = p.toString();
  return `${location.pathname}${s ? `?${s}` : ""}`;
}

function readStateFromURL() {
  const p = new URLSearchParams(location.search);
  state.weekend = Math.max(0, parseInt(p.get("w"), 10) || 0);
  state.day = ["fri", "sat", "sun"].includes(p.get("day")) ? p.get("day") : "all";
  state.free = p.get("free") === "1";
  state.ind = p.get("in") === "in" || p.get("in") === "out" ? p.get("in") : "";
  state.cat = CATEGORIES.includes(p.get("cat")) ? p.get("cat") : "";
  state.sort = ["best", "soon", "near"].includes(p.get("sort")) ? p.get("sort") : "best";
  state.q = (p.get("q") || "").slice(0, 80);
  state.event = p.get("e") || null;
  state.place = p.get("p") || null;
}

function pushState() {
  history.pushState({ tfw: true }, "", serializeState());
}

/* ---------- selection pipeline ---------- */

function inChosenWeekend(e, dates, day) {
  if (e.date) return !dates[day] || e.date === dates[day];
  // Legacy day-only events match only the feed's own weekend.
  const feedSun = feedWeekend.sun || (feedWeekend.fri ? addDaysISO(feedWeekend.fri, 2) : "");
  const isFeed = feedWeekend.fri && dates.fri === feedWeekend.fri && dates.sun === feedSun;
  return Boolean(isFeed) && (e.days || (e.day ? [e.day] : [])).includes(day);
}

function isFreeEvent(e) {
  if ((e.tags || []).some((t) => /^free/i.test(String(t)))) return true;
  const c = String(e.cost || "").trim().toLowerCase();
  return /^free\b/.test(c) || /^\$?0(\.00)?$/.test(c);
}

function matchesFilters(e) {
  if (state.free && !isFreeEvent(e)) return false;
  if (state.ind === "in" && e.indoor !== true) return false;
  if (state.ind === "out" && e.indoor !== false) return false;
  if (state.cat && (e.category || "community") !== state.cat) return false;
  if (state.q) {
    const hay = `${e.title || ""} ${e.venue || ""} ${e.city || ""} ${e.cost || ""} ${e.description || ""} ${e.why || ""} ${(e.tags || []).join(" ")} ${CATEGORY_LABELS[e.category] || ""}`.toLowerCase();
    if (!state.q.toLowerCase().split(/\s+/).every((term) => hay.includes(term))) return false;
  }
  return true;
}

function weekendForOffset(offset) {
  const feedSun = feedWeekend.sun || (feedWeekend.fri ? addDaysISO(feedWeekend.fri, 2) : "");
  if (!feedWeekend.fri) return {};
  const satOff = feedWeekend.sat ? Math.round((new Date(feedWeekend.sat + "T12:00:00") - new Date(feedWeekend.fri + "T12:00:00")) / 86400000) : 1;
  const sunOff = feedSun ? Math.round((new Date(feedSun + "T12:00:00") - new Date(feedWeekend.fri + "T12:00:00")) / 86400000) : 2;
  let weeks = 0;
  let sun = addDaysISO(feedWeekend.fri, sunOff);
  while (sun < todayISO() && weeks < 52) {
    weeks += 1;
    sun = addDaysISO(feedWeekend.fri, sunOff + weeks * 7);
  }
  const baseFri = addDaysISO(feedWeekend.fri, weeks * 7 + offset * 7);
  return { fri: baseFri, sat: addDaysISO(baseFri, satOff), sun: addDaysISO(baseFri, sunOff) };
}

function weekendOffsetsAvailable() {
  const base = weekendForOffset(0);
  if (!base.sun) return 1;
  const lastDate = allEvents.reduce((m, e) => (e.date && e.date > m ? e.date : m), base.sun);
  let n = 1;
  while (n < 52 && addDaysISO(base.sun, (n - 1) * 7) < lastDate) n += 1;
  return n;
}

function weekendRangeLabel(dates) {
  const a = new Date(dates.fri + "T12:00:00"), b = new Date(dates.sun + "T12:00:00");
  const sm = a.toLocaleDateString("en-US", { month: "short" }), em = b.toLocaleDateString("en-US", { month: "short" });
  return sm === em ? `${sm} ${a.getDate()}–${b.getDate()}` : `${sm} ${a.getDate()} – ${em} ${b.getDate()}`;
}

function mergeShowtimes(events, dateStr) {
  const seen = new Map();
  const merged = [];
  for (const e of events) {
    const key = `${e.id || e.title || ""}|${e.date || dateStr}|${e.venue || ""}`;
    const prev = seen.get(key);
    if (prev) {
      prev._showtimes.push({ start: e.start, end: e.end, url: e.url });
      continue;
    }
    const copy = Object.assign({}, e, { _showtimes: [{ start: e.start, end: e.end, url: e.url }] });
    seen.set(key, copy);
    merged.push(copy);
  }
  return merged;
}

function groupItems(items) {
  const map = new Map();
  for (const it of items) {
    const key = groupKeyOf(it.e);
    let g = map.get(key);
    if (!g) { g = { key, rep: it.e, dates: new Set(), days: new Set(), items: [] }; map.set(key, g); }
    g.items.push(it);
    if (it.e.date) g.dates.add(it.e.date);
    if (it.day) g.days.add(it.day);
    if (rankScore(it.e) > rankScore(g.rep)) g.rep = it.e;
  }
  return [...map.values()];
}

function withGroup(g) {
  return Object.assign({}, g.rep, { _groupDates: [...g.dates].sort() });
}

/* ---------- rendering ---------- */

const PAGE_SIZE = 6;
const BEFORE_PAGE = 4;
const PLACE_PAGE = 6;
const visibleCounts = { fri: PAGE_SIZE, sat: PAGE_SIZE, sun: PAGE_SIZE };
let beforeLimit = BEFORE_PAGE;
let placeLimit = PLACE_PAGE;
let lastBeforeGroups = [];
let lastPlaces = [];

function usableImage(e) {
  const url = safeUrl(e.image);
  if (!url) return "";
  try {
    const u = new URL(url);
    const host = u.hostname.replace(/^www\./i, "").toLowerCase();
    if ([...BLOCKED_IMAGE_HOSTS].some((b) => host === b || host.endsWith(`.${b}`))) return "";
    const path = decodeURIComponent(u.pathname) + u.search;
    if (/(logo|favicon|icon|badge|ticket)/i.test(path) || /\.svg$/i.test(u.pathname)) return "";
    // Agency wordmarks that have no hint in their file name.
    if (/documentid=(44135|52710)\b/i.test(u.search)) return "";
    if (/localist-images\.azureedge\.net\/photos\/(54746808976707|54734994890384)\//i.test(url)) return "";
  } catch { return ""; }
  return url;
}

function thumbHtml(e, large = false) {
  const url = usableImage(e);
  const icon = CAT_ICONS[e.category] || DEFAULT_ICON;
  if (url) {
    return `<span class="evt-thumb has-img${large ? " large" : ""}"><img src="${escapeAttr(url)}" alt="" loading="lazy" decoding="async" width="320" height="180" referrerpolicy="no-referrer" class="evt-img"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>`;
  }
  return `<span class="evt-thumb no-img${large ? " large" : ""}"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>`;
}

function reasonChips(e, max = 2) {
  const chips = [];
  const freeShown = isFreeEvent(e) && String(e.cost || "").trim() !== "";
  const catLabel = (CATEGORY_LABELS[e.category] || "").toLowerCase();
  const reasons = (Array.isArray(e.rank_reasons) ? e.rank_reasons : [])
    .filter((r) => typeof r === "string" && r.trim())
    .filter((r) => !(freeShown && /^free$/i.test(r.trim())))
    .filter((r) => r.trim().toLowerCase() !== catLabel)
    .slice(0, max);
  for (const r of reasons) chips.push(`<span class="reason">${escapeHtml(r)}</span>`);
  return chips.join("");
}

function priceChip(e) {
  const c = String(e.cost || "").trim();
  if (!c || /^contact\s+for\s+pricing/i.test(c)) return "";
  if (/^free\b/i.test(c) || isFreeEvent(e)) return '<span class="pill free">Free</span>';
  const text = c.length > 26 ? `${c.slice(0, 24).trim()}…` : c;
  return `<span class="pill cost">${escapeHtml(text)}</span>`;
}

function placeLabel(e) {
  const v = shortVenue(e);
  const city = String(e.city || "").trim();
  if (v && city && !v.toLowerCase().includes(city.toLowerCase())) return `${v}, ${city}`;
  return v || city;
}

function evtRow(e, dateStr, opts = {}) {
  const key = eventKey(e, dateStr);
  EVT_BY_KEY[key] = e;
  const id = e.id || key;
  const when = opts.when || timeLabel(e);
  const place = placeLabel(e);
  const dist = home ? eventDistanceMi(e) : null;
  const distPill = dist != null ? `<span class="pill dist">${dist} mi</span>` : "";
  const why = opts.lead ? (e.description || e.why || "") : (e.why || "");
  return `<article class="evt${opts.lead ? " lead" : ""}">
    <button type="button" class="evt-btn" data-eid="${escapeAttr(id)}" data-key="${escapeAttr(key)}" data-occ="${escapeAttr(occToken(e, dateStr))}" aria-haspopup="dialog">
      ${thumbHtml(e, opts.lead)}
      <span class="evt-text">
        <span class="evt-title">${escapeHtml(e.title)}</span>
        <span class="evt-when">${escapeHtml(when)}</span>
        ${place ? `<span class="evt-where">${escapeHtml(place)}</span>` : ""}
        ${why ? `<span class="evt-why">${escapeHtml(why)}</span>` : ""}
        <span class="evt-chips">${priceChip(e)}${distPill}${reasonChips(e, window.matchMedia("(max-width: 639px)").matches ? 1 : 2)}</span>
      </span>
    </button>
  </article>`;
}

function compactRow(e, dateStr, opts = {}) {
  const key = eventKey(e, dateStr);
  EVT_BY_KEY[key] = e;
  const id = e.id || key;
  const icon = CAT_ICONS[e.category] || DEFAULT_ICON;
  return `<article class="evt compact">
    <button type="button" class="evt-btn compact-btn" data-eid="${escapeAttr(id)}" data-key="${escapeAttr(key)}" data-occ="${escapeAttr(occToken(e, dateStr))}" aria-haspopup="dialog">
      <span class="mini-ico"><svg viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>
      <span class="compact-title">${escapeHtml(e.title)}</span>
      <span class="compact-when">${escapeHtml(opts.when || timeLabel(e))}</span>
    </button>
  </article>`;
}

function pickBestBets(groups) {
  const picked = [];
  const catCount = {};
  const titles = new Set();
  const ok = (g) => {
    const c = g.rep.category || "";
    if ((catCount[c] || 0) >= 2) return false;
    if (titles.has(normalizeTitle(g.rep.title))) return false;
    return true;
  };
  const take = (g) => {
    picked.push(g);
    catCount[g.rep.category || ""] = (catCount[g.rep.category || ""] || 0) + 1;
    titles.add(normalizeTitle(g.rep.title));
  };
  const sorted = [...groups].sort((a, b) => rankScore(b.rep) - rankScore(a.rep));
  for (const g of sorted) { if (picked.length >= 5) break; if (g.rep.recurring || !ok(g)) continue; take(g); }
  for (const g of sorted) { if (picked.length >= 5) break; if (picked.includes(g) || !ok(g)) continue; take(g); }
  return picked;
}

function renderBestBets(picks) {
  const section = $("best-bets");
  if (!picks.length) { section.hidden = true; return; }
  section.hidden = false;
  const when = (g) => `${rangeLabel([...g.dates])}, ${timeLabel(g.rep)}`;
  const lead = withGroup(picks[0]);
  $("bets-lead").innerHTML = evtRow(lead, lead.date || "", { lead: true, when: when(picks[0]) });
  $("bets-list").innerHTML = picks.slice(1, 5).map((g) => {
    const e = withGroup(g);
    return evtRow(e, e.date || "", { when: when(g) });
  }).join("");
}

const DAY_NAMES = { fri: "Friday", sat: "Saturday", sun: "Sunday" };

function renderDayList(day, list, dates) {
  const section = $(`section-${day}`);
  const container = $(`cards-${day}`);
  const alsoWrap = $(`also-${day}`);
  const moreBtn = $(`more-${day}`);
  if (list.length === 0) {
    const isSelectedDay = state.day === day;
    section.hidden = !isSelectedDay;
    container.innerHTML = isSelectedDay ? `<p class="day-empty">Nothing matches here yet.</p>` : "";
    alsoWrap.hidden = true;
    alsoWrap.innerHTML = "";
    moreBtn.hidden = true;
    return;
  }
  section.hidden = state.day !== "all" && state.day !== day;
  const also = list.filter((it) => it.kind !== "full");
  const full = list.filter((it) => it.kind === "full");
  if (also.length) {
    alsoWrap.hidden = false;
    const allBet = also.every((it) => it.kind === "bet");
    const heading = `Also on ${DAY_NAMES[day]}${allBet ? ", from Best bets" : ""}`;
    alsoWrap.innerHTML = `<p class="also-heading">${escapeHtml(heading)}</p>
      <div class="also-list">${also.map((it) => compactRow(it.e, dates[day], { when: `${rangeLabel(it.e._groupDates || [dates[day]])}, ${timeLabel(it.e, true)}` })).join("")}</div>`;
  } else {
    alsoWrap.hidden = true;
    alsoWrap.innerHTML = "";
  }
  const shown = full.slice(0, visibleCounts[day]);
  container.innerHTML = shown.map((it) => evtRow(it.e, dates[day], { when: timeLabel(it.e) })).join("");
  container.hidden = shown.length === 0;
  const rest = full.length - shown.length;
  moreBtn.hidden = rest <= 0;
  if (rest > 0) {
    moreBtn.textContent = `Show ${rest} more ${rest === 1 ? "event" : "events"}`;
    moreBtn.dataset.day = day;
  }
}

function renderBefore(groups, dates) {
  const section = $("before-section");
  lastBeforeGroups = groups;
  if (state.day !== "all" || groups.length === 0) { section.hidden = true; return; }
  section.hidden = false;
  const allDates = [...new Set(groups.flatMap((g) => [...g.dates]))].sort();
  const first = allDates[0], last = allDates[allDates.length - 1];
  const monthOf = (iso) => iso.slice(0, 7);
  const label = first === last ? monthDay(first)
    : monthOf(first) === monthOf(last) ? `${monthDay(first)}–${monthDay(last).split(" ")[1]}`
    : `${monthDay(first)} – ${monthDay(last)}`;
  $("before-heading").textContent = `Before the weekend, ${label}`;
  const shown = groups.slice(0, beforeLimit);
  $("cards-before").innerHTML = shown.map((g) => {
    const e = withGroup(g);
    const starts = new Set(g.items.map((it) => timeLabel(it.e)));
    const when = `${rangeLabel([...g.dates])}, ${starts.size === 1 ? timeLabel(g.rep) : "times vary"}`;
    return evtRow(e, e.date || "", { when });
  }).join("");
  const moreBtn = $("more-before");
  const rest = groups.length - shown.length;
  moreBtn.hidden = rest <= 0;
  if (rest > 0) moreBtn.textContent = `Show ${rest} more ${rest === 1 ? "event" : "events"}`;
}

function renderWeekend() {
  const dates = weekendForOffset(state.weekend);
  for (const day of ["fri", "sat", "sun"]) {
    const el = $(`date-${day}`);
    if (el && dates[day]) el.textContent = monthDay(dates[day]);
  }
  const pool = allEvents.filter((e) => !isStubLink(e) && !isOver(e) && matchesFilters(e));

  // Per-day lists, deduped by showtime within the day.
  const dayEvents = {};
  const entries = [];
  for (const day of ["fri", "sat", "sun"]) {
    const raw = pool.filter((e) => inChosenWeekend(e, dates, day));
    const merged = mergeShowtimes(raw, dates[day]);
    dayEvents[day] = merged;
    for (const e of merged) entries.push({ e, day });
  }
  const groups = groupItems(entries);
  const betGroups = pickBestBets(groups.filter((g) => state.day === "all" || g.days.has(state.day)));
  const betKeys = new Set(betGroups.map((g) => g.key));
  const fullDay = {};
  for (const g of groups) fullDay[g.key] = ["fri", "sat", "sun"].find((d) => g.days.has(d));

  // Before the weekend: Mon–Thu events between tomorrow and the chosen Friday.
  let beforeGroups = [];
  if (state.day === "all") {
    const beforeRaw = pool.filter((e) => {
      if (!e.date || e.date < todayISO() || e.date >= dates.fri) return false;
      if (e.date < addDaysISO(dates.fri, -7)) return false;
      const wd = new Date(e.date + "T12:00:00").getDay();
      return wd >= 1 && wd <= 4;
    });
    beforeGroups = groupItems(beforeRaw.map((e) => ({ e, day: null })));
    if (state.sort === "soon") beforeGroups.sort((a, b) => ([...a.dates][0] < [...b.dates][0] ? -1 : 1));
    else if (state.sort === "near") beforeGroups.sort((a, b) => (eventDistanceMi(a.rep) ?? 9999) - (eventDistanceMi(b.rep) ?? 9999));
    else beforeGroups.sort((a, b) => rankScore(b.rep) - rankScore(a.rep));
  }

  renderBestBets(betGroups);
  renderBefore(beforeGroups, dates);

  const dayLists = {};
  let weekendTotal = 0;
  for (const day of ["fri", "sat", "sun"]) {
    const list = dayEvents[day].map((e) => {
      const key = groupKeyOf(e);
      const g = groups.find((x) => x.key === key);
      const dated = g ? Object.assign({}, e, { _groupDates: [...g.dates].sort() }) : e;
      const kind = betKeys.has(key) ? "bet" : (fullDay[key] === day ? "full" : "compact");
      return { e: dated, kind };
    });
    list.sort((a, b) => {
      if (state.sort === "soon") {
        const ta = parseTime(a.e.start), tb = parseTime(b.e.start);
        return (ta ? ta.h * 60 + ta.min : 9999) - (tb ? tb.h * 60 + tb.min : 9999) || rankScore(b.e) - rankScore(a.e);
      }
      if (state.sort === "near") return (eventDistanceMi(a.e) ?? 9999) - (eventDistanceMi(b.e) ?? 9999) || rankScore(b.e) - rankScore(a.e);
      return rankScore(b.e) - rankScore(a.e);
    });
    dayLists[day] = list;
    weekendTotal += list.length;
    renderDayList(day, list, dates);
  }

  const empty = $("empty-state");
  if (weekendTotal === 0 && beforeGroups.length === 0) {
    empty.textContent = state.q
      ? `Nothing matches “${state.q}” for ${weekendRangeLabel(dates)}. Try clearing a filter or choosing another weekend.`
      : `No events listed yet for ${weekendRangeLabel(dates)}. Check back after the next refresh (Monday and Thursday).`;
    empty.hidden = false;
  } else {
    empty.hidden = true;
  }

  const count = $("result-count");
  if (state.day !== "all") {
    const dayName = { fri: "Friday", sat: "Saturday", sun: "Sunday" }[state.day];
    const n = dayLists[state.day].length;
    count.textContent = `${n} event${n === 1 ? "" : "s"} on ${dayName}, ${monthDay(dates[state.day])}`;
  } else {
    let text = `${weekendTotal} event${weekendTotal === 1 ? "" : "s"} for this weekend, ${weekendRangeLabel(dates)}`;
    if (beforeGroups.length) text += `, plus ${beforeGroups.length} before the weekend`;
    count.textContent = text;
  }

  syncWeekStrip();
}

function shortPlaceCost(cost) {
  const c = String(cost || "").trim();
  if (!c) return "";
  if (/^free\b/i.test(c)) return "Free";
  const nums = c.match(/\$[\d.]+/g) || [];
  if (!nums.length) return c.length > 22 ? `${c.slice(0, 20).trim()}…` : c;
  return nums.length > 1 ? `From ${nums[0]}` : nums[0];
}

function placeId(p, i) { return p.id || `place-${i}`; }

function renderPlaces() {
  const section = $("places-section");
  lastPlaces = (places && places.places) || [];
  if (!lastPlaces.length) { section.hidden = true; return; }
  section.hidden = false;
  const shown = lastPlaces.slice(0, placeLimit);
  $("places-grid").innerHTML = shown.map((p, i) => {
    const icon = CAT_ICONS[p.category] || DEFAULT_ICON;
    const url = usableImage(p);
    const thumb = url
      ? `<span class="evt-thumb place-thumb has-img"><img src="${escapeAttr(url)}" alt="" loading="lazy" decoding="async" width="160" height="120" referrerpolicy="no-referrer" class="evt-img"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>`
      : `<span class="evt-thumb place-thumb no-img"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>`;
    const meta = [p.city, shortPlaceCost(p.cost), p.ages].filter(Boolean).map(escapeHtml).join(", ");
    return `<article class="place">
      <button type="button" class="place-btn" data-pid="${escapeAttr(placeId(p, i))}" aria-haspopup="dialog">
        ${thumb}
        <span class="place-body">
          <span class="place-name">${escapeHtml(p.name)}</span>
          ${meta ? `<span class="place-meta">${meta}</span>` : ""}
          ${p.why ? `<span class="place-why">${escapeHtml(p.why)}</span>` : ""}
        </span>
      </button>
    </article>`;
  }).join("");
  const more = $("more-places");
  const rest = lastPlaces.length - shown.length;
  more.hidden = rest <= 0;
  if (rest > 0) more.textContent = `Show ${rest} more ${rest === 1 ? "place" : "places"}`;
}

function resolvePlace(id) {
  if (!id) return null;
  return lastPlaces.find((p, i) => placeId(p, i) === id || p.name === id) || null;
}

function openPlaceDialog(p) {
  const dlg = $("event-dialog");
  const icon = CAT_ICONS[p.category] || DEFAULT_ICON;
  const url = usableImage(p);
  const id = placeId(p, lastPlaces.indexOf(p));
  state.place = id;
  state.event = null;
  const mapUrl = p.city ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([p.name, p.city].join(", "))}` : "";
  const shareUrl = `${location.origin}${location.pathname}${serializeState()}`;
  $("dialog-inner").innerHTML = `
    <div class="dlg-media${url ? " has-img" : " no-img"}">${url ? `<img src="${escapeAttr(url)}" alt="" width="640" height="360" loading="lazy" decoding="async" referrerpolicy="no-referrer" class="evt-img"><svg class="cat-ico banner-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>` : `<svg class="cat-ico banner-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>`}</div>
    <div class="dlg-body">
      <p class="evt-cat">Good any weekend</p>
      <h2 id="dialog-title">${escapeHtml(p.name)}</h2>
      ${p.city ? `<p class="dlg-where">${escapeHtml(p.city)}</p>` : ""}
      ${p.cost ? `<p class="dlg-line">${escapeHtml(p.cost)}</p>` : ""}
      ${p.ages ? `<p class="dlg-line">Ages: ${escapeHtml(p.ages)}</p>` : ""}
      ${p.description ? `<p class="dlg-desc">${escapeHtml(p.description)}</p>` : ""}
      ${p.why ? `<p class="dlg-desc"><strong>${escapeHtml(p.why)}</strong></p>` : ""}
      <div class="dlg-actions">
        ${safeUrl(p.url) ? `<a class="mini-btn solid" href="${escapeAttr(safeUrl(p.url))}" target="_blank" rel="noopener">Official site</a>` : ""}
        ${mapUrl ? `<a class="mini-btn" href="${escapeAttr(mapUrl)}" target="_blank" rel="noopener">Map</a>` : ""}
        <button type="button" class="mini-btn ghost" id="share-btn" data-share="${escapeAttr(shareUrl)}">Copy link</button>
        <button type="button" class="mini-btn ghost" id="dialog-close">Close</button>
      </div>
    </div>`;
  if (!dlg.open) dlg.showModal();
}

function renderWoodcreek() {
  const section = $("woodcreek-section");
  if (!woodcreekData || !woodcreekData.events) { section.hidden = true; return; }
  section.hidden = false;
  const events = woodcreekData.events.filter((e) => e.date);
  const t0 = todayISO();
  const upcoming = events.filter((e) => e.date >= t0).sort((a, b) => (a.date < b.date ? -1 : 1));
  const past = events.filter((e) => e.date < t0).sort((a, b) => (a.date < b.date ? 1 : -1));
  const list = $("woodcreek-list");
  const pastWrap = $("woodcreek-past");
  if (upcoming.length) {
    $("woodcreek-note").textContent = "HOA events for Woodcreek residents.";
    list.innerHTML = upcoming.map((e) => woodcreekRow(e, false)).join("");
    if (past.length) {
      pastWrap.hidden = false;
      $("woodcreek-past-list").innerHTML = past.map((e) => woodcreekRow(e, true)).join("");
    }
  } else {
    list.innerHTML = "";
    $("woodcreek-note").textContent = past.length
      ? "All listed Woodcreek events have already passed — the next update comes with the HOA newsletter."
      : "No Woodcreek events in the feed yet. Check back after the next HOA newsletter.";
    if (past.length) {
      pastWrap.hidden = false;
      $("woodcreek-past-list").innerHTML = past.slice(0, 6).map((e) => woodcreekRow(e, true)).join("");
    }
  }
}

function woodcreekRow(e, past) {
  const key = eventKey(e, e.date);
  EVT_BY_KEY[key] = e;
  const when = new Date(e.date + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  const time = e.end ? `${e.start}–${e.end}` : e.start || "";
  return `<div class="wc-row">
    <div class="wc-text">
      <h3>${escapeHtml(e.title)}</h3>
      <p>${escapeHtml(when)}${time ? `, ${escapeHtml(time)}` : ""}${e.venue ? `, ${escapeHtml(e.venue)}` : ""}</p>
      ${e.description ? `<p class="wc-desc">${escapeHtml(e.description)}</p>` : ""}
    </div>
    ${past ? "" : calendarButtons(e, e.date, key, "wc")}
  </div>`;
}

/* ---------- dialog ---------- */

function fmtFullDate(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" });
}

function mapLink(e) {
  const q = [e.venue, e.city].filter(Boolean).join(", ");
  if (!q) return "";
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`;
}

function weekendDatesSet(wkDates, date) { return wkDates.includes(date); }

function openDialog(e, opts = {}) {
  const dlg = $("event-dialog");
  const inner = $("dialog-inner");
  const icon = CAT_ICONS[e.category] || DEFAULT_ICON;
  const url = usableImage(e);
  const slots = timeSlots(e);
  const when = e.date ? `${escapeHtml(fmtFullDate(e.date))}, ${escapeHtml(timeLabel(e))}` : escapeHtml(timeLabel(e));
  const mapUrl = mapLink(e);
  const cond = e.cost_condition || e.condition || e.admission_note || e.charge_conditions || "";
  const desc = e.description || e.why || "";
  const showtimes = slots.length > 1 ? slots : null;
  const key = eventKey(e, e.date || "");
  state.place = null;
  EVT_BY_KEY[key] = e;
  EVT_BY_ID.set(e.id || key, e);
  const shareUrl = `${location.origin}${location.pathname}${serializeState()}`;
  let groupDates = e._groupDates || [];
  if (!groupDates.length && e.date) {
    const wkDates = Object.values(weekendForOffset(state.weekend));
    const k = groupKeyOf(e);
    const matches = allEvents.filter((o) => o.date && groupKeyOf(o) === k && weekendDatesSet(wkDates, o.date)).map((o) => o.date);
    groupDates = [...new Set([e.date, ...matches])].sort();
  }
  const alsoOn = groupDates.filter((d) => d && d !== e.date).map((d) => weekdayLong(d));
  const costText = String(e.cost || "").trim();
  const showCost = costText && !/^contact\s+for\s+pricing/i.test(costText);
  const caution = /21\+|adults only|scary|not suitable/i.test(cond);

  inner.innerHTML = `
    <div class="dlg-media${url ? " has-img" : " no-img"}">${url ? `<img src="${escapeAttr(url)}" alt="" width="640" height="360" loading="lazy" decoding="async" referrerpolicy="no-referrer" class="evt-img"><svg class="cat-ico banner-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>` : `<svg class="cat-ico banner-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>`}</div>
    <div class="dlg-body">
      <p class="evt-cat">${escapeHtml(CATEGORY_LABELS[e.category] || "Event")}</p>
      <h2 id="dialog-title">${escapeHtml(e.title)}</h2>
      ${opts.passed ? `<p class="dlg-passed">This event has already ended.</p>` : ""}
      <p class="dlg-when"><strong>${when}</strong></p>
      ${placeLabel(e) ? `<p class="dlg-where">${escapeHtml(placeLabel(e))}</p>` : ""}
      ${alsoOn.length ? `<p class="dlg-line">Also on ${escapeHtml(alsoOn.join(" and "))}.</p>` : ""}
      ${e.ages ? `<p class="dlg-line">Ages: ${escapeHtml(e.ages)}</p>` : ""}
      ${showCost || cond ? `<p class="dlg-line">${showCost ? escapeHtml(costText) : ""}${showCost && cond ? " — " : ""}${cond ? `<span class="${caution ? "caution-text" : ""}">${escapeHtml(cond)}</span>` : ""}</p>` : ""}
      ${reasonChips(e, 3) ? `<p class="dlg-reasons">${reasonChips(e, 3)}</p>` : ""}
      ${desc ? `<p class="dlg-desc">${escapeHtml(desc)}</p>` : ""}
      ${showtimes ? `<div class="dlg-showtimes"><p class="opt-label">Showtimes</p>${showtimes.map((t) => `<p class="showtime-line"><span>${escapeHtml(t.start)}${t.end ? `–${escapeHtml(t.end)}` : ""}</span>${safeUrl(t.url) ? ` <a href="${escapeAttr(safeUrl(t.url))}" target="_blank" rel="noopener">Details</a>` : ""}</p>`).join("")}</div>` : ""}
      <div class="dlg-actions">
        ${safeUrl(e.url) ? `<a class="mini-btn solid" href="${escapeAttr(safeUrl(e.url))}" target="_blank" rel="noopener">Official listing</a>` : ""}
        ${mapUrl ? `<a class="mini-btn" href="${escapeAttr(mapUrl)}" target="_blank" rel="noopener">Map</a>` : ""}
        ${opts.passed ? "" : calendarButtons(e, e.date || "", key, "dlg")}
        <button type="button" class="mini-btn ghost" id="share-btn" data-share="${escapeAttr(shareUrl)}">Copy link</button>
        <button type="button" class="mini-btn ghost" id="dialog-close">Close</button>
      </div>
    </div>`;
  if (!dlg.open) dlg.showModal();
}

function closeDialogViaHistory() {
  if (dialogPushed) {
    dialogPushed = false;
    history.back();
  } else {
    state.event = null;
    state.place = null;
    history.replaceState({ tfw: true }, "", serializeState());
    $("event-dialog").close();
  }
}

function openMissingDialog(info) {
  const dlg = $("event-dialog");
  $("dialog-inner").innerHTML = `
    <div class="dlg-body">
      <p class="evt-cat">Event link</p>
      <h2 id="dialog-title">${escapeHtml(info.title || "Event not found")}</h2>
      <p class="dlg-desc">This event has already passed${info.date ? ` (${escapeHtml(fmtFullDate(info.date))})` : ""} and is no longer on the list.</p>
      <div class="dlg-actions"><button type="button" class="mini-btn ghost" id="dialog-close">Close</button></div>
    </div>`;
  if (!dlg.open) dlg.showModal();
}

function sortByOccurrence(a, b) {
  const da = a.date || "", db = b.date || "";
  if (da !== db) return da < db ? -1 : 1;
  const sa = minutesOf(a.start), sb = minutesOf(b.start);
  return (sa === null ? 9999 : sa) - (sb === null ? 9999 : sb);
}

/* Resolves an occurrence token exactly (id|date|start). Old id-only links
 * fall back to the next upcoming occurrence; when everything has passed a
 * result with passed:true is returned so the dialog can say so. */
function resolveOccurrence(token) {
  if (!token) return null;
  const { id, date, start } = parseOccToken(token);
  const matches = allEvents.filter((e) => (e.id || normalizeTitle(e.title)) === id);
  if (date) {
    const exact = matches.filter((e) => e.date === date);
    if (exact.length) {
      let pool = exact;
      if (start) {
        const byStart = exact.filter((e) => (e.start || "") === start);
        if (byStart.length) pool = byStart;
      }
      const merged = mergeShowtimes(pool, date)[0];
      return { event: merged, passed: isOver(merged) };
    }
    if (matches.length) {
      return { missing: true, title: matches[0].title, date };
    }
    return null;
  }
  if (!matches.length) return null;
  const upcoming = matches.filter((e) => !isOver(e)).sort(sortByOccurrence);
  if (upcoming.length) {
    const best = upcoming[0];
    const sameDay = upcoming.filter((e) => e.date === best.date);
    return { event: mergeShowtimes(sameDay, best.date)[0], passed: false };
  }
  const latest = [...matches].sort((a, b) => sortByOccurrence(b, a))[0];
  return { event: latest, passed: true };
}

function syncDialog() {
  const dlg = $("event-dialog");
  if (state.place) {
    const p = resolvePlace(state.place);
    if (p) { openPlaceDialog(p); return; }
  }
  if (state.event) {
    const r = resolveOccurrence(state.event);
    if (r && r.event) { openDialog(r.event, { passed: r.passed }); return; }
    if (r && r.missing) { openMissingDialog(r); return; }
  }
  if (dlg.open) dlg.close();
}

/* ---------- calendar actions (Google Calendar + .ics) ---------- */

function toIcsDateTime(dateStr, timeStr) {
  const t = parseTime(timeStr);
  if (!t) return null;
  const d = new Date(dateStr + "T12:00:00");
  d.setHours(t.h, t.min, 0, 0);
  return d.getFullYear() + String(d.getMonth() + 1).padStart(2, "0") + String(d.getDate()).padStart(2, "0")
    + "T" + String(t.h).padStart(2, "0") + String(t.min).padStart(2, "0") + "00";
}

function nextDateStr(dateStr) { return addDaysISO(dateStr, 1); }

function addHours(ics, hours) {
  const y = parseInt(ics.slice(0, 4), 10), mo = parseInt(ics.slice(4, 6), 10) - 1,
    d = parseInt(ics.slice(6, 8), 10), h = parseInt(ics.slice(9, 11), 10), mi = parseInt(ics.slice(11, 13), 10);
  const dt = new Date(y, mo, d, h + hours, mi);
  return `${dt.getFullYear()}${String(dt.getMonth() + 1).padStart(2, "0")}${String(dt.getDate()).padStart(2, "0")}T${String(dt.getHours()).padStart(2, "0")}${String(dt.getMinutes()).padStart(2, "0")}00`;
}

function calSpan(event, dateStr) {
  const start = event.start, end = event.end;
  const isAllDay = startKind(start) !== "timed";
  if (isAllDay) {
    const d = new Date(dateStr + "T12:00:00");
    const nxt = new Date(d.getTime() + 86400000);
    return { allDay: true, start: `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`,
             end: `${nxt.getFullYear()}${String(nxt.getMonth() + 1).padStart(2, "0")}${String(nxt.getDate()).padStart(2, "0")}` };
  }
  const st = toIcsDateTime(dateStr, start);
  if (!st) return null;
  const endParsed = parseTime(end || "");
  const startParsed = parseTime(start);
  const useEnd = endParsed && !(startParsed && (endParsed.h * 60 + endParsed.min) === (startParsed.h * 60 + startParsed.min));
  const endDate = useEnd && startParsed && (endParsed.h * 60 + endParsed.min) < (startParsed.h * 60 + startParsed.min) ? nextDateStr(dateStr) : dateStr;
  const en = useEnd ? toIcsDateTime(endDate, end) : addHours(st, 1);
  return { allDay: false, start: st, end: en };
}

function calendarDescription(event) {
  const parts = [event.description || event.why || "", event.url ? `Details: ${event.url}` : ""].filter(Boolean);
  if (event._startMissing) parts.push("Start time not listed");
  if (event._endMissing) parts.push("End time not listed");
  return parts.join("\n\n");
}

function buildGoogleCalUrl(event, dateStr) {
  const span = calSpan(event, dateStr);
  if (!span) return null;
  const title = event.title || "Event";
  const location = [event.venue, event.city].filter(Boolean).join(", ");
  const description = calendarDescription(event);
  const params = new URLSearchParams({
    action: "TEMPLATE", text: title, dates: `${span.start}/${span.end}`, location, details: description, ctz: "America/New_York",
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function icsEscape(s) {
  return String(s).replace(/\\/g, "\\\\").replace(/\r?\n/g, "\\n").replace(/[,;]/g, "\\$&");
}

function icsFold(line) {
  const enc = new TextEncoder();
  if (enc.encode(line).length <= 75) return line;
  const out = [];
  let cur = "", curLen = 0;
  for (const ch of line) {
    const n = enc.encode(ch).length;
    if (curLen + n > 75) {
      out.push(cur);
      cur = " " + ch;
      curLen = 1 + n;
    } else {
      cur += ch;
      curLen += n;
    }
  }
  if (cur) out.push(cur);
  return out.join("\r\n");
}

function buildIcsContent(event, dateStr) {
  const span = calSpan(event, dateStr);
  if (!span) return null;
  const title = event.title || "Event";
  const location = [event.venue, event.city].filter(Boolean).join(", ");
  const description = calendarDescription(event);
  const slotTag = (event.start || "allday").replace(/[^a-z0-9]/gi, "");
  const uid = `${eventKey(event, dateStr)}-${slotTag}@trianglefamilyweekend`;
  const now = new Date();
  const stamp = `${now.getUTCFullYear()}${String(now.getUTCMonth() + 1).padStart(2, "0")}${String(now.getUTCDate()).padStart(2, "0")}T${String(now.getUTCHours()).padStart(2, "0")}${String(now.getUTCMinutes()).padStart(2, "0")}${String(now.getUTCSeconds()).padStart(2, "0")}Z`;
  const dtstart = span.allDay ? `DTSTART;VALUE=DATE:${span.start}` : `DTSTART;TZID=America/New_York:${span.start}`;
  const dtend = span.allDay ? `DTEND;VALUE=DATE:${span.end}` : `DTEND;TZID=America/New_York:${span.end}`;
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Triangle Family Weekend//EN",
    "CALSCALE:GREGORIAN",
    "BEGIN:VEVENT",
    `UID:${uid}`,
    `DTSTAMP:${stamp}`,
    dtstart,
    dtend,
    `SUMMARY:${icsEscape(title)}`,
    `LOCATION:${icsEscape(location)}`,
    `DESCRIPTION:${icsEscape(description)}`,
    "END:VEVENT",
    "END:VCALENDAR",
  ];
  return lines.map(icsFold).join("\r\n") + "\r\n";
}

function downloadIcs(event, dateStr) {
  const ics = buildIcsContent(event, dateStr);
  if (!ics) return;
  const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  const whenTag = [dateStr, event.start].filter(Boolean).join("-").replace(/[^a-z0-9]+/gi, "").toLowerCase();
  a.download = `${(event.title || "event").replace(/[^a-z0-9]+/gi, "-").toLowerCase()}-${whenTag}.ics`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function slotCalendarEvent(event, slot, index) {
  const slots = timeSlots(event);
  let i = typeof index === "number" ? index : slots.findIndex((x) => x === slot);
  if (i < 0) i = slots.findIndex((x) => x.start === slot.start && x.end === slot.end);
  if (i < 0) i = Math.max(0, slots.indexOf(slot));
  const b = calendarSlotBounds(slots, i);
  return Object.assign({}, event, {
    start: slot.start,
    end: b ? minutesLabel(b.end) : "",
    url: slot.url || event.url || "",
    _startMissing: startKind(slot.start) === "unknown",
    _endMissing: Boolean(b && b.missing),
  });
}

function singleCalendarEvent(event) {
  const slots = timeSlots(event);
  return slotCalendarEvent(event, slots[0] || { start: "", end: "", url: event.url || "" }, 0);
}

function calendarButtons(event, dateStr, key, variant = "") {
  const slots = timeSlots(event);
  const times = slots.length > 1 ? slots : null;
  if (times) {
    const rows = times.map((t, i) => {
      const label = t.start || "Time TBA";
      const evCal = slotCalendarEvent(event, t, i);
      const g = buildGoogleCalUrl(evCal, dateStr);
      const icsOk = buildIcsContent(evCal, dateStr) !== null;
      const slotUrl = safeUrl(t.url);
      const allDayConvert = evCal._startMissing;
      return `<p class="showtime-row"><span class="showtime-label">${escapeHtml(label)}</span>
        ${slotUrl ? `<a href="${escapeAttr(slotUrl)}" target="_blank" rel="noopener" class="mini-btn" aria-label="Details for the ${escapeAttr(label)} session">Details</a>` : ""}
        ${g ? `<a href="${escapeAttr(g)}" target="_blank" rel="noopener" class="mini-btn" aria-label="${allDayConvert ? "Add the session as an all-day event to Google Calendar" : `Add the ${escapeAttr(label)} session to Google Calendar`}">${allDayConvert ? "Add as all-day" : "Google"}</a>` : ""}
        ${icsOk ? `<button type="button" class="mini-btn" data-ics="${escapeAttr(key)}" data-date="${escapeAttr(dateStr)}" data-slot="${i}" aria-label="${allDayConvert ? "Add the session as an all-day .ics file" : `Download .ics for the ${escapeAttr(label)} session`}">${allDayConvert ? "All-day .ics" : ".ics"}</button>` : ""}</p>`;
    }).join("");
    return rows ? `<div class="cal-links merged"><p class="opt-label">Add a showtime</p>${rows}</div>` : "";
  }
  const single = singleCalendarEvent(event);
  const singleUrl = buildGoogleCalUrl(single, dateStr);
  const icsOk = buildIcsContent(single, dateStr) !== null;
  if (!singleUrl && !icsOk) return "";
  const allDayConvert = !!single._startMissing;
  return `<span class="cal-links ${variant}">
    ${singleUrl ? `<a href="${escapeAttr(singleUrl)}" target="_blank" rel="noopener" class="mini-btn" title="${allDayConvert ? "Add as an all-day event (start time not listed)" : "Add to Google Calendar"}">${allDayConvert ? "Add as all-day" : "Google Calendar"}</a>` : ""}
    ${icsOk ? `<button type="button" class="mini-btn" data-ics="${escapeAttr(key)}" data-date="${escapeAttr(dateStr)}" title="${allDayConvert ? "Download an all-day .ics (start time not listed)" : "Download .ics for Apple or Outlook"}">${allDayConvert ? "All-day .ics" : ".ics file"}</button>` : ""}
  </span>`;
}

/* ---------- controls & events ---------- */

function activeFilterCount() {
  return (state.free ? 1 : 0) + (state.ind ? 1 : 0) + (state.cat ? 1 : 0) + (state.day !== "all" ? 1 : 0) + (state.sort !== "best" || home ? 1 : 0) + (state.q ? 1 : 0);
}

function anyFilterActive() {
  return state.free || state.ind || state.cat || state.day !== "all" || state.sort !== "best" || state.q;
}

function syncControls() {
  document.querySelectorAll("#primary-filters .chip[data-filter]").forEach((chip) => {
    const on = chip.dataset.filter === "free" ? state.free : chip.dataset.filter === "indoor" ? state.ind === "in" : state.ind === "out";
    chip.classList.toggle("is-active", on);
    chip.setAttribute("aria-pressed", String(on));
  });
  document.querySelectorAll("#day-filters .chip").forEach((chip) => {
    const on = chip.dataset.day === state.day;
    chip.classList.toggle("is-active", on);
    chip.setAttribute("aria-pressed", String(on));
  });
  document.querySelectorAll("#cat-filters .chip").forEach((chip) => {
    const on = chip.dataset.cat === state.cat;
    chip.classList.toggle("is-active", on);
    chip.setAttribute("aria-pressed", String(on));
  });
  document.querySelectorAll("#sort-group .seg").forEach((seg) => {
    const on = seg.dataset.sort === state.sort;
    seg.classList.toggle("is-active", on);
    seg.setAttribute("aria-pressed", String(on));
  });
  const search = $("search-input");
  if (document.activeElement !== search) search.value = state.q;
  $("clear-all").hidden = !anyFilterActive();
  $("more-dot").hidden = !(state.sort !== "best" || home);
  const n = activeFilterCount();
  const badge = $("filter-count");
  badge.hidden = n === 0;
  badge.textContent = String(n);
  $("filter-toggle").setAttribute("aria-label", n ? `Filters, ${n} active` : "Filters");
  const zipStatus = $("zip-status");
  if (home) zipStatus.textContent = `Sorting from ${home.zip}.`;
}

function updateStripButtons() {
  const strip = $("week-strip");
  const prev = $("strip-prev"), next = $("strip-next");
  const scrollable = strip.scrollWidth > strip.clientWidth + 4;
  const atStart = strip.scrollLeft <= 2;
  const atEnd = strip.scrollLeft >= strip.scrollWidth - strip.clientWidth - 2;
  strip.classList.toggle("is-scrollable", scrollable);
  prev.hidden = !scrollable || atStart;
  next.hidden = !scrollable || atEnd;
}

function syncWeekStrip() {
  const strip = $("week-strip");
  if (!strip.children.length) return;
  const changed = lastStripWeekend !== state.weekend;
  lastStripWeekend = state.weekend;
  [...strip.children].forEach((btn) => {
    const on = Number(btn.dataset.w) === state.weekend;
    btn.classList.toggle("is-active", on);
    btn.setAttribute("aria-pressed", String(on));
    if (on && changed) {
      const left = btn.offsetLeft - strip.clientWidth / 2 + btn.offsetWidth / 2;
      strip.scrollTo({ left: Math.max(0, left), behavior: "smooth" });
    }
  });
  updateStripButtons();
}

function buildWeekStrip() {
  const strip = $("week-strip");
  const n = Math.min(weekendOffsetsAvailable(), 26);
  const frag = document.createDocumentFragment();
  for (let i = 0; i < n; i++) {
    const dates = weekendForOffset(i);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "week-opt";
    btn.dataset.w = String(i);
    btn.setAttribute("aria-pressed", "false");
    const name = i === 0 ? "This weekend" : i === 1 ? "Next weekend" : "";
    btn.innerHTML = `${name ? `<span class="wk-name">${escapeHtml(name)}</span>` : ""}<span class="wk-range">${escapeHtml(weekendRangeLabel(dates))}</span>`;
    frag.appendChild(btn);
  }
  strip.appendChild(frag);
}

function rerender(push) {
  visibleCounts.fri = visibleCounts.sat = visibleCounts.sun = PAGE_SIZE;
  beforeLimit = BEFORE_PAGE;
  syncControls();
  renderWeekend();
  if (push) pushState();
}

function bindControls() {
  if (controlsBound) return;
  controlsBound = true;

  $("filter-toggle").addEventListener("click", () => {
    const controls = $("controls");
    const open = !controls.classList.contains("is-open");
    controls.classList.toggle("is-open", open);
    $("filter-toggle").setAttribute("aria-expanded", String(open));
  });

  $("primary-filters").addEventListener("click", (ev) => {
    const chip = ev.target.closest(".chip[data-filter]");
    if (!chip) return;
    const f = chip.dataset.filter;
    if (f === "free") state.free = !state.free;
    if (f === "indoor") state.ind = state.ind === "in" ? "" : "in";
    if (f === "outdoor") state.ind = state.ind === "out" ? "" : "out";
    rerender(true);
  });

  $("day-filters").addEventListener("click", (ev) => {
    const chip = ev.target.closest(".chip[data-day]");
    if (!chip || chip.dataset.day === state.day) return;
    state.day = chip.dataset.day;
    rerender(true);
    closeMobileFilters();
  });

  $("cat-filters").addEventListener("click", (ev) => {
    const chip = ev.target.closest(".chip[data-cat]");
    if (!chip || chip.dataset.cat === state.cat) return;
    state.cat = chip.dataset.cat;
    rerender(true);
    closeMobileFilters();
  });

  $("sort-group").addEventListener("click", (ev) => {
    const seg = ev.target.closest(".seg");
    if (!seg || seg.dataset.sort === state.sort) return;
    state.sort = seg.dataset.sort;
    rerender(true);
  });

  $("clear-all").addEventListener("click", () => {
    state.free = false; state.ind = ""; state.cat = ""; state.day = "all"; state.sort = "best"; state.q = "";
    rerender(true);
  });

  let searchTimer = null;
  $("search-input").addEventListener("input", (ev) => {
    state.q = ev.target.value.trim();
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      rerender(false);
      history.replaceState({ tfw: true }, "", serializeState());
    }, 250);
  });

  $("week-strip").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".week-opt");
    if (!btn || Number(btn.dataset.w) === state.weekend) return;
    state.weekend = Number(btn.dataset.w);
    rerender(true);
  });

  const smoothScroll = (dir) => $("week-strip").scrollBy({ left: dir * Math.max(200, $("week-strip").clientWidth * 0.7), behavior: "smooth" });
  $("strip-prev").addEventListener("click", () => smoothScroll(-1));
  $("strip-next").addEventListener("click", () => smoothScroll(1));
  $("week-strip").addEventListener("scroll", updateStripButtons, { passive: true });
  window.addEventListener("resize", updateStripButtons);

  document.querySelectorAll(".show-more[data-day]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const day = btn.dataset.day;
      visibleCounts[day] += PAGE_SIZE;
      renderWeekend();
      const first = $(`cards-${day}`).children[visibleCounts[day] - PAGE_SIZE];
      if (first) first.querySelector("button")?.focus();
    });
  });

  $("more-before").addEventListener("click", () => {
    beforeLimit += BEFORE_PAGE;
    renderWeekend();
  });

  $("more-places").addEventListener("click", () => {
    placeLimit += PLACE_PAGE;
    renderPlaces();
  });

  $("zip-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const zip = $("zip-input").value.trim();
    const status = $("zip-status");
    if (!/^\d{5}$/.test(zip)) {
      status.textContent = "Enter a 5-digit ZIP.";
      status.classList.add("error");
      return;
    }
    status.textContent = "Looking up ZIP…";
    status.classList.remove("error");
    try {
      home = await geocodeZip(zip);
      localStorage.setItem("home", JSON.stringify(home));
      status.textContent = `Distances now measured from ${zip}.`;
      $("zip-clear").hidden = false;
      rerender(true);
    } catch {
      status.textContent = "That ZIP was not recognized. Try again.";
      status.classList.add("error");
    }
  });

  $("zip-clear").addEventListener("click", () => {
    home = null;
    localStorage.removeItem("home");
    $("zip-input").value = "";
    $("zip-status").textContent = "";
    $("zip-clear").hidden = true;
    syncControls();
    renderWeekend();
  });

  $("retry-btn").addEventListener("click", () => main());
}

function closeMobileFilters() {
  if (window.matchMedia("(max-width: 1023px)").matches) {
    $("controls").classList.remove("is-open");
    $("filter-toggle").setAttribute("aria-expanded", "false");
  }
}

/* ---------- delegated listeners ---------- */

document.addEventListener("click", (ev) => {
  const icsBtn = ev.target.closest("[data-ics]");
  if (icsBtn) {
    const e = EVT_BY_KEY[icsBtn.dataset.ics];
    if (e) {
      const slot = icsBtn.dataset.slot;
      const slots = timeSlots(e);
      const target = slot != null && slots[slot] ? slotCalendarEvent(e, slots[slot], Number(slot)) : singleCalendarEvent(e);
      downloadIcs(target, icsBtn.dataset.date);
    }
    return;
  }
  const shareBtn = ev.target.closest("#share-btn");
  if (shareBtn) {
    const link = shareBtn.dataset.share;
    if (navigator.share) {
      navigator.share({ title: "Triangle Family Weekend", url: link }).catch(() => {});
    } else {
      navigator.clipboard?.writeText(link).then(() => {
        shareBtn.textContent = "Link copied";
        setTimeout(() => { shareBtn.textContent = "Copy link"; }, 2000);
      }).catch(() => {});
    }
    return;
  }
  if (ev.target.closest("#dialog-close")) { closeDialogViaHistory(); return; }
  const placeBtn = ev.target.closest(".place-btn");
  if (placeBtn) {
    const p = resolvePlace(placeBtn.dataset.pid);
    if (p) {
      state.place = placeBtn.dataset.pid;
      state.event = null;
      pushState();
      dialogPushed = true;
      openPlaceDialog(p);
    }
    return;
  }
  const openBtn = ev.target.closest(".evt-btn");
  if (openBtn) {
    const e = EVT_BY_KEY[openBtn.dataset.key] || EVT_BY_ID.get(openBtn.dataset.eid);
    if (e) {
      state.event = openBtn.dataset.occ || occToken(e, e.date);
      state.place = null;
      pushState();
      dialogPushed = true;
      openDialog(e, { passed: isOver(e) });
    }
    return;
  }
  const more = $("more-opts");
  if (more && more.open && !more.contains(ev.target)) more.open = false;
});

// Images fade in when decoded; tiny or logo-like images fall back to the
// illustration instead of showing a badge.
document.addEventListener("load", (ev) => {
  const img = ev.target;
  if (!(img instanceof HTMLImageElement) || !img.classList.contains("evt-img")) return;
  const w = img.naturalWidth || 0, h = img.naturalHeight || 0;
  const logoLike = !w || !h || w < 200 || h < 200;
  const wrap = img.closest(".evt-thumb, .dlg-media");
  if (logoLike) { img.remove(); wrap?.classList.add("img-failed"); return; }
  wrap?.classList.add("img-loaded");
}, true);

document.addEventListener("error", (ev) => {
  const img = ev.target;
  if (img instanceof HTMLImageElement && img.classList.contains("evt-img")) {
    img.closest(".evt-thumb, .dlg-media")?.classList.add("img-failed");
    img.remove();
  }
}, true);

document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape" && $("event-dialog").open) closeDialogViaHistory();
});

$("event-dialog").addEventListener("click", (ev) => {
  if (ev.target === $("event-dialog")) closeDialogViaHistory();
});

window.addEventListener("popstate", () => {
  dialogPushed = false;
  readStateFromURL();
  syncControls();
  renderWeekend();
  syncDialog();
});

/* ---------- boot ---------- */

const SOURCE_LABELS = {
  morehead: "Morehead Planetarium", ncartmuseum: "NC Museum of Art", marbles: "Marbles Kids Museum",
  raleighparent: "Raleigh Parent", curated: "editor picks", durhamlib: "Durham County Library",
  hollysprings: "Town of Holly Springs", wakegov: "Wake County", ncparks: "NC State Parks",
  chapelhilllib: "Chapel Hill Public Library", dpac: "DPAC", carypark: "Cary Parks & Recreation",
  naturalsciences: "NC Museum of Natural Sciences", clayton: "Town of Clayton", dixpark: "Dorothea Dix Park",
  raleighlittletheatre: "Raleigh Little Theatre", raleighnc: "City of Raleigh",
};

function renderFooter() {
  const el = $("foot-note");
  if (!el) return;
  const counts = {};
  for (const e of allEvents) {
    const src = String(e.source || "").trim();
    if (src) counts[src] = (counts[src] || 0) + 1;
  }
  const labels = Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .map(([k]) => SOURCE_LABELS[k] || k.charAt(0).toUpperCase() + k.slice(1));
  const unique = [...new Set(labels)];
  const credit = unique.length
    ? `Events gathered from ${unique.slice(0, -1).join(", ")}${unique.length > 1 ? `, and ${unique[unique.length - 1]}` : unique[0]}. `
    : "Events gathered from local listings. ";
  el.innerHTML = `${escapeHtml(credit)}Listings refresh every Monday, Thursday and Friday. ` +
    `Always verify times and prices with the venue before heading out. Place details come from each venue's own site.`;
}

function injectEventJsonLd() {
  if (document.querySelector('script[data-tfw-jsonld]')) return;
  const feedDates = [feedWeekend.fri, feedWeekend.sat, feedWeekend.sun].filter(Boolean);
  if (!feedDates.length) return;
  const items = allEvents
    .filter((e) => e.date && feedDates.includes(e.date) && !isOver(e))
    .sort((a, b) => rankScore(b) - rankScore(a))
    .slice(0, 12)
    .map((e) => {
      const ev = { "@type": "Event", name: e.title, startDate: e.date };
      if (e.url) ev.url = e.url;
      if (e.venue || e.city) ev.location = { "@type": "Place", name: [e.venue, e.city].filter(Boolean).join(", ") };
      if (e.cost && !/^contact for pricing/i.test(e.cost)) ev.offers = { "@type": "Offer", price: e.cost };
      return ev;
    });
  if (!items.length) return;
  const s = document.createElement("script");
  s.type = "application/ld+json";
  s.dataset.tfwJsonld = "1";
  s.textContent = JSON.stringify({
    "@context": "https://schema.org",
    "@type": "ItemList",
    itemListElement: items.map((item, i) => ({ "@type": "ListItem", position: i + 1, item })),
  });
  document.head.appendChild(s);
}

function buildCategoryChips() {
  const row = $("cat-filters");
  if (row.children.length > 1) return;
  for (const cat of CATEGORIES) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.dataset.cat = cat;
    chip.setAttribute("aria-pressed", "false");
    chip.textContent = CATEGORY_LABELS[cat];
    row.appendChild(chip);
  }
}

async function main() {
  $("loading-state").hidden = false;
  $("error-state").hidden = true;
  $("content-root").hidden = true;
  try {
    const data = await fetchJson("data/events.json");
    allEvents = (data.events || []).filter((e) => !isStubLink(e));
    for (const e of allEvents) if (e.id) EVT_BY_ID.set(e.id, e);
    feedWeekend = data.weekend || {};

    const generated = data.generated_at
      ? new Date(data.generated_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })
      : "";
    $("updated-stamp").textContent = `Kid-friendly events near Holly Springs, Apex & Cary${generated ? `, updated ${generated}.` : "."}`;

    buildCategoryChips();
    buildWeekStrip();

    try { places = await fetchJson("data/places.json"); }
    catch { places = null; }
    try { woodcreekData = await fetchJson("data/woodcreek_events.json"); }
    catch { woodcreekData = null; }

    const saved = localStorage.getItem("home");
    if (saved) {
      try {
        home = JSON.parse(saved);
        $("zip-input").value = home.zip || "";
        $("zip-clear").hidden = false;
        $("zip-status").textContent = `Distances now measured from ${home.zip}.`;
      } catch { localStorage.removeItem("home"); home = null; }
    }

    injectEventJsonLd();
    renderFooter();
    renderPlaces();
    renderWoodcreek();
    bindControls();
    $("loading-state").hidden = true;
    $("content-root").hidden = false;
    readStateFromURL();
    syncControls();
    renderWeekend();
    syncDialog();
    updateStripButtons();
  } catch (err) {
    $("loading-state").hidden = true;
    $("error-state").hidden = false;
  }
}

main();
