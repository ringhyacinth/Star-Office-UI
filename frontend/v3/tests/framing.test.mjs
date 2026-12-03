// GUL-2584 A1 red stage: the town overview must fill the window at clean zoom levels, keep
// houses, characters and name labels readable, and the camera must frame it with the town's
// own data.
//
// This file IS the contract for the green stage. The names below are fixed here because the
// acceptance criteria name the behaviour, not the module. They live in the paths the work
// order allows:
//
//   ../src/gestures.js : townFraming({ view, world, focus, houseW,
//                                      minHouseScreen = 96, minCharScreen = 24 })
//                                      -> { zoom, x, y }
//                          zoom is the smallest allowed level in 0.5, 1, 2, 3, ... at which
//                          the world covers the view, a house is >= 96 and a character
//                          frame is >= 24 screen px; x/y is the world-px centre the camera
//                          centres on, the focus clamped so the visible rect stays inside
//                          the world.
//   ../src/town-view.js: NAMEPLATE_FONT_PX (>= 24), used by the resident nameplate
//                        Town.prototype.overviewFocus -> { x, y } the cowork centre in px
//                        Town.prototype.houseWidth   -> one house picture's width in px
//   ../src/camera.js   : frames the town overview with townFraming(...), overviewFocus and
//                        houseWidth (the corridor rule is untouched)
//
// Pure data only: no Phaser, no browser, no path outside the repo, nothing host-specific.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { TILE, CHAR_H } from '../src/config.js';
import { layoutTown, PLOT_W } from '../src/town.js';
import { GRASS_MARGIN } from '../src/town-view.js';
import { townAgentsFor } from '../src/rooms.js';

const EPS = 1e-6;
const HOUSE_W = 320; // plot.house.w (10 tiles) * TILE today
const MIN_HOUSE_PX = 96;
const MIN_CHAR_PX = 24;
const MIN_LABEL_PX = 12;
const MARGIN = GRASS_MARGIN * TILE;
const names = (n) => Array.from({ length: n }, (_, i) => `agent-${i}`);

const VIEWS = [
  { name: '1280x800', width: 1280, height: 800 },
  { name: '1920x1080', width: 1920, height: 1080 },
  { name: '3840x2160', width: 3840, height: 2160 },
  { name: '390x780', width: 390, height: 780 },
];

// The town's camera bounds and cowork centre, exactly as town-view.js computes them:
// worldBounds is the town plus GRASS_MARGIN on every side, the focus is the cowork centre.
function townWorld(n) {
  const layout = layoutTown(townAgentsFor(names(n)));
  return {
    layout,
    world: {
      x: -MARGIN,
      y: -MARGIN,
      w: layout.width * TILE + 2 * MARGIN,
      h: layout.height * TILE + 2 * MARGIN,
    },
    focus: {
      x: (layout.cowork.x + layout.cowork.w / 2) * TILE,
      y: (layout.cowork.y + layout.cowork.h / 2) * TILE,
    },
    houseW: HOUSE_W,
  };
}

// Four views x five worlds: three town sizes, one world smaller than the window and one much
// bigger than it.
const WORLDS = [
  ...([1, 6, 20].map((n) => ({ name: `town-${n}`, ...townWorld(n) }))),
  { name: 'small', world: { x: 0, y: 0, w: 900, h: 600 }, focus: { x: 450, y: 300 }, houseW: HOUSE_W },
  { name: 'big', world: { x: 0, y: 0, w: 8000, h: 6000 }, focus: { x: 4000, y: 3000 }, houseW: HOUSE_W },
];
const CASES = VIEWS.flatMap((view) => WORLDS.map((w) => ({ view, ...w, where: `${w.name} @ ${view.name}` })));

const asRect = (r) => {
  const x = r.x;
  const y = r.y;
  const w = r.w ?? r.width;
  const h = r.h ?? r.height;
  return { x, y, w, h, right: r.right ?? x + w, bottom: r.bottom ?? y + h };
};

// the allowed ladder: 0.5 then the whole numbers 1, 2, 3, ...
const allowedZoom = (z) => z === 0.5 || (Number.isInteger(z) && z >= 1);
const smallerZoom = (z) => (z === 0.5 ? null : z === 1 ? 0.5 : z - 1);
const covers = (view, world, z) => world.w * z >= view.width - EPS && world.h * z >= view.height - EPS;
const bigEnough = (houseW, z) => houseW * z >= MIN_HOUSE_PX - EPS && CHAR_H * z >= MIN_CHAR_PX - EPS;
const meetsAll = (view, world, houseW, z) => covers(view, world, z) && bigEnough(houseW, z);

// The centre the camera needs: the focus, clamped so the visible rect stays inside the
// world; when the visible rect is exactly as big as the world on an axis, its centre wins.
function expectedCentre(focus, view, world, zoom) {
  const halfW = view.width / zoom / 2;
  const halfH = view.height / zoom / 2;
  const x = world.w <= view.width / zoom + EPS
    ? world.x + world.w / 2
    : Math.min(world.x + world.w - halfW, Math.max(world.x + halfW, focus.x));
  const y = world.h <= view.height / zoom + EPS
    ? world.y + world.h / 2
    : Math.min(world.y + world.h - halfH, Math.max(world.y + halfH, focus.y));
  return { x, y };
}

async function framing() {
  const { townFraming } = await import('../src/gestures.js');
  assert.equal(typeof townFraming, 'function', 'gestures.js exports townFraming({ view, world, focus, houseW })');
  return townFraming;
}

// ---------------------------------------------------------------------------------------------
// AC-1 — the smallest clean level that fills the window and keeps a house and a character
// readable, centred on the focus and clamped inside the world
// ---------------------------------------------------------------------------------------------
test('FRAME AC-1: townFraming picks the smallest clean zoom that covers the view and keeps a house and a character readable', async () => {
  const townFraming = await framing();

  for (const { view, world, focus, houseW, where } of CASES) {
    const f = townFraming({ view, world, focus, houseW });
    assert.ok(Number.isFinite(f.zoom) && allowedZoom(f.zoom),
      `${where}: the zoom is 0.5 or a whole number >= 1, got ${f.zoom}`);
    assert.ok(covers(view, world, f.zoom),
      `${where}: the world covers the ${view.width}x${view.height} view at zoom ${f.zoom}, got ${(world.w * f.zoom).toFixed(1)}x${(world.h * f.zoom).toFixed(1)} screen px`);
    assert.ok(houseW * f.zoom >= MIN_HOUSE_PX - EPS,
      `${where}: a ${houseW}px house is >= 96 screen px at zoom ${f.zoom}, got ${(houseW * f.zoom).toFixed(1)}`);
    assert.ok(CHAR_H * f.zoom >= MIN_CHAR_PX - EPS,
      `${where}: a ${CHAR_H}px character frame is >= 24 screen px at zoom ${f.zoom}, got ${(CHAR_H * f.zoom).toFixed(1)}`);

    const smaller = smallerZoom(f.zoom);
    if (smaller !== null) {
      assert.ok(!meetsAll(view, world, houseW, smaller),
        `${where}: zoom ${f.zoom} is the smallest level that works, but ${smaller} already covers the view and keeps house/character readable`);
    }

    const r = asRect(world);
    const halfW = view.width / f.zoom / 2;
    const halfH = view.height / f.zoom / 2;
    const want = expectedCentre(focus, view, r, f.zoom);
    assert.ok(Math.abs(f.x - want.x) <= EPS && Math.abs(f.y - want.y) <= EPS,
      `${where}: the camera centres on the focus (${focus.x},${focus.y}) clamped inside the world, expected ${want.x},${want.y}, got ${f.x},${f.y}`);
    assert.ok(f.x - halfW >= r.x - EPS && f.x + halfW <= r.right + EPS,
      `${where}: the visible x range ${(f.x - halfW).toFixed(1)}..${(f.x + halfW).toFixed(1)} stays inside the world ${r.x}..${r.right}`);
    assert.ok(f.y - halfH >= r.y - EPS && f.y + halfH <= r.bottom + EPS,
      `${where}: the visible y range ${(f.y - halfH).toFixed(1)}..${(f.y + halfH).toFixed(1)} stays inside the world ${r.y}..${r.bottom}`);
  }

  // today's town (2944x2624 world px, 320 px house, 48 px character frame): the fixed answers
  const town6 = townWorld(6);
  const answer = (view, extra = {}) =>
    townFraming({ view, world: town6.world, focus: town6.focus, houseW: HOUSE_W, ...extra });

  for (const [view, zoom, x, y] of [
    [{ width: 1280, height: 800 }, 0.5, 1472, 1600],
    [{ width: 1920, height: 1080 }, 1, 1792, 1600],
    [{ width: 3840, height: 2160 }, 2, 1792, 1600],
    [{ width: 390, height: 780 }, 0.5, 1824, 1600],
  ]) {
    const f = answer(view);
    assert.equal(f.zoom, zoom, `town-6 @ ${view.width}x${view.height}: zoom ${zoom}, got ${f.zoom}`);
    assert.ok(Math.abs(f.x - x) <= EPS && Math.abs(f.y - y) <= EPS,
      `town-6 @ ${view.width}x${view.height}: centre ${x},${y}, got ${f.x},${f.y}`);
  }
  for (const n of [1, 6, 20]) {
    const w = townWorld(n);
    const f = townFraming({ view: VIEWS[1], world: w.world, focus: w.focus, houseW: HOUSE_W });
    assert.equal(f.zoom, 1, `town-${n} @ 1920x1080: zoom 1, got ${f.zoom}`);
  }

  // a world much smaller than the window zooms in to keep the house readable
  const small = WORLDS.find((w) => w.name === 'small');
  const smallF = townFraming({ view: VIEWS[0], ...small });
  assert.equal(smallF.zoom, 2, `small world @ 1280x800: zoom 2, got ${smallF.zoom}`);
  assert.ok(Math.abs(smallF.x - 450) <= EPS && Math.abs(smallF.y - 300) <= EPS,
    `small world @ 1280x800: centre 450,300, got ${smallF.x},${smallF.y}`);

  // a world much bigger than the window still needs a readable house, not just cover
  const big = WORLDS.find((w) => w.name === 'big');
  const bigF = townFraming({ view: VIEWS[0], ...big });
  assert.equal(bigF.zoom, 0.5, `big world @ 1280x800: zoom 0.5, got ${bigF.zoom}`);
  assert.ok(Math.abs(bigF.x - 4000) <= EPS && Math.abs(bigF.y - 3000) <= EPS,
    `big world @ 1280x800: centre 4000,3000, got ${bigF.x},${bigF.y}`);
  assert.equal(townFraming({ view: VIEWS[0], world: big.world, focus: big.focus, houseW: 160 }).zoom, 1,
    'big world @ 1280x800 with a 160px house: zoom 1 (80px at 0.5 is too small)');
  assert.equal(townFraming({ view: VIEWS[0], world: big.world, focus: big.focus, houseW: 40 }).zoom, 3,
    'big world @ 1280x800 with a 40px house: zoom 3 (96 / 40 = 2.4 rounds up)');

  // a focus at the world's top-left corner is clamped to the visible rect's half size
  const corner = townFraming({
    view: VIEWS[0],
    world: { x: 0, y: 0, w: 900, h: 600 },
    focus: { x: 0, y: 0 },
    houseW: HOUSE_W,
  });
  assert.equal(corner.zoom, 2, `corner focus @ 1280x800: zoom 2, got ${corner.zoom}`);
  assert.ok(Math.abs(corner.x - 320) <= EPS && Math.abs(corner.y - 200) <= EPS,
    `corner focus @ 1280x800: clamped centre 320,200 (half the 640x400 visible rect), got ${corner.x},${corner.y}`);

  // an axis where the visible rect is exactly the world's size centres on that axis
  const exact = townFraming({
    view: { width: 800, height: 600 },
    world: { x: 0, y: 0, w: 900, h: 600 },
    focus: { x: 0, y: 0 },
    houseW: HOUSE_W,
  });
  assert.equal(exact.zoom, 1, `exact-height world @ 800x600: zoom 1, got ${exact.zoom}`);
  assert.ok(Math.abs(exact.x - 400) <= EPS, `exact-height world @ 800x600: x clamped to 400, got ${exact.x}`);
  assert.ok(Math.abs(exact.y - 300) <= EPS, `exact-height world @ 800x600: y is the world centre 300, got ${exact.y}`);
});

// ---------------------------------------------------------------------------------------------
// AC-2 — the town gives the camera its framing data, and the camera frames the town with it
// ---------------------------------------------------------------------------------------------
const getter = (proto, name) => {
  const d = Object.getOwnPropertyDescriptor(proto, name);
  assert.ok(d && typeof d.get === 'function', `Town.prototype.${name} is a getter`);
  return d.get;
};

test('FRAME AC-2: the Town exposes the cowork centre and house width in px and camera.js frames the town overview with townFraming', async () => {
  const { Town } = await import('../src/town-view.js');
  assert.equal(typeof Town, 'function', 'town-view.js exports the Town class');
  const overviewFocus = getter(Town.prototype, 'overviewFocus');
  const houseWidth = getter(Town.prototype, 'houseWidth');

  for (const n of [0, 1, 6]) {
    const layout = layoutTown(townAgentsFor(names(n)));
    const fake = { layout };
    const focus = overviewFocus.call(fake);
    const want = {
      x: (layout.cowork.x + layout.cowork.w / 2) * TILE,
      y: (layout.cowork.y + layout.cowork.h / 2) * TILE,
    };
    assert.ok(focus && Math.abs(focus.x - want.x) <= EPS && Math.abs(focus.y - want.y) <= EPS,
      `${n} agents: overviewFocus is the cowork centre (${want.x},${want.y}), got ${focus && focus.x},${focus && focus.y}`);

    const wantW = layout.plots.length ? layout.plots[0].house.w * TILE : (PLOT_W - 2) * TILE;
    assert.equal(houseWidth.call(fake), wantW,
      `${n} agents: houseWidth is ${wantW}px, got ${houseWidth.call(fake)}`);
  }
  assert.equal(houseWidth.call({ layout: layoutTown(townAgentsFor(names(6))) }), HOUSE_W,
    `houseWidth is today's ${HOUSE_W}px house picture`);

  // the camera's town branch really uses the framing function and the town's own data
  const camera = readFileSync(new URL('../src/camera.js', import.meta.url), 'utf8');
  assert.match(camera, /townFraming\s*\(/, 'camera.js calls townFraming(...)');
  assert.match(camera, /overviewFocus/, "camera.js passes the town's overviewFocus");
  assert.match(camera, /houseWidth/, "camera.js passes the town's houseWidth");
});

// ---------------------------------------------------------------------------------------------
// AC-3 — the name label is readable at every overview zoom AC-1 can pick
// ---------------------------------------------------------------------------------------------
test('FRAME AC-3: NAMEPLATE_FONT_PX is >= 24 and is >= 12 screen px at every overview zoom of AC-1', async () => {
  const townView = await import('../src/town-view.js');
  const px = townView.NAMEPLATE_FONT_PX;
  assert.equal(typeof px, 'number', 'town-view.js exports NAMEPLATE_FONT_PX as a number');
  assert.ok(Number.isFinite(px) && px >= 24, `NAMEPLATE_FONT_PX is >= 24, got ${px}`);

  const source = readFileSync(new URL('../src/town-view.js', import.meta.url), 'utf8');
  assert.match(source, /fontSize:[^,\n]*NAMEPLATE_FONT_PX/,
    'the resident nameplate fontSize is built from NAMEPLATE_FONT_PX (not a bare 10px)');

  const townFraming = await framing();
  for (const { view, world, focus, houseW, where } of CASES) {
    const f = townFraming({ view, world, focus, houseW });
    assert.ok(px * f.zoom >= MIN_LABEL_PX - EPS,
      `${where}: the ${px}px label is >= 12 screen px at zoom ${f.zoom}, got ${(px * f.zoom).toFixed(2)}`);
  }
});
