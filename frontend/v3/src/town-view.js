// Town: the Lodge's town view (GUL-2336). The corridor building (building.js) is still there
// behind ?layout=corridor; this draws the town the layout in town.js describes — ground tiles
// from the published set 1 (town-tiles.js), decor on the grass (town-decor.js), one house per
// plot and one resident walking its seven zones (town-life.js).
//
// Nothing here touches Phaser at module scope: the Node tests import this file with no
// `Phaser` global, so every sprite, texture and rectangle is made inside a method.
import { TILE, COLORS } from './config.js';
import { layoutTown, buildTownGrid, townPath, PLOT_W, PLOT_H } from './town.js';
import { townAgentsFor } from './rooms.js';
import { townZones, isNight, houseLook } from './town-life.js';
import { groundTileAt, TOWN_TILE_NAMES } from './town-tiles.js';
import { townDecor, TOWN_PROP_NAMES } from './town-decor.js';
import {
  VARIANTS, interiorVariant, houseGrid, houseAlphas, homeTarget, loopsFor, tiledData, isFloorProp,
  windowAlpha, roomVisible,
} from './interiors.js';
import { layoutVariant } from './homelife.js';
import { AgentCharacter } from './character.js';
import { ensureCharacterSheet } from './placeholders.js';
import { Helpers } from './helpers.js';

/** Asset paths the scene's preload() needs; the same names town-view draws with. */
export const TOWN_ART = {
  tiles: TOWN_TILE_NAMES.map((name) => [name, `assets/town/tiles/${name}.png`]),
  props: TOWN_PROP_NAMES.map((name) => [name, `assets/town/props/${name}.png`]),
};
export const townTileKey = (name) => `town-tile-${name}`;
export const townPropKey = (name) => `town-prop-${name}`;

const widthOf = (r) => r.w ?? r.width;
const heightOf = (r) => r.h ?? r.height;

/**
 * The town in world px: the tightest rectangle holding every plot, the cowork and every road
 * (GUL-2405). No margin of its own — the camera adds GRASS_MARGIN around it.
 */
export function townFrame(layout) {
  const pieces = [
    ...layout.plots.map((p) => ({ x: p.x, y: p.y, w: p.w ?? PLOT_W, h: p.h ?? PLOT_H })),
    layout.cowork,
    ...layout.roads,
  ];
  let x = Infinity;
  let y = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  for (const r of pieces) {
    x = Math.min(x, r.x);
    y = Math.min(y, r.y);
    right = Math.max(right, r.x + widthOf(r));
    bottom = Math.max(bottom, r.y + heightOf(r));
  }
  return { x: x * TILE, y: y * TILE, w: (right - x) * TILE, h: (bottom - y) * TILE };
}

const covers = (r, wx, wy) =>
  wx >= r.x && wx < r.x + widthOf(r) && wy >= r.y && wy < r.y + heightOf(r);

/**
 * What a click at a world point opens (GUL-2405): a resident's desk (its desk and seat tiles,
 * no more than 3x3) when the point is in the cowork, otherwise the plot the point is inside,
 * otherwise nothing — a road tile is not a target.
 */
export function townHit(layout, wx, wy) {
  for (const desk of layout.desks ?? []) {
    const x0 = Math.min(desk.tx, desk.seat.tx);
    const y0 = Math.min(desk.ty, desk.seat.ty);
    const x1 = Math.max(desk.tx, desk.seat.tx) + 1;
    const y1 = Math.max(desk.ty, desk.seat.ty) + 1;
    const rect = { x: x0 * TILE, y: y0 * TILE, w: (x1 - x0) * TILE, h: (y1 - y0) * TILE };
    if (covers(rect, wx, wy)) return { index: desk.index, rect };
  }
  for (const plot of layout.plots) {
    const rect = {
      x: plot.x * TILE,
      y: plot.y * TILE,
      w: (plot.w ?? PLOT_W) * TILE,
      h: (plot.h ?? PLOT_H) * TILE,
    };
    if (covers(rect, wx, wy)) return { index: plot.index, rect };
  }
  return null;
}

// A margin of grass around the town, so the overview never ends on a hard edge. The camera
// clamps to the town frame plus this much on every side (gestures.js townOverview).
export const GRASS_MARGIN = 6;
// GUL-2584: the resident name label is drawn in world px, so the overview zoom shrinks it too.
// At the smallest overview zoom (0.5) 26 px still reads as 13 screen px, over the 12 px floor.
export const NAMEPLATE_FONT_PX = 26;
const LOOK_MS = 1500; // house windows and the night shade are re-read this often
const NIGHT_ALPHA = 0.34;
const NIGHT_COLOR = 0x121a33;

// One palette per house kind (`HOUSE_KINDS` in town.js): wall, roof, trim. The town's houses
// have no generated art yet (set 1 is ground and props), so they are drawn once per kind.
const HOUSE_STYLE = {
  manor: ['#6b4b8a', '#3b2b58', '#c9a24f'],
  mystery: ['#2f3f5e', '#1d2740', '#7fd3c9'],
  ops: ['#3c4a5a', '#232c38', '#8fa3b8'],
  workshop: ['#7a5230', '#4a3320', '#e0a04a'],
  watchtower: ['#5d5d6b', '#37373f', '#a8b6c4'],
  library: ['#4a3b63', '#2b2140', '#c7b0e0'],
  writer: ['#6a4a3a', '#42291f', '#e8cf9a'],
  career: ['#3f5d55', '#263b36', '#9fe0c6'],
  atelier: ['#8a4a5d', '#552c38', '#f0c0a0'],
  sandstone: ['#b3955f', '#7d663e', '#f0dfae'],
  cottage: ['#8a6a45', '#5b4329', '#e8c48a'],
};

const AGENT_COLORS = [0x4f7cc9, 0xc94f6d, 0x4fc98a, 0xc9a24f, 0x8a4fc9, 0x4fbfc9];

// The furniture object each ambient loop sits on. A loop is drawn over the prop it belongs
// to, so a bubbling cauldron and a flickering television stay where the room put them.
const LOOP_PROP = {
  steam_pot: 'stove',
  tv_flicker: 'tv',
  paint_dots: 'easel',
  cauldron_bubbles: 'cauldron',
  monitor_glow: 'monitors',
  cat_basket_loop: 'cat_basket',
};

const layerNamed = (map, name) => {
  const layers = Array.isArray(map && map.layers) ? map.layers : [];
  return layers.find((layer) => layer && layer.name === name) || null;
};

const objectsOf = (map, name) => {
  const layer = layerNamed(map, name);
  return layer && Array.isArray(layer.objects) ? layer.objects : [];
};

const objectSize = (object, axis) => {
  const n = Number(object[axis]);
  return Number.isInteger(n) && n > 0 ? n : 1;
};

const basename = (path) => String(path || '').split('/').pop().replace(/\.png$/, '');

/** The art key of a Tiled gid in an image-collection tileset, or null. */
function tileKeyFor(map, gid) {
  if (!Number.isInteger(gid) || gid <= 0) return null;
  for (const set of map.tilesets || []) {
    if (gid < set.firstgid) continue;
    const index = gid - set.firstgid;
    const tile = Array.isArray(set.tiles) ? set.tiles[index] : null;
    const name = basename(tile && tile.image ? tile.image : set.image);
    if (name) return `interior-tile-${name}`;
  }
  return null;
}

/** A room tile (inside the interior map) as the absolute town tile it sits on. */
function homeTile(plot, tile) {
  const house = (plot && plot.house) || {};
  const x = Number.isInteger(house.x) ? house.x : 0;
  const y = Number.isInteger(house.y) ? house.y : 0;
  return { tx: x + tile.tx, ty: y + tile.ty };
}

/**
 * The floor and back wall of one interior, drawn once into a canvas texture under
 * `town-room-<kind>-<variant>`. Each interior map's tileset is an image collection, which
 * Phaser cannot lay down as a tile layer, so the tiles are blitted here instead.
 */
function roomTexture(scene, kind, variant, map) {
  const key = `town-room-${kind}-${variant}`;
  if (scene.textures.exists(key)) return key;
  const w = map.width * TILE;
  const h = map.height * TILE;
  const tex = scene.textures.createCanvas(key, w, h);
  const c = tex.context;
  c.imageSmoothingEnabled = false;
  c.fillStyle = '#1b1f2b';
  c.fillRect(0, 0, w, h);
  for (const name of ['floor', 'walls']) {
    const layer = layerNamed(map, name);
    if (!layer || !Array.isArray(layer.data)) continue;
    for (let i = 0; i < layer.data.length; i++) {
      const art = tileKeyFor(map, layer.data[i]);
      const tx = i % map.width;
      const ty = Math.floor(i / map.width);
      if (art && scene.textures.exists(art)) {
        const src = scene.textures.get(art).getSourceImage();
        c.drawImage(src, 0, 0, src.width, src.height, tx * TILE, ty * TILE, TILE, TILE);
      }
    }
  }
  tex.refresh();
  return key;
}

/** The floor/wall layer a room has already loaded, or null. */
function interiorForKind(scene, kind) {
  const cache = scene.cache && scene.cache.tilemap;
  const entry = cache && typeof cache.get === 'function' ? cache.get(`interior-${kind}`) : null;
  return tiledData(entry);
}

// FNV-1a over a tile name: the placeholder colour of an art file that is not there yet.
const hashName = (s) => {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
};

const colourOf = (name) => {
  const h = hashName(name);
  return (0x50 + (h & 0x5f)) << 16 | (0x50 + ((h >>> 8) & 0x5f)) << 8 | (0x50 + ((h >>> 16) & 0x5f));
};

/** A solid tile-sized texture under the real key, for whatever art has not landed yet. */
function placeholder(scene, key, name) {
  if (scene.textures.exists(key)) return key;
  const g = scene.make.graphics({ x: 0, y: 0 }, false);
  g.fillStyle(colourOf(name), 1).fillRect(0, 0, TILE, TILE);
  g.fillStyle(0x000000, 0.12).fillRect(0, TILE - 4, TILE, 4);
  g.generateTexture(key, TILE, TILE);
  g.destroy();
  return key;
}

// Furniture drawn where set 1 has no prop yet: one desk, and the four shared spots.
const FURNITURE = {
  desk: ['#7a5230', '#c9a24f', '#2a2f3a'],
  coffee: ['#8a5a3a', '#d8b98a', '#f0c0a0'],
  rack: ['#232c38', '#8fa3b8', '#4fe0b8'],
  bay: ['#3c2a1a', '#e0a04a', '#f0dfae'],
  books: ['#4a3b63', '#c7b0e0', '#e8cf9a'],
};

function furnitureTexture(scene, kind) {
  const key = `town-furniture-${kind}`;
  if (scene.textures.exists(key)) return key;
  const [base, top, detail] = FURNITURE[kind];
  const g = scene.make.graphics({ x: 0, y: 0 }, false);
  g.fillStyle(0x000000, 0.22).fillRect(3, TILE - 7, TILE - 6, 5);
  g.fillStyle(base, 1).fillRect(4, 12, TILE - 8, TILE - 18);
  g.fillStyle(top, 1).fillRect(4, 10, TILE - 8, 4);
  g.fillStyle(detail, 1).fillRect(8, 16, TILE - 16, 8);
  g.generateTexture(key, TILE, TILE);
  g.destroy();
  return key;
}

/** A house of `kind`, drawn once: gable roof, walls, door and dark windows. */
function houseTexture(scene, kind) {
  const key = `town-house-${kind}`;
  if (scene.textures.exists(key)) return key;
  const w = (PLOT_W - 2) * TILE;
  const h = (PLOT_H - 2) * TILE;
  const [wall, roof, trim] = HOUSE_STYLE[kind] || HOUSE_STYLE.cottage;
  const tex = scene.textures.createCanvas(key, w, h);
  const c = tex.context;
  c.imageSmoothingEnabled = false;
  const eaveY = Math.round(h * 0.46);
  const ridgeY = Math.round(h * 0.12);
  const inset = Math.round(TILE * 0.6);
  const baseY = h - Math.round(TILE * 0.4);

  // the shadow the house throws on its lot, then the walls
  c.fillStyle = 'rgba(10, 14, 28, 0.35)';
  c.fillRect(inset + 6, baseY, w - inset * 2 + 4, 8);
  c.fillStyle = wall;
  c.fillRect(inset, eaveY, w - inset * 2, baseY - eaveY);
  c.fillStyle = 'rgba(0, 0, 0, 0.18)';
  c.fillRect(inset, baseY - Math.round(TILE * 0.35), w - inset * 2, Math.round(TILE * 0.35));

  // the gable roof, with its ridge line and the trim under the eaves
  c.fillStyle = roof;
  c.beginPath();
  c.moveTo(inset - 4, eaveY);
  c.lineTo(w >> 1, ridgeY);
  c.lineTo(w - inset + 4, eaveY);
  c.closePath();
  c.fill();
  c.fillStyle = 'rgba(255, 255, 255, 0.14)';
  c.fillRect(w >> 1, ridgeY + 4, Math.round(TILE * 0.5), eaveY - ridgeY - 8);
  c.fillStyle = trim;
  c.fillRect(inset - 4, eaveY, w - (inset - 4) * 2, 4);

  // a chimney on the kinds that have a workshop or a fire inside
  if (['manor', 'cottage', 'workshop', 'writer', 'sandstone'].includes(kind)) {
    const cx = Math.round(w * 0.72);
    c.fillStyle = '#5b4329';
    c.fillRect(cx, ridgeY + 6, Math.round(TILE * 0.5), Math.round(TILE * 0.9));
    c.fillStyle = trim;
    c.fillRect(cx - 2, ridgeY + 4, Math.round(TILE * 0.5) + 4, 4);
  }

  // door, two windows (left dark: the lit overlay is a separate sprite)
  const doorW = Math.round(TILE * 0.85);
  const doorH = Math.round(TILE * 1.1);
  const doorX = (w - doorW) >> 1;
  c.fillStyle = trim;
  c.fillRect(doorX - 2, baseY - doorH - 2, doorW + 4, doorH + 2);
  c.fillStyle = '#2a1f18';
  c.fillRect(doorX, baseY - doorH, doorW, doorH);
  c.fillStyle = trim;
  c.fillRect(doorX + 3, baseY - doorH + 3, doorW - 6, 3);

  for (const wx of [inset + Math.round(TILE * 0.5), w - inset - Math.round(TILE * 1.5)]) {
    c.fillStyle = trim;
    c.fillRect(wx - 2, eaveY + 12, TILE + 4, TILE - 4);
    c.fillStyle = '#23304a';
    c.fillRect(wx, eaveY + 14, TILE, TILE - 8);
    c.fillStyle = 'rgba(120, 160, 220, 0.25)';
    c.fillRect(wx, eaveY + 14, TILE >> 1, TILE - 8);
  }

  tex.refresh();
  return key;
}

/**
 * Depth bands inside a room, relative to the bottom edge of its plot. The floor goes in the
 * first band, then the things that lie flat on it (rugs), then anything that stands up
 * (drawn at its own y + 1), then the character. The window light is not in here: it stays on
 * the house front, above the house picture (GUL-2562), never inside the room.
 */
const ROOM_FLOOR_BAND = 400;
const ROOM_RUG_BAND = 390;
const houseDepthOf = (plot) => (plot.y + plot.h) * TILE;

/** Where a resident's window light sits on its house, in world px. */
const windowSpot = (plot, side) => {
  const w = (PLOT_W - 2) * TILE;
  const h = (PLOT_H - 2) * TILE;
  const inset = Math.round(TILE * 0.6);
  const x = plot.house.x * TILE + (side === 'left' ? inset + Math.round(TILE * 0.5) : w - inset - Math.round(TILE * 1.5));
  const y = plot.house.y * TILE + Math.round(h * 0.46) + 14;
  return { x, y, w: TILE, h: TILE - 8 };
};

/**
 * The town the page draws by default: `new Town(scene, { season })`, then one `addOffice`
 * per agent, exactly like the Building it replaces.
 */
export class Town {
  constructor(scene, { season = 'winter', margin = GRASS_MARGIN } = {}) {
    this.scene = scene;
    this.season = season;
    this.margin = margin;
    this.offices = new Map(); // agentId -> resident (what main.js, the rig and the roster use)
    this.agents = []; // agent ids, in plot order
    this.layout = layoutTown([]);
    this.grid = buildTownGrid(this.layout);
    this.ground = null;
    this.shell = []; // ground, fences, houses and props, cleared and redrawn on a rebuild
    this.houses = new Map(); // plot index -> roof sprite, faded by roofAlpha()
    this.rooms = new Map(); // plot index -> the room images (floor, furniture) hidden with it
    this.looks = []; // one window overlay per resident
    this.idleSince = new Map();
    this.shade = scene.add.rectangle(0, 0, 1, 1, NIGHT_COLOR, 1).setOrigin(0, 0).setDepth(200000);
    this.draw();
    scene.events.on('update', () => {
      this.updateShade();
      this.updateLabels();
    });
    scene.time.addEvent({ delay: LOOK_MS, loop: true, callback: () => this.updateLooks() });
    this.updateShade();
  }

  // the whole town in world px
  get bounds() {
    return new Phaser.Geom.Rectangle(0, 0, this.layout.width * TILE, this.layout.height * TILE);
  }

  // the plots, the cowork and the roads, without the grass: what the overview frames
  get frame() {
    const f = townFrame(this.layout);
    return new Phaser.Geom.Rectangle(f.x, f.y, f.w, f.h);
  }

  /** GUL-2584: the world-px point the overview centres on — the cowork's centre. */
  get overviewFocus() {
    const c = this.layout.cowork;
    return { x: (c.x + c.w / 2) * TILE, y: (c.y + c.h / 2) * TILE };
  }

  /** GUL-2584: one house picture's width in world px — what keeps a house readable on screen. */
  get houseWidth() {
    const plot = this.layout.plots[0];
    return plot ? plot.house.w * TILE : (PLOT_W - 2) * TILE;
  }

  // everything worth scrolling to: the town plus its grass margin and a roof-height of sky
  get worldBounds() {
    const b = this.bounds;
    const m = this.margin * TILE;
    return new Phaser.Geom.Rectangle(-m, -m, b.width + m * 2, b.height + m * 2);
  }

  get night() {
    return isNight(new Date());
  }

  /** The resident a click at a world point belongs to (GUL-2405): its plot or its desk. */
  officeAt(wx, wy) {
    const hit = townHit(this.layout, wx, wy);
    return hit ? this.offices.get(this.agents[hit.index]) || null : null;
  }

  addOffice(agentId, { arrive = true } = {}) {
    if (this.offices.has(agentId)) return this.offices.get(agentId);
    const index = this.agents.length;
    this.agents.push(agentId);
    // a plot and a desk never move once they exist and the cowork is fixed, so a redraw is
    // the whole rebuild: the residents already here keep the zones they had. The room is the
    // agent's house kind, so the plot is drawn as the house the registry named.
    this.layout = layoutTown(townAgentsFor(this.agents));
    this.grid = buildTownGrid(this.layout);
    for (const resident of this.offices.values()) resident.rebind(this.layout, this.grid);
    this.draw();
    const resident = this.makeResident(agentId, index, arrive);
    this.offices.set(agentId, resident);
    this.scene.events.emit('building-grew', resident);
    return resident;
  }

  /** One agent as a walking resident: its house, its zones and its character. */
  makeResident(agentId, index, arrive) {
    const scene = this.scene;
    const plot = this.layout.plots[index];
    const layout = this.layout;
    const self = this;

    // A resident walks on the town grid with its own room opened up: houseGrid() leaves the
    // roads and every other house as they are, and makes this room's floor and door walkable.
    const roomGrid = (nextLayout, townGrid) => {
      const nextPlot = nextLayout.plots[index];
      const interior = self.layoutInterior(agentId, nextPlot.kind);
      return interior ? houseGrid(townGrid, nextPlot, interior) : townGrid;
    };
    const roomZones = (nextLayout) => {
      const zones = townZones(nextLayout, index);
      const interior = self.layoutInterior(agentId, nextLayout.plots[index].kind);
      if (interior) {
        const target = homeTarget(agentId, nextLayout.plots[index].kind, Date.now(), interior);
        // homeTarget answers in room tiles; a zone is an absolute town tile
        if (target.tile) zones.rest = homeTile(nextLayout.plots[index], target.tile);
      }
      return zones;
    };

    const homeGrid = roomGrid(layout, this.grid);
    const nav = {
      scene,
      zones: roomZones(layout),
      grid: homeGrid,
      tileToWorld: (tx, ty) => ({ x: tx * TILE + TILE / 2, y: ty * TILE + TILE / 2 }),
      path: (from, to) => townPath(nav.grid, from, to),
      // helpers.js walks its bots in room-local tiles; the town's zones are already absolute
      ox: 0,
      oy: 0,
      originX: 0,
      widthTiles: layout.width,
      blocked: homeGrid.blocked,
    };
    nav.nav = nav;
    const resident = {
      agentId,
      slot: index,
      roomType: plot.kind,
      scene,
      plot,
      zones: nav.zones,
      nav,
      ox: 0,
      oy: 0,
      originX: 0,
      widthTiles: layout.width,
      blocked: homeGrid.blocked,
      tide: { tx: plot.door.tx, ty: plot.door.ty },
      get heightTiles() {
        return this.layout ? this.layout.height : homeGrid.height;
      },
      lightsOn: true,
      layout,
      // lights out while the agent sleeps: the window goes dark and the Zzz goes up
      setLights(on) {
        if (on === this.lightsOn) return;
        this.lightsOn = on;
        if (!on) {
          this.look = 'asleep';
          this.window.setAlpha(windowAlpha('asleep', self.houseAlphaOf(plot.index)));
          this.window.setFillStyle(0x33507a, 1);
        }
        if (this.character) this.character.zzz.setVisible(!on);
      },
      rebind(nextLayout, nextGrid) {
        this.layout = nextLayout;
        this.grid = roomGrid(nextLayout, nextGrid);
        this.zones = roomZones(nextLayout) || this.zones;
        nav.grid = this.grid;
        nav.zones = this.zones;
        this.blocked = this.grid.blocked;
        nav.blocked = this.grid.blocked;
      },
      loopSprites: new Map(),
    };
    resident.tileToWorld = nav.tileToWorld;
    resident.bounds = new Phaser.Geom.Rectangle(
      plot.x * TILE, plot.y * TILE, PLOT_W * TILE, PLOT_H * TILE,
    );
    const sheet = scene.textures.exists('sheet-office-01')
      ? 'sheet-office-01'
      : ensureCharacterSheet(scene, `ph-sheet-${agentId}`, AGENT_COLORS[index % AGENT_COLORS.length]);
    const start = arrive ? resident.zones.entry : resident.zones.work;
    resident.character = new AgentCharacter(nav, { agentId, sheetKey: sheet, start });
    resident.helpers = new Helpers(resident);

    // the window light: a sign on the house front, above the house picture, never in the room
    const spot = windowSpot(plot, 'right');
    resident.window = scene.add.rectangle(spot.x, spot.y, spot.w, spot.h, 0xffd27a, 1).setOrigin(0, 0)
      .setDepth(houseDepthOf(plot) + 1).setAlpha(0);
    // the label rides the character (updateLabels), it is not pinned to the door tile
    resident.nameplate = scene.add.text(0, 0, agentId, {
      fontFamily: 'monospace', fontSize: `${NAMEPLATE_FONT_PX}px`, color: COLORS.label,
      stroke: COLORS.labelShadow, strokeThickness: 3,
    }).setOrigin(0.5, 0).setDepth(100000);
    resident.look = 'away';
    this.looks.push(resident);
    this.placeLabel(resident);
    this.idleSince.set(agentId, Date.now());
    this.updateLook(resident, Date.now());
    this.syncLoops(resident);
    return resident;
  }

  setLights(agentId, on) {
    const resident = this.offices.get(agentId);
    if (resident) resident.setLights(on);
  }

  /** The interior map of a house kind, loaded by main.js as `interior-<kind>`. */
  interiorFor(kind) {
    return interiorForKind(this.scene, kind);
  }

  /** This agent's stable layout of a house kind, or null until the map is loaded. */
  layoutInterior(agentId, kind) {
    const raw = this.interiorFor(kind);
    return raw ? interiorVariant(raw, layoutVariant(agentId, kind, VARIANTS)) : null;
  }

  /**
   * GUL-2338: what the agent is doing at home right now and where in its own room — the
   * layout variant is stable per agent, homeTarget follows homeActivity, and loopsFor names
   * the ambient loops the room plays. Null until main.js has loaded the interior map.
   */
  homeAt(resident, now) {
    const interior = this.layoutInterior(resident.agentId, resident.roomType);
    if (!interior) return null;
    const target = homeTarget(resident.agentId, resident.roomType, now, interior);
    return { interior, target, loops: loopsFor(interior, target) };
  }

  /** How a house looks from outside, re-read from the character's own state. */
  updateLook(resident, now) {
    const st = (resident.character.walking && resident.character.target) || resident.character.state || {};
    const moving = resident.character.walking || resident.character.seated;
    const last = this.idleSince.get(resident.agentId) ?? now;
    if (moving || st.zone !== 'rest') this.idleSince.set(resident.agentId, now);
    const idleMs = now - (this.idleSince.get(resident.agentId) ?? now);
    const look = houseLook(st, { instant: new Date(now), idleMs });
    const home = this.homeAt(resident, now);
    const loops = home ? home.loops : [];
    resident.home = home;
    resident.loops = loops;
    if (home && home.target.tile) {
      // the rest zone is the tile homeActivity() picked, inside the room rather than the door,
      // in absolute town tiles like every other zone
      resident.zones.rest = homeTile(resident.plot, home.target.tile);
      resident.nav.zones = resident.zones;
    }
    const changed = look !== resident.look;
    resident.look = look;
    // the window light never moves into the room: it keeps its spot on the house front, and
    // only its colour follows the look — blue while the tv flickers, warm otherwise, dark for
    // every look that is not home. Its alpha belongs to the house (windowAlpha).
    const spot = windowSpot(resident.plot, 'right');
    resident.window.setPosition(spot.x, spot.y);
    resident.window.setFillStyle(
      look === 'home' && loops.includes('tv_flicker') ? 0x9fd0ff : look === 'home' ? 0xffd27a : 0x33507a,
      1,
    );
    resident.window.setAlpha(windowAlpha(look, this.houseAlphaOf(resident.plot.index)));
    if (changed) resident.character.zzz.setVisible(look === 'asleep');
    return look;
  }

  /** Keep one resident's name label under its feet, wherever it stands. */
  placeLabel(resident) {
    const sprite = resident.character && resident.character.sprite;
    if (!sprite || !resident.nameplate) return;
    resident.nameplate.setPosition(Math.round(sprite.x), Math.round(sprite.y) + 2);
  }

  /** Every label follows its character: they move every frame, the labels follow every frame. */
  updateLabels() {
    for (const resident of this.offices.values()) this.placeLabel(resident);
  }

  updateLooks() {
    const now = Date.now();
    for (const resident of this.looks) {
      this.updateLook(resident, now);
      this.syncLoops(resident);
    }
  }

  /**
   * Draw one sprite per ambient loop the resident's current room plays, over the prop the
   * loop belongs to. The loop frames are separate published images, so the sprite swaps its
   * texture on a timer rather than using a spritesheet animation.
   */
  syncLoops(resident) {
    if (!resident || !resident.plot) return;
    const want = new Set(Array.isArray(resident.loops) ? resident.loops : []);
    const sprites = resident.loopSprites || (resident.loopSprites = new Map());
    for (const [name, sprite] of sprites) {
      if (want.has(name)) continue;
      if (sprite.loopTimer) sprite.loopTimer.remove(false);
      sprite.destroy();
      sprites.delete(name);
    }
    const interior = resident.home && resident.home.interior;
    if (!interior) return;
    const scene = this.scene;
    const plot = resident.plot;
    for (const name of want) {
      if (sprites.has(name)) continue;
      const prop = objectsOf(interior, 'furniture').find((o) => o.name === LOOP_PROP[name]);
      if (!prop) continue;
      const frames = [0, 1, 2]
        .map((i) => `interior-prop-${name}_${i}`)
        .filter((key) => scene.textures.exists(key));
      if (!frames.length) continue;
      const tx = Number(prop.tx);
      const ty = Number(prop.ty);
      const w = objectSize(prop, 'w');
      const h = objectSize(prop, 'h');
      if (!Number.isInteger(tx) || !Number.isInteger(ty)) continue;
      const x = (plot.house.x + tx) * TILE;
      const y = (plot.house.y + ty + h) * TILE;
      const sprite = scene.add.image(x, y, frames[0]).setOrigin(0, 1)
        .setDepth((plot.house.y + ty + h) * TILE + 1);
      if (frames.length > 1) {
        let frame = 0;
        sprite.loopTimer = scene.time.addEvent({
          delay: 260,
          loop: true,
          callback: () => {
            frame = (frame + 1) % frames.length;
            sprite.setTexture(frames[frame]);
          },
        });
      }
      this.shell.push(sprite);
      sprites.set(name, sprite);
      // the loop is a sprite, not part of the room texture: the prop stays under it
      if (w < 1 || h < 1) {
        sprite.alwaysHidden = true;
        sprite.setVisible(false);
      }
    }
  }

  updateShade() {
    const b = this.bounds;
    const night = this.night;
    this.shade.setPosition(b.x, b.y).setSize(b.width, b.height);
    this.shade.setAlpha(night ? NIGHT_ALPHA : 0);
    this.updateRoofs();
  }

  /**
   * This plot's house alpha right now: the roof sprite is the record (1 closed, 0 open, and
   * anything between while it fades). The window light and the room follow it.
   */
  houseAlphaOf(index) {
    const roof = this.houses && this.houses.get(index);
    return roof ? roof.alpha : 1;
  }

  /**
   * GUL-2338: the roof is solid from outside and gone while the room is focused or the
   * camera is at the interior zoom (INTERIOR_ZOOM in interiors.js), so the room shows through.
   * GUL-2562: a closed house hides its room — the floor and every furniture image of that plot
   * are visible only while its roof is open — and the window light on the house front takes
   * its alpha from the same number.
   */
  updateRoofs() {
    if (!this.houses || !this.houses.size) return;
    const cam = this.scene.cameras && this.scene.cameras.main;
    const rig = this.scene.rig;
    const focused = rig && rig.mode === 'focus' && rig.focused ? rig.focused : null;
    const zoom = cam ? cam.zoom : 1;
    const alphas = houseAlphas({
      count: this.houses.size,
      focusedIndex: focused && focused.plot ? focused.plot.index : null,
      zoom,
    });
    for (const [index, roof] of this.houses) {
      const alpha = alphas[index] ?? 1;
      roof.setAlpha(alpha);
      const room = this.rooms && this.rooms.get(index);
      if (room) for (const img of room) img.setVisible(roomVisible(alpha));
      const resident = this.residentOnPlot(index);
      if (resident) {
        const open = roomVisible(alpha);
        resident.window.setAlpha(windowAlpha(resident.look, alpha));
        // the ambient loop overlays (steam, tv flicker, ...) are interior-prop-* images too:
        // they belong to the room and are hidden with it
        if (resident.loopSprites) {
          for (const sprite of resident.loopSprites.values()) {
            if (!sprite.alwaysHidden) sprite.setVisible(open);
          }
        }
      }
    }
  }

  /** The resident whose house sits on this plot index, if one has joined yet. */
  residentOnPlot(index) {
    for (const resident of this.offices.values()) {
      if (resident.plot && resident.plot.index === index) return resident;
    }
    return null;
  }

  // ---- painting ----------------------------------------------------------------------

  clear() {
    for (const obj of this.shell) {
      if (obj.loopTimer) obj.loopTimer.remove(false);
      obj.destroy();
    }
    this.shell = [];
    this.houses.clear();
    if (this.rooms) this.rooms.clear();
    for (const resident of this.offices.values()) {
      if (resident.loopSprites) resident.loopSprites.clear();
    }
    for (const key of [this.ground, 'town-edge']) {
      if (key && this.scene.textures.exists(key)) this.scene.textures.remove(key);
    }
    this.ground = null;
  }

  /** Ground, houses, desks, shared spots and decor — everything that follows from the layout. */
  draw() {
    this.clear();
    this.drawGround();
    this.drawCowork();
    this.drawDecor();
    this.drawRooms();
    this.drawHouses();
    this.drawFences();
    for (const resident of this.offices.values()) this.syncLoops(resident);
  }

  /**
   * The room behind every house: its floor and back wall under the roof sprite, then each
   * furniture prop anchored at the bottom of its footprint so the character sorts against it.
   * The images are kept per plot index in `this.rooms`, so updateRoofs() can hide them all
   * while the house is closed (GUL-2562).
   */
  drawRooms() {
    const scene = this.scene;
    if (!this.rooms) this.rooms = new Map();
    for (const plot of this.layout.plots) {
      const agentId = this.agents[plot.index];
      const interior = this.layoutInterior(agentId, plot.kind);
      if (!interior) continue;
      const variant = layoutVariant(agentId, plot.kind, VARIANTS);
      const houseDepth = houseDepthOf(plot);
      const room = roomTexture(scene, plot.kind, variant, interior);
      const images = [];
      const floor = scene.add.image(plot.house.x * TILE, plot.house.y * TILE, room)
        .setOrigin(0, 0).setDepth(houseDepth - ROOM_FLOOR_BAND);
      this.shell.push(floor);
      images.push(floor);
      for (const prop of objectsOf(interior, 'furniture')) {
        const key = `interior-prop-${prop.name}`;
        if (!scene.textures.exists(key)) continue;
        const tx = Number(prop.tx);
        const ty = Number(prop.ty);
        if (!Number.isInteger(tx) || !Number.isInteger(ty)) continue;
        const y = (plot.house.y + ty + objectSize(prop, 'h')) * TILE;
        // a rug lies on the floor: it goes in the floor band, under the character and under
        // everything that stands up, so it never sorts against them
        const depth = isFloorProp(prop.name) ? houseDepth - ROOM_RUG_BAND : y + 1;
        const img = scene.add.image((plot.house.x + tx) * TILE, y, key)
          .setOrigin(0, 1).setDepth(depth);
        this.shell.push(img);
        images.push(img);
      }
      this.rooms.set(plot.index, images);
    }
  }

  drawGround() {
    const scene = this.scene;
    const { width, height } = this.layout;
    const key = 'town-ground';
    if (scene.textures.exists(key)) scene.textures.remove(key);
    const tex = scene.textures.createCanvas(key, width * TILE, height * TILE);
    const c = tex.context;
    c.imageSmoothingEnabled = false;
    for (let ty = 0; ty < height; ty++) {
      for (let tx = 0; tx < width; tx++) {
        const name = groundTileAt(this.layout, tx, ty);
        const src = scene.textures.get(placeholder(scene, townTileKey(name), name)).getSourceImage();
        c.drawImage(src, 0, 0, src.width, src.height, tx * TILE, ty * TILE, TILE, TILE);
      }
    }
    tex.refresh();
    this.ground = key;
    const img = scene.add.image(0, 0, key).setOrigin(0, 0).setDepth(-5000);
    this.shell.push(img);
    // grass well past the town's edge, so the overview never ends on the map's last tile
    const grass = ['grass_a', 'grass_b', 'grass_c']
      .map((name) => scene.textures.get(placeholder(scene, townTileKey(name), name)).getSourceImage());
    const m = this.margin * TILE;
    const edge = scene.textures.createCanvas('town-edge', width * TILE + m * 2, height * TILE + m * 2);
    const e = edge.context;
    e.imageSmoothingEnabled = false;
    for (let y = 0; y < edge.height; y += TILE) {
      for (let x = 0; x < edge.width; x += TILE) {
        const src = grass[hashName(`${x},${y}`) % grass.length];
        e.drawImage(src, 0, 0, src.width, src.height, x, y, TILE, TILE);
      }
    }
    edge.refresh();
    this.shell.unshift(scene.add.image(-m, -m, 'town-edge').setOrigin(0, 0).setDepth(-5001));
  }

  drawHouses() {
    const scene = this.scene;
    for (const plot of this.layout.plots) {
      const img = scene.add.image(plot.house.x * TILE, plot.house.y * TILE, houseTexture(scene, plot.kind))
        .setOrigin(0, 0)
        .setDepth((plot.y + plot.h) * TILE);
      this.shell.push(img);
      this.houses.set(plot.index, img);
    }
    this.updateRoofs();
  }

  // the lantern-lit plank fence around every lot, with its gate on the plot's door
  drawFences() {
    const scene = this.scene;
    for (const plot of this.layout.plots) {
      const tile = (name, tx, ty, depth) => {
        const img = scene.add.image(tx * TILE, ty * TILE, placeholder(scene, townTileKey(name), name))
          .setOrigin(0, 0).setDepth(depth);
        this.shell.push(img);
      };
      const base = (plot.y + plot.h) * TILE - 2;
      const top = plot.y;
      const bottom = plot.y + plot.h - 1;
      const left = plot.x;
      const right = plot.x + plot.w - 1;
      for (let x = left + 1; x < right; x++) {
        tile('fence_h', x, top, base);
        tile('fence_h', x, bottom, base);
      }
      for (let y = top + 1; y < bottom; y++) {
        tile('fence_v', left, y, base);
        tile('fence_v', right, y, base);
      }
      for (const [x, y] of [[left, top], [right, top], [left, bottom], [right, bottom]]) tile('fence_post', x, y, base);
      const door = plot.door;
      tile('fence_gate', door.tx, door.ty, base + 1);
    }
  }

  // the cowork: desks with a seat under each, and the four shared spots town-life.js names
  drawCowork() {
    const scene = this.scene;
    const desk = furnitureTexture(scene, 'desk');
    for (const d of this.layout.desks) {
      const img = scene.add.image(d.tx * TILE, d.ty * TILE, desk).setOrigin(0, 0)
        .setDepth((d.ty + 1) * TILE);
      this.shell.push(img);
    }
    const spots = [
      ['coffee', { tx: 8, ty: 1 }, 2],
      ['rack', { tx: 12, ty: 1 }, 2],
      ['bay', { tx: 8, ty: 7 }, 2],
      ['books', { tx: 12, ty: 7 }, 2],
    ];
    for (const [kind, at, size] of spots) {
      const key = furnitureTexture(scene, kind);
      for (let dy = 0; dy < size; dy++) {
        for (let dx = 0; dx < size; dx++) {
          const tx = this.layout.cowork.x + at.tx + dx;
          const ty = this.layout.cowork.y + at.ty + dy;
          this.shell.push(scene.add.image(tx * TILE, ty * TILE, key).setOrigin(0, 0).setDepth((ty + 1) * TILE - 1));
        }
      }
    }
  }

  drawDecor() {
    const scene = this.scene;
    for (const item of townDecor(this.layout)) {
      const key = placeholder(scene, townPropKey(item.name), item.name);
      const img = scene.add.image(item.tx * TILE + TILE / 2, item.ty * TILE + TILE, key)
        .setOrigin(0.5, 1)
        .setDepth((item.ty + 1) * TILE);
      this.shell.push(img);
    }
  }

  destroy() {
    this.clear();
    for (const resident of this.looks) {
      resident.window.destroy();
      resident.nameplate.destroy();
    }
    this.looks = [];
    this.shade.destroy();
  }
}
