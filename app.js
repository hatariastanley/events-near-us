/* Triangle Family Weekend — renders data/events.json into ranked day sections.
 * Contract: data/events.json schema is defined in docs/plans/ (the ONLY interface
 * between the refresh pipeline and this frontend). Do not change field names
 * without updating the scraper and REFRESH.md together. */

const NEARBY_TOWNS = ["Holly Springs", "Apex", "Cary", "Fuquay-Varina", "Morrisville", "New Hill",
                      "Wake Forest", "Knightdale", "Garner"];

// Town centroids (lat,lng) for distance sorting — Triangle NC.
const TOWN_COORDS = {
  "Holly Springs": [35.651, -78.834], "Apex": [35.733, -78.851], "Cary": [35.791, -78.781],
  "Fuquay-Varina": [35.584, -78.800], "Morrisville": [35.823, -78.825], "New Hill": [35.678, -78.940],
  "Wake Forest": [35.980, -78.510], "Knightdale": [35.788, -78.480], "Garner": [35.711, -78.614],
  "Raleigh": [35.780, -78.639], "Durham": [35.994, -78.899], "Chapel Hill": [35.913, -79.056],
  "Carrboro": [35.910, -79.075], "Hillsborough": [36.075, -79.100], "Wendell": [35.781, -78.370],
  "Clayton": [35.650, -78.456], "Youngsville": [36.025, -78.474], "Pittsboro": [35.720, -79.177],
  "Sanford": [35.480, -79.180], "Zebulon": [35.824, -78.315],
};

let home = null; // {zip, lat, lng} once the user sets a ZIP

function haversineMi(a, b) {
  const R = 3958.8, rad = (d) => (d * Math.PI) / 180;
  const dLat = rad(b[0] - a[0]), dLng = rad(b[1] - a[1]);
  const h = Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

function eventDistanceMi(e) {
  if (!home) return null;
  let coords = TOWN_COORDS[e.city];
  if (!coords) {
    const hay = `${e.city || ""} ${e.venue || ""} ${e.title || ""}`.toLowerCase();
    for (const [town, c] of Object.entries(TOWN_COORDS)) {
      if (hay.includes(town.toLowerCase())) { coords = c; break; }
    }
  }
  return coords ? Math.round(haversineMi([home.lat, home.lng], coords)) : null;
}

async function geocodeZip(zip) {
  const res = await fetch(`https://api.zippopotam.us/us/${zip}`);
  if (!res.ok) throw new Error("ZIP not found");
  const data = await res.json();
  const place = data.places?.[0];
  if (!place) throw new Error("ZIP not found");
  return { zip, lat: parseFloat(place.latitude), lng: parseFloat(place.longitude) };
}

const FILTERS = {
  all: () => true,
  free: (e) => (e.tags || []).includes("free"),
  outdoor: (e) => e.indoor === false,
  indoor: (e) => e.indoor === true,
  // With a ZIP set, "nearby" shows all events sorted by distance.
  nearby: (e) => home ? true : NEARBY_TOWNS.includes(e.city),
};

let allEvents = [];
let woodcreekData = null;

async function loadEvents() {
  const res = await fetch("data/events.json");
  if (!res.ok) throw new Error(`events.json: ${res.status}`);
  return res.json();
}

async function loadWoodcreekEvents() {
  const res = await fetch("data/woodcreek_events.json");
  if (!res.ok) throw new Error(`woodcreek_events.json: ${res.status}`);
  return res.json();
}

function scoreBadge(score) {
  const top = score >= 85 ? " top" : "";
  return `<div class="score" title="Family-fit score">
    <span class="score-num${top}">${score}</span>
    <span class="score-label">family fit</span>
  </div>`;
}

function tagChip(tag) {
  const cls = tag === "free" ? " free" : tag === "scary" || tag === "21+" ? " caution" : "";
  return `<span class="tag${cls}">${escapeHtml(tag)}</span>`;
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

function cardHtml(e, dateStr, showDate = false) {
  const time = e._showtimes && e._showtimes.length > 1
    ? e._showtimes.map((t) => (t.end ? `${t.start}–${t.end}` : t.start || "Time TBA")).join(" · ")
    : e.end ? `${e.start}–${e.end}` : e.start || "Time TBA";
  // Venue strings often restate the city — as a trailing segment, a
  // comma-delimited component, or the start of a "City ST ZIP" component
  // inside a full address — so don't repeat it.
  const cityLow = (e.city || "").trim().toLowerCase();
  const cityHead = new RegExp(`^${cityLow.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(\\s|$)`);
  const venueHasCity = !!(e.venue && cityLow) && (
    e.venue.trim().toLowerCase().endsWith(cityLow)
    || e.venue.split(",").some((p) => {
      const c = p.trim().toLowerCase();
      return c === cityLow || cityHead.test(c);
    }));
  const place = [e.venue, venueHasCity ? "" : e.city].filter(Boolean).join(", ");
  // Merged-showtime cards link per slot below; a top-level link would imply
  // every showing shares the first booking URL.
  const merged = e._showtimes && e._showtimes.length > 1;
  const link = e.url && !merged
    ? `<a class="event-link" href="${escapeAttr(e.url)}" target="_blank" rel="noopener" aria-label="Details for ${escapeAttr(e.title)}">Details →</a>`
    : "";
  const dist = eventDistanceMi(e);
  const distChip = dist != null ? `<span class="tag distance">${dist} mi</span>` : "";
  const hasFreeTag = (e.tags || []).some((t) => /free/i.test(t));
  // Only a bare "Free" is redundant with the free tag — cost text carrying
  // real info (registration instructions, materials fee) still shows.
  const bareFree = /^\s*free[.!]?\s*$/i.test(e.cost || "");
  const costChip = e.cost && !(bareFree && hasFreeTag)
    ? `<span class="tag cost">${escapeHtml(e.cost)}</span>` : "";
  // Admission conditions (membership/registration/etc.) — keep whatever the
  // pipeline supplies under any of the condition field names.
  const cond = e.cost_condition || e.condition || e.admission_note || e.charge_conditions || "";
  const condChip = cond ? `<span class="tag condition">${escapeHtml(cond)}</span>` : "";
  const evtKey = eventKey(e, dateStr);
  window._evtMap[evtKey] = e;
  const dateLabel = showDate && dateStr ? `${escapeHtml(fmtCardDate(dateStr))} · ` : "";
  return `<article class="card">
    ${scoreBadge(e.family_score)}
    <div class="card-body">
      <h3>${escapeHtml(e.title)}</h3>
      <p class="meta">${dateLabel}<strong>${escapeHtml(time)}</strong>${place ? ` · ${escapeHtml(place)}` : ""}</p>
      ${e.why ? `<p class="why">${escapeHtml(e.why)}</p>` : ""}
      <div class="tags">${distChip}${costChip}${condChip}${(e.tags || []).map(tagChip).join("")}${link}</div>
      ${calendarLinks(e, dateStr, evtKey)}
    </div>
  </article>`;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const escapeAttr = escapeHtml;

function eventKey(e, dateStr) {
  const base = [e.id || "", e.title || "", dateStr, e.source || "", e.venue || "", e.url || ""].join("|");
  let h = 5381;
  for (let i = 0; i < base.length; i++) h = ((h << 5) + h + base.charCodeAt(i)) >>> 0;
  return `${e.id || "event"}-${dateStr}-${h.toString(36)}`;
}

function parseTime(timeStr) {
  if (!timeStr) return null;
  const m = timeStr.match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)?/i);
  if (!m) return null;
  let h = parseInt(m[1], 10);
  const min = m[2] ? parseInt(m[2], 10) : 0;
  const ampm = (m[3] || "").toLowerCase();
  if (ampm === "pm" && h < 12) h += 12;
  if (ampm === "am" && h === 12) h = 0;
  return { h, min };
}

function toIcsDateTime(dateStr, timeStr, allDay = false) {
  const d = new Date(dateStr + "T12:00:00");
  if (allDay) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}${m}${day}`;
  }
  const t = parseTime(timeStr);
  if (!t) return null;
  d.setHours(t.h, t.min, 0, 0);
  const y = d.getFullYear();
  const mo = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  const hr = String(t.h).padStart(2, "0");
  const mi = String(t.min).padStart(2, "0");
  return `${y}${mo}${day}T${hr}${mi}00`;
}

function toGcalDateTime(dateStr, timeStr) {
  const d = new Date(dateStr + "T12:00:00");
  const t = parseTime(timeStr);
  if (!t) return null;
  d.setHours(t.h, t.min, 0, 0);
  const y = d.getFullYear();
  const mo = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  const hr = String(t.h).padStart(2, "0");
  const mi = String(t.min).padStart(2, "0");
  return `${y}${mo}${day}T${hr}${mi}00`;
}

function nextDateStr(dateStr) {
  const d = new Date(dateStr + "T12:00:00");
  d.setDate(d.getDate() + 1);
  const y = d.getFullYear();
  const mo = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${mo}-${day}`;
}

function addHours(dateTimeStr, hours) {
  const y = parseInt(dateTimeStr.slice(0, 4), 10);
  const mo = parseInt(dateTimeStr.slice(4, 6), 10) - 1;
  const d = parseInt(dateTimeStr.slice(6, 8), 10);
  const h = parseInt(dateTimeStr.slice(9, 11), 10);
  const mi = parseInt(dateTimeStr.slice(11, 13), 10);
  const dt = new Date(y, mo, d, h + hours, mi);
  const ny = dt.getFullYear();
  const nm = String(dt.getMonth() + 1).padStart(2, "0");
  const nd = String(dt.getDate()).padStart(2, "0");
  const nh = String(dt.getHours()).padStart(2, "0");
  const nmi = String(dt.getMinutes()).padStart(2, "0");
  return `${ny}${nm}${nd}T${nh}${nmi}00`;
}

function buildGoogleCalUrl(event, dateStr) {
  const title = event.title || "Event";
  const location = [event.venue, event.city].filter(Boolean).join(", ");
  const description = [event.why || event.description || "", event.url ? `Details: ${event.url}` : ""].filter(Boolean).join("\n\n");
  
  let dates;
  const startTime = event.start;
  const endTime = event.end;
  const isAllDay = !startTime || /all\s*day/i.test(startTime);
  
  if (isAllDay) {
    const d = new Date(dateStr + "T12:00:00");
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    const nextDay = new Date(d.getTime() + 86400000);
    const ny = nextDay.getFullYear();
    const nm = String(nextDay.getMonth() + 1).padStart(2, "0");
    const nd = String(nextDay.getDate()).padStart(2, "0");
    dates = `${y}${m}${day}/${ny}${nm}${nd}`;
  } else {
    const start = toGcalDateTime(dateStr, startTime);
    if (!start) return null;
    let end;
    const endParsed = endTime ? parseTime(endTime) : null;
    const st = parseTime(startTime);
    const endMinutes = endParsed ? endParsed.h * 60 + endParsed.min : null;
    const startMinutes = st ? st.h * 60 + st.min : 0;
    const useParsedEnd = endParsed && !(st && endMinutes === startMinutes);
    const endDate = useParsedEnd && st && endMinutes < startMinutes ? nextDateStr(dateStr) : dateStr;
    end = useParsedEnd ? toGcalDateTime(endDate, endTime) : addHours(start, 1); // 1-hour default when no end time
    dates = `${start}/${end}`;
  }
  
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: title,
    dates: dates,
    location: location,
    details: description,
    ctz: "America/New_York"
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function buildIcsContent(event, dateStr) {
  const title = event.title || "Event";
  const location = [event.venue, event.city].filter(Boolean).join(", ");
  const description = [event.why || event.description || "", event.url ? `Details: ${event.url}` : ""].filter(Boolean).join("\\n\\n");
  const slotTag = (event.start || "allday").replace(/[^a-z0-9]/gi, "");
  const uid = `${eventKey(event, dateStr)}-${slotTag}@trianglefamilyweekend`;
  
  const startTime = event.start;
  const endTime = event.end;
  const isAllDay = !startTime || /all\s*day/i.test(startTime);
  
  let dtstart, dtend;
  if (isAllDay) {
    dtstart = `DTSTART;VALUE=DATE:${toIcsDateTime(dateStr, null, true)}`;
    const nextDay = new Date(new Date(dateStr + "T12:00:00").getTime() + 86400000);
    const ny = nextDay.getFullYear();
    const nm = String(nextDay.getMonth() + 1).padStart(2, "0");
    const nd = String(nextDay.getDate()).padStart(2, "0");
    dtend = `DTEND;VALUE=DATE:${ny}${nm}${nd}`;
  } else {
    const start = toIcsDateTime(dateStr, startTime);
    if (!start) return null;
    let end;
    const endParsed = endTime ? parseTime(endTime) : null;
    const st = parseTime(startTime);
    const endMinutes = endParsed ? endParsed.h * 60 + endParsed.min : null;
    const startMinutes = st ? st.h * 60 + st.min : 0;
    const useParsedEnd = endParsed && !(st && endMinutes === startMinutes);
    const endDate = useParsedEnd && st && endMinutes < startMinutes ? nextDateStr(dateStr) : dateStr;
    end = useParsedEnd ? toIcsDateTime(endDate, endTime) : addHours(start, 1); // 1-hour default when no end time
    dtstart = `DTSTART;TZID=America/New_York:${start}`;
    dtend = `DTEND;TZID=America/New_York:${end}`;
  }
  
  const now = new Date();
  const stamp = `${now.getUTCFullYear()}${String(now.getUTCMonth() + 1).padStart(2, "0")}${String(now.getUTCDate()).padStart(2, "0")}T${String(now.getUTCHours()).padStart(2, "0")}${String(now.getUTCMinutes()).padStart(2, "0")}${String(now.getUTCSeconds()).padStart(2, "0")}Z`;
  
  return `BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Triangle Family Weekend//EN
BEGIN:VEVENT
UID:${uid}
DTSTAMP:${stamp}
${dtstart}
${dtend}
SUMMARY:${title.replace(/[,;]/g, "\\$&")}
LOCATION:${location.replace(/[,;]/g, "\\$&")}
DESCRIPTION:${description.replace(/[,;]/g, "\\$&")}
END:VEVENT
END:VCALENDAR`;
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

function calendarLinks(event, dateStr, evtKey) {
  const key = evtKey || eventKey(event, dateStr);
  const times = event._showtimes && event._showtimes.length > 1 ? event._showtimes : null;
  if (times) {
    const rows = times.map((t, i) => {
      const label = t.end ? `${t.start}–${t.end}` : t.start || "Time TBA";
      const det = t.url
        ? `<a class="cal-btn det" href="${escapeAttr(t.url)}" target="_blank" rel="noopener" aria-label="Details for the ${escapeAttr(label)} showing of ${escapeAttr(event.title)}">Details →</a>` : "";
      const g = buildGoogleCalUrl(Object.assign({}, event, t), dateStr);
      const gcal = g
        ? `<a href="${escapeAttr(g)}" target="_blank" rel="noopener" class="cal-btn gcal" title="Add the ${escapeAttr(label)} showing to Google Calendar" aria-label="Add the ${escapeAttr(label)} showing to Google Calendar">📅 Google</a>` : "";
      return `<div class="showtime-row"><span class="showtime-label">${escapeHtml(label)}</span>${det}${gcal}<button type="button" class="cal-btn ics" data-evt-key="${escapeAttr(key)}" data-date="${escapeAttr(dateStr)}" data-slot="${i}" title="Download .ics for the ${escapeAttr(label)} showing">📥 .ics</button></div>`;
    }).join("");
    return `<div class="cal-links cal-links-merged"><span class="cal-label">Pick a showtime:</span>${rows}</div>`;
  }
  const gcalUrl = buildGoogleCalUrl(event, dateStr);
  if (!gcalUrl) return "";
  return `<div class="cal-links">
    <a href="${escapeAttr(gcalUrl)}" target="_blank" rel="noopener" class="cal-btn gcal" title="Add to Google Calendar">📅 Google</a>
    <button type="button" class="cal-btn ics" data-evt-key="${escapeAttr(key)}" data-date="${escapeAttr(dateStr)}" title="Download .ics for Apple/Outlook">📥 .ics</button>
  </div>`;
}

window._evtMap = {};

document.addEventListener("click", (ev) => {
  const btn = ev.target.closest(".cal-btn.ics[data-evt-key]");
  if (!btn) return;
  let e = window._evtMap[btn.dataset.evtKey];
  if (!e) return;
  const slot = btn.dataset.slot;
  if (slot != null && e._showtimes && e._showtimes[slot]) {
    e = Object.assign({}, e, e._showtimes[slot]);
  }
  downloadIcs(e, btn.dataset.date);
});

function fmtDate(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric" });
}

function fmtCardDate(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" });
}

function fmtWeekRange(startDate) {
  const end = new Date(startDate.getFullYear(), startDate.getMonth(), startDate.getDate() + 6);
  const startMonth = startDate.toLocaleDateString("en-US", { month: "short" });
  const endMonth = end.toLocaleDateString("en-US", { month: "short" });
  if (startMonth === endMonth) {
    return `${startMonth} ${startDate.getDate()}–${end.getDate()}`;
  }
  return `${startMonth} ${startDate.getDate()} – ${endMonth} ${end.getDate()}`;
}

const WEEKEND_COUNT = 2; // minimum options; grows to cover the feed's last dated event

function fmtShortDate(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function addDaysISO(iso, days) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + days);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function todayISO() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function currentWeekendDates() {
  if (!weekendDates.fri) return {};
  const fri = weekendDates.fri;
  const satOff = weekendDates.sat
    ? Math.round((new Date(weekendDates.sat + "T12:00:00") - new Date(fri + "T12:00:00")) / 86400000)
    : 1;
  const sunOff = weekendDates.sun
    ? Math.round((new Date(weekendDates.sun + "T12:00:00") - new Date(fri + "T12:00:00")) / 86400000)
    : 2;
  const today = todayISO();
  let weeks = 0;
  let sun = addDaysISO(fri, sunOff);
  while (sun < today) {
    weeks += 1;
    sun = addDaysISO(fri, sunOff + weeks * 7);
  }
  const baseFri = addDaysISO(fri, weeks * 7);
  return { fri: baseFri, sat: addDaysISO(baseFri, satOff), sun: addDaysISO(baseFri, sunOff) };
}

function weekendForOffset(offset) {
  const base = currentWeekendDates();
  if (!base.fri) return {};
  const shift = offset * 7;
  return {
    fri: addDaysISO(base.fri, shift),
    sat: addDaysISO(base.sat || addDaysISO(base.fri, 1), shift),
    sun: addDaysISO(base.sun || addDaysISO(base.fri, 2), shift),
  };
}

function weekendOffsetsAvailable() {
  const base = currentWeekendDates();
  if (!base.fri) return WEEKEND_COUNT;
  const lastSun = base.sun || addDaysISO(base.fri, 2);
  const lastDate = allEvents.reduce(
    (m, e) => (e.date && e.date > m ? e.date : m), lastSun);
  let n = 1;
  while (n < 52 && addDaysISO(lastSun, (n - 1) * 7) < lastDate) n += 1;
  return Math.max(WEEKEND_COUNT, n);
}

function weekendOptionLabel(offset, dates) {
  const start = new Date(dates.fri + "T12:00:00");
  const end = new Date(dates.sun + "T12:00:00");
  const startMonth = start.toLocaleDateString("en-US", { month: "short" });
  const endMonth = end.toLocaleDateString("en-US", { month: "short" });
  const range = startMonth === endMonth && start.getFullYear() === end.getFullYear()
    ? `${startMonth} ${start.getDate()}–${end.getDate()}`
    : `${fmtShortDate(dates.fri)}–${fmtShortDate(dates.sun)}`;
  if (offset === 0) return `This weekend · ${range}`;
  if (offset === 1) return `Next weekend · ${range}`;
  return `Weekend of ${range}`;
}

function sortEventsForFilter(events, filter) {
  return events.sort((a, b) => {
    // Setting a ZIP is a distance-sort request — distance leads, score breaks ties.
    if (filter === "nearby" && home) {
      const d = (eventDistanceMi(a) ?? 9999) - (eventDistanceMi(b) ?? 9999);
      if (d !== 0) return d;
    }
    return b.family_score - a.family_score;
  });
}

let weekendDates = {};
let activeWeekend = 0;
let activeQuery = "";

function eventDays(e) {
  return e.days || (e.day ? [e.day] : []);
}

function matchesQuery(e, q) {
  const hay = `${e.title || ""} ${e.venue || ""} ${e.city || ""} ${e.cost || ""} ${(e.tags || []).join(" ")} ${e.why || ""}`.toLowerCase();
  return q.split(/\s+/).every((term) => hay.includes(term));
}

// Navigation/category stubs scraped as "events" carry no details at all —
// a deliberate listing-pointer keeps at least a cost like "See listing".
function isStubLink(e) {
  const noTime = !e.start || e.start === "Time TBA";
  return !e.date && noTime && !e.venue && !e.city && !e.cost;
}

function renderWeekend(offset, filter = "all") {
  const dates = weekendForOffset(offset);
  restoreWeekendView(dates);
  const match = FILTERS[filter] || FILTERS.all;
  const feedSun = weekendDates.sun || (weekendDates.fri ? addDaysISO(weekendDates.fri, 2) : "");
  const isFeedWeekend = weekendDates.fri && dates.fri === weekendDates.fri && dates.sun === feedSun;
  const narrowing = filter !== "all" || activeQuery !== "";
  let shown = 0;
  for (const day of ["fri", "sat", "sun"]) {
    const dateStr = dates[day] || "";
    const events = allEvents.filter((e) => {
      const inWeekend = e.date
        ? e.date === dateStr
        : Boolean(isFeedWeekend) && eventDays(e).includes(day);
      return inWeekend && !isStubLink(e) && match(e) && (!activeQuery || matchesQuery(e, activeQuery));
    });
    const deduped = mergeShowtimes(events, dateStr);
    sortEventsForFilter(deduped, filter);
    document.getElementById(`cards-${day}`).innerHTML = deduped.length
      ? deduped.map((e) => cardHtml(e, dateStr)).join("")
      : `<p class="day-empty">${narrowing ? "Nothing matches here." : "No events listed."}</p>`;
    shown += deduped.length;
  }
  const empty = document.getElementById("empty-state");
  empty.textContent = activeQuery
    ? `No events match “${activeQuery}” — ${weekendOptionLabel(offset, dates)}.`
    : `No events found for ${weekendOptionLabel(offset, dates)}.`;
  empty.hidden = shown > 0;
  const count = document.getElementById("result-count");
  if (count) {
    count.textContent = `${shown} event${shown === 1 ? "" : "s"}${activeQuery ? ` matching “${activeQuery}”` : ""}`;
  }
}

let activeFilter = "all";
let activeTab = "weekend";

function fmtFullDate(iso) {
  const d = new Date(iso + "T12:00:00");
  return d.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" });
}

function woodcreekCardHtml(e) {
  const time = e.end ? `${e.start}–${e.end}` : e.start || "";
  const dateStrDisplay = fmtFullDate(e.date);
  const evtKey = eventKey(e, e.date);
  window._evtMap[evtKey] = e;
  return `<article class="card woodcreek-card">
    <div class="card-body">
      <h3>${escapeHtml(e.title)}</h3>
      <p class="meta"><strong>${escapeHtml(dateStrDisplay)}</strong>${time ? ` · ${escapeHtml(time)}` : ""}${e.venue ? ` · ${escapeHtml(e.venue)}` : ""}${e.cost ? ` · ${escapeHtml(e.cost)}` : ""}</p>
      ${e.description ? `<p class="description">${escapeHtml(e.description)}</p>` : ""}
      ${calendarLinks(e, e.date, evtKey)}
    </div>
  </article>`;
}

function renderWoodcreek() {
  if (!woodcreekData) return;
  const allWcEvents = woodcreekData.events || [];
  const container = document.getElementById("woodcreek-cards");
  const sourceEl = document.getElementById("woodcreek-source");
  const emptyEl = document.getElementById("woodcreek-empty");

  if (woodcreekData.source_info) {
    const info = woodcreekData.source_info;
    sourceEl.textContent = `Source: ${info.source_name || "Woodcreek Newsletter"} (${info.organizer || "Woodcreek HOA"})`;
  }

  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const upcomingEvents = allWcEvents.filter((e) => {
    if (!e.date) return false;
    const eventDate = new Date(e.date + "T23:59:59");
    return eventDate >= today;
  });

  if (upcomingEvents.length > 0) {
    const sorted = [...upcomingEvents].sort((a, b) => new Date(a.date) - new Date(b.date));
    container.innerHTML = sorted.map(woodcreekCardHtml).join("");
    emptyEl.hidden = true;
  } else if (allWcEvents.length > 0) {
    const past = [...allWcEvents].sort((a, b) => new Date(b.date) - new Date(a.date));
    container.innerHTML = past.map(woodcreekCardHtml).join("");
    emptyEl.hidden = true;
    sourceEl.textContent += " · No upcoming events — showing recent past events.";
  } else {
    container.innerHTML = "";
    emptyEl.hidden = false;
  }
}

function switchTab(tab) {
  activeTab = tab;
  document.querySelectorAll(".tab").forEach((t) => {
    const on = t.dataset.tab === tab;
    t.classList.toggle("is-active", on);
    t.setAttribute("aria-selected", String(on));
  });

  const weekendRoot = document.getElementById("events-root");
  const woodcreekRoot = document.getElementById("woodcreek-root");
  const controlBar = document.getElementById("control-bar");

  if (tab === "weekend") {
    weekendRoot.hidden = false;
    woodcreekRoot.hidden = true;
    controlBar.hidden = false;
    renderWeekend(activeWeekend, activeFilter);
  } else if (tab === "woodcreek") {
    weekendRoot.hidden = true;
    woodcreekRoot.hidden = false;
    controlBar.hidden = true;
    renderWoodcreek();
  }
}

function restoreWeekendView(dates = weekendDates) {
  const container = document.getElementById("events-root");
  container.innerHTML = `
    <section class="day-section" data-day="fri" aria-labelledby="day-fri">
      <h2 id="day-fri"><span class="day-name">Friday</span><span class="day-date" id="date-fri">${fmtDate(dates.fri || "")}</span></h2>
      <div class="cards" id="cards-fri"></div>
    </section>
    <section class="day-section" data-day="sat" aria-labelledby="day-sat">
      <h2 id="day-sat"><span class="day-name">Saturday</span><span class="day-date" id="date-sat">${fmtDate(dates.sat || "")}</span></h2>
      <div class="cards" id="cards-sat"></div>
    </section>
    <section class="day-section" data-day="sun" aria-labelledby="day-sun">
      <h2 id="day-sun"><span class="day-name">Sunday</span><span class="day-date" id="date-sun">${fmtDate(dates.sun || "")}</span></h2>
      <div class="cards" id="cards-sun"></div>
    </section>
    <p class="empty-state" id="empty-state" hidden>No events match those filters this weekend.</p>
  `;
}

function bindTabs() {
  document.getElementById("tabs").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".tab");
    if (!btn) return;
    switchTab(btn.dataset.tab);
  });
}

function populateWeekendSelect() {
  const select = document.getElementById("range-select");
  if (!select) return;
  select.innerHTML = "";
  for (let i = 0; i < weekendOffsetsAvailable(); i++) {
    const dates = weekendForOffset(i);
    const option = document.createElement("option");
    option.value = String(i);
    option.textContent = weekendOptionLabel(i, dates);
    select.appendChild(option);
  }
  select.value = String(activeWeekend);
}

function bindRangeSelector() {
  const select = document.getElementById("range-select");
  select.addEventListener("change", () => {
    activeWeekend = parseInt(select.value, 10) || 0;
    renderWeekend(activeWeekend, activeFilter);
    const bar = document.getElementById("control-bar");
    const top = document.getElementById("events-root").getBoundingClientRect().top
      + window.scrollY - (bar ? bar.offsetHeight : 0) - 8;
    window.scrollTo(0, Math.max(0, top));
  });
}

function setActiveChip(filter) {
  document.querySelectorAll(".chip").forEach((c) => {
    if (c.classList.contains("zip-btn")) return;
    const on = c.dataset.filter === filter;
    c.classList.toggle("is-active", on);
    c.setAttribute("aria-pressed", String(on));
  });
}

function clearZipState() {
  home = null;
  localStorage.removeItem("home");
  document.getElementById("zip-input").value = "";
  document.getElementById("zip-status").textContent = "";
  document.getElementById("zip-clear").hidden = true;
  // A cleared ZIP can't sort by distance — drop back to the default view.
  if (activeFilter === "nearby") {
    activeFilter = "all";
    setActiveChip("all");
  }
}

function bindFilters() {
  document.getElementById("filters").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".chip");
    if (!btn || btn.classList.contains("zip-btn")) return;
    setActiveChip(btn.dataset.filter);
    activeFilter = btn.dataset.filter;
    // Leaving the distance view: drop the stored ZIP and stale sort text.
    if (activeFilter !== "nearby" && home) clearZipState();
    renderWeekend(activeWeekend, activeFilter);
  });

  document.getElementById("search-input").addEventListener("input", (ev) => {
    activeQuery = ev.target.value.trim().toLowerCase();
    renderWeekend(activeWeekend, activeFilter);
  });

  document.getElementById("zip-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const input = document.getElementById("zip-input");
    const status = document.getElementById("zip-status");
    const zip = input.value.trim();
    if (!/^\d{5}$/.test(zip)) {
      status.textContent = "Enter a 5-digit ZIP";
      status.classList.add("error");
      return;
    }
    status.textContent = "…";
    status.classList.remove("error");
    try {
      home = await geocodeZip(zip);
      localStorage.setItem("home", JSON.stringify(home));
      status.textContent = `Sorting from ${zip}`;
      document.getElementById("zip-clear").hidden = false;
      // Jump straight to distance view — that's why they set it.
      setActiveChip("nearby");
      activeFilter = "nearby";
      renderWeekend(activeWeekend, "nearby");
    } catch {
      status.textContent = "ZIP not recognized";
      status.classList.add("error");
    }
  });

  document.getElementById("zip-clear").addEventListener("click", () => {
    clearZipState();
    renderWeekend(activeWeekend, activeFilter);
  });
}

function injectEventJsonLd() {
  const feedDates = [weekendDates.fri, weekendDates.sat, weekendDates.sun].filter(Boolean);
  if (!feedDates.length) return;
  const items = allEvents
    .filter((e) => e.date && feedDates.includes(e.date))
    .sort((a, b) => b.family_score - a.family_score)
    .slice(0, 12)
    .map((e) => {
      const ev = { "@type": "Event", name: e.title, startDate: e.date };
      if (e.url) ev.url = e.url;
      if (e.venue || e.city) {
        ev.location = { "@type": "Place", name: [e.venue, e.city].filter(Boolean).join(", ") };
      }
      if (e.cost) ev.offers = { "@type": "Offer", price: e.cost };
      return ev;
    });
  if (!items.length) return;
  const s = document.createElement("script");
  s.type = "application/ld+json";
  s.textContent = JSON.stringify({
    "@context": "https://schema.org",
    "@type": "ItemList",
    itemListElement: items.map((item, i) => ({ "@type": "ListItem", position: i + 1, item })),
  });
  document.head.appendChild(s);
}

async function main() {
  try {
    const data = await loadEvents();
    allEvents = data.events || [];
    const wk = data.weekend || {};
    weekendDates = wk;
    for (const day of ["fri", "sat", "sun"]) {
      if (wk[day]) document.getElementById(`date-${day}`).textContent = fmtDate(wk[day]);
    }
    populateWeekendSelect();
    if (data.generated_at) {
      const when = new Date(data.generated_at).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });
      document.getElementById("updated-stamp").textContent = `Updated ${when} · ${allEvents.length} events this season`;
    }
    const saved = localStorage.getItem("home");
    if (saved) {
      try {
        home = JSON.parse(saved);
        document.getElementById("zip-input").value = home.zip;
        document.getElementById("zip-status").textContent = `Sorting from ${home.zip}`;
        document.getElementById("zip-clear").hidden = false;
        activeFilter = "nearby";
        setActiveChip("nearby");
      } catch { localStorage.removeItem("home"); home = null; }
    }

    try {
      woodcreekData = await loadWoodcreekEvents();
    } catch {
      woodcreekData = { events: [] };
    }
    // Hide the Woodcreek tab entirely when nothing is upcoming (stale data).
    const todayStart = new Date();
    todayStart.setHours(0, 0, 0, 0);
    const wcUpcoming = (woodcreekData.events || []).some(
      (e) => e.date && new Date(e.date + "T23:59:59") >= todayStart);
    document.querySelector('.tab[data-tab="woodcreek"]').hidden = !wcUpcoming;

    injectEventJsonLd();
    bindTabs();
    bindRangeSelector();
    bindFilters();
    renderWeekend(activeWeekend, activeFilter);
  } catch (err) {
    document.getElementById("events-root").innerHTML =
      `<p class="empty-state">Couldn't load events (${escapeHtml(err.message)}). Check back soon.</p>`;
  }
}

main();
