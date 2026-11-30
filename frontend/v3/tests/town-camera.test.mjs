// GUL-2405 red stage: the Lodge town on screen — its frame, the overview that fits it, the
// hit-test that opens a plot, and the weather textures the town path must build.
//
// This file IS the contract for the green stage. The names below are fixed here because the
// acceptance criteria name the behaviour, not the module. They live in the paths the work
// order allows:
//
//   ../src/town-view.js : townFrame(layout)               -> { x, y, w, h } in px
//                         townHit(layout, wx, wy)         -> null | { index, rect: { x, y, w, h } }
//   ../src/gestures.js  : townOverview({ view, frame })   -> { zoom, x, y }; x/y the world-px
//                                                           centre the camera centres on
//   ../src/ambience.js  : WEATHER_TEXTURES               -> { <season>: [ textureKey, ... ] }
//                         ensureWeatherTextures(scene)    -> creates every one of those keys
//   ../src/main.js      : calls ensureWeatherTextures(this) before weather(this, ...)
//
// Pure data only: no Phaser, no browser, no path outside the repo, nothing host-specific.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { TILE } from '../src/config.js';
import { SEASONS } from '../src/seasons.js';
import { layoutTown, PLOT_W, PLOT_H } from '../src/town.js';

const EPS = 1e-6;
const VIEW = { width: 1600, height: 1000 };
// GRASS_MARGIN in town-view.js: the camera clamps to the town frame plus this, on all sides
const MARGIN = 6 * TILE;
const ROOMS = ['garage', 'library', 'workshop', 'serverroom', 'atelier', 'manor', 'mystery', 'career'];

const agentsFor = (n) => Array.from({ length: n }, (_, i) => ({ name: `resident-${i}`, room: ROOMS[i % ROOMS.length] }));
const layoutFor = (n) => layoutTown(agentsFor(n));

// one rect shape for every producer: our own px rects, a Phaser.Geom.Rectangle, w/h or width/height
const asRect = (r) => {
  const x = r.x;
  const y = r.y;
  const w = r.w ?? r.width;
  const h = r.h ?? r.height;
  return { x, y, w, h, right: r.right ?? x + w, bottom: r.bottom ?? y + h, cx: x + w / 2, cy: y + h / 2 };
};
const tilesToPx = (r) => asRect({ x: r.x * TILE, y: r.y * TILE, w: r.w * TILE, h: r.h * TILE });
const frameArg = (frame) => {
  const f = asRect(frame);
  return {
    x: f.x, y: f.y, w: f.w, h: f.h, width: f.w, height: f.h,
    right: f.right, bottom: f.bottom, centerX: f.cx, centerY: f.cy,
  };
};
const centreOf = (ov) => ({
  x: ov.x ?? ov.centre?.x ?? ov.center?.x,
  y: ov.y ?? ov.centre?.y ?? ov.center?.y,
});
const inside = (outer, inner) =>
  inner.x >= outer.x - EPS && inner.y >= outer.y - EPS
  && inner.x + inner.w <= outer.x + outer.w + EPS && inner.y + inner.h <= outer.y + outer.h + EPS;

// where Phaser puts the camera after clamping to `world` (bounds smaller than the view are centred)
function clampedCentre(want, start, size, viewSize, zoom) {
  const visible = viewSize / zoom;
  if (size <= visible) return start + size / 2;
  const half = visible / 2;
  return Math.min(start + size - half, Math.max(start + half, want));
}

// ---------------------------------------------------------------------------------------------
// AC-1 — the frame the camera flies to
// ---------------------------------------------------------------------------------------------
test('AC-1: townFrame covers every plot, the cowork and every road, with at most a tile of slack', async () => {
  const { townFrame } = await import('../src/town-view.js');
  assert.equal(typeof townFrame, 'function', 'town-view.js exports townFrame(layout)');

  for (const n of [1, 2, 10, 20]) {
    const layout = layoutFor(n);
    const frame = asRect(townFrame(layout));
    const where = `n=${n}`;
    assert.ok(Number.isFinite(frame.w) && frame.w > 0 && Number.isFinite(frame.h) && frame.h > 0,
      `${where}: townFrame has a positive size, got ${frame.w}x${frame.h}`);

    const pieces = [
      ...layout.plots.map((p) => tilesToPx({ x: p.x, y: p.y, w: PLOT_W, h: PLOT_H })),
      tilesToPx(layout.cowork),
      ...layout.roads.map(tilesToPx),
    ];
    for (const piece of pieces) {
      assert.ok(inside(frame, piece),
        `${where}: townFrame (${frame.x},${frame.y},${frame.w}x${frame.h}) holds (${piece.x},${piece.y},${piece.w}x${piece.h})`);
    }

    const union = pieces.reduce((a, r) => ({
      x: Math.min(a.x, r.x), y: Math.min(a.y, r.y),
      right: Math.max(a.right, r.right), bottom: Math.max(a.bottom, r.bottom),
    }), { x: Infinity, y: Infinity, right: -Infinity, bottom: -Infinity });

    assert.ok(frame.x >= union.x - TILE - EPS, `${where}: at most 1 tile of slack on the left (${union.x - frame.x}px)`);
    assert.ok(frame.y >= union.y - TILE - EPS, `${where}: at most 1 tile of slack on the top (${union.y - frame.y}px)`);
    assert.ok(frame.right <= union.right + TILE + EPS, `${where}: at most 1 tile of slack on the right (${frame.right - union.right}px)`);
    assert.ok(frame.bottom <= union.bottom + TILE + EPS, `${where}: at most 1 tile of slack at the bottom (${frame.bottom - union.bottom}px)`);
  }
});

// ---------------------------------------------------------------------------------------------
// AC-2 — the overview: the whole town on a 1600x1000 screen, centred, and the clamp agrees
// ---------------------------------------------------------------------------------------------
test('AC-2: townOverview centres the whole townFrame on a 1600x1000 screen and survives the clamp', async () => {
  const { townFrame } = await import('../src/town-view.js');
  const { townOverview } = await import('../src/gestures.js');
  assert.equal(typeof townOverview, 'function', 'gestures.js exports townOverview({ view, frame })');

  for (const n of [1, 2, 10, 20]) {
    const where = `n=${n}`;
    const frame = asRect(townFrame(layoutFor(n)));
    const ov = townOverview({ view: VIEW, frame: frameArg(frame) });
    const c = centreOf(ov);
    assert.ok(Number.isFinite(ov.zoom) && ov.zoom > 0, `${where}: a usable zoom, got ${ov.zoom}`);
    assert.ok(Number.isFinite(c.x) && Number.isFinite(c.y), `${where}: a numeric centre, got ${c.x},${c.y}`);

    // the whole frame is on screen
    const left = VIEW.width / 2 + (frame.x - c.x) * ov.zoom;
    const top = VIEW.height / 2 + (frame.y - c.y) * ov.zoom;
    const right = VIEW.width / 2 + (frame.right - c.x) * ov.zoom;
    const bottom = VIEW.height / 2 + (frame.bottom - c.y) * ov.zoom;
    assert.ok(left >= -EPS && top >= -EPS && right <= VIEW.width + EPS && bottom <= VIEW.height + EPS,
      `${where}: the whole townFrame is on screen, got screen box ${left.toFixed(1)},${top.toFixed(1)}..${right.toFixed(1)},${bottom.toFixed(1)}`);

    // the frame's centre is the screen centre: the centred point is the frame's own centre
    assert.ok(Math.abs(c.x - frame.cx) <= TILE + EPS,
      `${where}: the camera centres on the frame centre, off by ${(c.x - frame.cx).toFixed(1)}px in x`);
    assert.ok(Math.abs(c.y - frame.cy) <= TILE + EPS,
      `${where}: the camera centres on the frame centre, off by ${(c.y - frame.cy).toFixed(1)}px in y`);

    // the camera clamp to the world (frame plus an equal margin all round) moves nothing
    const world = { x: frame.x - MARGIN, y: frame.y - MARGIN, w: frame.w + 2 * MARGIN, h: frame.h + 2 * MARGIN };
    const cx = clampedCentre(c.x, world.x, world.w, VIEW.width, ov.zoom);
    const cy = clampedCentre(c.y, world.y, world.h, VIEW.height, ov.zoom);
    assert.ok(Math.abs(cx - c.x) <= 1e-3,
      `${where}: the world clamp leaves x at ${c.x.toFixed(1)}px, got ${cx.toFixed(1)}px (margin ${MARGIN}px)`);
    assert.ok(Math.abs(cy - c.y) <= 1e-3,
      `${where}: the world clamp leaves y at ${c.y.toFixed(1)}px, got ${cy.toFixed(1)}px (margin ${MARGIN}px)`);
  }
});

// ---------------------------------------------------------------------------------------------
// AC-3 — clicking: a plot, a desk seat, and a road that is nothing
// ---------------------------------------------------------------------------------------------
test('AC-3: townHit maps plot and seat centres to their resident, road tiles to null', async () => {
  const { townHit } = await import('../src/town-view.js');
  const { townFrame } = await import('../src/town-view.js');
  const { townOverview } = await import('../src/gestures.js');
  assert.equal(typeof townHit, 'function', 'town-view.js exports townHit(layout, wx, wy)');

  const n = 10;
  const layout = layoutFor(n);

  for (let i = 0; i < n; i++) {
    const plot = layout.plots[i];
    const rect = tilesToPx({ x: plot.x, y: plot.y, w: PLOT_W, h: PLOT_H });

    const hit = townHit(layout, rect.cx, rect.cy);
    assert.ok(hit, `plot ${i}: townHit at its centre returned a hit, got ${JSON.stringify(hit)}`);
    assert.equal(hit.index, i, `plot ${i}: the hit names the plot it is inside (got ${hit.index})`);
    const hitRect = asRect(hit.rect);
    assert.ok(hitRect.w <= PLOT_W * TILE + EPS && hitRect.h <= PLOT_H * TILE + EPS,
      `plot ${i}: the focus rect is at most ${PLOT_W}x${PLOT_H} tiles, got ${hitRect.w}x${hitRect.h}px`);
    assert.ok(inside(hitRect, rect) && hitRect.x <= rect.x + EPS && hitRect.y <= rect.y + EPS,
      `plot ${i}: the focus rect is the plot in px, got (${hitRect.x},${hitRect.y},${hitRect.w}x${hitRect.h}) for (${rect.x},${rect.y},${rect.w}x${rect.h})`);
    assert.ok(Math.abs(hitRect.cx - rect.cx) <= TILE + EPS && Math.abs(hitRect.cy - rect.cy) <= TILE + EPS,
      `plot ${i}: the focus rect sits on plot ${i}, not ${(hitRect.cx - rect.cx).toFixed(1)},${(hitRect.cy - rect.cy).toFixed(1)}px away`);

    const desk = layout.desks[i];
    const seat = { tx: desk.seat.tx, ty: desk.seat.ty };
    const seatHit = townHit(layout, (seat.tx + 0.5) * TILE, (seat.ty + 0.5) * TILE);
    assert.ok(seatHit, `desk ${i}: townHit at its seat returned a hit, got ${JSON.stringify(seatHit)}`);
    assert.equal(seatHit.index, i, `desk ${i}: the seat belongs to resident ${i} (got ${seatHit.index})`);
    const seatRect = asRect(seatHit.rect);
    assert.ok(seatRect.w <= 3 * TILE + EPS && seatRect.h <= 3 * TILE + EPS,
      `desk ${i}: the focus rect is at most 3x3 tiles, got ${seatRect.w}x${seatRect.h}px`);
    const deskTile = { x: desk.tx * TILE, y: desk.ty * TILE, w: TILE, h: TILE };
    const seatTile = { x: seat.tx * TILE, y: seat.ty * TILE, w: TILE, h: TILE };
    assert.ok(inside(seatRect, deskTile), `desk ${i}: the focus rect covers the desk tile`);
    assert.ok(inside(seatRect, seatTile), `desk ${i}: the focus rect covers the seat tile`);
  }

  // a road tile between the plots is nobody's house
  const plotTiles = layout.plots.map((p) => ({ x: p.x, y: p.y, w: p.w, h: p.h }));
  const inTile = (r, tx, ty) => tx >= r.x && tx < r.x + r.w && ty >= r.y && ty < r.y + r.h;
  let road = null;
  for (const r of layout.roads) {
    for (let ty = r.y; ty < r.y + r.h && !road; ty++) {
      for (let tx = r.x; tx < r.x + r.w && !road; tx++) {
        if (plotTiles.some((p) => inTile(p, tx, ty))) continue;
        if (inTile(layout.cowork, tx, ty)) continue;
        // touching a plot: a road tile that runs between two of them
        if (!plotTiles.some((p) => tx >= p.x - 1 && tx <= p.x + p.w && ty >= p.y - 1 && ty <= p.y + p.h)) continue;
        road = { tx, ty };
      }
    }
    if (road) break;
  }
  assert.ok(road, 'the layout has a road tile between plots to click on');
  assert.equal(townHit(layout, (road.tx + 0.5) * TILE, (road.ty + 0.5) * TILE), null,
    `the road tile at ${road.tx},${road.ty} is not a target`);

  // a plot is small enough that focusing it zooms in well past the overview
  const frame = asRect(townFrame(layout));
  const ov = townOverview({ view: VIEW, frame: frameArg(frame) });
  const p0 = layout.plots[0];
  const plotRect = tilesToPx({ x: p0.x, y: p0.y, w: PLOT_W, h: PLOT_H });
  const focus = Math.min(VIEW.width / (plotRect.w + TILE), VIEW.height / (plotRect.h + TILE));
  assert.ok(focus >= 2 * ov.zoom - EPS,
    `focusing plot 0 zooms ${(focus / ov.zoom).toFixed(2)}x the overview (${focus.toFixed(2)} vs ${ov.zoom.toFixed(2)}), which must be at least 2x`);
});

// ---------------------------------------------------------------------------------------------
// AC-4 — weather: the town path must build every texture its season's weather emits
// ---------------------------------------------------------------------------------------------

// A scene that records the texture keys a drawing function creates, and nothing else. Phaser
// is never imported here: `textures.createCanvas` and `graphics.generateTexture` are the only
// two ways ambience.js brings a key into being, so recording both is enough to know.
function fakeScene() {
  const created = [];
  const ctx = new Proxy({}, {
    get(target, prop) {
      if (prop in target) return target[prop];
      if (prop === 'createRadialGradient' || prop === 'createLinearGradient') return () => ({ addColorStop() {} });
      if (prop === 'getImageData') return (x, y, w, h) => ({ data: new Uint8ClampedArray(Math.max(4, w * h * 4)) });
      if (prop === 'measureText') return () => ({ width: 1 });
      return () => undefined;
    },
    set(target, prop, value) { target[prop] = value; return true; },
  });
  const graphics = () => {
    const proxy = new Proxy({}, {
      get(_target, prop) {
        if (prop === 'generateTexture') return (key) => { created.push(key); };
        if (prop === 'destroy') return () => {};
        return () => proxy;
      },
      set() { return true; },
    });
    return proxy;
  };
  const scene = {
    textures: {
      exists: (key) => created.includes(key),
      createCanvas: (key, w, h) => {
        created.push(key);
        return { key, width: w, height: h, context: ctx, refresh() {}, add() {} };
      },
      get: () => ({ add() {}, getSourceImage: () => ({ width: 1, height: 1 }) }),
      remove() {},
    },
    make: { graphics },
  };
  return { scene, created };
}

test('AC-4: WEATHER_TEXTURES lists every season and ensureWeatherTextures creates those keys before weather()', async () => {
  const { WEATHER_TEXTURES, ensureWeatherTextures } = await import('../src/ambience.js');
  assert.ok(WEATHER_TEXTURES && typeof WEATHER_TEXTURES === 'object' && !Array.isArray(WEATHER_TEXTURES),
    'ambience.js exports WEATHER_TEXTURES as an object keyed by season');
  assert.equal(typeof ensureWeatherTextures, 'function',
    'ambience.js exports ensureWeatherTextures(scene), the function that creates the weather textures');

  const seasons = Object.keys(SEASONS);
  for (const season of seasons) {
    const entry = WEATHER_TEXTURES[season];
    const keys = Array.isArray(entry) ? entry : entry && Array.isArray(entry.textures) ? entry.textures : null;
    assert.ok(keys && keys.length > 0,
      `WEATHER_TEXTURES has an entry for the '${season}' season listing its texture key(s), got ${JSON.stringify(entry)}`);
    for (const key of keys) assert.equal(typeof key, 'string', `WEATHER_TEXTURES.${season} holds texture keys, got ${JSON.stringify(key)}`);
    const used = SEASONS[season].weather?.texture;
    if (used) {
      assert.ok(keys.includes(used),
        `WEATHER_TEXTURES.${season} lists '${used}', the texture its weather emits, got ${JSON.stringify(keys)}`);
    }
  }

  const { scene, created } = fakeScene();
  ensureWeatherTextures(scene);
  for (const season of seasons) {
    const entry = WEATHER_TEXTURES[season];
    const keys = Array.isArray(entry) ? entry : entry.textures;
    for (const key of keys) {
      assert.ok(created.includes(key),
        `ensureWeatherTextures creates '${key}' (the '${season}' weather), it created ${JSON.stringify(created)}`);
      assert.ok(scene.textures.exists(key), `'${key}' exists after ensureWeatherTextures`);
    }
  }

  // the town path is main.js: it has to build these textures before it spawns the weather
  const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
  const callAt = main.indexOf('ensureWeatherTextures(');
  const weatherAt = main.indexOf('weather(this');
  assert.ok(callAt >= 0, 'main.js calls ensureWeatherTextures(...) — the town path draws the weather too');
  assert.ok(weatherAt >= 0, 'main.js still spawns the weather with weather(this, this.building, SEASON)');
  assert.ok(callAt < weatherAt,
    'main.js creates the weather textures before it calls weather(), not after (first texture call at index ' + callAt + ', weather at ' + weatherAt + ')');
});
