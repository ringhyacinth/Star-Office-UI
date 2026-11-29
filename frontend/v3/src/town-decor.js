// Town decor (GUL-2336): what stands on the grass of the Lodge's town.
// Lamps at every road crossing, a fountain corner in the first empty ring cell, trees in the
// cells that hold no house, and one to three bushes or flower beds in every plot's yard.
// Everything follows from the layout (agent names included), so a reload draws the town twice.
import { buildTownGrid, CELL_W, CELL_H, PLOT_W, PLOT_H } from './town.js';

/** Every set-1 prop this module can return, for the loader and the publish check. */
export const TOWN_PROP_NAMES = [
  'tree_a', 'tree_b', 'tree_c', 'bush_a', 'bush_b', 'flower_bed_a', 'flower_bed_b',
  'lamp_lit', 'lamp_unlit', 'bench', 'fountain', 'notice_board', 'well',
];

const inRect = (r, x, y) => x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
const key = (x, y) => `${x},${y}`;

// mulberry32, seeded from the layout: the same layout always scatters the same trees.
function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const seedOf = (layout) => {
  let h = 2166136261;
  const mix = (v) => { h = Math.imul(h ^ (v | 0), 16777619); };
  mix(layout.width);
  mix(layout.height);
  mix(layout.rings);
  for (const p of layout.plots) {
    mix(p.x);
    mix(p.y);
    for (let i = 0; i < p.kind.length; i++) mix(p.kind.charCodeAt(i));
  }
  return h >>> 0;
};

// The cells of ring r, in the same order town.js lays plots out (duplicated here because
// town.js is frozen): north half first, then the mirrored south half.
const ringCells = (r) => {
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
  return cells;
};

// town.js anchors its cell grid so the widest ring starts at 0; the cowork sits one cell
// inset by 2 tiles, which is the only place that offset is visible from the outside.
const anchorCells = (layout) => (layout.cowork.x - 2) / CELL_W;

/**
 * The first empty cell in ring order: the lowest ring that still has a free slot, and the
 * first free slot of that ring. `null` when every cell of the used rings holds a house.
 */
export function firstFreeCell(layout) {
  const anchor = anchorCells(layout);
  for (let ring = 1; ring <= layout.rings; ring++) {
    const taken = new Set(
      layout.plots.filter((p) => p.ring === ring).map((p) => p.index - 4 * (ring - 1) * ring),
    );
    const cells = ringCells(ring);
    for (let slot = 0; slot < cells.length; slot++) {
      if (taken.has(slot)) continue;
      const [dx, dy] = cells[slot];
      return { ring, slot, x: (anchor + dx) * CELL_W, y: (anchor + dy) * CELL_H };
    }
  }
  return null;
}

// Every place where two road rectangles overlap: with 2-wide roads those are the crossings.
const crossings = (layout) => {
  const out = [];
  for (let i = 0; i < layout.roads.length; i++) {
    for (let j = i + 1; j < layout.roads.length; j++) {
      const a = layout.roads[i];
      const b = layout.roads[j];
      const x = Math.max(a.x, b.x);
      const y = Math.max(a.y, b.y);
      const w = Math.min(a.x + a.w, b.x + b.w) - x;
      const h = Math.min(a.y + a.h, b.y + b.h) - y;
      if (w > 0 && h > 0) out.push({ x, y, w, h });
    }
  }
  return out;
};

// Chebyshev distance from a rectangle: 0 inside, 1 on the ring touching it, and so on.
const distanceTo = (r, x, y) => Math.max(r.x - x, x - (r.x + r.w - 1), r.y - y, y - (r.y + r.h - 1), 0);

/**
 * What stands in the town: `[{ name, tx, ty }]`, one prop per tile, all on set-1 art.
 * Never a walkable tile, never inside a house, never outside the town.
 */
export function townDecor(layout) {
  const grid = buildTownGrid(layout);
  const random = seeded(seedOf(layout));
  const houses = layout.plots.map((p) => p.house);
  const used = new Set();
  const items = [];

  const inside = (x, y) => x >= 0 && y >= 0 && x < layout.width && y < layout.height;
  const solid = (x, y) => inside(x, y) && grid.blocked[y][x] === true;
  const free = (x, y) =>
    solid(x, y) && !houses.some((h) => inRect(h, x, y)) && !used.has(key(x, y));
  const put = (name, x, y) => {
    if (!free(x, y)) return false;
    used.add(key(x, y));
    items.push({ name, tx: x, ty: y });
    return true;
  };

  // 1. a lamp on the grass touching every crossing of two roads, walking outwards
  crossings(layout).forEach((c, i) => {
    const name = i % 2 === 0 ? 'lamp_lit' : 'lamp_unlit';
    for (let r = 1; r <= 5; r++) {
      const ring = [];
      for (let ty = c.y - r; ty < c.y + c.h + r; ty++) {
        for (let tx = c.x - r; tx < c.x + c.w + r; tx++) {
          if (distanceTo(c, tx, ty) === r) ring.push([tx, ty]);
        }
      }
      ring.sort((a, b) => a[1] - b[1] || a[0] - b[0]);
      if (ring.some(([tx, ty]) => put(name, tx, ty))) return;
    }
  });

  // 2. the plaza corner: the first empty ring cell takes the fountain, the notice board,
  //    two benches and a well. A full ring has no free cell, so it has no fountain.
  const cell = firstFreeCell(layout);
  if (cell) {
    const midX = cell.x + (CELL_W >> 1) - 1;
    const midY = cell.y + (CELL_H >> 1) - 1;
    const spots = [
      ['fountain', midX, midY],
      ['notice_board', midX - 2, midY - 2],
      ['bench', midX + 2, midY - 2],
      ['bench', midX - 2, midY + 2],
      ['well', midX + 2, midY + 2],
    ];
    for (const [name, tx, ty] of spots) {
      if (put(name, tx, ty)) continue;
      // a neighbour's driveway may own the preferred tile: look around the cell for one
      const fallback = [];
      for (let dy = 2; dy < CELL_H - 2; dy++) {
        for (let dx = 2; dx < CELL_W - 2; dx++) {
          fallback.push([cell.x + dx, cell.y + dy]);
        }
      }
      fallback.sort((a, b) => Math.abs(a[0] - tx) + Math.abs(a[1] - ty) - (Math.abs(b[0] - tx) + Math.abs(b[1] - ty)));
      for (const [fx, fy] of fallback) if (put(name, fx, fy)) break;
    }
  }

  // 3. every plot's yard gets one to three bushes or flower beds
  const yardKinds = ['bush_a', 'bush_b', 'flower_bed_a', 'flower_bed_b'];
  for (const plot of layout.plots) {
    const want = 1 + Math.floor(random() * 3);
    let placed = 0;
    const yard = [];
    for (let ty = plot.y; ty < plot.y + PLOT_H; ty++) {
      for (let tx = plot.x; tx < plot.x + PLOT_W; tx++) {
        if (inRect(plot.house, tx, ty)) continue;
        if (free(tx, ty)) yard.push([tx, ty]);
      }
    }
    // deterministic shuffle, so the yard does not always put its bush in the same corner
    for (let i = yard.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [yard[i], yard[j]] = [yard[j], yard[i]];
    }
    for (const [tx, ty] of yard) {
      if (placed >= want) break;
      if (put(yardKinds[Math.floor(random() * yardKinds.length)], tx, ty)) placed += 1;
    }
  }

  // 4. trees in the cells that hold no house, thicker towards the town's edge
  const anchor = anchorCells(layout);
  const center = (layout.cowork.x + layout.cowork.w / 2) / layout.width;
  const trees = ['tree_a', 'tree_b', 'tree_c'];
  for (let ring = 1; ring <= layout.rings; ring++) {
    ringCells(ring).forEach(([dx, dy], slot) => {
      const occupied = layout.plots.some((p) => p.ring === ring && p.index - 4 * (ring - 1) * ring === slot);
      if (occupied) return;
      const x0 = (anchor + dx) * CELL_W;
      const y0 = (anchor + dy) * CELL_H;
      const outward = Math.abs(x0 / layout.width - center) + Math.abs(y0 / layout.height - 0.5);
      const count = 2 + Math.floor(random() * 3) + (outward > 0.6 || ring >= layout.rings ? 2 : 0);
      const tiles = [];
      for (let ty = y0 + 1; ty < y0 + CELL_H - 1; ty++) {
        for (let tx = x0 + 1; tx < x0 + CELL_W - 1; tx++) {
          if (free(tx, ty)) tiles.push([tx, ty]);
        }
      }
      for (let i = tiles.length - 1; i > 0; i--) {
        const j = Math.floor(random() * (i + 1));
        [tiles[i], tiles[j]] = [tiles[j], tiles[i]];
      }
      for (let i = 0; i < count && i < tiles.length; i++) {
        put(trees[Math.floor(random() * trees.length)], tiles[i][0], tiles[i][1]);
      }
    });
  }

  return items;
}
