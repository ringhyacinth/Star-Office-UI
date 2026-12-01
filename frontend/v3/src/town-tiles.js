// Town ground (GUL-2336): which published set-1 tile goes on each town tile.
// Roads autotile from their neighbours, driveways are dirt, the cowork is the plaza and
// everything else outside is grass with a few flowers. Pure: no Phaser, no I/O.
import { buildTownGrid } from './town.js';

// The fence pieces are here too: drawFences() asks for the same town-tile-<name> keys, and a
// name the loader never asked for falls back to a flat placeholder on screen (GUL-2540: that
// was the flat grey and green ring around every open house).
/** Every set-1 ground tile this module can return, for the loader and the publish check. */
export const TOWN_TILE_NAMES = [
  'grass_a', 'grass_b', 'grass_c', 'flowers_grass_a', 'flowers_grass_b', 'dirt',
  'plaza_a', 'plaza_b',
  'fence_h', 'fence_v', 'fence_post', 'fence_gate',
  'road_center',
  'road_edge_n', 'road_edge_s', 'road_edge_e', 'road_edge_w',
  'road_outer_nw', 'road_outer_ne', 'road_outer_sw', 'road_outer_se',
  'road_inner_nw', 'road_inner_ne', 'road_inner_sw', 'road_inner_se',
];

// buildTownGrid is not free (it fills the whole town), and the ground is asked tile by tile:
// one grid per layout object is enough, since a layout is immutable once created.
const grids = new WeakMap();
const gridFor = (layout) => {
  let grid = grids.get(layout);
  if (!grid) {
    grid = buildTownGrid(layout);
    grids.set(layout, grid);
  }
  return grid;
};

const inRect = (r, x, y) => x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;

const roadAt = (layout, x, y) => layout.roads.some((r) => inRect(r, x, y));

/** FNV-1a over (x, y): the same tile always gets the same grass, reload after reload. */
const hash2 = (x, y) => {
  let h = 2166136261;
  h = Math.imul(h ^ x, 16777619);
  h = Math.imul(h ^ y, 16777619);
  h ^= h >>> 13;
  return h >>> 0;
};

/**
 * Road autotiling. The rules are the spec's, named by where the grass is:
 *   - `road_center`: all 8 neighbours are road (an interior tile);
 *   - `road_edge_n`: only the north neighbour is not road (grass north), same for e/s/w;
 *   - `road_outer_nw`: the north and west neighbours are not road (a convex corner);
 *   - `road_inner_nw`: all four cardinals are road but the north-west neighbour is not
 *     (a concave corner, i.e. the notch at one tile of a crossing), same for the diagonals.
 */
function roadName(layout, x, y) {
  const road = (dx, dy) => roadAt(layout, x + dx, y + dy);
  const n = road(0, -1);
  const s = road(0, 1);
  const e = road(1, 0);
  const w = road(-1, 0);
  if (n && s && e && w && road(-1, -1) && road(1, -1) && road(-1, 1) && road(1, 1)) return 'road_center';
  if (!n && e && w && s) return 'road_edge_n';
  if (!s && e && w && n) return 'road_edge_s';
  if (!w && n && s && e) return 'road_edge_w';
  if (!e && n && s && w) return 'road_edge_e';
  if (!n && !w) return 'road_outer_nw';
  if (!n && !e) return 'road_outer_ne';
  if (!s && !w) return 'road_outer_sw';
  if (!s && !e) return 'road_outer_se';
  if (n && s && e && w) {
    if (!road(-1, -1)) return 'road_inner_nw';
    if (!road(1, -1)) return 'road_inner_ne';
    if (!road(-1, 1)) return 'road_inner_sw';
    if (!road(1, 1)) return 'road_inner_se';
  }
  return 'road_center';
}

/**
 * The published set-1 tile name for town tile (x, y): a `road_*` inside a road rectangle,
 * `dirt` on a driveway (walkable, not a desk seat), the plaza inside the cowork, grass
 * (with flowers now and then) everywhere else.
 */
export function groundTileAt(layout, x, y) {
  if (roadAt(layout, x, y)) return roadName(layout, x, y);
  if (inRect(layout.cowork, x, y)) return (hash2(x, y) & 3) === 0 ? 'plaza_b' : 'plaza_a';
  const grid = gridFor(layout);
  const seat = layout.desks.some((d) => d.seat.tx === x && d.seat.ty === y);
  if (!grid.blocked[y][x] && !seat) return 'dirt';
  const h = hash2(x, y);
  if (h % 12 === 0) return h & 1 ? 'flowers_grass_b' : 'flowers_grass_a';
  return ['grass_a', 'grass_b', 'grass_c'][h % 3];
}
