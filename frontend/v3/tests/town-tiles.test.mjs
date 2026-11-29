// AC-4 of GUL-2336: which set-1 ground tile goes where. Roads autotile from their
// neighbours, driveways are dirt, everything else outside the cowork is grass.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';

import { layoutTown, buildTownGrid } from '../src/town.js';
import { groundTileAt } from '../src/town-tiles.js';

const AGENTS = Array.from({ length: 40 }, (_, i) => ({ name: `agent-${i}`, room: null }));
const TILE_DIR = new URL('../assets/town/tiles/', import.meta.url);
const GRASS = /^(grass_[abc]|flowers_grass_[ab])$/;

let published = null;
const tileNames = () => {
  if (published) return published;
  let files;
  try {
    files = readdirSync(TILE_DIR);
  } catch (err) {
    assert.fail(`frontend/v3/assets/town/tiles is not published (AC-7): ${err.code || err.message}`);
  }
  published = new Set(files.filter((f) => f.endsWith('.png')).map((f) => f.slice(0, -4)));
  return published;
};

const inRect = (r, x, y) => x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
const isRoad = (layout, x, y) => layout.roads.some((r) => inRect(r, x, y));

test('AC-4: every town tile gets a published set-1 name that follows the rules', () => {
  const names = tileNames();
  for (const n of [2, 9, 20]) {
    const layout = layoutTown(AGENTS.slice(0, n));
    const grid = buildTownGrid(layout);
    const seats = new Set(layout.desks.map((d) => `${d.seat.tx},${d.seat.ty}`));
    for (let y = 0; y < layout.height; y++) {
      for (let x = 0; x < layout.width; x++) {
        const at = `n=${n} tile (${x},${y})`;
        const name = groundTileAt(layout, x, y);
        assert.equal(typeof name, 'string', `${at}: groundTileAt returns a name, got ${JSON.stringify(name)}`);
        assert.ok(names.has(name), `${at}: ${name} is not published as frontend/v3/assets/town/tiles/${name}.png`);
        if (isRoad(layout, x, y)) {
          assert.ok(name.startsWith('road_'), `${at}: a road tile gets a road_* name, got ${name}`);
          continue;
        }
        if (inRect(layout.cowork, x, y)) continue;
        const driveway = !grid.blocked[y][x] && !seats.has(`${x},${y}`);
        if (driveway) {
          assert.equal(name, 'dirt', `${at}: a driveway tile gets dirt, got ${name}`);
        } else {
          assert.ok(GRASS.test(name), `${at}: grass outside the cowork, got ${name}`);
        }
      }
    }
  }
});

test('AC-4: edge, outer-corner and inner-corner names follow the rule on a hand-made crossing', () => {
  // A real empty town, but with one 2-wide vertical road, one 2-wide horizontal road
  // crossing it, and a 4x4 road block for the outer corners and the centre.
  const base = layoutTown([]);
  const layout = {
    ...base,
    roads: [
      { x: 10, y: 0, w: 2, h: base.height },
      { x: 0, y: 20, w: base.width, h: 2 },
      { x: 60, y: 5, w: 4, h: 4 },
    ],
  };
  const expected = {
    '10,2': 'road_edge_w',
    '11,2': 'road_edge_e',
    '30,20': 'road_edge_n',
    '30,21': 'road_edge_s',
    '60,5': 'road_outer_nw',
    '63,8': 'road_outer_se',
    '10,20': 'road_inner_nw',
    '11,21': 'road_inner_se',
  };
  for (const [key, want] of Object.entries(expected)) {
    const [x, y] = key.split(',').map(Number);
    assert.equal(groundTileAt(layout, x, y), want, `tile (${x},${y}) of the hand-made crossing`);
  }
  assert.equal(groundTileAt(layout, 61, 6), 'road_center', 'a road tile whose 8 neighbours are road is road_center');
});

test('AC-4: groundTileAt is a pure function of the layout', () => {
  const layout = layoutTown(AGENTS.slice(0, 9));
  for (let y = 0; y < layout.height; y += 7) {
    for (let x = 0; x < layout.width; x += 5) {
      assert.equal(groundTileAt(layout, x, y), groundTileAt(layout, x, y), `tile (${x},${y}) is stable`);
    }
  }
});
