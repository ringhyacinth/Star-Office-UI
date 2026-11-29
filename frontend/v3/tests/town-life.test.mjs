// AC-1..AC-3 of GUL-2336: where a resident goes (townZones, SHARED_SPOTS) and how its
// house looks (isNight, houseLook). Pure modules: no Phaser, no DOM, no clock of their own.
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

import { layoutTown, buildTownGrid, townPath } from '../src/town.js';
import { SHARED_SPOTS, townZones, isNight, houseLook } from '../src/town-life.js';

const AGENTS = Array.from({ length: 40 }, (_, i) => ({ name: `agent-${i}`, room: null }));
const ZONES = ['entry', 'rest', 'work', 'wait', 'ops', 'build', 'read'];

const alive = (v) => typeof v === 'number' && Number.isFinite(v);

// A zone tile may be { tx, ty } or [x, y]; both are tiles, so accept either.
const tile = (v, what) => {
  if (Array.isArray(v) && v.length === 2 && alive(v[0]) && alive(v[1])) return [v[0], v[1]];
  if (v && typeof v === 'object') {
    if (alive(v.tx) && alive(v.ty)) return [v.tx, v.ty];
    if (alive(v.x) && alive(v.y)) return [v.x, v.y];
  }
  assert.fail(`${what}: not a tile (${JSON.stringify(v)})`);
};

const towns = new Map();
const town = (n) => {
  if (!towns.has(n)) {
    const layout = layoutTown(AGENTS.slice(0, n));
    towns.set(n, { layout, grid: buildTownGrid(layout) });
  }
  return towns.get(n);
};

test('AC-1: zones: the 7 zones are walkable, on the plot door and on the desk seat', () => {
  for (const n of [1, 2, 8, 9, 20, 24]) {
    const { layout, grid } = town(n);
    for (let i = 0; i < n; i++) {
      const at = `n=${n} agent ${i}`;
      const zones = townZones(layout, i);
      assert.ok(zones && typeof zones === 'object', `${at}: townZones returns an object`);
      assert.deepEqual(Object.keys(zones).sort(), [...ZONES].sort(), `${at}: exactly the 7 zones`);

      for (const name of ZONES) {
        const [x, y] = tile(zones[name], `${at}.${name}`);
        assert.ok(x >= 0 && y >= 0 && x < layout.width && y < layout.height, `${at}.${name} (${x},${y}) is inside the town`);
        assert.equal(grid.blocked[y][x], false, `${at}.${name} (${x},${y}) is walkable`);
      }

      const door = layout.plots[i].door;
      assert.deepEqual(tile(zones.entry, `${at}.entry`), [door.tx, door.ty], `${at}: entry is plot ${i}'s door`);
      assert.deepEqual(tile(zones.rest, `${at}.rest`), [door.tx, door.ty], `${at}: rest is plot ${i}'s door`);

      const seat = layout.desks[i].seat;
      assert.deepEqual(tile(zones.work, `${at}.work`), [seat.tx, seat.ty], `${at}: work is desk ${i}'s seat`);
    }
  }
});

test('AC-1: zones: adding agents never moves an existing plot, and the same input gives the same zones', () => {
  const GROWTH = [1, 2, 8, 9, 20, 24];
  for (const i of [0, 1, 7, 8, 15, 19, 23]) {
    const first = town(i + 1).layout;
    const baseline = townZones(first, i);
    for (const n of GROWTH) {
      if (n <= i) continue;
      assert.deepEqual(
        townZones(town(n).layout, i),
        baseline,
        `agent ${i}: zones change between n=${i + 1} and n=${n}`,
      );
    }
  }
  for (const n of GROWTH) {
    const { layout } = town(n);
    for (const i of [0, n - 1]) {
      assert.deepEqual(townZones(layout, i), townZones(layout, i), `n=${n} agent ${i}: townZones is deterministic`);
    }
  }
});

test('AC-2: shared spots: four spots of 4+ distinct, walkable tiles inside the cowork', () => {
  const layout = layoutTown(AGENTS.slice(0, 24));
  const grid = buildTownGrid(layout);
  const { cowork } = layout;
  const spots = ['wait', 'ops', 'build', 'read'];
  assert.deepEqual(Object.keys(SHARED_SPOTS).sort(), [...spots].sort(), 'SHARED_SPOTS has wait, ops, build and read');

  const seats = new Set(layout.desks.flatMap((d) => [`${d.seat.tx},${d.seat.ty}`, `${d.tx},${d.ty}`]));
  const seen = new Set();
  let total = 0;
  for (const spot of spots) {
    const list = SHARED_SPOTS[spot];
    assert.ok(Array.isArray(list), `SHARED_SPOTS.${spot} is a list of tiles`);
    assert.ok(list.length >= 4, `SHARED_SPOTS.${spot} has at least 4 tiles, got ${list.length}`);
    for (const rel of list) {
      const at = `SHARED_SPOTS.${spot}`;
      const [dx, dy] = tile(rel, at);
      const x = cowork.x + dx;
      const y = cowork.y + dy;
      assert.ok(
        x >= cowork.x && y >= cowork.y && x < cowork.x + cowork.w && y < cowork.y + cowork.h,
        `${at}: tile (${dx},${dy}) is inside the cowork, absolute (${x},${y})`,
      );
      assert.equal(grid.blocked[y][x], false, `${at}: (${x},${y}) is walkable`);
      assert.equal(seats.has(`${x},${y}`), false, `${at}: (${x},${y}) is neither a desk tile nor a desk seat`);
      const key = `${x},${y}`;
      assert.equal(seen.has(key), false, `${at}: tile (${x},${y}) is used by two shared spots`);
      seen.add(key);
      total += 1;
    }
  }
  assert.ok(total >= 16, `at least 16 shared tiles, got ${total}`);
  assert.equal(seen.size, total, 'all shared tiles are distinct');

  const entrance = [cowork.entrance.tx, cowork.entrance.ty];
  const lastDoor = layout.plots[23].door;
  for (const key of seen) {
    const [x, y] = key.split(',').map(Number);
    assert.ok(townPath(grid, entrance, [x, y]), `shared tile (${x},${y}) is reachable from the cowork entrance`);
    assert.ok(
      townPath(grid, [lastDoor.tx, lastDoor.ty], [x, y]),
      `shared tile (${x},${y}) is reachable from plot 23's door`,
    );
  }
});

test('AC-3: isNight reads the Warsaw clock, whatever the process time zone is', () => {
  const cases = [
    ['2026-01-15T21:30:00Z', true, '22:30 Warsaw in winter'],
    ['2026-07-15T04:30:00Z', true, '06:30 Warsaw in summer'],
    ['2026-01-15T20:30:00Z', false, '21:30 Warsaw in winter'],
    ['2026-07-15T05:30:00Z', false, '07:30 Warsaw in summer'],
  ];
  for (const [iso, want, why] of cases) {
    assert.equal(isNight(new Date(iso)), want, `${why} (${iso})`);
  }
  assert.equal(isNight(new Date('2026-01-15T21:30:00Z').getTime()), true, 'isNight accepts ms since the epoch');

  // The module is imported in this process already, so ask four fresh processes, one per TZ.
  const moduleUrl = new URL('../src/town-life.js', import.meta.url).href;
  const probe = [
    `const { isNight } = await import(${JSON.stringify(moduleUrl)});`,
    'const out = [',
    ...cases.map(([iso]) => `  isNight(new Date(${JSON.stringify(iso)})),`),
    '];',
    'process.stdout.write(JSON.stringify(out));',
  ].join('\n');
  const want = cases.map(([, night]) => night);
  for (const tz of ['America/New_York', 'Asia/Tokyo']) {
    const out = execFileSync(process.execPath, ['--input-type=module', '-e', probe], {
      encoding: 'utf8',
      timeout: 60000,
      env: { ...process.env, TZ: tz },
    });
    assert.deepEqual(JSON.parse(out), want, `isNight answers change with TZ=${tz}`);
  }
});

test('AC-3: houseLook: away, home, asleep from the zone, the night and the idle time', () => {
  const day = new Date('2026-01-15T11:00:00Z'); // 12:00 Warsaw
  const night = new Date('2026-01-15T22:00:00Z'); // 23:00 Warsaw
  const rest = { zone: 'rest', activity: 'sleeping' };
  const home = (zone, opts) => houseLook(zone === null ? null : { zone, activity: 'typing' }, opts);

  assert.equal(home('work', { instant: day, idleMs: 0 }), 'away', 'working means nobody is home');
  assert.equal(houseLook(null, { instant: day, idleMs: 0 }), 'away', 'no state means nobody is home');
  assert.equal(home('rest', { instant: day, idleMs: 60000 }), 'home', 'home by day after a minute');
  assert.equal(houseLook(rest, { instant: night, idleMs: 60000 }), 'asleep', 'asleep at night');
  assert.equal(home('rest', { instant: day, idleMs: 7200000 }), 'asleep', 'asleep after two idle hours by day');
});
