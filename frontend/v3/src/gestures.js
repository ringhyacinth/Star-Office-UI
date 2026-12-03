// Touch and framing maths (SOU-299), kept free of Phaser so the Node tests import it.
import { TILE, CHAR_H } from './config.js';
import { GRASS_MARGIN } from './town-view.js';

export const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
export const midpoint = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// two fingers apart -> the zoom the pinch started at, scaled by how far they spread
export function pinchZoom(startZoom, startDist, dist, min, max) {
  if (!(startDist > 0) || !(dist > 0)) return clamp(startZoom, min, max);
  return clamp(startZoom * (dist / startDist), min, max);
}

// the smallest zoom at which the world still covers the whole screen: below it the view
// would show the void past the forest's edge
export function coverZoom(view, world) {
  const w = world.width ?? world.w;
  const h = world.height ?? world.h;
  if (!(w > 0) || !(h > 0)) return 0;
  return Math.max(view.width / w, view.height / h);
}

/**
 * The town overview the town really wants (GUL-2584): the smallest zoom on the ladder
 * 0.5, 1, 2, 3, ... at which the world still covers the view *and* a house and a character
 * stay readable on screen, plus the world-px centre to point the camera at — the focus,
 * clamped so the visible rect never leaves the world.
 *
 * Fitting the whole town at any zoom was the old rule, and on a laptop it produced 0.43 and
 * a screen of grass with speck-sized houses. Here the town fills the window instead: the
 * camera starts somewhere in it and panning shows the rest.
 */
export function townFraming({ view, world, focus, houseW, minHouseScreen = 96, minCharScreen = 24 }) {
  const x = world.x ?? 0;
  const y = world.y ?? 0;
  const w = world.w ?? world.width ?? 0;
  const h = world.h ?? world.height ?? 0;
  const covered = Math.max(w > 0 ? view.width / w : Infinity, h > 0 ? view.height / h : Infinity);
  const readable = Math.max(houseW > 0 ? minHouseScreen / houseW : 0, minCharScreen / CHAR_H);
  const need = Math.max(covered, readable);
  // the ladder starts at a half and continues with whole numbers: snap the requirement up
  const zoom = need <= 0.5 + 1e-6 ? 0.5 : Math.ceil(need - 1e-6);

  const halfW = view.width / zoom / 2;
  const halfH = view.height / zoom / 2;
  const cx = w <= view.width / zoom + 1e-6 ? x + w / 2 : clamp(focus.x, x + halfW, x + w - halfW);
  const cy = h <= view.height / zoom + 1e-6 ? y + h / 2 : clamp(focus.y, y + halfH, y + h - halfH);
  return { zoom, x: cx, y: cy };
}

// a phone: the short side is small, whatever the orientation
export const isPhone = (view) => Math.min(view.width, view.height) < 600;

// screen px at the bottom the HUD covers (roster strip, controls) and the overview avoids
export const reservedBottom = (view) => (isPhone(view) ? 64 : 0);

/**
 * The town overview (GUL-2405): the zoom and world-px centre that put the whole townFrame on
 * screen, centred — and that the camera clamp to townFrame + GRASS_MARGIN on every side leaves
 * exactly where they are. The frame is fitted together with that margin, so the clamp never
 * has to nudge the view, and the grass border shows instead of a hard edge.
 */
export function townOverview({ view, frame, margin = GRASS_MARGIN * TILE }) {
  const w = frame.w ?? frame.width;
  const h = frame.h ?? frame.height;
  const zoom = Math.min(view.width / (w + margin * 2), view.height / (h + margin * 2));
  return { zoom, x: frame.x + w / 2, y: frame.y + h / 2 };
}

/**
 * Overview zoom: fit the building, but never so far out that the forest stops covering the
 * screen, and in portrait on a phone never so far out that rooms turn into specks: the
 * building's height fills at least `portraitShare` of the screen, the rest is a pan away.
 */
export function overviewZoom({ view, building, world, fit, portraitShare = 0.34 }) {
  let z = Math.max(fit, coverZoom(view, world));
  if (isPhone(view) && view.height > view.width && building.height > 0) {
    z = Math.max(z, (view.height * portraitShare) / building.height);
  }
  return z;
}
