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
const HOME_TOWN = TOWN_COORDS["Holly Springs"]; // default origin for "Nearest"

const CATEGORY_LABELS = {
  shows: "Shows", museums: "Museums", nature: "Nature", festivals: "Festivals",
  arts: "Arts & crafts", sports: "Sports & rec", storytime: "Storytime",
  play: "Play", food: "Food & markets", community: "Community",
};
const CATEGORIES = Object.keys(CATEGORY_LABELS);

/* Flat category illustrations (inline SVG, no emoji). Main shape uses
 * currentColor so it follows the theme ink; accents stay sun/sky. */
const CAT_ICONS = {
  shows: '<path d="M12 3.2l2.1 4.6 5 .6-3.7 3.4.9 4.9-4.3-2.4-4.3 2.4.9-4.9L4.9 8.4l5-.6z" fill="currentColor"/><circle cx="18.6" cy="18.6" r="2.1" fill="#FFC93C"/>',
  museums: '<path d="M4 9.6 12 4l8 5.6v1.6H4zM5.4 13h2.6v6.4H5.4zm5.3 0h2.6v6.4h-2.6zm5.3 0h2.6v6.4H16zM3.6 19.4h16.8V21H3.6z" fill="currentColor"/>',
  nature: '<path d="M12 3.4 7.4 10h2L6 15.4h4.2v3.2h3.6v-3.2H18L14.6 10h2z" fill="currentColor"/><circle cx="18.8" cy="5" r="2.3" fill="#FFC93C"/>',
  festivals: '<path d="M3.4 6.2c5.8 2.6 11.4 2.6 17.2 0l.6 1.7c-6.1 2.8-12.3 2.8-18.4 0z" fill="currentColor"/><path d="M5.4 8.4l1 3.4 1.8-2.6zM10.2 9.6l1 3.4 1.7-2.7zM15 9.5l1 3.4 1.7-2.7z" fill="#B6402C"/>',
  arts: '<path d="M12 4.2c-4.4 0-7.8 3.1-7.8 7.1 0 4.1 3.3 6.6 6.6 6.6 1.6 0 2.1-.8 2.1-1.6 0-1.3-1.3-1.4-1.3-2.6 0-.9.7-1.5 1.7-1.5h2.6c2 0 3.9-1.5 3.9-3.8 0-2.5-3-4.2-7.8-4.2zM8 8.2a1.3 1.3 0 1 1 0 2.6 1.3 1.3 0 0 1 0-2.6zm4-1.2a1.3 1.3 0 1 1 0 2.6 1.3 1.3 0 0 1 0-2.6zm4.2 1.2a1.3 1.3 0 1 1 0 2.6 1.3 1.3 0 0 1 0-2.6z" fill="currentColor"/>',
  sports: '<circle cx="12" cy="12" r="8" fill="currentColor"/><path d="M12 8.2l3.4 2.5-1.3 4H9.9l-1.3-4z" fill="#FFC93C"/>',
  storytime: '<path d="M12 6.2c-1.8-1.4-4.1-2-6.6-2v13.4c2.5 0 4.8.6 6.6 2 1.8-1.4 4.1-2 6.6-2V4.2c-2.5 0-4.8.6-6.6 2zm-1 10.5c-1.3-.7-3-1.1-4.8-1.2V6.3c1.8.1 3.5.5 4.8 1.3zm6.8-1.2c-1.8.1-3.5.5-4.8 1.2V7.6c1.3-.8 3-1.2 4.8-1.3z" fill="currentColor"/>',
  play: '<rect x="4" y="13" width="7" height="7" rx="1.4" fill="currentColor"/><rect x="13" y="13" width="7" height="7" rx="1.4" fill="#7BB5E0"/><rect x="8.5" y="5" width="7" height="7" rx="1.4" fill="#FFC93C"/>',
  food: '<path d="M12 7.6c-3.6 0-5.8 2.4-5.8 5.8 0 3.5 2.3 6.2 5.8 6.2s5.8-2.7 5.8-6.2c0-3.4-2.2-5.8-5.8-5.8z" fill="currentColor"/><path d="M12.2 3.2c.2 1.5-.8 2.8-2.4 3 0-1.6 1-2.7 2.4-3z" fill="#3E7A44"/><path d="M12 6.9c.4-1.7 1.5-2.6 3-2.7" stroke="#3E7A44" stroke-width="1.6" fill="none" stroke-linecap="round"/>',
  community: '<path d="M4.4 11.4 10 7l5.6 4.4v8H4.4zM14.8 11.4 20 7.4V19h-5.2v-7.6z" fill="currentColor"/><rect x="7.6" y="13" width="2.8" height="2.8" fill="#FFC93C"/>',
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

function todayISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function addDaysISO(iso, days) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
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
  let origin = HOME_TOWN;
  if (home) origin = [home.lat, home.lng];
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

/* Navigation/category stubs scraped as "events" carry no details at all. */
function isStubLink(e) {
  const noTime = !e.start || e.start === "Time TBA";
  return !e.date && noTime && !e.venue && !e.city && !e.cost;
}

const today = todayISO();
function isOver(e) {
  if (e.date && e.date < today) return true;
  if (e.date === today) {
    const t = parseTime(e.end || e.start || "");
    if (t) {
      const now = new Date();
      return t.h * 60 + t.min <= now.getHours() * 60 + now.getMinutes();
    }
  }
  return false;
}

/* ---------- state & URL ---------- */

const state = { weekend: 0, day: "all", free: false, ind: "", cat: "", sort: "best", q: "", event: null };
let dialogPushed = false;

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
}

function pushState() {
  history.pushState({ tfw: true }, "", serializeState());
}

/* ---------- selection pipeline ---------- */

const dateOf = (e) => e.date || "";
function inChosenWeekend(e, dates, day) {
  if (e.date) return !dates[day] || e.date === dates[day];
  // Legacy day-only events match only the feed's own weekend.
  const feedSun = feedWeekend.sun || (feedWeekend.fri ? addDaysISO(feedWeekend.fri, 2) : "");
  const isFeed = feedWeekend.fri && dates.fri === feedWeekend.fri && dates.sun === feedSun;
  return Boolean(isFeed) && (e.days || (e.day ? [e.day] : [])).includes(day);
}

function isFreeEvent(e) {
  if ((e.tags || []).some((t) => /free/i.test(t))) return true;
  const c = String(e.cost || "").trim().toLowerCase();
  return /free/.test(c) || /^\$?0(\.00)?$/.test(c);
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
  while (sun < today && weeks < 52) {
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

function weekendLabel(offset, dates) {
  const start = new Date(dates.fri + "T12:00:00");
  const end = new Date(dates.sun + "T12:00:00");
  const sm = start.toLocaleDateString("en-US", { month: "short" });
  const em = end.toLocaleDateString("en-US", { month: "short" });
  const range = sm === em ? `${sm} ${start.getDate()}–${end.getDate()}` : `${sm} ${start.getDate()} – ${em} ${end.getDate()}`;
  if (offset === 0) return `this weekend, ${range}`;
  if (offset === 1) return `next weekend, ${range}`;
  return `the weekend of ${range}`;
}

function sortEvents(list) {
  const key = (e) => rankScore(e);
  if (state.sort === "soon") {
    return list.sort((a, b) => {
      if (a.date !== b.date) return a.date < b.date ? -1 : 1;
      const ta = parseTime(a.start), tb = parseTime(b.start);
      const ma = ta ? ta.h * 60 + ta.min : 9999, mb = tb ? tb.h * 60 + tb.min : 9999;
      if (ma !== mb) return ma - mb;
      return key(b) - key(a);
    });
  }
  if (state.sort === "near") {
    return list.sort((a, b) => {
      const da = eventDistanceMi(a) ?? 9999, db = eventDistanceMi(b) ?? 9999;
      if (da !== db) return da - db;
      return key(b) - key(a);
    });
  }
  return list.sort((a, b) => key(b) - key(a) || (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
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

/* ---------- rendering ---------- */

const PAGE_SIZE = 6;
const visibleCounts = { fri: PAGE_SIZE, sat: PAGE_SIZE, sun: PAGE_SIZE };

function thumbHtml(e, large = false) {
  const url = safeUrl(e.image);
  const icon = CAT_ICONS[e.category] || DEFAULT_ICON;
  if (url) {
    return `<span class="evt-thumb has-img${large ? " large" : ""}"><img src="${escapeAttr(url)}" alt="" loading="lazy" decoding="async" width="320" height="180" class="evt-img"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>`;
  }
  return `<span class="evt-thumb${large ? " large" : ""} no-img"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>`;
}

function reasonChips(e, max = 2) {
  const chips = [];
  const freeShown = isFreeEvent(e);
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
  const cost = String(e.cost || "").trim();
  if (/free/i.test(cost) || (e.tags || []).some((t) => /free/i.test(t))) return '<span class="pill free">Free</span>';
  if (!cost || /^see listing/i.test(cost)) return "";
  return `<span class="pill">${escapeHtml(cost)}</span>`;
}

function evtRow(e, dateStr, opts = {}) {
  const key = eventKey(e, dateStr);
  EVT_BY_KEY[key] = e;
  const id = e.id || key;
  if (!EVT_BY_ID.has(id)) EVT_BY_ID.set(id, e);
  const time = e._showtimes && e._showtimes.length > 1
    ? e._showtimes.map((t) => (t.end ? `${t.start}–${t.end}` : t.start || "Time TBA")).join(", ")
    : e.end ? `${e.start || ""}–${e.end}` : (e.start || "Time TBA");
  const cityLow = (e.city || "").trim().toLowerCase();
  const cityHead = new RegExp(`^${cityLow.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(\\s|$)`);
  const venueHasCity = !!(e.venue && cityLow) && (
    e.venue.trim().toLowerCase().endsWith(cityLow)
    || e.venue.split(",").some((p) => {
      const c = p.trim().toLowerCase();
      return c === cityLow || cityHead.test(c);
    }));
  const place = [e.venue, venueHasCity ? "" : e.city].filter(Boolean).join(", ");
  const dist = eventDistanceMi(e);
  const distPill = home && dist != null ? `<span class="pill dist">${dist} mi</span>` : "";
  const cond = e.cost_condition || e.condition || e.admission_note || e.charge_conditions || "";
  const catLabel = CATEGORY_LABELS[e.category] || "";
  const dateLabel = opts.showDate && dateStr
    ? new Date(dateStr + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })
    : "";
  return `<article class="evt${opts.lead ? " lead" : ""}">
    <button type="button" class="evt-btn" data-eid="${escapeAttr(id)}" data-key="${escapeAttr(key)}" aria-haspopup="dialog">
      ${thumbHtml(e, opts.lead)}
      <span class="evt-text">
        ${catLabel ? `<span class="evt-cat">${escapeHtml(catLabel)}</span>` : ""}
        <span class="evt-title">${escapeHtml(e.title)}</span>
        <span class="evt-when">${dateLabel ? `<strong>${escapeHtml(dateLabel)}</strong>, ` : ""}${escapeHtml(time)}</span>
        ${place ? `<span class="evt-where">${escapeHtml(place)}</span>` : ""}
        ${opts.lead && (e.description || e.why) ? `<span class="evt-why">${escapeHtml(e.description || e.why)}</span>` : ""}
        ${!opts.lead && e.why ? `<span class="evt-why">${escapeHtml(e.why)}</span>` : ""}
        <span class="evt-chips">${priceChip(e)}${cond ? `<span class="pill cond">${escapeHtml(cond)}</span>` : ""}${distPill}${reasonChips(e)}</span>
      </span>
    </button>
  </article>`;
}

function bestBets(pool, dates) {
  // Top 5 by rank with variety: max two per category, no repeated title,
  // recurring programs only used to fill leftover slots.
  const picked = [];
  const catCount = {};
  const titles = new Set();
  const capOk = (e) => {
    const c = e.category || "";
    if ((catCount[c] || 0) >= 2) return false;
    if (titles.has(e.title)) return false;
    return true;
  };
  const take = (e) => {
    picked.push(e);
    catCount[e.category || ""] = (catCount[e.category || ""] || 0) + 1;
    titles.add(e.title);
  };
  const pass = (allowRecurring, limit) => {
    for (const e of pool) {
      if (picked.length >= limit) break;
      if (picked.includes(e) || !capOk(e)) continue;
      if (e.recurring && !allowRecurring) continue;
      take(e);
    }
  };
  pass(false, 5);
  pass(true, 5);
  return picked;
}

function renderBestBets(picks, dates) {
  const section = $("best-bets");
  if (picks.length === 0) { section.hidden = true; return; }
  section.hidden = false;
  const lead = picks[0];
  $("bets-lead").innerHTML = evtRow(lead, lead.date || "", { lead: true, showDate: true });
  $("bets-list").innerHTML = picks.slice(1, 5).map((e) => evtRow(e, e.date || "", { showDate: true })).join("");
}

function renderDayList(day, list, dates) {
  const section = $(`section-${day}`);
  const container = $(`cards-${day}`);
  const moreBtn = $(`more-${day}`);
  if (list.length === 0) {
    const isSelectedDay = state.day === day;
    section.hidden = !isSelectedDay;
    container.innerHTML = isSelectedDay ? `<p class="day-empty">Nothing matches here yet.</p>` : "";
    moreBtn.hidden = true;
    return;
  }
  section.hidden = state.day !== "all" && state.day !== day;
  const shown = list.slice(0, visibleCounts[day]);
  container.innerHTML = shown.map((e) => evtRow(e, dates[day])).join("");
  const rest = list.length - shown.length;
  moreBtn.hidden = rest <= 0;
  if (rest > 0) {
    moreBtn.textContent = `Show ${rest} more ${rest === 1 ? "event" : "events"}`;
    moreBtn.dataset.day = day;
  }
}

function renderBefore(list) {
  const section = $("before-section");
  if (state.day !== "all" || list.length === 0) { section.hidden = true; return; }
  section.hidden = false;
  $("cards-before").innerHTML = list.map((e) => evtRow(e, e.date || "", { showDate: true })).join("");
}

function renderWeekend() {
  const dates = weekendForOffset(state.weekend);
  for (const day of ["fri", "sat", "sun"]) {
    const el = $(`date-${day}`);
    if (el && dates[day]) el.textContent = new Date(dates[day] + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric" });
  }
  const pool = allEvents.filter((e) => !isStubLink(e) && !isOver(e) && matchesFilters(e));
  const dayEvents = {};
  let total = 0;
  for (const day of ["fri", "sat", "sun"]) {
    const list = pool.filter((e) => inChosenWeekend(e, dates, day));
    dayEvents[day] = mergeShowtimes(list, dates[day]);
    sortEvents(dayEvents[day]);
    total += dayEvents[day].length;
  }
  // Mon–Thu events in the week before the chosen weekend.
  const before = state.day === "all"
    ? pool.filter((e) => {
        if (!e.date || e.date >= dates.fri || e.date < addDaysISO(dates.fri, -7) || e.date < today) return false;
        const wd = new Date(e.date + "T12:00:00").getDay();
        return wd >= 1 && wd <= 4;
      })
    : [];
  sortEvents(before);
  const betPool = state.day === "all"
    ? [...dayEvents.fri, ...dayEvents.sat, ...dayEvents.sun]
    : [...dayEvents[state.day]];
  renderBestBets(bestBets(betPool.sort((a, b) => rankScore(b) - rankScore(a)), dates), dates);
  renderBefore(before);
  for (const day of ["fri", "sat", "sun"]) renderDayList(day, dayEvents[day], dates);

  const empty = $("empty-state");
  if (total === 0 && before.length === 0) {
    const label = weekendLabel(state.weekend, dates);
    empty.textContent = state.q
      ? `Nothing matches “${state.q}” for ${label}. Try clearing a filter or choosing another weekend.`
      : `No events listed yet for ${label}. Check back after the next refresh (Monday and Thursday).`;
    empty.hidden = false;
  } else {
    empty.hidden = true;
  }
  $("result-count").textContent = `${total} event${total === 1 ? "" : "s"} for ${weekendLabel(state.weekend, dates)}`;
  syncWeekStrip();
}

function renderPlaces() {
  const section = $("places-section");
  if (!places || !places.places || places.places.length === 0) { section.hidden = true; return; }
  section.hidden = false;
  $("places-grid").innerHTML = places.places.map((p) => {
    const icon = CAT_ICONS[p.category] || DEFAULT_ICON;
    const url = safeUrl(p.url);
    return `<article class="place">
      <span class="place-tile"><svg class="cat-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg></span>
      <div class="place-body">
        <h3>${escapeHtml(p.name)}</h3>
        <p class="place-meta">${[p.city, p.cost, p.ages].filter(Boolean).map(escapeHtml).join(", ")}</p>
        ${p.description ? `<p class="place-desc">${escapeHtml(p.description)}</p>` : ""}
        ${p.why ? `<p class="place-why">${escapeHtml(p.why)}</p>` : ""}
        ${url ? `<a class="plain-link" href="${escapeAttr(url)}" target="_blank" rel="noopener">Visit site</a>` : ""}
      </div>
    </article>`;
  }).join("");
}

function renderWoodcreek() {
  const section = $("woodcreek-section");
  if (!woodcreekData || !woodcreekData.events) { section.hidden = true; return; }
  section.hidden = false;
  const events = woodcreekData.events.filter((e) => e.date);
  const upcoming = events.filter((e) => e.date >= today).sort((a, b) => (a.date < b.date ? -1 : 1));
  const past = events.filter((e) => e.date < today).sort((a, b) => (a.date < b.date ? 1 : -1));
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
  EVT_BY_ID.set(e.id || key, e);
  const when = new Date(e.date + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  const time = e.end ? `${e.start}–${e.end}` : e.start || "";
  return `<article class="wc-row">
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

function openDialog(e) {
  const dlg = $("event-dialog");
  const inner = $("dialog-inner");
  const icon = CAT_ICONS[e.category] || DEFAULT_ICON;
  const url = safeUrl(e.image);
  const time = e._showtimes && e._showtimes.length > 1
    ? ""
    : (e.end ? `${e.start || "Time TBA"}–${e.end}` : (e.start || "Time TBA"));
  const when = e.date ? `${fmtFullDate(e.date)}${time ? `, ${escapeHtml(time)}` : ""}` : escapeHtml(time || "");
  const mapUrl = mapLink(e);
  const cond = e.cost_condition || e.condition || e.admission_note || e.charge_conditions || "";
  const desc = e.description || e.why || "";
  const showtimes = (e._showtimes && e._showtimes.length > 1) ? e._showtimes : null;
  const wkDates = weekendForOffset(state.weekend);
  const alsoOn = ["fri", "sat", "sun"]
    .filter((d) => wkDates[d] && wkDates[d] !== e.date)
    .filter((d) => allEvents.some((o) => o.date === wkDates[d] && o.title === e.title && (o.venue || "") === (e.venue || "")))
    .map((d) => new Date(wkDates[d] + "T12:00:00").toLocaleDateString("en-US", { weekday: "long" }));
  const key = eventKey(e, e.date || "");
  state.event = e.id || key;
  EVT_BY_KEY[key] = e;
  EVT_BY_ID.set(e.id || key, e);
  const shareUrl = `${location.origin}${location.pathname}${serializeState()}`;

  inner.innerHTML = `
    <div class="dlg-media${url ? " has-img" : ""}">${url ? `<img src="${escapeAttr(url)}" alt="" width="640" height="360" loading="lazy" decoding="async" class="evt-img"><svg class="cat-ico banner-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>` : `<svg class="cat-ico banner-ico" viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>`}</div>
    <div class="dlg-body">
      <p class="evt-cat">${escapeHtml(CATEGORY_LABELS[e.category] || "Event")}</p>
      <h2 id="dialog-title">${escapeHtml(e.title)}</h2>
      ${when ? `<p class="dlg-when"><strong>${when}</strong></p>` : ""}
      ${e.venue || e.city ? `<p class="dlg-where">${escapeHtml([e.venue, e.city].filter(Boolean).join(", "))}</p>` : ""}
      ${alsoOn.length ? `<p class="dlg-line">Also on ${escapeHtml(alsoOn.join(" and "))}.</p>` : ""}
      ${e.ages ? `<p class="dlg-line">Ages: ${escapeHtml(e.ages)}</p>` : ""}
      ${e.cost || cond ? `<p class="dlg-line">${e.cost ? escapeHtml(e.cost) : ""}${cond ? (e.cost ? " — " : "") + `<span class="caution-text">${escapeHtml(cond)}</span>` : ""}</p>` : ""}
      ${reasonChips(e, 3) ? `<p class="dlg-reasons">${reasonChips(e, 3)}</p>` : ""}
      ${desc ? `<p class="dlg-desc">${escapeHtml(desc)}</p>` : ""}
      ${showtimes ? `<div class="dlg-showtimes"><p class="opt-label">Showtimes</p>${showtimes.map((t) => `<p>${escapeHtml(t.end ? `${t.start}–${t.end}` : t.start || "Time TBA")}</p>`).join("")}</div>` : ""}
      <div class="dlg-actions">
        ${safeUrl(e.url) ? `<a class="mini-btn solid" href="${escapeAttr(safeUrl(e.url))}" target="_blank" rel="noopener">Official listing</a>` : ""}
        ${mapUrl ? `<a class="mini-btn" href="${escapeAttr(mapUrl)}" target="_blank" rel="noopener">Map</a>` : ""}
        ${calendarButtons(e, e.date || "", key, "dlg")}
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
    history.replaceState({ tfw: true }, "", serializeState());
    $("event-dialog").close();
  }
}

function resolveEvent(idOrKey) {
  if (!idOrKey) return null;
  if (EVT_BY_KEY[idOrKey]) return EVT_BY_KEY[idOrKey];
  const matches = allEvents.filter((e) => (e.id || "") === idOrKey);
  if (!matches.length) return null;
  const wk = weekendForOffset(state.weekend);
  const inWk = matches.filter((e) => e.date && Object.values(wk).includes(e.date));
  const pool = inWk.length ? inWk : matches;
  const byDate = new Map();
  for (const e of pool) {
    if (!byDate.has(e.date)) byDate.set(e.date, []);
    byDate.get(e.date).push(e);
  }
  const best = [...byDate.entries()].sort((a, b) => b[1].length - a[1].length || (a[0] < b[0] ? -1 : 1))[0];
  return mergeShowtimes(best[1], best[0])[0];
}

function syncDialog() {
  const dlg = $("event-dialog");
  const target = resolveEvent(state.event);
  if (target) {
    openDialog(target);
  } else if (dlg.open) {
    dlg.close();
  }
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
  const isAllDay = !start || /all\s*day/i.test(start);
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

function buildGoogleCalUrl(event, dateStr) {
  const span = calSpan(event, dateStr);
  if (!span) return null;
  const title = event.title || "Event";
  const location = [event.venue, event.city].filter(Boolean).join(", ");
  const description = [event.description || event.why || "", event.url ? `Details: ${event.url}` : ""].filter(Boolean).join("\n\n");
  const params = new URLSearchParams({
    action: "TEMPLATE", text: title, dates: `${span.start}/${span.end}`, location, details: description, ctz: "America/New_York",
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function icsEscape(s) {
  return String(s).replace(/\\/g, "\\\\").replace(/\r?\n/g, "\\n").replace(/[,;]/g, "\\$&");
}

function icsFold(line) {
  // RFC 5545: lines longer than 75 octets are folded with CRLF + space.
  const enc = new TextEncoder();
  if (enc.encode(line).length <= 75) return line;
  const out = [];
  let cur = "", curLen = 0, limit = 75;
  for (const ch of line) {
    const n = enc.encode(ch).length;
    if (curLen + n > limit) {
      out.push(cur);
      cur = " " + ch;
      curLen = 1 + n;
      limit = 75;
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
  const description = [event.description || event.why || "", event.url ? `Details: ${event.url}` : ""].filter(Boolean).join("\n\n");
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

function calendarButtons(event, dateStr, key, variant = "") {
  const times = event._showtimes && event._showtimes.length > 1 ? event._showtimes : null;
  const gcalUrl = buildGoogleCalUrl(event, dateStr);
  if (times) {
    const rows = times.map((t, i) => {
      const label = t.end ? `${t.start}–${t.end}` : t.start || "Time TBA";
      const g = buildGoogleCalUrl(Object.assign({}, event, t), dateStr);
      return `<p class="showtime-row"><span class="showtime-label">${escapeHtml(label)}</span>
        ${g ? `<a href="${escapeAttr(g)}" target="_blank" rel="noopener" class="mini-btn" aria-label="Add the ${escapeAttr(label)} showing to Google Calendar">Google</a>` : ""}
        <button type="button" class="mini-btn" data-ics="${escapeAttr(key)}" data-date="${escapeAttr(dateStr)}" data-slot="${i}" aria-label="Download .ics for the ${escapeAttr(label)} showing">.ics</button></p>`;
    }).join("");
    return `<div class="cal-links merged"><p class="opt-label">Add a showtime</p>${rows}</div>`;
  }
  return `<span class="cal-links ${variant}">
    ${gcalUrl ? `<a href="${escapeAttr(gcalUrl)}" target="_blank" rel="noopener" class="mini-btn" title="Add to Google Calendar">Google Calendar</a>` : ""}
    <button type="button" class="mini-btn" data-ics="${escapeAttr(key)}" data-date="${escapeAttr(dateStr)}" title="Download .ics for Apple or Outlook">.ics file</button>
  </span>`;
}

/* ---------- controls & events ---------- */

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
  const zipStatus = $("zip-status");
  if (home) zipStatus.textContent = `Sorting from ${home.zip}.`;
}

let lastStripWeekend = -1;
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
    const start = new Date(dates.fri + "T12:00:00");
    const end = new Date(dates.sun + "T12:00:00");
    const sm = start.toLocaleDateString("en-US", { month: "short" });
    const em = end.toLocaleDateString("en-US", { month: "short" });
    const range = sm === em ? `${sm} ${start.getDate()}–${end.getDate()}` : `${sm} ${start.getDate()} – ${em} ${end.getDate()}`;
    const small = i === 0 ? "This weekend" : i === 1 ? "Next weekend" : "Weekend";
    btn.innerHTML = `<span class="wk-name">${escapeHtml(small)}</span><span class="wk-range">${escapeHtml(range)}</span>`;
    frag.appendChild(btn);
  }
  strip.appendChild(frag);
}

function rerender(push) {
  visibleCounts.fri = visibleCounts.sat = visibleCounts.sun = PAGE_SIZE;
  syncControls();
  renderWeekend();
  if (push) pushState();
}

let controlsBound = false;
function bindControls() {
  if (controlsBound) return;
  controlsBound = true;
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
    document.getElementById("main").scrollIntoView({ behavior: "smooth", block: "start" });
  });

  $("cat-filters").addEventListener("click", (ev) => {
    const chip = ev.target.closest(".chip[data-cat]");
    if (!chip || chip.dataset.cat === state.cat) return;
    state.cat = chip.dataset.cat;
    rerender(true);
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

  const rail = $("filter-rail");
  rail.addEventListener("wheel", (ev) => {
    if (Math.abs(ev.deltaY) <= Math.abs(ev.deltaX)) return;
    if (rail.scrollWidth <= rail.clientWidth) return;
    ev.preventDefault();
    rail.scrollLeft += ev.deltaY;
  }, { passive: false });

  $("week-strip").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".week-opt");
    if (!btn || Number(btn.dataset.w) === state.weekend) return;
    state.weekend = Number(btn.dataset.w);
    rerender(true);
  });

  document.querySelectorAll(".show-more").forEach((btn) => {
    btn.addEventListener("click", () => {
      const day = btn.dataset.day;
      visibleCounts[day] += PAGE_SIZE;
      renderWeekend();
      const first = $(`cards-${day}`).children[visibleCounts[day] - PAGE_SIZE];
      if (first) first.querySelector("button")?.focus();
    });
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

/* ---------- delegated listeners ---------- */

document.addEventListener("click", (ev) => {
  const icsBtn = ev.target.closest("[data-ics]");
  if (icsBtn) {
    const e = EVT_BY_KEY[icsBtn.dataset.ics];
    if (e) {
      const slot = icsBtn.dataset.slot;
      const target = slot != null && e._showtimes && e._showtimes[slot] ? Object.assign({}, e, e._showtimes[slot]) : e;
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
  const openBtn = ev.target.closest(".evt-btn");
  if (openBtn) {
    const e = EVT_BY_KEY[openBtn.dataset.key] || EVT_BY_ID.get(openBtn.dataset.eid);
    if (e) {
      state.event = e.id || openBtn.dataset.eid;
      pushState();
      dialogPushed = true;
      openDialog(e);
    }
  }
});

// Broken images fall back to their category illustration.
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

document.addEventListener("click", (ev) => {
  const more = $("more-opts");
  if (more.open && !more.contains(ev.target)) more.open = false;
});

window.addEventListener("popstate", () => {
  const wasOpen = $("event-dialog").open;
  dialogPushed = false;
  readStateFromURL();
  syncControls();
  renderWeekend();
  syncDialog();
  if (!wasOpen && !state.event) $("event-dialog").close();
});

/* ---------- boot ---------- */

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
      if (e.cost) ev.offers = { "@type": "Offer", price: e.cost };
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
      ? new Date(data.generated_at).toLocaleDateString("en-US", { month: "long", day: "numeric" })
      : "";
    $("updated-stamp").textContent = `Kid-friendly events this weekend near Holly Springs, Apex, and Cary.${generated ? ` Updated ${generated}.` : ""}`;

    for (const day of ["fri", "sat", "sun"]) {
      const iso = weekendForOffset(0)[day];
      if (iso) $(`date-${day}`).textContent = new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric" });
    }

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
    renderPlaces();
    renderWoodcreek();
    bindControls();
    $("loading-state").hidden = true;
    $("content-root").hidden = false;
    readStateFromURL();
    syncControls();
    renderWeekend();
    syncDialog();
  } catch (err) {
    $("loading-state").hidden = true;
    $("error-state").hidden = false;
  }
}

main();
