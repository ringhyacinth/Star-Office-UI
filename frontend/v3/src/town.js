// The Lodge town (GUL-2330), pure: rings of plots around one cowork building, the roads
// between them, the desk block inside the cowork, and A* over the resulting tile grid.
// No Phaser, no I/O: everything follows from layoutTown/buildTownGrid input.
//
// Geometry, in tiles:
//   - the town is a (2r+1) x (2r+1) grid of CELL_W x CELL_H cells, r rings around the
//     centre cell; ring r has 8r cells (8, 16, 24 for rings 1, 2, 3)
//   - the centre cell holds the plaza and, inside it, the cowork building with the desks
//   - every other cell holds one plot: a lot with a house, fenced by a 2-tile margin, and
//     a door facing the town centre with a driveway onto the nearest road
//   - roads are 2 tiles wide and run along every interior cell boundary
//   - a plot's cell is decided by its index alone, and the cell grid is anchored at a
//     fixed corner (ANCHOR_CELLS of slack for the widest ring), so adding agents never
//     moves an existing plot: the town only adds cells to the right and below

export const HOUSE_KINDS = [
  'manor', 'mystery', 'ops', 'workshop', 'watchtower',
  'library', 'writer', 'career', 'atelier', 'sandstone', 'cottage',
];

export const PLOT_W = 12;
export const PLOT_H = 10;
export const CELL_W = 16;
export const CELL_H = 14;
export const ROAD_W = 2;

// widest ring we lay plots out for; the cell grid is anchored so ring 3 starts at 0
const ANCHOR_CELLS = 3;
const PLOT_MARGIN = 2;
const HOUSE_INSET = 1;
const DRIVEWAY_STEPS = 4;

const ROOM_TO_HOUSE = {
  garage: 'workshop',
  serverroom: 'ops',
  factory: 'cottage',
  tokenden: 'cottage',
};

const FALLBACK_HOUSE = 'cottage';

/** The 11 house kinds of the spec; anything else becomes a cottage. */
export const houseKindFor = (room) => {
  if (typeof room === 'string' && HOUSE_KINDS.includes(room)) return room;
  if (typeof room === 'string' && Object.hasOwn(ROOM_TO_HOUSE, room)) return ROOM_TO_HOUSE[room];
  return FALLBACK_HOUSE;
};

/** Ring 1 holds 8 plots, ring 2 sixteen more, ring 3 twenty-four more. */
export const ringOf = (i) => {
  for (let r = 1; ; r++) if (i < 4 * r * (r + 1)) return r;
};

const cellCache = new Map();

// The cells of ring r, in an order where opposite cells sit next to each other: that keeps
// every partial ring balanced around the centre (AC-4) and keeps plot i stable for any n.
const ringCells = (r) => {
  if (cellCache.has(r)) return cellCache.get(r);
  const half = [];
  for (let dy = 0; dy <= r; dy++) {
    for (let dx = -r; dx <= r; dx++) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue;
      if (!(dy > 0 || (dy === 0 && dx > 0))) continue;
      half.push([dx, dy]);
    }
  }
  half.sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  const cells = [];
  for (const [dx, dy] of half) cells.push([dx, dy], [-dx, -dy]);
  cellCache.set(r, cells);
  return cells;
};

// FNV-1a over the agent name: the only thing the jitter is allowed to see.
const hashName = (name) => {
  const s = String(name ?? '');
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
};

/** -1..1 on each axis, decided by the agent name only. */
const jitterFor = (name) => {
  const h = hashName(name);
  return { x: (h % 3) - 1, y: ((h >>> 11) % 3) - 1 };
};

// Which way a plot's door looks: always at the town centre.
const facingFor = (dx, dy) => {
  if (dy < 0) return [0, 1]; // north of the centre, door on the south wall
  if (dy > 0) return [0, -1]; // south of the centre, door on the north wall
  return dx > 0 ? [-1, 0] : [1, 0]; // east / west of the centre
};

const doorFor = (x, y, [fx, fy]) => {
  if (fy > 0) return { tx: x + (PLOT_W >> 1), ty: y + PLOT_H - 1, dx: fx, dy: fy };
  if (fy < 0) return { tx: x + (PLOT_W >> 1), ty: y, dx: fx, dy: fy };
  return { tx: fx < 0 ? x : x + PLOT_W - 1, ty: y + (PLOT_H >> 1), dx: fx, dy: fy };
};

const coworkRect = () => ({
  x: ANCHOR_CELLS * CELL_W + 2,
  y: ANCHOR_CELLS * CELL_H + 2,
  w: CELL_W - 2,
  h: CELL_H - 2,
});

const plazaRect = () => ({ ...coworkRect() });

// The cowork fills the centre cell: a 6-wide, 4-deep block of 24 desks with a seat under
// each, then an annex of up to 16 more below it, outside the block's bounding box.
const deskFor = (i, cowork) => {
  let gx;
  let gy;
  let sy;
  if (i < 24) {
    gx = 1 + (i % 6);
    gy = 1 + 2 * Math.floor(i / 6);
    sy = gy + 1;
  } else {
    const k = i - 24;
    gx = 1 + (k % 8);
    gy = k < 8 ? 9 : 10;
    sy = gy === 9 ? 8 : 11;
  }
  return {
    index: i,
    tx: cowork.x + gx,
    ty: cowork.y + gy,
    seat: { tx: cowork.x + gx, ty: cowork.y + sy },
  };
};

const roadsFor = (rings, width, height) => {
  const roads = [];
  for (let k = ANCHOR_CELLS + 1 - rings; k <= ANCHOR_CELLS + rings; k++) {
    roads.push({ x: k * CELL_W, y: 0, w: ROAD_W, h: height });
    roads.push({ x: 0, y: k * CELL_H, w: width, h: ROAD_W });
  }
  return roads;
};

/** Plots on rings, roads, the cowork with its desks: all pure data. */
export function layoutTown(agents) {
  const list = Array.isArray(agents) ? agents : [];
  const n = list.length;
  const rings = n > 0 ? ringOf(n - 1) : 1;
  const cells = ANCHOR_CELLS + rings + 1;
  const width = cells * CELL_W;
  const height = cells * CELL_H;

  const plots = [];
  for (let i = 0; i < n; i++) {
    const ring = ringOf(i);
    const slot = i - 4 * (ring - 1) * ring;
    const [dx, dy] = ringCells(ring)[slot];
    const agent = list[i] ?? {};
    const jitter = jitterFor(agent.name);
    const x = (ANCHOR_CELLS + dx) * CELL_W + PLOT_MARGIN + jitter.x;
    const y = (ANCHOR_CELLS + dy) * CELL_H + PLOT_MARGIN + jitter.y;
    const facing = facingFor(dx, dy);
    plots.push({
      index: i,
      ring,
      x,
      y,
      w: PLOT_W,
      h: PLOT_H,
      kind: houseKindFor(agent.room),
      house: { x: x + HOUSE_INSET, y: y + HOUSE_INSET, w: PLOT_W - 2 * HOUSE_INSET, h: PLOT_H - 2 * HOUSE_INSET },
      door: doorFor(x, y, facing),
    });
  }

  const cowork = coworkRect();
  cowork.entrance = { tx: cowork.x + 11, ty: cowork.y + cowork.h - 1 };

  const desks = [];
  for (let i = 0; i < n; i++) desks.push(deskFor(i, cowork));

  return {
    width,
    height,
    rings,
    plots,
    cowork,
    plaza: plazaRect(),
    roads: roadsFor(rings, width, height),
    desks,
  };
}

/** Walkability over a town layout: roads, plaza, driveways and seats open; desks blocked. */
export function buildTownGrid(layout) {
  const { width, height } = layout;
  const blocked = Array.from({ length: height }, () => new Array(width).fill(true));
  const open = (x, y) => {
    if (x < 0 || y < 0 || x >= width || y >= height) return false;
    blocked[y][x] = false;
    return true;
  };
  const fill = (r) => {
    for (let y = r.y; y < r.y + r.h; y++) for (let x = r.x; x < r.x + r.w; x++) open(x, y);
  };

  for (const road of layout.roads) fill(road);
  fill(layout.plaza);

  for (const plot of layout.plots) {
    const { tx, ty, dx, dy } = plot.door;
    open(tx, ty);
    for (let s = 0, x = tx + dx, y = ty + dy; s < DRIVEWAY_STEPS; s++, x += dx, y += dy) {
      if (x < 0 || y < 0 || x >= width || y >= height) break;
      if (!blocked[y][x]) break; // reached a road
      open(x, y);
    }
  }

  for (const desk of layout.desks) {
    open(desk.seat.tx, desk.seat.ty);
    if (desk.ty >= 0 && desk.ty < height && desk.tx >= 0 && desk.tx < width) blocked[desk.ty][desk.tx] = true;
  }

  return { width, height, blocked };
}

const DIRS = [[0, -1], [1, 0], [0, 1], [-1, 0]];

/** A* (4-way, Manhattan, binary heap) over a town grid; [[x, y], ...] or null. */
export function townPath(grid, from, to) {
  const { width: W, height: H, blocked } = grid;
  const [sx, sy] = from;
  const [gx, gy] = to;
  const free = (x, y) => x >= 0 && y >= 0 && x < W && y < H && !blocked[y][x];
  if (!free(sx, sy) || !free(gx, gy)) return null;

  const key = (x, y) => y * W + x;
  const h = (x, y) => Math.abs(x - gx) + Math.abs(y - gy);
  const heap = new MinHeap();
  const best = new Map([[key(sx, sy), 0]]);
  const came = new Map();
  const done = new Set();
  heap.push([h(sx, sy), 0, sx, sy]);

  while (heap.size) {
    const [, cost, x, y] = heap.pop();
    const k = key(x, y);
    if (done.has(k)) continue;
    done.add(k);
    if (x === gx && y === gy) {
      const out = [[x, y]];
      let c = k;
      while (came.has(c)) {
        c = came.get(c);
        out.unshift([c % W, Math.floor(c / W)]);
      }
      return out;
    }
    for (const [dx, dy] of DIRS) {
      const nx = x + dx;
      const ny = y + dy;
      if (!free(nx, ny)) continue;
      const nk = key(nx, ny);
      const ng = cost + 1;
      if (ng < (best.get(nk) ?? Infinity)) {
        best.set(nk, ng);
        came.set(nk, k);
        heap.push([ng + h(nx, ny), ng, nx, ny]);
      }
    }
  }
  return null;
}

// ties broken towards the larger g, so paths run straight instead of zigzagging
const less = (a, b) => a[0] < b[0] || (a[0] === b[0] && a[1] > b[1]);

class MinHeap {
  constructor() {
    this.a = [];
  }

  get size() {
    return this.a.length;
  }

  push(v) {
    const a = this.a;
    a.push(v);
    let i = a.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (!less(a[i], a[p])) break;
      [a[i], a[p]] = [a[p], a[i]];
      i = p;
    }
  }

  pop() {
    const a = this.a;
    const top = a[0];
    const last = a.pop();
    if (a.length) {
      a[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1;
        const r = l + 1;
        let m = i;
        if (l < a.length && less(a[l], a[m])) m = l;
        if (r < a.length && less(a[r], a[m])) m = r;
        if (m === i) break;
        [a[i], a[m]] = [a[m], a[i]];
        i = m;
      }
    }
    return top;
  }
}
