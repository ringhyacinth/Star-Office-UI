// Interiors (GUL-2338): the room behind every Lodge house door. The maps under
// frontend/v3/maps/interiors/ are Tiled JSON (10x8 tiles of 32 px), the art is published by
// scripts/v3/publish_interior_art.py, and everything here is pure: no Phaser, no DOM, no I/O,
// so the renderer and the Node tests derive the same layout in any process time zone.
//
//   SHARED_PROPS        the props every home holds (every map names all of them)
//   HOBBY_PROPS         { [kind]: [prop, ...] } — the own props of each kind
//   INTERIOR_ZOOM       2 — the integer zoom an interior is drawn at
//   interiorVariant(x, v) 0 = x, 1 = mirrored in x, 2 = 1 with the rug recoloured
//   isFloorProp(name)  true for rugs: they lie flat on the floor, under everything else
//   interiorGrid(interior) walkability over a map, same shape as buildTownGrid
//   entryTile(side)     the clear tile just inside the south/north/east/west door
//   homeTarget(...)     homeActivity(...) plus the tile of its spot in an interior
//   roofAlpha({ focused, zoom }) 0 hides a roof (focused room or interior zoom), 1 shows it
//   loopsFor(interior, activity) the ambient loops a room plays

import { HOME_KINDS, homeActivity } from './homelife.js';

export const MAP_W = 10;
export const MAP_H = 8;
export const TILE_PX = 32;
export const INTERIOR_ZOOM = 2;
export const VARIANTS = 3;

export const SHARED_PROPS = [
  'bed',
  'shelf',
  'tv',
  'plant_a',
  'cat_basket',
  'couch',
  'armchair',
  'stove',
  'table_2chairs',
];

export const HOBBY_PROPS = {
  manor: ['piano', 'writing_desk'],
  mystery: ['cauldron', 'old_map'],
  ops: ['monitors', 'soldering_bench'],
  workshop: ['workbench'],
  watchtower: ['logbook_desk', 'telescope_window'],
  library: ['book_piles', 'window_seat'],
  writer: ['typewriter_desk', 'cork_board'],
  career: ['ironing_board', 'lectern'],
  atelier: ['easel', 'sketch_table'],
  sandstone: ['potted_palms', 'scroll_table'],
  cottage: ['knitting_chair'],
};

// GUL-2540: the green rug art reads as a patch of grass at any zoom, so it is never used:
// variant 2 recolours the blue rug red, the red one blue, and the unused green one red.
const RUG_NEXT = { rug_blue: 'rug_red', rug_red: 'rug_blue', rug_green: 'rug_red' };

/**
 * Whether a prop lies flat on the floor (a rug) instead of standing on it. A floor prop is
 * drawn under every other prop and under the character, so it never sorts against them.
 */
export function isFloorProp(name) {
  return /^rug_/.test(String(name ?? ''));
}

// The clear tile in front of each compass door: the first room tile behind the door. The
// maps keep these open in every variant because the room is mirrored but the doors are not.
export const ENTRIES = {
  south: { tx: 5, ty: 7 },
  north: { tx: 5, ty: 1 },
  east: { tx: 9, ty: 4 },
  west: { tx: 0, ty: 4 },
};

const clone = (value) => JSON.parse(JSON.stringify(value));

const layerNamed = (interior, name) => {
  const layers = Array.isArray(interior && interior.layers) ? interior.layers : [];
  return layers.find((layer) => layer && layer.name === name) || null;
};

const objectsNamed = (interior, name) => {
  const layer = layerNamed(interior, name);
  return layer && Array.isArray(layer.objects) ? layer.objects : [];
};

const nameOf = (value) => String((value && (value.name ?? value.id ?? value.loop)) ?? '');

const propWidth = (object) => (Number.isInteger(object.w) && object.w > 0 ? object.w : 1);
const propHeight = (object) => (Number.isInteger(object.h) && object.h > 0 ? object.h : 1);

/**
 * One layout variant of an interior map:
 *   0 — the map itself (the same object, not a copy);
 *   1 — mirrored in x: furniture tx -> MAP_W - tx - w, spots tx -> MAP_W - 1 - tx;
 *   2 — variant 1 with the rug recoloured (blue -> red, see RUG_NEXT).
 * Pure and repeatable: the same (map, variant) always gives a deep-equal answer.
 */
export function interiorVariant(interior, variant = 0) {
  if (!variant) return interior;
  const out = clone(interior);
  const furniture = layerNamed(out, 'furniture');
  if (furniture && Array.isArray(furniture.objects)) {
    for (const object of furniture.objects) {
      if (!Number.isInteger(object.tx)) continue;
      object.tx = MAP_W - object.tx - propWidth(object);
      if (Number.isFinite(object.x)) object.x = object.tx * TILE_PX;
    }
  }
  const spots = layerNamed(out, 'spots');
  if (spots && Array.isArray(spots.objects)) {
    for (const object of spots.objects) {
      if (!Number.isInteger(object.tx)) continue;
      object.tx = MAP_W - 1 - object.tx;
      if (Number.isFinite(object.x)) object.x = object.tx * TILE_PX;
    }
  }
  if (variant >= 2) {
    for (const object of objectsNamed(out, 'furniture')) {
      if (RUG_NEXT[object.name]) object.name = RUG_NEXT[object.name];
    }
  }
  return out;
}

/**
 * Walkability over an interior: the wall row and the furniture footprints are blocked, rugs
 * are walkable. The shape matches buildTownGrid so townPath() can walk a room unchanged.
 */
export function interiorGrid(interior) {
  const width = Number.isInteger(interior && interior.width) ? interior.width : MAP_W;
  const height = Number.isInteger(interior && interior.height) ? interior.height : MAP_H;
  const blocked = Array.from({ length: height }, () => new Array(width).fill(false));
  if (height > 0) blocked[0].fill(true); // the north wall
  for (const object of objectsNamed(interior, 'furniture')) {
    const name = nameOf(object);
    if (isFloorProp(name)) continue;
    const tx = Number(object.tx);
    const ty = Number(object.ty);
    if (!Number.isInteger(tx) || !Number.isInteger(ty)) continue;
    const w = propWidth(object);
    const h = propHeight(object);
    for (let y = ty; y < ty + h; y++) {
      for (let x = tx; x < tx + w; x++) {
        if (y >= 0 && y < height && x >= 0 && x < width) blocked[y][x] = true;
      }
    }
  }
  return { width, height, blocked };
}

/**
 * The map behind a Phaser tilemap cache entry ({ format, data }) or a bare Tiled map.
 * Anything else (null, undefined, {}) is not a map and gives null.
 */
export function tiledData(entry) {
  if (!entry || typeof entry !== 'object') return null;
  if (entry.data && typeof entry.data === 'object') return entry.data;
  if (Array.isArray(entry.layers)) return entry;
  return null;
}

const normalisePath = (path) => String(path ?? '').replace(/^\/+/, '').replace(/\/{2,}/g, '/');

const entryName = (entry) => {
  if (typeof entry.name === 'string' && entry.name) return entry.name.replace(/\.png$/, '');
  const file = String(entry.file ?? '').split('/').pop() || '';
  return file.replace(/\.png$/, '');
};

const isTileEntry = (entry) => {
  const folder = String(entry.folder ?? '');
  const file = String(entry.file ?? '');
  if (folder === 'tiles' || file.includes('/tiles/')) return true;
  if (folder === 'props' || file.includes('/props/')) return false;
  return /^(floor|wall)_/.test(entryName(entry));
};

/**
 * Every published interior file as [key, path] pairs, from the parsed
 * assets/town/interior/index.json: interior-tile-<name> / interior-prop-<name>, the path
 * relative to frontend/v3/ and with the index's doubled slashes normalised away.
 */
export function interiorArt(index) {
  const list = Array.isArray(index) ? index : Array.isArray(index && index.files) ? index.files : [];
  const out = [];
  for (const entry of list) {
    if (!entry || typeof entry !== 'object') continue;
    const name = entryName(entry);
    if (!name) continue;
    const tile = isTileEntry(entry);
    const fallback = `${tile ? 'tiles' : 'props'}/${name}.png`;
    out.push([`interior-${tile ? 'tile' : 'prop'}-${name}`, normalisePath(entry.file ?? fallback)]);
  }
  return out;
}

/**
 * A copy of the town grid with one plot's house rect replaced by the walkability of its
 * interior (offset by house.x, house.y). The town grid itself is never changed. A north
 * door also opens the wall cell it steps through, (5,0), so the agent can come in.
 */
export function houseGrid(grid, plot, interior) {
  const width = Number.isInteger(grid && grid.width) ? grid.width : 0;
  const height = Number.isInteger(grid && grid.height) ? grid.height : 0;
  const blocked = Array.from({ length: height }, (_, y) =>
    Array.from({ length: width }, (_, x) => Boolean(grid.blocked && grid.blocked[y] && grid.blocked[y][x])),
  );
  const house = (plot && plot.house) || {};
  const hx = Number.isInteger(house.x) ? house.x : 0;
  const hy = Number.isInteger(house.y) ? house.y : 0;
  const ig = interiorGrid(interior);
  for (let y = 0; y < ig.height; y++) {
    for (let x = 0; x < ig.width; x++) {
      const wx = hx + x;
      const wy = hy + y;
      if (wx < 0 || wy < 0 || wx >= width || wy >= height) continue;
      blocked[wy][wx] = Boolean(ig.blocked[y][x]);
    }
  }
  const door = (plot && plot.door) || {};
  // The caller may ask about any compass door, not just the plot's own one, so make the
  // door tile itself walkable as well as the room behind it.
  if (Number.isInteger(door.tx) && Number.isInteger(door.ty) && door.tx >= 0 && door.ty >= 0 && door.tx < width && door.ty < height) {
    blocked[door.ty][door.tx] = false;
  }
  if (door.dy < 0) {
    // north door: the wall cell just inside it is the doorway
    const wx = hx + (MAP_W >> 1);
    const wy = hy;
    if (wx >= 0 && wy >= 0 && wx < width && wy < height) blocked[wy][wx] = false;
  }
  return { width, height, blocked };
}

/**
 * The roof opacity per plot: only the focused plot opens at normal zoom; at the interior
 * zoom every roof opens, so the whole town is a dollhouse.
 */
export function houseAlphas({ count = 0, focusedIndex = null, zoom = 1 } = {}) {
  const n = Number.isInteger(count) && count > 0 ? count : 0;
  const hidden = zoom >= INTERIOR_ZOOM;
  return Array.from({ length: n }, (_, i) => (hidden || i === focusedIndex ? 0 : 1));
}

/** The clear tile just inside one of the room's four doors; the doors never mirror. */
export function entryTile(side) {
  const at = ENTRIES[side] || ENTRIES.south;
  return { tx: at.tx, ty: at.ty };
}

/**
 * The home target at an instant: the activity homeActivity() picks, plus the tile of its
 * spot in this interior. The interior must hold every spot activitiesFor(kind) uses.
 */
export function homeTarget(name, kind, instant, interior) {
  const activity = homeActivity(name, kind, instant);
  const spot = objectsNamed(interior, 'spots').find((object) => nameOf(object) === activity.spot);
  return {
    id: activity.id,
    pose: activity.pose,
    spot: activity.spot,
    prop: activity.prop,
    tile: spot ? { tx: Number(spot.tx), ty: Number(spot.ty) } : null,
  };
}

/**
 * How much of a house roof is drawn: gone while the room is focused or the camera is at the
 * interior zoom, solid when the town is viewed from outside.
 */
export function roofAlpha({ focused = false, zoom = 1 } = {}) {
  if (focused) return 0;
  return zoom >= INTERIOR_ZOOM ? 0 : 1;
}

/**
 * The alpha of a resident's window light (GUL-2562). The light is a sign on the house front,
 * so it belongs to the house: while the house is open (alpha 0) there is no front wall to
 * glow on and it is gone. A closed house keeps it — warm when the agent is home, nearly out
 * while it sleeps, dim for any other look.
 */
export function windowAlpha(look, houseAlpha) {
  if (!(Number(houseAlpha) > 0)) return 0;
  if (look === 'home') return 0.85;
  if (look === 'asleep') return 0.06;
  return 0.2;
}

/**
 * Whether a plot's room may be drawn: the room shows through only while its house is open.
 * A closed house (alpha 1) hides it behind the house picture, gable gaps and all.
 */
export function roomVisible(houseAlpha) {
  return !(Number(houseAlpha) >= 1);
}

/**
 * The ambient loops a room plays for an activity: the activity's own loop (steam while
 * cooking, flicker while watching tv, paint while painting) and one loop per ambient prop
 * the interior actually holds. The loop frames are published as <loop>_0..2.png.
 */
export function loopsFor(interior, activity) {
  const id = nameOf(activity);
  const holds = new Set(objectsNamed(interior, 'furniture').map(nameOf));
  const loops = [];
  if (id === 'cook') loops.push('steam_pot');
  if (id === 'tv') loops.push('tv_flicker');
  if (id === 'paint') loops.push('paint_dots');
  if (holds.has('cauldron')) loops.push('cauldron_bubbles');
  if (holds.has('monitors')) loops.push('monitor_glow');
  if (holds.has('cat_basket')) loops.push('cat_basket_loop');
  return loops;
}

export { HOME_KINDS };
