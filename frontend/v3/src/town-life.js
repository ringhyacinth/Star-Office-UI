// Town life (GUL-2336): where a resident goes inside the cowork and how its house looks.
// Pure data and `Intl` only — no Phaser, no DOM, no Date.now() of its own (the caller passes
// the instant), so the renderer and the Node tests share exactly one answer.

/**
 * The four shared places in the cowork, as tiles relative to `layout.cowork`'s top-left
 * corner. The cowork is 14x12 and desks 0..23 fill columns 1..6, rows 1..8 (seats included),
 * so columns 8..13 are free: coffee bar top-left, server rack top-right, build bay
 * bottom-left, bookshelf bottom-right. Each list is a standing spot per resident.
 */
export const SHARED_SPOTS = {
  wait: [{ tx: 8, ty: 1 }, { tx: 9, ty: 1 }, { tx: 8, ty: 2 }, { tx: 9, ty: 2 }],
  ops: [{ tx: 12, ty: 1 }, { tx: 13, ty: 1 }, { tx: 12, ty: 2 }, { tx: 13, ty: 2 }],
  build: [{ tx: 8, ty: 7 }, { tx: 9, ty: 7 }, { tx: 8, ty: 8 }, { tx: 9, ty: 8 }],
  read: [{ tx: 12, ty: 7 }, { tx: 13, ty: 7 }, { tx: 12, ty: 8 }, { tx: 13, ty: 8 }],
};

const absolute = (cowork, rel) => ({ tx: cowork.x + rel.tx, ty: cowork.y + rel.ty });

/**
 * The seven zones of resident `index`, in absolute town tiles: its door (entry, rest), its
 * desk seat (work) and one standing tile of each shared spot. A plot and a desk never move
 * once they exist (town.js), so this only depends on the layout it is given.
 */
export function townZones(layout, index) {
  const plot = layout.plots[index];
  const desk = layout.desks[index];
  if (!plot || !desk) return null;
  const zone = (name) => {
    const list = SHARED_SPOTS[name];
    return absolute(layout.cowork, list[index % list.length]);
  };
  return {
    entry: { tx: plot.door.tx, ty: plot.door.ty },
    rest: { tx: plot.door.tx, ty: plot.door.ty },
    work: { tx: desk.seat.tx, ty: desk.seat.ty },
    wait: zone('wait'),
    ops: zone('ops'),
    build: zone('build'),
    read: zone('read'),
  };
}

// The Warsaw wall clock, through `Intl` only: the answer does not depend on the process's
// own time zone (a test runs the same question under TZ=America/New_York and Asia/Tokyo).
const WARSAW = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Europe/Warsaw', hourCycle: 'h23', hour: '2-digit', minute: '2-digit',
});

const minutesOf = (instant) => {
  const d = instant instanceof Date ? instant : new Date(instant);
  if (Number.isNaN(d.getTime())) return null;
  const parts = WARSAW.formatToParts(d);
  const hour = Number(parts.find((p) => p.type === 'hour')?.value);
  const minute = Number(parts.find((p) => p.type === 'minute')?.value);
  if (!Number.isFinite(hour) || !Number.isFinite(minute)) return null;
  return hour * 60 + minute;
};

/** Night is the Warsaw clock reading 22:00..06:59, in summer and in winter alike. */
export const isNight = (instant) => {
  const minutes = minutesOf(instant);
  return minutes === null ? false : minutes >= 22 * 60 || minutes < 7 * 60;
};

/** Two hours without a new event is as good as asleep, even in the middle of the day. */
export const ASLEEP_IDLE_MS = 2 * 3600 * 1000;

/**
 * How a house looks from outside: `away` (nobody home), `home` (window lit) or `asleep`
 * (dark window, `Zzz` over the roof).
 */
export function houseLook(state, { instant = Date.now(), idleMs = 0 } = {}) {
  if (!state || state.zone !== 'rest') return 'away';
  if (isNight(instant)) return 'asleep';
  return idleMs >= ASLEEP_IDLE_MS ? 'asleep' : 'home';
}
