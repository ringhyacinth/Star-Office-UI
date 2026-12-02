#!/usr/bin/env python3
"""Closed house check (GUL-2562 AC-3): does a closed house hide its room in a browser?

GUL-2540 ruled that the window light stays outside the house; the build kept moving it into the
room. The house picture's gable is also transparent on both sides of its slant, so the back row
of the room showed above every closed roof. Neither is visible to a pure Node test, so this
starts the real backend and opens the real `/v3/` page in a headed Chromium. Playwright is not a
project dependency and CI has no display, so `scripts/check.sh` never runs this; the check is:

    PLAYWRIGHT_BROWSERS_PATH=~/Library/Caches/ms-playwright \\
        uv run --with playwright python scripts/v3/closed_house_check.py

Steps (the numbers are the ones the spec uses):

  1. overview: every house picture has alpha 1 and no room image is visible
  2. overview pixels: under 2 % of each plot's strip above the eaves is room art (interior
     colours the town tiles do not hold), the house's own gable and chimney excluded
  3. open house: click agent-0's house, zoom to 2, wait for it on its home tile; alpha 0 and its
     room images visible
  4. no window light in the room: it sits at `windowSpot(plot, 'right')` (+-1 px) with alpha 0,
     sampled every 200 ms for 5 s
  5. close it again: Escape, then within 3 s alpha 1, room images hidden, window light alpha > 0
  6. every screenshot path printed, then `CLOSED-HOUSE: PASS`; a failure prints
     `CLOSED-HOUSE: FAIL <step> <what it saw>` and exits 1

Nothing writes to the repo tree: the database, screenshots and backend log live in a temporary
directory that is printed.
"""

from __future__ import annotations

import glob
import os
import sys
import tempfile
import time

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from interior_browser_check import (  # noqa: E402 - same directory, shared browser plumbing
    AGENTS,
    NOON,
    REPO,
    SCENE,
    TILE,
    VIEW,
    Failure,
    chromium_executable,
    clip_of,
    house_rect,
    near,
    settle,
    start_backend,
    wait_for,
)
from interior_look_check import colours, crop  # noqa: E402 - same plumbed crop/palette helpers

HERO = AGENTS[0]
HOME_WALK_S = 30
SAMPLE_MS = 200
SAMPLES_S = 5
CLOSE_S = 3
# fewer than 2 % of the strip above the eaves may be room art
MAX_ROOM_SHARE = 0.02
# the same tolerance the other browser checks use, +-8 per channel
READ_VIEW = """
() => {
  const cam = %s.cameras.main;
  return { x: cam.worldView.x, y: cam.worldView.y, zoom: cam.zoom,
           width: cam.worldView.width, height: cam.worldView.height };
}
""" % SCENE

READ_CLOSED = """
() => {
  const scene = %s;
  const town = scene.building;
  const out = { zoom: scene.cameras.main.zoom, houses: {}, rooms: {}, residents: {}, strays: [] };
  for (const [index, roof] of town.houses) {
    out.houses[index] = { alpha: roof.alpha, visible: roof.visible };
  }
  for (const [index, images] of (town.rooms || new Map())) {
    out.rooms[index] = images.map((img) => ({
      key: img.texture && img.texture.key,
      visible: img.visible,
      alpha: img.alpha,
    }));
  }
  // a room floor texture drawn outside the bookkeeping must still be hidden; the loop
  // overlays sit behind the house picture like the props they play over
  for (const obj of town.shell) {
    const key = obj && obj.texture && obj.texture.key;
    if (typeof key !== 'string' || !key.startsWith('town-room-')) continue;
    if (obj.visible && obj.alpha > 0) out.strays.push(key);
  }
  for (const [agentId, r] of town.offices) {
    const win = r.window;
    out.residents[agentId] = {
      index: r.plot ? r.plot.index : null,
      kind: r.roomType,
      look: r.look,
      house: r.plot ? { tx: r.plot.house.x, ty: r.plot.house.y, w: r.plot.house.w, h: r.plot.house.h } : null,
      tile: r.character ? { tx: r.character.tile.x, ty: r.character.tile.y } : null,
      // Town.homeAt() answers { interior, target, loops }; target.tile is a room tile, and
      // town-view's homeTile() lifts it onto the town by the house origin
      target: r.home && r.home.target && r.home.target.tile
        ? { tx: r.plot.house.x + r.home.target.tile.tx, ty: r.plot.house.y + r.home.target.tile.ty } : null,
      anim: r.character && r.character.sprite.anims.currentAnim
        ? r.character.sprite.anims.currentAnim.key : null,
      window: win ? {
        x: win.x, y: win.y, w: win.width, h: win.height,
        alpha: win.alpha, depth: win.depth, fill: win.fillColor,
      } : null,
    };
  }
  return out;
}
""" % SCENE

# the town-view.js `windowSpot(plot, 'right')`: a sign on the house front, never in the room
PLOT_W_TILES = 12
PLOT_H_TILES = 10
HOUSE_W_TILES = PLOT_W_TILES - 2
HOUSE_H_TILES = PLOT_H_TILES - 2
INSET = int(TILE * 0.6 + 0.5)
CHIMNEY_KINDS = ('manor', 'cottage', 'workshop', 'writer', 'sandstone')


def round_half_up(value: float) -> int:
    return int(value + 0.5)


def window_spot(house: dict) -> dict:
    w = HOUSE_W_TILES * TILE
    h = HOUSE_H_TILES * TILE
    return {
        'x': house['tx'] * TILE + (w - INSET - round_half_up(TILE * 1.5)),
        'y': house['ty'] * TILE + round_half_up(h * 0.46) + 14,
        'w': TILE,
        'h': TILE - 8,
    }


def room_palette() -> set[tuple[int, int, int]]:
    """Every colour the room art holds that the town's own tiles do not: a colour the town
    also uses (grass, roads, fences) cannot tell a leaking room from the town behind it.
    """
    town = set()
    for path in sorted(glob.glob(os.path.join(REPO, 'frontend/v3/assets/town/tiles/*.png'))):
        with Image.open(path) as img:
            town.update((r, g, b) for r, g, b, a in img.convert('RGBA').getdata() if a > 200)
    if not town:
        raise Failure('2 the published town tiles hold no opaque pixels')
    room = set()
    for path in sorted(glob.glob(os.path.join(REPO, 'frontend/v3/assets/town/interior/**/*.png'),
                                recursive=True)):
        with Image.open(path) as img:
            room.update((r, g, b) for r, g, b, a in img.convert('RGBA').getdata() if a > 200)
    if not room:
        raise Failure('2 the published interior art holds no opaque pixels')
    return room - town


def strip_of(house: dict) -> dict:
    """The world-px strip from the top of the house picture down to its eave row."""
    return {
        'x': house['tx'] * TILE,
        'y': house['ty'] * TILE,
        'w': house['w'] * TILE,
        'h': round_half_up(house['h'] * TILE * 0.46),
    }


def house_mask_holds(house: dict, kind: str, rx: float, ry: float) -> bool:
    """True when (rx, ry), px from the house picture's top-left, is drawn by the house itself:
    above the eave row only its gable triangle and, on some kinds, its chimney, and those
    pixels say nothing about the room.
    """
    w = house['w'] * TILE
    h = house['h'] * TILE
    eave_y = round_half_up(h * 0.46)
    ridge_y = round_half_up(h * 0.12)
    if ridge_y <= ry <= eave_y:
        t = (ry - ridge_y) / max(1, eave_y - ridge_y)
        left = w / 2 + (INSET - 4 - w / 2) * t
        right = w / 2 + (w - INSET + 4 - w / 2) * t
        if left - 1 <= rx <= right + 1:
            return True
    if kind in CHIMNEY_KINDS:
        cx = round_half_up(w * 0.72)
        cy = ridge_y + 6
        if cx - 2 <= rx <= cx + round_half_up(TILE * 0.5) + 2 \
                and cy - 2 <= ry <= cy + round_half_up(TILE * 0.9) + 2:
            return True
    return False


def room_share(img: Image.Image, house: dict, kind: str, zoom: float, palette) -> float:
    """Fraction of the strip's pixels that are room art rather than the town behind it."""
    total = 0
    hits = 0
    pixels = img.load()
    for py in range(img.height):
        for px in range(img.width):
            rx = px / zoom
            ry = py / zoom
            if house_mask_holds(house, kind, rx, ry):
                continue
            total += 1
            if near(pixels[px, py], palette):
                hits += 1
    if not total:
        raise Failure('2 the strip above the eaves holds no readable pixels')
    return hits / total


def state(page) -> dict:
    data = page.evaluate(READ_CLOSED)
    if not data:
        raise Failure('1 the page has no town yet')
    return data


def hero_window(page) -> dict:
    data = state(page)
    resident = data['residents'].get(HERO)
    if not resident or not resident['window']:
        raise Failure(f'4 the resident {HERO} has no window light')
    return resident


def run(workdir: str, headless: bool) -> None:
    shots: list[str] = []

    def shot(page, path: str) -> str:
        full = os.path.join(workdir, path)
        page.screenshot(path=full)
        shots.append(full)
        return full

    backend, port, log = start_backend(workdir)
    base = f'http://127.0.0.1:{port}'
    try:
        wait_for(f'{base}/v3/')
        url = f'{base}/v3/?agents={",".join(AGENTS)}&season=summer'
        print(f'backend on {base}, page {url}')

        executable = chromium_executable()
        print(f'chromium: {executable}')
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=executable,
                headless=headless,
                args=[
                    '--disable-background-timer-throttling',
                    '--disable-backgrounding-occluded-windows',
                    '--disable-renderer-backgrounding',
                    '--autoplay-policy=no-user-gesture-required',
                ],
            )
            page = browser.new_page(viewport=VIEW)
            errors: list[str] = []
            page.on('pageerror', lambda err: errors.append(str(err)))
            page.on('console', lambda msg: errors.append(f'console.{msg.type}: {msg.text}')
                    if msg.type == 'error' else None)
            try:
                page.clock.install(time=NOON)
                page.goto(url)
                page.wait_for_function(
                    '() => window.__lodge && window.__lodge.scene && window.__lodge.scene.building'
                    ' && window.__lodge.scene.building.offices && window.__lodge.scene.building.offices.size >= %d'
                    ' && window.__lodge.scene.building.offices.values().next().value.home !== undefined'
                    % len(AGENTS),
                    timeout=60_000,
                )
                page.wait_for_timeout(1500)

                # ---- step 1: overview, every house closed --------------------------
                data = state(page)
                if len(data['residents']) != len(AGENTS):
                    raise Failure(
                        f'1 the page has {len(data["residents"])} residents, expected {len(AGENTS)}')
                if data['zoom'] >= 2:
                    raise Failure(f'1 the page starts at zoom {data["zoom"]}: the overview never '
                                  'shows a closed house')
                closed = {index: info for index, info in data['houses'].items() if info['alpha'] != 1}
                if closed:
                    raise Failure(f'1 these houses are not closed in the overview: {sorted(closed)}')
                if data['strays']:
                    raise Failure(
                        f'1 these room images are drawn under a closed house: {sorted(set(data["strays"]))}')
                shown = {index: [img['key'] for img in images if img['visible'] and img['alpha'] > 0]
                         for index, images in data['rooms'].items()}
                leaked = {index: keys for index, keys in shown.items() if keys}
                if leaked:
                    raise Failure(f'1 the room shows through closed houses: {leaked}')
                print(f'step 1 ok: {len(data["houses"])} houses closed at zoom {data["zoom"]}, '
                      f'no room image visible')
                shot(page, '1-overview.png')

                # ---- step 2: no room art above the eaves ---------------------------
                palette = room_palette()
                view = page.evaluate(READ_VIEW)
                shares: dict[str, float] = {}
                for agent_id, resident in sorted(data['residents'].items()):
                    house = resident['house']
                    if not house:
                        continue
                    strip = strip_of(house)
                    left = strip['x'] - view['x']
                    top = strip['y'] - view['y']
                    if left < 0 or top < 0 \
                            or left + strip['w'] > view['width'] \
                            or top + strip['h'] > view['height']:
                        print(f'step 2: plot {agent_id} is not fully on screen, skipped')
                        continue
                    img = crop(page, strip)
                    if resident['index'] == 0:
                        img.save(os.path.join(workdir, '2-plot-0.png'))
                        shots.append(os.path.join(workdir, '2-plot-0.png'))
                    share = room_share(img, house, resident['kind'], view['zoom'], palette)
                    shares[agent_id] = share
                if not shares:
                    raise Failure('2 no plot was fully on screen to read the strip above its eaves')
                worst = max(shares.items(), key=lambda item: item[1])
                print('step 2: room art above the eaves per plot: '
                      + ', '.join(f'{i}: {s:.1%}' for i, s in sorted(shares.items())))
                if worst[1] >= MAX_ROOM_SHARE:
                    raise Failure(
                        f'2 {worst[1]:.1%} of plot {worst[0]} above its eaves is room art (needs '
                        f'under {MAX_ROOM_SHARE:.0%}): the back of the room shows over a closed house')
                print(f'step 2 ok: worst plot {worst[0]} at {worst[1]:.1%}, under {MAX_ROOM_SHARE:.0%}')

                # ---- step 3: one house open ----------------------------------------
                before = data['residents'][HERO]
                if not before['house']:
                    raise Failure(f'3 the resident {HERO} has no house')
                index = before['index']
                rect = house_rect(page, before['house'])
                clip = clip_of(rect)
                page.mouse.click(clip['x'] + clip['width'] / 2, clip['y'] + clip['height'] / 2)
                settle(page)
                page.wait_for_timeout(600)
                data = state(page)
                if data['zoom'] < 2:
                    # the focus fly lands below the interior zoom; one step up opens the town
                    page.keyboard.press('+')
                    settle(page)
                    data = state(page)
                if data['zoom'] < 2:
                    raise Failure(f'3 the camera never reached the 2x zoom (stuck at {data["zoom"]})')
                if data['houses'][str(index)]['alpha'] != 0:
                    raise Failure(
                        f'3 the clicked house is still at alpha {data["houses"][str(index)]["alpha"]}: '
                        'it never opened')
                room = data['rooms'].get(str(index)) or []
                hidden = [img['key'] for img in room if not img['visible'] or img['alpha'] <= 0]
                if not room:
                    raise Failure(f'3 plot {index} has no room images to open')
                if hidden:
                    raise Failure(f'3 the open house still hides its room images: {hidden}')
                page.evaluate(
                    '([id]) => window.office.agent(id).do({ zone: "rest", activity: "resting",'
                    ' bubble: "at home" })',
                    [HERO],
                )
                deadline = time.time() + HOME_WALK_S
                arrived = None
                while time.time() < deadline:
                    page.wait_for_timeout(400)
                    me = page.evaluate(READ_CLOSED)['residents'][HERO]
                    if me['tile'] == me['target'] and me['anim'] and 'walk' not in me['anim']:
                        arrived = me
                        break
                if not arrived:
                    raise Failure(f'3 {HERO} never reached its home tile inside the open room')
                page.wait_for_timeout(400)
                print(f'step 3 ok: plot {index} open at zoom {data["zoom"]}, '
                      f'{len(room)} room images visible, {HERO} home')
                shot(page, '3-open-house.png')

                # ---- step 4: the window light is not in the room -------------------
                spot = window_spot(before['house'])
                samples = int(SAMPLES_S * 1000 / SAMPLE_MS)
                for i in range(samples):
                    me = hero_window(page)
                    win = me['window']
                    moved = max(abs(win['x'] - spot['x']), abs(win['y'] - spot['y']))
                    if moved > 1:
                        raise Failure(
                            f'4 the window light sits at ({win["x"]:.0f},{win["y"]:.0f}), the house '
                            f'front spot is ({spot["x"]},{spot["y"]}): it went into the room')
                    if win['alpha'] != 0:
                        raise Failure(
                            f'4 the window light is at alpha {win["alpha"]:.2f} inside the open house '
                            f'(sample {i + 1}/{samples}): a light with no front wall to glow on')
                    page.wait_for_timeout(SAMPLE_MS)
                print(f'step 4 ok: window light parked at ({spot["x"]},{spot["y"]}) with alpha 0 '
                      f'over {samples} samples')
                room_shot = {
                    'x': before['house']['tx'] * TILE,
                    'y': before['house']['ty'] * TILE,
                    'w': 6 * TILE,
                    'h': 4 * TILE,
                }
                crop(page, room_shot).save(os.path.join(workdir, '4-room.png'))
                shots.append(os.path.join(workdir, '4-room.png'))

                # ---- step 5: close it again ----------------------------------------
                page.keyboard.press('Escape')
                deadline = time.time() + CLOSE_S
                last = None
                while time.time() < deadline:
                    page.wait_for_timeout(150)
                    last = page.evaluate(READ_CLOSED)
                    house = last['houses'].get(str(index)) if last else None
                    images = (last['rooms'].get(str(index)) or []) if last else []
                    win = (last['residents'].get(HERO) or {}).get('window') if last else None
                    if house and house['alpha'] == 1 \
                            and images and not any(img['visible'] and img['alpha'] > 0 for img in images) \
                            and win and win['alpha'] > 0:
                        break
                if not last:
                    raise Failure('5 the page went away while the house was closing')
                house = last['houses'].get(str(index)) or {}
                images = last['rooms'].get(str(index)) or []
                win = (last['residents'].get(HERO) or {}).get('window') or {}
                if house.get('alpha') != 1:
                    raise Failure(f'5 {CLOSE_S}s after Escape plot {index} is at alpha '
                                  f'{house.get("alpha")}, not closed again')
                visible = [img['key'] for img in images if img['visible'] and img['alpha'] > 0]
                if visible:
                    raise Failure(f'5 the room still shows through the closed house: {visible}')
                if not win.get('alpha', 0) > 0:
                    raise Failure(f'5 the window light stayed at alpha {win.get("alpha", 0):.2f} '
                                  'on the closed house')
                print(f'step 5 ok: plot {index} closed again (zoom {last["zoom"]}), room hidden, '
                      f'window light back at alpha {win["alpha"]:.2f}')
                shot(page, '5-closed-again.png')

                if errors:
                    print('page errors:')
                    for line in errors[:10]:
                        print('  ' + line)
                print('screenshots:')
                for path in shots:
                    print(f'  {path}')
                print('CLOSED-HOUSE: PASS')
            finally:
                page.close()
                browser.close()
    finally:
        backend.terminate()
        try:
            backend.wait(timeout=10)
        except Exception:  # noqa: BLE001 - a stuck backend must not hide the result
            backend.kill()
        log.close()


def main() -> int:
    headless = os.environ.get('CLOSED_HOUSE_HEADLESS') == '1'
    workdir = tempfile.mkdtemp(prefix='closed-house-')
    try:
        run(workdir, headless)
    except Failure as failure:
        print(f'CLOSED-HOUSE: FAIL {failure}')
        return 1
    except Exception as err:  # noqa: BLE001 - the tick box needs one line, whatever broke
        print(f'CLOSED-HOUSE: FAIL 0 {type(err).__name__}: {err}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
