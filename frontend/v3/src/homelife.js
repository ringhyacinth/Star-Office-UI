// Home life (GUL-2331, Lodge v4 T10): what an agent does at home when nobody is
// watching — random but repeatable. Pure logic only: no Phaser, no DOM, no
// Math.random(), no Date.now(). Every instant is an argument, so the same
// (name, kind, instant) gives the same answer in any process time zone.
//
//   HOME_KINDS        the 11 home kinds of the Lodge table, in order
//   SHARED_ACTIVITIES the 8 activities every home has
//   SPOTS             the places an activity can happen at
//   activitiesFor(kind)     8 shared + 2..3 own activities (unknown kind -> cottage)
//   dayScheduleFor(name, kind, date)  one Warsaw day, midnight to midnight,
//                            contiguous 5..20 minute segments, deterministic
//   homeActivity(name, kind, instant) the segment covering an instant
//   layoutVariant(name, kind, count)  stable furniture variant 0..count-1
//
// The day is walked in absolute time from Warsaw midnight to the next Warsaw
// midnight, so DST days are 23 or 25 hours long without special cases, while
// the phases (night, morning, day, evening) are decided on the Warsaw clock.

const WARSAW_TZ = 'Europe/Warsaw';
const MIN = 60 * 1000;

// ---------------------------------------------------------------------------
// Data
// ---------------------------------------------------------------------------

export const HOME_KINDS = [
  'manor',
  'mystery',
  'ops',
  'workshop',
  'watchtower',
  'library',
  'writer',
  'career',
  'atelier',
  'sandstone',
  'cottage',
];

export const FALLBACK_KIND = 'cottage';

// Every activity has a pose (stand/sit/lie/walk), a spot from SPOTS and a prop
// name (or null). prop names are art lookups, not file paths.
export const SHARED_ACTIVITIES = [
  { id: 'sleep', pose: 'lie', spot: 'bed', prop: null },
  { id: 'nap', pose: 'lie', spot: 'sofa', prop: 'cushion' },
  { id: 'read', pose: 'sit', spot: 'armchair', prop: 'book' },
  { id: 'cook', pose: 'stand', spot: 'kitchen', prop: 'pan' },
  { id: 'eat', pose: 'sit', spot: 'table', prop: 'plate' },
  { id: 'cat', pose: 'sit', spot: 'cat_nook', prop: 'cat_toy' },
  { id: 'plants', pose: 'stand', spot: 'window', prop: 'watering_can' },
  { id: 'tv', pose: 'sit', spot: 'sofa', prop: 'remote' },
];

export const SPOTS = [
  'bed',
  'sofa',
  'armchair',
  'kitchen',
  'table',
  'bookshelf',
  'cat_nook',
  'window',
  'garden',
  'desk',
  'hearth',
  'workbench',
  'porch',
  'rack',
  'easel',
  'telescope',
  'craft_bench',
];

// Two or three own activities per kind: the thing only that home does.
const OWN_ACTIVITIES = {
  manor: [
    { id: 'tea', pose: 'sit', spot: 'hearth', prop: 'teacup' },
    { id: 'stoke_fire', pose: 'stand', spot: 'hearth', prop: 'poker' },
  ],
  mystery: [
    { id: 'investigate', pose: 'walk', spot: 'bookshelf', prop: 'magnifier' },
    { id: 'candles', pose: 'stand', spot: 'window', prop: 'candle' },
  ],
  ops: [
    { id: 'check_logs', pose: 'sit', spot: 'desk', prop: 'laptop' },
    { id: 'patch_panel', pose: 'stand', spot: 'rack', prop: 'cable' },
  ],
  workshop: [
    { id: 'tinker', pose: 'sit', spot: 'workbench', prop: 'wrench' },
    { id: 'solder', pose: 'sit', spot: 'workbench', prop: 'soldering_iron' },
    { id: 'drill', pose: 'stand', spot: 'workbench', prop: 'drill' },
  ],
  watchtower: [
    { id: 'scan', pose: 'stand', spot: 'telescope', prop: 'binoculars' },
    { id: 'signal', pose: 'sit', spot: 'desk', prop: 'radio' },
  ],
  library: [
    { id: 'catalogue', pose: 'sit', spot: 'desk', prop: 'card_box' },
    { id: 'dust_shelves', pose: 'stand', spot: 'bookshelf', prop: 'duster' },
  ],
  writer: [
    { id: 'draft', pose: 'sit', spot: 'desk', prop: 'pen' },
    { id: 'pace', pose: 'walk', spot: 'window', prop: null },
  ],
  career: [
    { id: 'prep', pose: 'sit', spot: 'desk', prop: 'notes' },
    { id: 'rehearse', pose: 'stand', spot: 'window', prop: 'script' },
  ],
  atelier: [
    { id: 'paint', pose: 'stand', spot: 'easel', prop: 'brush' },
    { id: 'sketch', pose: 'sit', spot: 'desk', prop: 'pencil' },
    { id: 'sculpt', pose: 'stand', spot: 'craft_bench', prop: 'chisel' },
  ],
  sandstone: [
    { id: 'sunbathe', pose: 'lie', spot: 'porch', prop: 'towel' },
    { id: 'sweep', pose: 'walk', spot: 'porch', prop: 'broom' },
  ],
  cottage: [
    { id: 'garden', pose: 'walk', spot: 'garden', prop: 'trowel' },
    { id: 'knit', pose: 'sit', spot: 'armchair', prop: 'yarn' },
  ],
};

export const SHARED_IDS = SHARED_ACTIVITIES.map((a) => a.id);

const kindKey = (kind) => (HOME_KINDS.includes(kind) ? kind : FALLBACK_KIND);

const byId = new Map(SHARED_ACTIVITIES.map((a) => [a.id, a]));

/**
 * The activities of one kind: the 8 shared ones in table order, then the
 * kind's own. An unknown kind falls back to the cottage (never throws).
 */
export function activitiesFor(kind) {
  const own = OWN_ACTIVITIES[kindKey(kind)] || [];
  for (const a of own) byId.set(a.id, a);
  return SHARED_ACTIVITIES.concat(own).map((a) => ({ ...a }));
}

const activityOf = (id) => byId.get(id) || SHARED_ACTIVITIES[0];

// ---------------------------------------------------------------------------
// Warsaw clock. Intl only: the result never depends on the process time zone.
// ---------------------------------------------------------------------------

const partsFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: WARSAW_TZ,
  hourCycle: 'h23',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

function warsawParts(ms) {
  const out = {};
  for (const part of partsFmt.formatToParts(new Date(ms))) {
    if (part.type !== 'literal') out[part.type] = Number(part.value);
  }
  return out;
}

/** Warsaw UTC offset (ms) at an instant. */
function offsetAt(ms) {
  const wholeSecond = Math.floor(ms / 1000) * 1000;
  const p = warsawParts(wholeSecond);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - wholeSecond;
}

/** UTC instant of a Warsaw wall-clock time. Boundaries used here never fall in a DST gap. */
function wallToUtc(dateStr, hour, minute) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const wall = Date.UTC(y, m - 1, d, hour, minute, 0);
  let utc = wall - offsetAt(wall);
  utc = wall - offsetAt(utc);
  return utc;
}

const pad = (n, w = 2) => String(n).padStart(w, '0');

/** The Warsaw calendar date ('YYYY-MM-DD') of an instant. */
function warsawDateOf(ms) {
  const p = warsawParts(ms);
  return `${pad(p.year, 4)}-${pad(p.month)}-${pad(p.day)}`;
}

function addDays(dateStr, n) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d) + n * 86400000);
  return `${pad(t.getUTCFullYear(), 4)}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`;
}

// ---------------------------------------------------------------------------
// Deterministic pseudo-randomness: a string seed and a mulberry32 stream.
// ---------------------------------------------------------------------------

function hash32(str) {
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

function stream(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const int = (rng, maxExclusive) => Math.floor(rng() * maxExclusive);

// ---------------------------------------------------------------------------
// Schedules
// ---------------------------------------------------------------------------

const nameKey = (name) => String(name == null ? '' : name).trim().toLowerCase();

const WAKE_FROM_MIN = 6 * 60; // never awake before 06:00: the night is quiet
const WAKE_SPAN_MIN = 61;
const SLEEP_FROM_MIN = 22 * 60;
const SLEEP_SPAN_MIN = 81;

// Weighted pools per phase. The weights are the whole "time of day" rule:
// mornings cook and eat, days are for work and the kind's own habits, evenings
// are tv / reading / the kind's own thing. Sleep and nap never appear in a
// daytime pool, so 10:00-17:00 stays awake.
const MORNING_POOL = [
  ['cook', 30],
  ['eat', 28],
  ['read', 12],
  ['cat', 10],
  ['plants', 10],
];
const DAY_POOL = [
  ['read', 16],
  ['cat', 14],
  ['plants', 12],
  ['cook', 9],
  ['eat', 9],
  ['tv', 8],
];
const EVENING_POOL = [
  ['tv', 26],
  ['read', 24],
];

function poolFor(phase, kind) {
  const own = OWN_ACTIVITIES[kindKey(kind)] || [];
  if (phase === 'morning') {
    return MORNING_POOL.concat(own.map((a) => [a.id, 4]));
  }
  if (phase === 'day') {
    const ownWeight = Math.round(70 / Math.max(own.length, 1));
    return DAY_POOL.concat(own.map((a) => [a.id, ownWeight]));
  }
  const ownWeight = Math.round(50 / Math.max(own.length, 1));
  return EVENING_POOL.concat(own.map((a) => [a.id, ownWeight]));
}

/** Pick from a weighted pool, never the activity we are already doing. */
function pick(pool, prevId, rng) {
  const allowed = pool.length > 1 ? pool.filter(([id]) => id !== prevId) : pool;
  const total = allowed.reduce((sum, [, w]) => sum + w, 0);
  let roll = rng() * total;
  for (const [id, w] of allowed) {
    roll -= w;
    if (roll < 0) return id;
  }
  return allowed[allowed.length - 1][0];
}

function segment(id, startMs, endMs) {
  const activity = activityOf(id);
  return {
    id,
    startMs,
    endMs,
    pose: activity.pose,
    spot: activity.spot,
    prop: activity.prop,
  };
}

const MIN_SEGMENT_MS = 5 * MIN;
const MAX_SEGMENT_MS = 20 * MIN;

// Chop [startMs, endMs) into 5..20 minute segments, never the same id twice in
// a row. Our phases are hours long, so the tail is always >= 5 minutes.
function fillPhase(out, startMs, endMs, pool, state, rng) {
  let t = startMs;
  if (endMs <= t) return;
  // A phase shorter than one segment is folded into the previous one when it fits.
  if (endMs - t < MIN_SEGMENT_MS && out.length > 0) {
    const prev = out[out.length - 1];
    if (endMs - prev.startMs <= MAX_SEGMENT_MS) {
      prev.endMs = endMs;
      return;
    }
  }
  while (t < endMs) {
    const remaining = endMs - t;
    let dur;
    if (remaining <= MAX_SEGMENT_MS) {
      dur = remaining;
    } else {
      dur = MIN * (5 + int(rng, 16));
      if (remaining - dur < MIN_SEGMENT_MS) dur = remaining - MIN_SEGMENT_MS;
    }
    const id = pick(pool, state.prevId, rng);
    out.push(segment(id, t, t + dur));
    state.prevId = id;
    t += dur;
  }
}

const SLEEP_ONLY = [['sleep', 1]];
const cache = new Map();

/**
 * The home schedule of one agent on one Warsaw day.
 *
 * Segments are contiguous and cover Warsaw midnight to the next Warsaw
 * midnight (23 h on 2027-03-28, 25 h on 2027-10-31). The same arguments always
 * give the same schedule. The array is cached and must be treated as read-only.
 */
export function dayScheduleFor(name, kind, dateStr) {
  const k = kindKey(kind);
  const key = `${nameKey(name)}|${k}|${dateStr}`;
  const hit = cache.get(key);
  if (hit) return hit;

  const rng = stream(hash32(`${key}|homelife`));
  const dayStart = wallToUtc(dateStr, 0, 0);
  const dayEnd = wallToUtc(addDays(dateStr, 1), 0, 0);

  const wakeUtc = wallToUtc(dateStr, 0, WAKE_FROM_MIN + int(rng, WAKE_SPAN_MIN));
  const morningUtc = wallToUtc(dateStr, 9, 0);
  const dayPhaseUtc = wallToUtc(dateStr, 19, 0);
  const bedUtc = wallToUtc(dateStr, 0, SLEEP_FROM_MIN + int(rng, SLEEP_SPAN_MIN));

  const out = [];
  const state = { prevId: 'sleep' }; // the night segment is what the day starts on
  fillPhase(out, dayStart, wakeUtc, SLEEP_ONLY, state, rng);
  fillPhase(out, wakeUtc, morningUtc, poolFor('morning', k), state, rng);
  fillPhase(out, morningUtc, dayPhaseUtc, poolFor('day', k), state, rng);
  fillPhase(out, dayPhaseUtc, bedUtc, poolFor('evening', k), state, rng);
  fillPhase(out, bedUtc, dayEnd, SLEEP_ONLY, state, rng);

  cache.set(key, out);
  return out;
}

/**
 * The segment an agent is living through at `instant` (ms since epoch). The day
 * is the Warsaw date of the instant, so 00:30 Warsaw belongs to the new day.
 */
export function homeActivity(name, kind, instant) {
  const schedule = dayScheduleFor(name, kind, warsawDateOf(instant));
  let lo = 0;
  let hi = schedule.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const seg = schedule[mid];
    if (instant < seg.startMs) hi = mid - 1;
    else if (instant >= seg.endMs) lo = mid + 1;
    else return seg;
  }
  return schedule[schedule.length - 1];
}

/**
 * Which furniture layout of a home this agent uses: an integer in
 * 0..count-1, stable for the same name and kind.
 */
export function layoutVariant(name, kind, count = 3) {
  const n = Math.max(1, Math.floor(Number(count) || 1));
  return hash32(`${nameKey(name)}|${kindKey(kind)}|layout`) % n;
}
