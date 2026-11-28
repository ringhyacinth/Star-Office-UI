// GUL-2330 (Lodge v4 T2): the town layout as pure code. Plots on rings around the
// cowork, roads, desks, jitter from the agent name only, and A* over the town grid.
// No Phaser, no I/O: everything here follows from layoutTown/buildTownGrid input.
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  PLOT_W, PLOT_H, ringOf, layoutTown, buildTownGrid, townPath, HOUSE_KINDS, houseKindFor,
} from '../src/town.js';

const agents = (n) => Array.from({ length: n }, (_, i) => ({ name: `agent-${i}`, index: i }));

const cache = new Map();
const townFor = (n) => {
  if (!cache.has(n)) cache.set(n, layoutTown(agents(n)));
  return cache.get(n);
};
const plotsOf = (layout) => [...layout.plots].sort((a, b) => a.index - b.index);
const rect = (r) => ({ x: r.x, y: r.y, w: r.w, h: r.h });
const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const inside = (r, w, h) => r.x >= 0 && r.y >= 0 && r.x + r.w <= w && r.y + r.h <= h;

test('AC-1: ringOf fills 8/16/24 per ring and adding agents never moves a plot', () => {
  for (let i = 0; i < 8; i++) assert.equal(ringOf(i), 1, `ringOf(${i})`);
  for (let i = 8; i < 24; i++) assert.equal(ringOf(i), 2, `ringOf(${i})`);
  for (let i = 24; i < 48; i++) assert.equal(ringOf(i), 3, `ringOf(${i})`);

  const full = plotsOf(townFor(40));
  assert.equal(full.length, 40, '40 agents, 40 plots');
  for (let n = 1; n <= 40; n++) {
    const plots = plotsOf(townFor(n));
    assert.equal(plots.length, n, `n=${n}: one plot per agent`);
    plots.forEach((p, i) => {
      assert.equal(p.index, i, `n=${n}: plot ${i} index`);
      assert.equal(p.x, full[i].x, `n=${n}: plot ${i} moved in x`);
      assert.equal(p.y, full[i].y, `n=${n}: plot ${i} moved in y`);
      assert.equal(p.ring, full[i].ring, `n=${n}: plot ${i} moved to another ring`);
      assert.equal(p.ring, ringOf(i), `n=${n}: plot ${i} ring`);
    });
  }

  assert.deepEqual(townFor(40), layoutTown(agents(40)), 'layoutTown is pure');
  assert.deepEqual(townFor(9), layoutTown(agents(9)), 'layoutTown is pure for a small town');
});

test('AC-2: plots, cowork, plaza and roads never overlap and stay inside the map', () => {
  for (let n = 1; n <= 40; n++) {
    const t = townFor(n);
    const plots = plotsOf(t).map(rect);

    for (let i = 0; i < plots.length; i++) {
      for (let j = i + 1; j < plots.length; j++) {
        assert.ok(!overlaps(plots[i], plots[j]), `n=${n}: plots ${i} and ${j} overlap`);
      }
    }
    plots.forEach((p, i) => {
      assert.ok(!overlaps(p, rect(t.cowork)), `n=${n}: plot ${i} overlaps the cowork`);
      assert.ok(!overlaps(p, rect(t.plaza)), `n=${n}: plot ${i} overlaps the plaza`);
      for (const road of t.roads) {
        assert.ok(!overlaps(rect(t.plots[i].house), rect(road)), `n=${n}: house ${i} sits on a road`);
      }
    });

    const parts = [...plots, rect(t.cowork), ...t.roads.map(rect)];
    for (const r of parts) {
      assert.ok(inside(r, t.width, t.height), `n=${n}: ${JSON.stringify(r)} escapes ${t.width}x${t.height}`);
    }
  }
});

test('AC-3: the town stays roughly square and grows with the ring count', () => {
  for (let n = 1; n <= 40; n++) {
    const t = townFor(n);
    const ratio = t.width / t.height;
    assert.ok(ratio >= 0.75 && ratio <= 1.34, `n=${n}: ${t.width}x${t.height}, ratio ${ratio.toFixed(3)}`);
  }

  const area = (n) => {
    const t = townFor(n);
    return t.width * t.height;
  };
  assert.ok(area(8) < area(9), `8 agents (${area(8)}) must be smaller than 9 agents (${area(9)})`);
  assert.ok(area(2) <= area(8), `2 agents (${area(2)}) must not be larger than 8 agents (${area(8)})`);
});

test('AC-4: plots are balanced around the cowork', () => {
  for (const n of [2, 4, 8, 16, 24]) {
    const t = townFor(n);
    const cx = t.cowork.x + t.cowork.w / 2;
    const cy = t.cowork.y + t.cowork.h / 2;
    const plots = plotsOf(t);
    const mx = plots.reduce((s, p) => s + p.x + p.w / 2, 0) / n;
    const my = plots.reduce((s, p) => s + p.y + p.h / 2, 0) / n;
    assert.ok(Math.abs(mx - cx) <= PLOT_W, `n=${n}: mean plot x ${mx.toFixed(2)} vs cowork x ${cx}`);
    assert.ok(Math.abs(my - cy) <= PLOT_H, `n=${n}: mean plot y ${my.toFixed(2)} vs cowork y ${cy}`);
  }

  const t = townFor(2);
  const cx = t.cowork.x + t.cowork.w / 2;
  const cy = t.cowork.y + t.cowork.h / 2;
  const [a, b] = plotsOf(t);
  const dxa = a.x + a.w / 2 - cx;
  const dxb = b.x + b.w / 2 - cx;
  const dya = a.y + a.h / 2 - cy;
  const dyb = b.y + b.h / 2 - cy;
  assert.ok(dxa * dxb < 0 || dya * dyb < 0, `n=2: plots at ${dxa},${dya} and ${dxb},${dyb} are not on opposite sides`);
});

test('AC-5: jitter is a small name-only offset and the town is not on a grid', () => {
  // Same name at the same index, with the other agents renamed: the plot stays put.
  const base = agents(24);
  const renamed = base.map((a) => ({ ...a }));
  renamed[7] = { name: 'someone-else', index: 7 };
  renamed[19] = { name: 'another-one', index: 19 };
  const plain = plotsOf(layoutTown(base));
  const other = plotsOf(layoutTown(renamed));
  for (const i of [3, 11, 23]) {
    const pick = (p) => ({ x: p.x, y: p.y, ring: p.ring, w: p.w, h: p.h, house: p.house, door: p.door });
    assert.deepEqual(pick(other[i]), pick(plain[i]), `plot ${i} moved when other agents were renamed`);
  }

  // Probe the un-jittered position of each index by sampling names: the jitter is
  // -1..1 on each axis, so all sampled positions must sit in a 3-tile window.
  const NAMES = 32;
  let jittered = 0;
  const reference = plotsOf(townFor(24));
  for (let i = 0; i < 24; i++) {
    const xs = [];
    const ys = [];
    for (let s = 0; s < NAMES; s++) {
      const list = agents(24);
      list[i] = { name: `probe-${i}-${s}`, index: i };
      const p = plotsOf(layoutTown(list))[i];
      xs.push(p.x);
      ys.push(p.y);
    }
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    assert.ok(maxX - minX <= 2, `index ${i}: jitter spans ${maxX - minX} tiles in x`);
    assert.ok(maxY - minY <= 2, `index ${i}: jitter spans ${maxY - minY} tiles in y`);

    const offX = reference[i].x - (minX + maxX) / 2;
    const offY = reference[i].y - (minY + maxY) / 2;
    assert.ok(Math.abs(offX) <= 1 + 1e-9, `index ${i}: x offset ${offX} is outside -1..1`);
    assert.ok(Math.abs(offY) <= 1 + 1e-9, `index ${i}: y offset ${offY} is outside -1..1`);
    if (offX !== 0 || offY !== 0) jittered++;
  }
  assert.ok(jittered >= 6, `only ${jittered}/24 plots of agent-0..agent-23 carry a jitter`);
});

test('AC-6: the cowork entrance reaches every door and desk seat on 4-way walkable tiles', () => {
  const grids = new Map();
  const gridFor = (n) => {
    if (!grids.has(n)) grids.set(n, buildTownGrid(townFor(n)));
    return grids.get(n);
  };

  const checkPath = (grid, from, to, label) => {
    const path = townPath(grid, from, to);
    assert.ok(Array.isArray(path) && path.length > 0, `${label}: no path`);
    assert.deepEqual(path[0], from, `${label}: path does not start at the entrance`);
    assert.deepEqual(path[path.length - 1], to, `${label}: path does not end at the target`);
    for (let k = 0; k < path.length; k++) {
      const [x, y] = path[k];
      assert.ok(x >= 0 && y >= 0 && x < grid.width && y < grid.height, `${label}: step ${k} leaves the grid`);
      assert.equal(grid.blocked[y][x], false, `${label}: step ${k} is a blocked tile`);
      if (k > 0) {
        const [px, py] = path[k - 1];
        assert.equal(Math.abs(x - px) + Math.abs(y - py), 1, `${label}: step ${k} is not a 4-way step`);
      }
    }
    return path;
  };

  for (const n of [1, 8, 9, 24, 40]) {
    const t = townFor(n);
    const grid = gridFor(n);
    assert.equal(grid.width, t.width, `n=${n}: grid width`);
    assert.equal(grid.height, t.height, `n=${n}: grid height`);
    const from = [t.cowork.entrance.tx, t.cowork.entrance.ty];
    for (const p of plotsOf(t)) {
      checkPath(grid, from, [p.door.tx, p.door.ty], `n=${n} plot ${p.index} door`);
    }
    for (const d of t.desks) {
      checkPath(grid, from, [d.seat.tx, d.seat.ty], `n=${n} desk ${d.index} seat`);
    }
  }

  const t = townFor(40);
  const grid = gridFor(40);
  const from = [t.cowork.entrance.tx, t.cowork.entrance.ty];
  const door = plotsOf(t)[39].door;
  const started = performance.now();
  townPath(grid, from, [door.tx, door.ty]);
  const elapsed = performance.now() - started;
  assert.ok(elapsed < 50, `path to plot 39 door took ${elapsed.toFixed(1)} ms, budget is 50 ms`);
});

test('AC-7: 30 desks form a 6x4 block plus an annex, on blocked tiles with walkable seats', () => {
  const n = 30;
  const t = townFor(n);
  const grid = buildTownGrid(t);
  assert.equal(t.desks.length, n, 'one desk per agent');
  assert.equal(t.plots.length, n, 'one plot per agent');

  const desks = [...t.desks].sort((a, b) => a.index - b.index);
  desks.forEach((d, i) => assert.equal(d.index, i, `desk ${i} carries its agent index`));
  const tiles = new Set(desks.map((d) => `${d.tx},${d.ty}`));
  assert.equal(tiles.size, n, 'desk tiles are unique');

  const co = rect(t.cowork);
  for (const d of desks) {
    assert.ok(
      d.tx >= co.x && d.tx < co.x + co.w && d.ty >= co.y && d.ty < co.y + co.h,
      `desk ${d.index} at ${d.tx},${d.ty} is outside the cowork`,
    );
    assert.equal(grid.blocked[d.ty][d.tx], true, `desk ${d.index} tile must be blocked`);
    assert.equal(grid.blocked[d.seat.ty][d.seat.tx], false, `desk ${d.index} seat must be walkable`);
  }

  const block = desks.slice(0, 24);
  const xs = new Set(block.map((d) => d.tx));
  const ys = new Set(block.map((d) => d.ty));
  assert.equal(xs.size, 6, 'desks 0..23 span 6 columns');
  assert.equal(ys.size, 4, 'desks 0..23 span 4 rows');
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  for (const d of desks.slice(24)) {
    assert.ok(
      d.tx < minX || d.tx > maxX || d.ty < minY || d.ty > maxY,
      `desk ${d.index} at ${d.tx},${d.ty} is not in the annex, it sits inside the 6x4 block`,
    );
  }
});

test('AC-8: HOUSE_KINDS and houseKindFor match the spec', () => {
  assert.deepEqual(HOUSE_KINDS, [
    'manor', 'mystery', 'ops', 'workshop', 'watchtower',
    'library', 'writer', 'career', 'atelier', 'sandstone', 'cottage',
  ]);
  for (const kind of HOUSE_KINDS) assert.equal(houseKindFor(kind), kind, `kind ${kind} maps to itself`);
  assert.equal(houseKindFor('garage'), 'workshop', 'garage maps to workshop');
  assert.equal(houseKindFor('serverroom'), 'ops', 'serverroom maps to ops');
  assert.equal(houseKindFor('factory'), 'cottage', 'factory maps to cottage');
  assert.equal(houseKindFor('tokenden'), 'cottage', 'tokenden maps to cottage');
  assert.equal(houseKindFor(null), 'cottage', 'null maps to cottage');
  assert.equal(houseKindFor(undefined), 'cottage', 'undefined maps to cottage');
  assert.equal(houseKindFor('spaceship'), 'cottage', 'an unknown room maps to cottage');
});
