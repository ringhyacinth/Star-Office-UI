/**
 * interiors.test.mjs — red-stage contract tests for frontend/v3/src/interiors.js
 * (GUL-2338: Lodge house interiors, roof fade and home life on screen).
 *
 * The API this file expects from ../src/interiors.js:
 *
 *   SHARED_PROPS           every home holds these props (bed, couch, armchair, ...)
 *   HOBBY_PROPS            { [kind]: [propName, ...] } — the own props of each kind
 *   INTERIOR_ZOOM          2 — the integer zoom the interior is drawn at
 *   interiorVariant(x, v)  parsed interior `x` at variant 0..2:
 *                            0 = x itself (deep-equal),
 *                            1 = mirrored in x (furniture tx -> 10 - tx - w, spots tx -> 9 - tx),
 *                            2 = variant 1 with the rug recoloured blue -> red (GUL-2540:
 *                                rug_green is never used in any variant)
 *   isFloorProp(name)      true for the rugs (they lie flat under the character), false for
 *                          the props that stand on the floor and sort against it
 *   interiorGrid(interior) { width, height, blocked } — same shape as buildTownGrid
 *   entryTile(side)        the tile just inside the door on 'south'|'north'|'east'|'west'
 *   homeTarget(name, kind, instant, interior)
 *                          { id, pose, spot, tile } — homeActivity(name, kind, instant) plus
 *                          the tile of that spot in `interior`
 *   roofAlpha({ focused, zoom })  the roof's alpha: 0 hidden, 1 solid
 *   loopsFor(interior, activity)  the ambient loops to play (names, or { name, frames })
 *
 * Maps live in frontend/v3/maps/interiors/<kind>.json: orthogonal Tiled JSON, 10x8 tiles of
 * 32 px, tile layers `floor` and `walls` (row 0 of walls is wall_<kind>, rows 1..7 empty),
 * object layers `furniture` and `spots`. Objects carry tile-space `tx`/`ty`; furniture also
 * carries its footprint in tiles as `w`/`h` (or falls back to the prop's manifest
 * `footprint_tiles`). The published art lives in frontend/v3/assets/town/interior/ with its
 * index.json, published by scripts/v3/publish_interior_art.py.
 *
 * Every test name starts with its AC id, so the factory checks can select it with
 * --test-name-pattern="^AC-n:". No Phaser, no DOM, no $HOME and no absolute paths: every
 * file is found relative to this file, so the suite gives the same answer on the M1 and CI.
 */
'use strict';

import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

import { HOME_KINDS, activitiesFor, homeActivity, layoutVariant } from '../src/homelife.js';
import { townPath, layoutTown, buildTownGrid, PLOT_W, PLOT_H } from '../src/town.js';

// ---------------------------------------------------------------------------
// Where everything is
// ---------------------------------------------------------------------------

const REPO = new URL('../../../', import.meta.url); // repo root
const V3 = new URL('frontend/v3/', REPO);
const SERVED = new URL('assets/town/interior/', V3); // published, served by Flask
const MAPS = new URL('maps/interiors/', V3);
const SET4 = new URL('assets/generated/town/set4/', REPO); // the generated record

const REPO_DIR = fileURLToPath(REPO);
const rel = (abs) => relative(REPO_DIR, abs).split('\\').join('/');
const dirOf = (url) => fileURLToPath(url);
const fileOf = (url) => fileURLToPath(url);

const TILE = 32;
const MAP_W = 10;
const MAP_H = 8;
const VARIANTS = [0, 1, 2];
const SIDES = ['south', 'north', 'east', 'west'];
// GUL-2540: the rugs are blue or red now; the green rug reads as a patch of grass.
const RUG_NAMES = ['rug_blue', 'rug_red'];
const RUG_V2 = { rug_blue: 'rug_red' };
const LOOP_FRAMES = ['steam_pot', 'tv_flicker', 'paint_dots', 'cauldron_bubbles', 'monitor_glow', 'cat_basket_loop'];
const LOOP_FRAME_NAME = new RegExp(`^(${LOOP_FRAMES.join('|')})_\\d+$`);
const PROP_LOOP = [
  ['cauldron_bubbles', 'cauldron'],
  ['monitor_glow', 'monitors'],
  ['cat_basket_loop', 'cat_basket'],
];
const EXPECTED_TILES = HOME_KINDS.flatMap((kind) => [`floor_${kind}`, `wall_${kind}`]);

// ---------------------------------------------------------------------------
// interiors.js is loaded late, so every AC test still runs (and fails with a readable
// message) while the module does not exist yet.
// ---------------------------------------------------------------------------

let modulePromise;
function loadInteriors() {
  if (!modulePromise) {
    modulePromise = import('../src/interiors.js').catch((err) => {
      throw new Error(
        `frontend/v3/src/interiors.js cannot be loaded yet: ${err && err.message ? err.message : err}`,
      );
    });
  }
  return modulePromise;
}

// ---------------------------------------------------------------------------
// Small helpers: files, maps, tiles
// ---------------------------------------------------------------------------

const sha256 = (path) => createHash('sha256').update(readFileSync(path)).digest('hex');

function pngNamesIn(dir) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((name) => name.endsWith('.png'))
    .map((name) => name.slice(0, -4))
    .sort();
}

function readJson(path, what) {
  assert.ok(existsSync(path), `${what} is missing (${rel(path)})`);
  try {
    return JSON.parse(readFileSync(path, 'utf8'));
  } catch (err) {
    throw new Error(`${what} is not valid JSON (${rel(path)}): ${err.message}`);
  }
}

function entryName(entry) {
  if (typeof entry.name === 'string' && entry.name) return entry.name.replace(/\.png$/, '');
  if (typeof entry.file === 'string' && entry.file) return entry.file.split('/').pop().replace(/\.png$/, '');
  return '';
}

function isTileEntry(entry) {
  const folder = String(entry.folder ?? '');
  const file = String(entry.file ?? '');
  if (folder === 'tiles' || file.includes('/tiles/')) return true;
  if (folder === 'props' || file.includes('/props/')) return false;
  return /^(floor|wall)_/.test(entryName(entry));
}

function resolvePublished(file) {
  if (typeof file !== 'string' || file === '') return null;
  let relPath = file.replace(/^\/+/, '');
  if (relPath.startsWith('frontend/v3/')) relPath = relPath.slice('frontend/v3/'.length);
  return fileURLToPath(new URL(`../${relPath}`, import.meta.url));
}

function findPublished(name, tile) {
  const root = dirOf(SERVED);
  const candidates = [
    join(root, tile ? 'tiles' : 'props', `${name}.png`),
    join(root, 'tiles', `${name}.png`),
    join(root, 'props', `${name}.png`),
    join(root, `${name}.png`),
  ];
  return candidates.find((p) => existsSync(p)) ?? null;
}

function readIndex() {
  const path = join(dirOf(SERVED), 'index.json');
  assert.ok(
    existsSync(path),
    'frontend/v3/assets/town/interior/index.json is missing — run scripts/v3/publish_interior_art.py',
  );
  const raw = readJson(path, 'frontend/v3/assets/town/interior/index.json');
  const list = Array.isArray(raw.files) ? raw.files : Array.isArray(raw.entries) ? raw.entries : null;
  assert.ok(list, 'frontend/v3/assets/town/interior/index.json has no files array');
  return list;
}

/**
 * What is published right now: `tiles` and `props` map a name to its PNG path (or null), the
 * index first and the served folders second, so a missing index only fails AC-1.
 */
function published() {
  const tiles = new Map();
  const props = new Map();
  const entries = [];
  let indexFiles = [];
  try {
    indexFiles = readIndex();
  } catch {
    indexFiles = [];
  }
  for (const entry of indexFiles) {
    const name = entryName(entry);
    if (!name) continue;
    const tile = isTileEntry(entry);
    const file = resolvePublished(entry.file) ?? findPublished(name, tile);
    entries.push({ name, tile, file, entry });
    (tile ? tiles : props).set(name, file);
  }
  const root = dirOf(SERVED);
  for (const name of pngNamesIn(join(root, 'tiles'))) {
    if (!tiles.has(name)) tiles.set(name, join(root, 'tiles', `${name}.png`));
  }
  for (const name of pngNamesIn(join(root, 'props'))) {
    if (!props.has(name)) props.set(name, join(root, 'props', `${name}.png`));
  }
  return { tiles, props, entries };
}

function loadMap(kind) {
  const path = join(dirOf(MAPS), `${kind}.json`);
  return readJson(path, `the ${kind} interior map (frontend/v3/maps/interiors/${kind}.json)`);
}

function layerOf(map, name, ctx) {
  const layers = Array.isArray(map.layers) ? map.layers : [];
  const layer = layers.find((l) => l && l.name === name);
  assert.ok(
    layer,
    `${ctx}: no '${name}' layer (layers: ${layers.map((l) => l && l.name).join(', ') || 'none'})`,
  );
  return layer;
}

function tileLayerData(map, name, ctx) {
  const layer = layerOf(map, name, ctx);
  assert.equal(layer.type, 'tilelayer', `${ctx}: layer '${name}' must be a tile layer`);
  assert.ok(Array.isArray(layer.data), `${ctx}: layer '${name}' has no data array`);
  return layer.data;
}

function objectsOf(map, name, ctx) {
  const layer = layerOf(map, name, ctx);
  assert.equal(layer.type, 'objectgroup', `${ctx}: layer '${name}' must be an object layer`);
  assert.ok(Array.isArray(layer.objects), `${ctx}: layer '${name}' has no objects array`);
  return layer.objects;
}

/** Tile-space coordinates of a furniture/spot object; the maps use tx/ty by contract. */
function tileCoords(obj, ctx) {
  const tx = obj.tx;
  const ty = obj.ty;
  assert.ok(
    Number.isInteger(tx) && Number.isInteger(ty),
    `${ctx}: object ${JSON.stringify(obj.name ?? '?')} must carry integer tile coords tx/ty, got tx=${JSON.stringify(tx)} ty=${JSON.stringify(ty)}`,
  );
  return { tx, ty };
}

function nameOf(value) {
  if (typeof value === 'string') return value;
  return String((value && (value.name ?? value.id ?? value.loop)) ?? '');
}

const listOf = (value) => (Array.isArray(value) ? value : value instanceof Set ? [...value] : []);

function hobbyOf(hobbies, kind) {
  if (!hobbies) return [];
  if (hobbies instanceof Map) return listOf(hobbies.get(kind)).map(nameOf);
  if (typeof hobbies.get === 'function') return listOf(hobbies.get(kind)).map(nameOf);
  return listOf(hobbies[kind]).map(nameOf);
}

/** The footprint of a published prop, in tiles: the object's w/h, else the manifest's. */
function footprintOf(object, props, ctx) {
  if (Number.isInteger(object.w) && Number.isInteger(object.h)) return { w: object.w, h: object.h };
  const name = nameOf(object);
  const file = props.get(name);
  const manifestPath = file ? `${file}.manifest.json` : null;
  assert.ok(
    manifestPath && existsSync(manifestPath),
    `${ctx}: furniture '${name}' has no w/h and its published manifest is missing (${manifestPath ? rel(manifestPath) : 'no published prop'})`,
  );
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  const fp = manifest.footprint_tiles;
  assert.ok(
    Array.isArray(fp) && fp.length === 2 && fp.every((n) => Number.isInteger(n) && n > 0),
    `${ctx}: ${rel(manifestPath)} has no usable footprint_tiles`,
  );
  return { w: fp[0], h: fp[1] };
}

function furnitureOf(map, props, ctx) {
  return objectsOf(map, 'furniture', ctx).map((object) => {
    const name = nameOf(object);
    assert.ok(name, `${ctx}: a furniture object has no name`);
    const { tx, ty } = tileCoords(object, ctx);
    const { w, h } = footprintOf(object, props, ctx);
    return { name, tx, ty, w, h };
  });
}

function spotsOf(map, ctx) {
  return objectsOf(map, 'spots', ctx).map((object) => {
    const name = nameOf(object);
    assert.ok(name, `${ctx}: a spot object has no name`);
    const { tx, ty } = tileCoords(object, ctx);
    return { name, tx, ty };
  });
}

/** The tile a published tile gid names, if the tilesets say so; null when they do not. */
function tileNameOfGid(map, gid) {
  const sets = Array.isArray(map.tilesets) ? map.tilesets : [];
  for (const set of sets) {
    if (!set) continue;
    const first = Number(set.firstgid ?? 1);
    if (Number.isInteger(set.firstgid) && gid < first) continue;
    for (const tile of Array.isArray(set.tiles) ? set.tiles : []) {
      const image = String((tile && tile.image) || '');
      if (!image) continue;
      if (first + Number(tile.id ?? 0) === gid) return image.split('/').pop().replace(/\.png$/, '');
    }
    if (set.image) {
      const base = String(set.image).split('/').pop().replace(/\.png$/, '');
      if (first === gid) return base;
    }
    if (set.name && first === gid) return String(set.name);
  }
  return null;
}

function normalizeTile(value, ctx) {
  if (Array.isArray(value) && value.length >= 2) {
    return { tx: Number(value[0]), ty: Number(value[1]) };
  }
  if (value && typeof value === 'object') {
    const tx = value.tx ?? value.x;
    const ty = value.ty ?? value.y;
    if (Number.isFinite(tx) && Number.isFinite(ty)) return { tx, ty };
  }
  throw new Error(`${ctx}: expected a tile as [x, y] or { tx, ty }, got ${JSON.stringify(value)}`);
}

function loopNames(result) {
  const list = Array.isArray(result)
    ? result
    : result && Array.isArray(result.loops)
      ? result.loops
      : result && Array.isArray(result.frames)
        ? result.frames
        : null;
  assert.ok(list, `loopsFor returned ${JSON.stringify(result)}, expected an array of loop names`);
  return list.map(nameOf);
}

function targetOf(result, ctx) {
  assert.ok(result && typeof result === 'object', `${ctx}: homeTarget returned ${JSON.stringify(result)}`);
  const activity = result.activity && typeof result.activity === 'object' ? result.activity : result;
  const id = activity.id ?? activity.activity;
  const pose = activity.pose;
  const spot = activity.spot;
  let tile = result.tile ?? result.spotTile ?? null;
  if (!tile && result.tx != null) tile = { tx: result.tx, ty: result.ty };
  if (!tile && Array.isArray(result.at)) tile = result.at;
  return {
    id,
    pose,
    spot,
    tile: normalizeTile(tile, `${ctx}: homeTarget returned no tile for spot ${JSON.stringify(spot)}`),
  };
}

/** Warsaw wall clock -> UTC instant, Intl only, so the result is process-TZ independent. */
const WARSAW = 'Europe/Warsaw';
const warParts = new Intl.DateTimeFormat('en-GB', {
  timeZone: WARSAW,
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
  for (const part of warParts.formatToParts(new Date(ms))) {
    if (part.type !== 'literal') out[part.type] = Number(part.value);
  }
  return out;
}

function warsawOffsetAt(ms) {
  const whole = Math.floor(ms / 1000) * 1000;
  const p = warsawParts(whole);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - whole;
}

function warsawWallToUtc(dateStr, hour, minute) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const wall = Date.UTC(y, m - 1, d, hour, minute, 0);
  let utc = wall - warsawOffsetAt(wall);
  utc = wall - warsawOffsetAt(utc);
  return utc;
}

// ---------------------------------------------------------------------------
// AC-1 — the interior art is published, byte for byte
// ---------------------------------------------------------------------------

test('AC-1: every set-4 interior PNG and manifest is published byte for byte and listed', () => {
  const index = readIndex();
  const byKey = new Map();
  for (const entry of index) {
    const name = entryName(entry);
    if (!name) continue;
    byKey.set(`${isTileEntry(entry) ? 'tiles' : 'props'}/${name}`, entry);
  }

  const servedRoot = `${dirOf(SERVED)}/`;

  for (const folder of ['tiles', 'props']) {
    const srcDir = dirOf(new URL(`${folder}/`, SET4));
    const names = pngNamesIn(srcDir);
    assert.ok(names.length > 0, `assets/generated/town/set4/${folder}/ holds no PNGs`);
    for (const name of names) {
      const where = `${folder}/${name}`;
      const src = join(srcDir, `${name}.png`);
      const entry = byKey.get(where);
      assert.ok(
        entry,
        `frontend/v3/assets/town/interior/index.json does not list ${where} (it lists ${byKey.size} files)`,
      );

      const publishedFile = resolvePublished(entry.file) ?? findPublished(name, folder === 'tiles');
      assert.ok(publishedFile && existsSync(publishedFile), `${where} is not published under frontend/v3/assets/town/interior/`);
      assert.ok(
        publishedFile.startsWith(servedRoot),
        `${where} was published outside frontend/v3/assets/town/interior/ (${rel(publishedFile)})`,
      );
      assert.equal(sha256(publishedFile), sha256(src), `${where} is not a byte-for-byte copy of its generated PNG`);

      const srcManifest = `${src}.manifest.json`;
      const publishedManifest = `${publishedFile}.manifest.json`;
      assert.ok(existsSync(srcManifest), `the generated ${where} has no manifest next to it`);
      assert.ok(existsSync(publishedManifest), `${where} was published without its manifest`);
      assert.equal(
        sha256(publishedManifest),
        sha256(srcManifest),
        `${where}.manifest.json is not a byte-for-byte copy of its generated manifest`,
      );

      if (entry.sha256) assert.equal(entry.sha256, sha256(src), `index.json has the wrong sha256 for ${where}`);
      if (entry.bytes != null) assert.equal(Number(entry.bytes), readFileSync(src).length, `index.json has the wrong byte size for ${where}`);
    }
  }

  const tileNames = index.filter(isTileEntry).map(entryName);
  assert.deepEqual(
    [...new Set(tileNames)].sort(),
    [...EXPECTED_TILES].sort(),
    `index.json must list exactly the 22 tiles floor_<kind> and wall_<kind> for the 11 HOME_KINDS, got ${tileNames.length} tile entries`,
  );
  assert.equal(tileNames.length, EXPECTED_TILES.length, 'index.json lists a tile twice');

  const propNames = index.filter((entry) => !isTileEntry(entry)).map(entryName);
  const generatedProps = pngNamesIn(dirOf(new URL('props/', SET4)));
  for (const name of generatedProps) {
    assert.ok(propNames.includes(name), `index.json does not list the generated prop ${name}`);
  }
});

// ---------------------------------------------------------------------------
// AC-2 — one valid map per kind
// ---------------------------------------------------------------------------

test('AC-2: one valid 10x8 Tiled interior map per home kind', async () => {
  const mod = await loadInteriors();
  const pub = published();
  const shared = listOf(mod.SHARED_PROPS).map(nameOf);
  assert.ok(shared.length > 0, 'interiors.js must export SHARED_PROPS with the props every home holds');
  assert.ok(mod.HOBBY_PROPS, 'interiors.js must export HOBBY_PROPS: { [kind]: [prop, ...] }');

  for (const kind of HOME_KINDS) {
    const map = loadMap(kind);
    const ctx = `frontend/v3/maps/interiors/${kind}.json`;

    assert.equal(map.orientation, 'orthogonal', `${ctx}: orientation must be "orthogonal"`);
    assert.equal(map.width, MAP_W, `${ctx}: width must be ${MAP_W} tiles`);
    assert.equal(map.height, MAP_H, `${ctx}: height must be ${MAP_H} tiles`);
    assert.equal(map.tilewidth, TILE, `${ctx}: tilewidth must be ${TILE} px`);
    assert.equal(map.tileheight, TILE, `${ctx}: tileheight must be ${TILE} px`);

    const floor = tileLayerData(map, 'floor', ctx);
    const walls = tileLayerData(map, 'walls', ctx);
    assert.equal(floor.length, MAP_W * MAP_H, `${ctx}: the floor layer must cover all ${MAP_W * MAP_H} tiles`);
    assert.equal(walls.length, MAP_W * MAP_H, `${ctx}: the walls layer must cover all ${MAP_W * MAP_H} tiles`);

    const wallGid = walls[0];
    assert.ok(Number.isInteger(wallGid) && wallGid > 0, `${ctx}: walls row 0 is empty, it must be the wall tile`);
    for (let x = 0; x < MAP_W; x++) {
      assert.equal(walls[x], wallGid, `${ctx}: walls row 0 must be one wall tile everywhere (x=${x})`);
    }
    for (let y = 1; y < MAP_H; y++) {
      for (let x = 0; x < MAP_W; x++) {
        assert.equal(walls[y * MAP_W + x], 0, `${ctx}: walls row ${y} must be empty (x=${x})`);
      }
    }
    const wallName = tileNameOfGid(map, wallGid);
    if (wallName) {
      assert.equal(wallName, `wall_${kind}`, `${ctx}: walls row 0 is ${wallName}, expected wall_${kind}`);
    }
    assert.ok(
      JSON.stringify(map.tilesets ?? []).includes(`wall_${kind}`),
      `${ctx}: the map's tilesets do not name wall_${kind}, so row 0 cannot be the kind's wall tile`,
    );

    const furniture = furnitureOf(map, pub.props, ctx);
    for (const item of furniture) {
      assert.ok(
        pub.props.has(item.name),
        `${ctx}: furniture '${item.name}' is not a published prop under frontend/v3/assets/town/interior/`,
      );
      assert.ok(
        !LOOP_FRAME_NAME.test(item.name),
        `${ctx}: furniture '${item.name}' is a loop frame, not a furniture prop`,
      );
      assert.ok(
        item.tx >= 0 && item.tx + item.w <= MAP_W,
        `${ctx}: furniture '${item.name}' at tx=${item.tx} (w=${item.w}) leaves the ${MAP_W}-wide map`,
      );
      assert.ok(
        item.ty >= 1 && item.ty + item.h - 1 <= MAP_H - 1,
        `${ctx}: furniture '${item.name}' at ty=${item.ty} (h=${item.h}) is not on rows 1..${MAP_H - 1}`,
      );
    }

    const names = furniture.map((item) => item.name);
    for (const prop of shared) {
      assert.ok(names.includes(prop), `${ctx}: holds no ${prop} (every home holds every SHARED_PROPS item)`);
    }
    const rugs = names.filter((name) => /^rug_/.test(name));
    assert.equal(rugs.length, 1, `${ctx}: has ${rugs.length} rugs (${rugs.join(', ')}), expected exactly one`);

    const hobbies = hobbyOf(mod.HOBBY_PROPS, kind);
    assert.ok(hobbies.length > 0, `${ctx}: HOBBY_PROPS has no entry for ${kind}`);
    for (const prop of hobbies) {
      assert.ok(names.includes(prop), `${ctx}: holds no ${prop}, which is a HOBBY_PROPS item of ${kind}`);
    }

    const spots = spotsOf(map, ctx);
    assert.ok(spots.length > 0, `${ctx}: the spots layer is empty`);
  }
});

// ---------------------------------------------------------------------------
// AC-3 — every activity has a reachable spot from every door
// ---------------------------------------------------------------------------

test('AC-3: every spot is in the map and reachable from every door side, per variant', async () => {
  const mod = await loadInteriors();
  const pub = published();

  for (const kind of HOME_KINDS) {
    const raw = loadMap(kind);
    const ctx = `frontend/v3/maps/interiors/${kind}.json`;
    const spotNames = [...new Set(activitiesFor(kind).map((activity) => activity.spot))];

    for (const variant of VARIANTS) {
      const interior = mod.interiorVariant(raw, variant);
      const vctx = `${ctx} variant ${variant}`;
      const spots = new Map(spotsOf(interior, vctx).map((spot) => [spot.name, spot]));
      for (const name of spotNames) {
        assert.ok(spots.has(name), `${vctx}: no '${name}' spot, but activitiesFor('${kind}') uses it`);
      }

      const grid = mod.interiorGrid(interior);
      assert.ok(grid && typeof grid === 'object', `${vctx}: interiorGrid returned nothing`);
      assert.equal(grid.width, MAP_W, `${vctx}: interiorGrid width must be ${MAP_W}`);
      assert.equal(grid.height, MAP_H, `${vctx}: interiorGrid height must be ${MAP_H}`);
      assert.ok(Array.isArray(grid.blocked) && grid.blocked.length === MAP_H, `${vctx}: interiorGrid has no ${MAP_H}-row blocked array`);

      for (const side of SIDES) {
        const entry = normalizeTile(mod.entryTile(side), `${vctx}: entryTile('${side}')`);
        for (const name of spotNames) {
          const spot = spots.get(name);
          assert.ok(
            spot.tx >= 0 && spot.tx < MAP_W && spot.ty >= 0 && spot.ty < MAP_H,
            `${vctx}: the '${name}' spot (${spot.tx},${spot.ty}) is outside the ${MAP_W}x${MAP_H} map`,
          );
          assert.equal(
            grid.blocked[spot.ty][spot.tx],
            false,
            `${vctx}: the '${name}' spot (${spot.tx},${spot.ty}) is blocked in interiorGrid`,
          );
          const path = townPath(grid, [entry.tx, entry.ty], [spot.tx, spot.ty]);
          assert.ok(
            path && path.length > 0,
            `${vctx}: no path from the ${side} entry (${entry.tx},${entry.ty}) to the '${name}' spot (${spot.tx},${spot.ty})`,
          );
        }
      }
    }
  }
  void pub;
});

// ---------------------------------------------------------------------------
// AC-4 — variants differ, mirror, rotate the rug, and repeat
// ---------------------------------------------------------------------------

const layoutOf = (interior, props, ctx) => ({
  furniture: furnitureOf(interior, props, ctx).map(({ name, tx, ty, w, h }) => ({ name, tx, ty, w, h })),
  spots: spotsOf(interior, ctx).map(({ name, tx, ty }) => ({ name, tx, ty })),
});

const byName = (items) => new Map(items.map((item) => [item.name, item]));

test('AC-4: variant 0 is the map, 1 mirrors, 2 rotates the rug, and both repeat', async () => {
  const mod = await loadInteriors();
  const pub = published();

  for (const kind of HOME_KINDS) {
    const raw = loadMap(kind);
    const ctx = `frontend/v3/maps/interiors/${kind}.json`;

    const v0 = mod.interiorVariant(raw, 0);
    assert.deepEqual(v0, raw, `${ctx}: interiorVariant(x, 0) must deep-equal x`);

    const base = layoutOf(raw, pub.props, ctx);
    const v1 = layoutOf(mod.interiorVariant(raw, 1), pub.props, `${ctx} variant 1`);

    assert.equal(v1.furniture.length, base.furniture.length, `${ctx} variant 1: furniture count changed`);
    const mirroredFurniture = byName(v1.furniture);
    for (const item of base.furniture) {
      const got = mirroredFurniture.get(item.name);
      assert.ok(got, `${ctx} variant 1: furniture '${item.name}' disappeared when mirrored`);
      assert.equal(got.ty, item.ty, `${ctx} variant 1: furniture '${item.name}' changed ty, mirroring only moves tx`);
      assert.equal(
        got.tx,
        MAP_W - item.tx - item.w,
        `${ctx} variant 1: furniture '${item.name}' tx=${got.tx}, expected ${MAP_W} - ${item.tx} - ${item.w}`,
      );
    }

    assert.equal(v1.spots.length, base.spots.length, `${ctx} variant 1: spot count changed`);
    const mirroredSpots = byName(v1.spots);
    for (const spot of base.spots) {
      const got = mirroredSpots.get(spot.name);
      assert.ok(got, `${ctx} variant 1: spot '${spot.name}' disappeared when mirrored`);
      assert.equal(got.ty, spot.ty, `${ctx} variant 1: spot '${spot.name}' changed ty, mirroring only moves tx`);
      assert.equal(got.tx, MAP_W - 1 - spot.tx, `${ctx} variant 1: spot '${spot.name}' tx=${got.tx}, expected ${MAP_W - 1} - ${spot.tx}`);
    }

    // variant 2 is variant 1 with the rug recoloured blue -> red
    const v2 = layoutOf(mod.interiorVariant(raw, 2), pub.props, `${ctx} variant 2`);
    const expectedV2 = {
      furniture: v1.furniture
        .map((item) => (RUG_V2[item.name] ? { ...item, name: RUG_V2[item.name] } : item))
        .sort((a, b) => a.name.localeCompare(b.name) || a.tx - b.tx || a.ty - b.ty),
      spots: [...v1.spots].sort((a, b) => a.name.localeCompare(b.name) || a.tx - b.tx || a.ty - b.ty),
    };
    const gotV2 = {
      furniture: [...v2.furniture].sort((a, b) => a.name.localeCompare(b.name) || a.tx - b.tx || a.ty - b.ty),
      spots: [...v2.spots].sort((a, b) => a.name.localeCompare(b.name) || a.tx - b.tx || a.ty - b.ty),
    };
    assert.deepEqual(gotV2, expectedV2, `${ctx} variant 2 must be variant 1 with the rug recoloured blue->red`);

    for (const variant of VARIANTS) {
      assert.deepEqual(
        mod.interiorVariant(raw, variant),
        mod.interiorVariant(raw, variant),
        `${ctx}: interiorVariant(x, ${variant}) must give deep-equal results on every call`,
      );
    }
  }

  const variants = new Set();
  for (let i = 0; i < 10; i++) {
    const variant = layoutVariant(`agent-${i}`, 'workshop');
    assert.ok(Number.isInteger(variant) && variant >= 0 && variant <= 2, `agent-${i}: layoutVariant returned ${variant}, expected 0..2`);
    variants.add(variant);
  }
  assert.ok(
    variants.size >= 2,
    `layoutVariant puts agent-0..agent-9 of kind workshop all on variant ${[...variants][0]}, expected at least two different variants`,
  );
});

// ---------------------------------------------------------------------------
// AC-5 — the home target follows the home life
// ---------------------------------------------------------------------------

test('AC-5: homeTarget follows homeActivity at every quarter hour of 2026-12-01', async () => {
  const mod = await loadInteriors();
  const pub = published();
  const kind = 'cottage';
  const raw = loadMap(kind);
  const ctx = `frontend/v3/maps/interiors/${kind}.json`;
  const interior = mod.interiorVariant(raw, 0);
  const spots = byName(spotsOf(interior, ctx));

  const instants = [];
  for (let hour = 0; hour < 24; hour++) {
    for (const minute of [0, 15, 30, 45]) instants.push(warsawWallToUtc('2026-12-01', hour, minute));
  }
  assert.equal(instants.length, 96, 'sanity: 2026-12-01 has 96 quarter hours');

  const answers = new Map();
  for (const name of ['agent-0', 'agent-1']) {
    const seen = [];
    for (const instant of instants) {
      const at = `agent ${name} at ${new Date(instant).toISOString()}`;
      const activity = homeActivity(name, kind, instant);
      const target = targetOf(mod.homeTarget(name, kind, instant, interior), at);

      assert.equal(target.id, activity.id, `${at}: homeTarget id ${JSON.stringify(target.id)}, homeActivity says ${JSON.stringify(activity.id)}`);
      assert.equal(target.pose, activity.pose, `${at}: homeTarget pose ${JSON.stringify(target.pose)}, homeActivity says ${JSON.stringify(activity.pose)}`);
      assert.equal(target.spot, activity.spot, `${at}: homeTarget spot ${JSON.stringify(target.spot)}, homeActivity says ${JSON.stringify(activity.spot)}`);

      const spot = spots.get(activity.spot);
      assert.ok(spot, `${at}: the ${kind} map has no '${activity.spot}' spot`);
      assert.equal(target.tile.tx, spot.tx, `${at}: homeTarget tile tx ${target.tile.tx}, the '${spot.name}' spot is at ${spot.tx}`);
      assert.equal(target.tile.ty, spot.ty, `${at}: homeTarget tile ty ${target.tile.ty}, the '${spot.name}' spot is at ${spot.ty}`);

      const again = targetOf(mod.homeTarget(name, kind, instant, interior), `${at} (second call)`);
      assert.deepEqual(again, target, `${at}: homeTarget must give the same answer on every call`);
      seen.push(`${target.id}/${target.pose}/${target.spot}/${target.tile.tx},${target.tile.ty}`);
    }
    answers.set(name, seen);
  }

  const other = answers.get('agent-1');
  const differs = answers.get('agent-0').some((answer, i) => answer !== other[i]);
  assert.ok(differs, 'agent-0 and agent-1 of kind cottage are identical at all 96 instants of 2026-12-01');
  void pub;
});

// ---------------------------------------------------------------------------
// AC-6 — roof fade and ambient loops are data
// ---------------------------------------------------------------------------

test('AC-6: roofAlpha fades the roof, INTERIOR_ZOOM is 2 and loopsFor is data-driven', async () => {
  const mod = await loadInteriors();
  const pub = published();

  assert.equal(mod.INTERIOR_ZOOM, 2, `INTERIOR_ZOOM is ${JSON.stringify(mod.INTERIOR_ZOOM)}, expected 2`);

  const alpha = (q) => {
    assert.equal(typeof mod.roofAlpha, 'function', 'interiors.js does not export roofAlpha');
    return mod.roofAlpha(q);
  };
  assert.equal(alpha({ focused: true, zoom: 1 }), 0, 'roofAlpha({focused:true, zoom:1}) must be 0 (the focused room shows its interior)');
  assert.equal(alpha({ focused: false, zoom: 2 }), 0, 'roofAlpha({focused:false, zoom:2}) must be 0 (the interior zoom hides the roof)');
  assert.equal(alpha({ focused: false, zoom: 4 }), 0, 'roofAlpha({focused:false, zoom:4}) must be 0 (zoomed in, the roof is gone)');
  assert.equal(alpha({ focused: false, zoom: 1.5 }), 1, 'roofAlpha({focused:false, zoom:1.5}) must be 1 (from outside, the roof is solid)');

  assert.equal(typeof mod.loopsFor, 'function', 'interiors.js does not export loopsFor');
  const steam = new Set(['cook']);
  const tv = new Set(['tv']);
  const paint = new Set(['paint']);

  for (const kind of HOME_KINDS) {
    const raw = loadMap(kind);
    const ctx = `frontend/v3/maps/interiors/${kind}.json`;
    const interior = mod.interiorVariant(raw, 0);
    const holds = new Set(furnitureOf(interior, pub.props, ctx).map((item) => item.name));

    for (const activity of activitiesFor(kind)) {
      const at = `${ctx} activity '${activity.id}'`;
      const loops = loopNames(mod.loopsFor(interior, activity));

      assert.equal(
        loops.includes('steam_pot'),
        steam.has(activity.id),
        `${at}: steam_pot must play only while cooking, got [${loops.join(', ')}]`,
      );
      assert.equal(
        loops.includes('tv_flicker'),
        tv.has(activity.id),
        `${at}: tv_flicker must play only while watching tv, got [${loops.join(', ')}]`,
      );
      assert.equal(
        loops.includes('paint_dots'),
        paint.has(activity.id),
        `${at}: paint_dots must play only while painting, got [${loops.join(', ')}]`,
      );
      for (const [loop, prop] of PROP_LOOP) {
        assert.equal(
          loops.includes(loop),
          holds.has(prop),
          `${at}: ${loop} must play whenever the interior holds ${prop} (it ${holds.has(prop) ? 'does' : 'does not'}), got [${loops.join(', ')}]`,
        );
      }
    }
  }

  for (const loop of LOOP_FRAMES) {
    for (const frame of [0, 1, 2]) {
      assert.ok(
        pub.props.has(`${loop}_${frame}`),
        `${loop} frame ${frame} is not published as ${loop}_${frame}.png under frontend/v3/assets/town/interior/`,
      );
    }
  }
});

// ---------------------------------------------------------------------------
// ROOMS — GUL-2531: the interiors are wired into the town view.
//
// These four tests are the red stage of "draw the house interiors and walk the agent
// home". They are named `ROOMS AC-n:` so the factory selects them with
// --test-name-pattern="^ROOMS AC-n:". Unlike the AC-1..AC-6 block above (GUL-2338,
// already green) they describe what is still missing:
//
//   ROOMS AC-1  tiledData(entry) reads a Phaser 4 tilemap cache entry ({format, data}),
//               a bare Tiled map or nothing; town-view.js reads cache.tilemap.
//   ROOMS AC-2  interiorArt(index.json) -> [[key, path], ...] for every published file,
//               `interior-tile-<name>` / `interior-prop-<name>`, clean paths under
//               frontend/v3/ that exist on disk; main.js calls it in preload().
//   ROOMS AC-3  houseGrid(townGrid, plot, interior) opens the room on the town grid —
//               the input grid stays untouched, the entry tile is open and townPath()
//               reaches every spot activitiesFor(kind) uses from all four doors; every
//               furniture w is ceil(published PNG width / 32).
//   ROOMS AC-4  houseAlphas({ count, focusedIndex, zoom }) hides only the focused roof,
//               or every roof at the interior zoom; town-view.js calls it.
//
// The module that owns a helper is not pinned by the AC except for houseGrid (which the
// AC puts in interiors.js), so tiledData / interiorArt / houseAlphas are looked up in
// interiors.js first and town-view.js second.
// ---------------------------------------------------------------------------

const MODULE_CANDIDATES = ['../src/interiors.js', '../src/town-view.js'];

/** The first exported function called `name` in interiors.js or town-view.js, else null. */
async function findExport(name) {
  for (const spec of MODULE_CANDIDATES) {
    let mod = null;
    try {
      mod = await import(spec);
    } catch {
      continue;
    }
    if (mod && typeof mod[name] === 'function') return mod[name];
  }
  return null;
}

function sourceOf(name) {
  return readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8');
}

/** Pixel width from a PNG's IHDR; no decoder, no dependency. */
function pngWidth(path) {
  const buf = readFileSync(path);
  assert.ok(
    buf.length >= 24 && buf.toString('latin1', 1, 4) === 'PNG',
    `${rel(path)} is not a PNG`,
  );
  return buf.readUInt32BE(16);
}

/** The plot with its door forced to one compass side, per town.js doorFor(). */
function plotWithDoor(plot, side) {
  const { x, y } = plot;
  const door =
    side === 'south'
      ? { tx: x + (PLOT_W >> 1), ty: y + PLOT_H - 1, dx: 0, dy: 1 }
      : side === 'north'
        ? { tx: x + (PLOT_W >> 1), ty: y, dx: 0, dy: -1 }
        : side === 'west'
          ? { tx: x, ty: y + (PLOT_H >> 1), dx: -1, dy: 0 }
          : { tx: x + PLOT_W - 1, ty: y + (PLOT_H >> 1), dx: 1, dy: 0 };
  return { ...plot, door };
}

const INDEX_PATH = join(dirOf(V3), 'assets/town/interior/index.json');

test('ROOMS AC-1: tiledData reads the tilemap cache entry and town-view.js reads cache.tilemap', async () => {
  const tiledData = await findExport('tiledData');
  assert.equal(
    typeof tiledData,
    'function',
    'no tiledData(...) is exported by frontend/v3/src/interiors.js or frontend/v3/src/town-view.js',
  );

  const map = loadMap('cottage');
  assert.equal(tiledData(map), map, 'tiledData(bareTiledMap) must return the map itself, not a copy or null');
  assert.equal(
    tiledData({ format: 'TILED_JSON', data: map }),
    map,
    'tiledData({format, data}) must return entry.data (the Phaser 4 cache.tilemap entry shape)',
  );
  assert.equal(tiledData(null), null, 'tiledData(null) must be null');
  assert.equal(tiledData({}), null, 'tiledData({}) must be null (an empty object is not a Tiled map)');
  assert.equal(tiledData(undefined), null, 'tiledData(undefined) must be null');

  const townView = sourceOf('town-view.js');
  assert.ok(
    townView.includes('cache.tilemap'),
    'town-view.js does not read this.scene.cache.tilemap: the interior maps are loaded with load.tilemapTiledJSON, not the json cache',
  );
  assert.ok(
    !townView.includes('cache.json'),
    'town-view.js still reads the json cache; the interior maps live in cache.tilemap now',
  );
});

test('ROOMS AC-2: interiorArt lists every published interior file under frontend/v3/', async () => {
  const interiorArt = await findExport('interiorArt');
  assert.equal(
    typeof interiorArt,
    'function',
    'no interiorArt(...) is exported by frontend/v3/src/interiors.js or frontend/v3/src/town-view.js',
  );

  const index = readJson(INDEX_PATH, 'frontend/v3/assets/town/interior/index.json');
  const expected = Array.isArray(index.files) ? index.files : null;
  assert.ok(expected, 'frontend/v3/assets/town/interior/index.json has no files array');
  assert.ok(expected.length >= 73, `index.json lists ${expected.length} files, expected at least the 73 published today`);

  // The index object is the natural argument; the index path is accepted too.
  let pairs = null;
  let threw = null;
  try {
    pairs = interiorArt(index);
  } catch (err) {
    threw = err;
  }
  if (!Array.isArray(pairs) || pairs.length === 0) {
    try {
      pairs = interiorArt(INDEX_PATH);
    } catch (err) {
      threw = threw || err;
    }
  }
  assert.ok(
    Array.isArray(pairs),
    `interiorArt(index.json) returned ${JSON.stringify(pairs)}${threw ? ` after throwing: ${threw.message}` : ''}, expected [[key, path], ...]`,
  );

  const seen = new Map();
  for (const pair of pairs) {
    assert.ok(Array.isArray(pair) && pair.length >= 2, `interiorArt returned ${JSON.stringify(pair)}, expected a [key, path] pair`);
    const [key, path] = pair;
    assert.equal(typeof key, 'string', `interiorArt returned the key ${JSON.stringify(key)}`);
    assert.equal(typeof path, 'string', `${key}: interiorArt returned the path ${JSON.stringify(path)}`);
    assert.match(key, /^interior-(tile|prop)-[a-z0-9_]+$/, `${key}: keys must be interior-tile-<name> or interior-prop-<name>`);
    assert.ok(!path.includes('//'), `${key}: ${path} contains '//' (index.json's file fields do)`);
    const stripped = path.replace(/^\/+/, '').replace(/^frontend\/v3\//, '');
    const abs = join(dirOf(V3), stripped);
    assert.ok(existsSync(abs), `${key}: ${path} does not exist under frontend/v3/ (${rel(abs)})`);
    assert.ok(!seen.has(key), `interiorArt lists ${key} twice`);
    seen.set(key, path);
  }
  assert.equal(pairs.length, expected.length, `interiorArt lists ${pairs.length} files, index.json lists ${expected.length}`);

  for (const entry of expected) {
    const name = entryName(entry);
    const key = `interior-${isTileEntry(entry) ? 'tile' : 'prop'}-${name}`;
    assert.ok(seen.has(key), `interiorArt does not list ${key} (${name} is in index.json)`);
  }

  const main = sourceOf('main.js');
  assert.ok(main.includes('interiorArt'), 'main.js does not call interiorArt(index.json), so no interior art is loaded in preload()');
});

test('ROOMS AC-3: houseGrid opens the room and every home spot is reachable from every door', async () => {
  const mod = await loadInteriors();
  assert.equal(typeof mod.houseGrid, 'function', 'interiors.js does not export houseGrid');
  const pub = published();

  for (const kind of HOME_KINDS) {
    const layout = layoutTown([{ name: 'acme', room: kind }]);
    const plot = layout.plots[0];
    assert.equal(plot.kind, kind, `layoutTown put an agent whose room is ${kind} in a ${plot.kind} house`);
    const grid = buildTownGrid(layout);
    const townBefore = JSON.stringify(grid.blocked);
    const raw = loadMap(kind);
    const ctx = `frontend/v3/maps/interiors/${kind}.json`;
    const spotNames = [...new Set(activitiesFor(kind).map((activity) => activity.spot))];

    for (const item of furnitureOf(raw, pub.props, ctx)) {
      const file = pub.props.get(item.name);
      assert.ok(file && existsSync(file), `${ctx}: furniture '${item.name}' is not published under frontend/v3/assets/town/interior/props/`);
      const tiles = Math.ceil(pngWidth(file) / TILE);
      assert.equal(
        item.w,
        tiles,
        `${ctx}: furniture '${item.name}' is ${item.w} tiles wide, its published PNG is ${pngWidth(file)} px = ${tiles} tiles`,
      );
    }

    for (const variant of VARIANTS) {
      const interior = mod.interiorVariant(raw, variant);
      const spots = byName(spotsOf(interior, `${ctx} variant ${variant}`));
      for (const side of ['south', 'north', 'east', 'west']) {
        const p = plotWithDoor(plot, side);
        const at = `${ctx} variant ${variant}, ${side} door`;
        const out = mod.houseGrid(grid, p, interior);
        assert.ok(
          out && typeof out === 'object' && Array.isArray(out.blocked),
          `${at}: houseGrid(townGrid, plot, interior) returned ${JSON.stringify(out)}, expected { width, height, blocked }`,
        );
        assert.equal(out.width, grid.width, `${at}: houseGrid changed the grid width`);
        assert.equal(out.height, grid.height, `${at}: houseGrid changed the grid height`);
        assert.equal(
          JSON.stringify(grid.blocked),
          townBefore,
          `${at}: houseGrid changed the town grid it was given (it must return a new grid)`,
        );

        const abs = (tile) => [p.house.x + Number(tile.tx), p.house.y + Number(tile.ty)];
        const entry = abs(mod.entryTile(side));
        assert.equal(
          out.blocked[entry[1]][entry[0]],
          false,
          `${at}: the interior entry tile (${entry[0]},${entry[1]}) is still blocked`,
        );
        const toEntry = townPath(out, [p.door.tx, p.door.ty], entry);
        assert.ok(
          toEntry && toEntry.length > 0,
          `${at}: no path from the ${side} door (${p.door.tx},${p.door.ty}) to the entry tile (${entry[0]},${entry[1]})`,
        );

        for (const name of spotNames) {
          const spot = spots.get(name);
          assert.ok(spot, `${at}: no '${name}' spot, but activitiesFor('${kind}') uses it`);
          const [gx, gy] = abs(spot);
          assert.equal(out.blocked[gy][gx], false, `${at}: the '${name}' spot (${gx},${gy}) is blocked in houseGrid`);
          const path = townPath(out, [p.door.tx, p.door.ty], [gx, gy]);
          assert.ok(
            path && path.length > 0,
            `${at}: no path from the ${side} door (${p.door.tx},${p.door.ty}) to the '${name}' spot (${gx},${gy})`,
          );
        }
      }
    }
  }
});

test('ROOMS AC-4: houseAlphas hides the focused roof, or every roof at the interior zoom', async () => {
  const houseAlphas = await findExport('houseAlphas');
  assert.equal(
    typeof houseAlphas,
    'function',
    'no houseAlphas(...) is exported by frontend/v3/src/interiors.js or frontend/v3/src/town-view.js',
  );

  const alpha = (q, why) => {
    const got = houseAlphas(q);
    assert.ok(Array.isArray(got), `houseAlphas(${JSON.stringify(q)}) returned ${JSON.stringify(got)}, expected an array of alphas`);
    return got;
  };

  assert.deepEqual(
    alpha({ count: 4, focusedIndex: 2, zoom: 1 }),
    [1, 1, 0, 1],
    'houseAlphas({count:4, focusedIndex:2, zoom:1}) must hide only the focused house',
  );
  assert.deepEqual(
    alpha({ count: 4, focusedIndex: null, zoom: 1.5 }),
    [1, 1, 1, 1],
    'houseAlphas({count:4, focusedIndex:null, zoom:1.5}) must leave every roof solid from outside',
  );
  assert.deepEqual(
    alpha({ count: 4, focusedIndex: 2, zoom: 2 }),
    [0, 0, 0, 0],
    'houseAlphas({count:4, focusedIndex:2, zoom:2}) must hide every roof at the interior zoom',
  );
  assert.deepEqual(
    alpha({ count: 4, focusedIndex: 2, zoom: 4 }),
    [0, 0, 0, 0],
    'houseAlphas({count:4, focusedIndex:2, zoom:4}) must hide every roof at 4x zoom',
  );
  assert.deepEqual(
    alpha({ count: 3, focusedIndex: 0, zoom: 1 }),
    [0, 1, 1],
    'houseAlphas({count:3, focusedIndex:0, zoom:1}) must hide the first house only',
  );
  assert.deepEqual(alpha({ count: 0, focusedIndex: null, zoom: 1 }), [], 'houseAlphas({count:0}) must be []');

  const townView = sourceOf('town-view.js');
  assert.ok(townView.includes('houseAlphas'), 'town-view.js does not call houseAlphas(...): every roof still gets the same alpha');
  assert.ok(townView.includes('homeTarget'), 'town-view.js no longer calls homeTarget(...)');
});

// ---------------------------------------------------------------------------
// LOOK — GUL-2540: fix the open-house look.
//
// The room was drawn as a dollhouse in GUL-2531, but on screen the character's body
// disappeared, the name label did not follow, the room had no side walls, and the rug read
// as a patch of grass. These two tests pin the parts of that fix that are pure data:
//
//   LOOK AC-1  interiorVariant(x, 0|1|2) never holds rug_green for any of the 11 kinds, and
//              variant 2 recolours the blue rug to red.
//   LOOK AC-2  interiors.js exports isFloorProp(name): true for rug_blue / rug_red /
//              rug_green, false for the props that stand on the floor (table_2chairs, tv,
//              bed, cat_basket); town-view.js calls it so a rug is drawn flat, under the
//              character, instead of sorting against it.
//
// The browser half of the look (AC-3) is scripts/v3/interior_look_check.py, which needs a
// headed Chromium; CI has no display, so scripts/check.sh cannot run it either.
// ---------------------------------------------------------------------------

/** The one rug a variant holds; every room holds exactly one. */
function rugOf(interior, ctx) {
  const rugs = objectsOf(interior, 'furniture', ctx).map(nameOf).filter((name) => /^rug_/.test(name));
  assert.equal(rugs.length, 1, `${ctx}: holds ${rugs.length} rugs (${rugs.join(', ') || 'none'}), expected exactly one`);
  return rugs[0];
}

test('LOOK AC-1: no variant ever holds rug_green and variant 2 turns the blue rug red', async () => {
  const mod = await loadInteriors();

  let blueRugs = 0;
  for (const kind of HOME_KINDS) {
    const raw = loadMap(kind);
    const base = `frontend/v3/maps/interiors/${kind}.json`;
    const byVariant = new Map();

    for (const variant of VARIANTS) {
      const ctx = `${base} variant ${variant}`;
      const interior = mod.interiorVariant(raw, variant);
      assert.ok(interior && typeof interior === 'object', `${ctx}: interiorVariant returned ${JSON.stringify(interior)}`);

      const names = objectsOf(interior, 'furniture', ctx).map(nameOf);
      assert.ok(
        !names.includes('rug_green'),
        `${ctx}: holds rug_green; the green rug is never used (rugs are ${RUG_NAMES.join(' / ')})`,
      );

      const rug = rugOf(interior, ctx);
      assert.ok(
        RUG_NAMES.includes(rug),
        `${ctx}: the rug is ${rug}, expected one of ${RUG_NAMES.join(', ')} — rug_green is never used`,
      );
      byVariant.set(variant, rug);
    }

    // variant 0 and 1 only mirror, they never recolour the rug
    assert.equal(byVariant.get(1), byVariant.get(0), `${base} variant 1: the rug changed to ${byVariant.get(1)}, mirroring must keep ${byVariant.get(0)}`);

    if (byVariant.get(0) === 'rug_blue') {
      blueRugs++;
      assert.equal(
        byVariant.get(2),
        'rug_red',
        `${base} variant 2: the rug is ${byVariant.get(2)}, expected rug_red — variant 2 turns rug_blue into rug_red`,
      );
    }
  }

  assert.equal(blueRugs, HOME_KINDS.length, `${blueRugs} of the ${HOME_KINDS.length} kinds hold a rug_blue map, so the rotation is not covered for every kind`);
});

const FLOOR_PROPS = ['rug_blue', 'rug_red', 'rug_green'];
const STANDING_PROPS = ['table_2chairs', 'tv', 'bed', 'cat_basket'];

test('LOOK AC-2: isFloorProp is true for the rugs, false for standing props, and town-view.js calls it', async () => {
  const mod = await loadInteriors();
  assert.equal(typeof mod.isFloorProp, 'function', 'interiors.js does not export isFloorProp(name)');
  assert.match(
    readFileSync(new URL('../src/interiors.js', import.meta.url), 'utf8'),
    /export\s+function\s+isFloorProp\b/,
    'interiors.js must declare `export function isFloorProp(...)`, so the factory check and town-view.js see the same helper',
  );

  for (const name of FLOOR_PROPS) {
    assert.equal(mod.isFloorProp(name), true, `isFloorProp('${name}') must be true: a rug lies flat on the floor`);
  }
  for (const name of STANDING_PROPS) {
    assert.equal(
      mod.isFloorProp(name),
      false,
      `isFloorProp('${name}') must be false: it stands on the floor and must still sort against the character`,
    );
  }

  // every prop a room actually holds answers yes/no, and the answer agrees with the name
  for (const kind of HOME_KINDS) {
    const ctx = `frontend/v3/maps/interiors/${kind}.json`;
    for (const name of objectsOf(loadMap(kind), 'furniture', ctx).map(nameOf)) {
      const floor = mod.isFloorProp(name);
      assert.equal(typeof floor, 'boolean', `isFloorProp('${name}') returned ${JSON.stringify(floor)}, expected true or false`);
      assert.equal(
        floor,
        /^rug_/.test(name),
        `isFloorProp('${name}') is ${floor} for a prop that ${/^rug_/.test(name) ? 'lies flat on the floor' : 'stands on the floor'}`,
      );
    }
  }

  const townView = sourceOf('town-view.js');
  assert.ok(townView.includes('isFloorProp'), 'town-view.js neither imports nor calls isFloorProp(...)');
  assert.match(
    townView,
    /isFloorProp\s*\(/,
    'town-view.js mentions isFloorProp but never calls it: a rug is still drawn as a standing prop, on top of the character',
  );
});

// ---------------------------------------------------------------------------
// CLOSED AC-1 — the window light fades with the house, the room shows below 1
// ---------------------------------------------------------------------------

test('CLOSED AC-1: windowAlpha follows the house and roomVisible opens below alpha 1', async () => {
  const mod = await loadInteriors();

  assert.equal(
    typeof mod.windowAlpha,
    'function',
    'interiors.js does not export windowAlpha(look, houseAlpha): the window light cannot fade with its house',
  );
  assert.equal(
    typeof mod.roomVisible,
    'function',
    'interiors.js does not export roomVisible(houseAlpha): a closed house cannot hide its room',
  );

  // A closed house (alpha 1) keeps its own window light: home is warm, asleep dark, away dim.
  const lit = { home: 0.85, asleep: 0.06, away: 0.2 };
  for (const [look, alpha] of Object.entries(lit)) {
    assert.equal(
      mod.windowAlpha(look, 1),
      alpha,
      `windowAlpha('${look}', 1) must be ${alpha}: the closed house keeps its window light`,
    );
    assert.equal(
      mod.windowAlpha(look, 0),
      0,
      `windowAlpha('${look}', 0) must be 0: an open house has no window light inside its room`,
    );
  }

  assert.equal(mod.roomVisible(0), true, 'roomVisible(0) must be true: a fully open house shows its room');
  assert.equal(
    mod.roomVisible(0.5),
    true,
    'roomVisible(0.5) must be true: a half-faded roof already shows the room behind it',
  );
  assert.equal(mod.roomVisible(1), false, 'roomVisible(1) must be false: a closed house hides its room');
});
