// AC-5 of GUL-2336: what stands on the grass. Props are set-1 names on solid tiles
// inside the town, never on a walkable tile or inside a house, one per tile, lamps at
// every road crossing, a fountain and a notice board in the first free ring cell.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';

import { layoutTown, buildTownGrid } from '../src/town.js';
import { townDecor } from '../src/town-decor.js';

const AGENTS = Array.from({ length: 40 }, (_, i) => ({ name: `agent-${i}`, room: null }));
const PROP_DIR = new URL('../assets/town/props/', import.meta.url);
const COUNTS = [1, 2, 8, 9, 20];

let published = null;
const propNames = () => {
  if (published) return published;
  let files;
  try {
    files = readdirSync(PROP_DIR);
  } catch (err) {
    assert.fail(`frontend/v3/assets/town/props is not published (AC-7): ${err.code || err.message}`);
  }
  published = new Set(files.filter((f) => f.endsWith('.png')).map((f) => f.slice(0, -4)));
  return published;
};

const inRect = (r, x, y) => x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;

const towns = new Map();
const town = (n) => {
  if (!towns.has(n)) {
    const layout = layoutTown(AGENTS.slice(0, n));
    towns.set(n, { layout, grid: buildTownGrid(layout), decor: townDecor(layout) });
  }
  return towns.get(n);
};

// Every place where two road rectangles overlap: with 2-wide roads those are the 2x2 crossings.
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

// A tile touching the crossing (8-neighbourhood) but not inside it -- the crossing is road.
const touches = (r, tx, ty) =>
  tx >= r.x - 1 && tx <= r.x + r.w && ty >= r.y - 1 && ty <= r.y + r.h && !inRect(r, tx, ty);

test('AC-5: decor is published set-1 props on solid tiles inside the town, one per tile', () => {
  const names = propNames();
  for (const n of COUNTS) {
    const { layout, grid, decor } = town(n);
    assert.ok(Array.isArray(decor), `n=${n}: townDecor returns a list`);
    const seen = new Set();
    for (const item of decor) {
      const at = `n=${n} ${item && item.name} at (${item && item.tx},${item && item.ty})`;
      assert.equal(typeof item.name, 'string', `${at}: has a name`);
      assert.ok(names.has(item.name), `${at}: ${item.name} is not published as assets/town/props/${item.name}.png`);
      assert.ok(Number.isInteger(item.tx) && Number.isInteger(item.ty), `${at}: has integer tile coordinates`);
      assert.ok(
        item.tx >= 0 && item.ty >= 0 && item.tx < layout.width && item.ty < layout.height,
        `${at}: lies inside the town (${layout.width}x${layout.height})`,
      );
      assert.equal(grid.blocked[item.ty][item.tx], true, `${at}: stands on a tile that is not walkable`);
      for (const plot of layout.plots) {
        assert.equal(inRect(plot.house, item.tx, item.ty), false, `${at}: is outside house footprint of plot ${plot.index}`);
      }
      const key = `${item.tx},${item.ty}`;
      assert.equal(seen.has(key), false, `${at}: tile ${key} carries two props`);
      seen.add(key);
    }
  }
});

test('AC-5: the first free ring cell holds one fountain and one notice board, and a full ring holds none', () => {
  for (const n of COUNTS) {
    assert.doesNotThrow(() => townDecor(layoutTown(AGENTS.slice(0, n))), `n=${n}: townDecor does not throw`);
  }
  const two = town(2).decor;
  assert.equal(two.filter((d) => d.name.startsWith('fountain')).length, 1, 'n=2: exactly one fountain');
  assert.equal(two.filter((d) => d.name === 'notice_board').length, 1, 'n=2: exactly one notice board');
  const eight = town(8).decor;
  assert.equal(eight.filter((d) => d.name.startsWith('fountain')).length, 0, 'n=8: no fountain when ring 1 is full');
});

test('AC-5: every road crossing has a lamp on a tile touching it', () => {
  for (const n of COUNTS) {
    const { layout, decor } = town(n);
    const lamps = decor.filter((d) => d.name.startsWith('lamp'));
    for (const crossing of crossings(layout)) {
      assert.ok(
        lamps.some((l) => touches(crossing, l.tx, l.ty)),
        `n=${n}: no lamp touches the crossing at (${crossing.x},${crossing.y})`,
      );
    }
  }
});

test('AC-5: the same layout draws the same town, and plot 0 keeps 1 to 3 bushes or flower beds', () => {
  for (const n of COUNTS) {
    const layout = layoutTown(AGENTS.slice(0, n));
    assert.deepEqual(townDecor(layout), townDecor(layout), `n=${n}: townDecor is deterministic`);
  }
  const { layout, decor } = town(20);
  const plot = layout.plots[0];
  const yard = decor.filter(
    (d) => (d.name.startsWith('bush_') || d.name.startsWith('flower_bed_')) && inRect(plot, d.tx, d.ty),
  );
  assert.ok(yard.length >= 1 && yard.length <= 3, `plot 0's yard has 1 to 3 bushes or flower beds, got ${yard.length}`);
});
