#!/usr/bin/env python3
"""Interior look check (GUL-2540 AC-3): does an open house *look* right in a browser?

`interior_browser_check.py` proves a room is drawn; it cannot see that the room still looks
wrong. GUL-2338's review found four things on screen that no pure test caught:

  1. the character's body was a flat light-blue box (something translucent drawn over it)
  2. the house edges were flat colour blocks instead of fence art
  3. the name label stayed at the door while the character stood in the room
  4. a green, grass-looking rug sat inside every room, drawn on top of everything

This script starts the real backend, opens the real `/v3/` page in a headed Chromium, clicks a
house at 2x zoom and reads both the live scene and the pixels inside it. Playwright is not a
project dependency and CI has no display, so `scripts/check.sh` never runs this; the check is:

    PLAYWRIGHT_BROWSERS_PATH=/Users/paperclip/Library/Caches/ms-playwright \\
        uv run --with playwright python scripts/v3/interior_look_check.py

Steps (the numbers are the ones the ticket uses):

  1. start `backend/app.py` on a free port with a throwaway SQLite database and open
     `/v3/?agents=agent-0..agent-5&season=summer` with the clock fixed at noon
  2. click agent-0's house: it opens, fades to alpha 0, and the room's own floor and wall
     tiles are what shows inside it
  3. the character body is visible: the body box holds real sprite art (several colours, no
     single flat colour dominating) and nothing translucent is drawn over it
  4. the name label follows the character: it is centred under the sprite, not still on the
     door tile, and it moves when the character moves
  5. the room edge is art: the fence pieces around the open house are the published PNGs,
     not flat placeholders, and the edge band on screen holds several colours
  6. the rug is flat and not green: the rug prop is blue or red, it is drawn under the
     character instead of sorting against it, and its pixels are not a patch of grass

It prints `INTERIOR-LOOK: PASS` and exits 0, or `INTERIOR-LOOK: FAIL <step> <what it saw>` and
exits 1. The screenshots in the temp dir show what it saw.

Nothing here writes to the repo tree: the database, the screenshots and the backend log all
live in a temporary directory that is printed and kept only until the process exits.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import time

from PIL import Image
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from interior_browser_check import (  # noqa: E402 - same directory, shared browser plumbing
    AGENTS,
    REPO,
    NOON,
    READ_HOUSES,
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
    tile_palette,
    wait_for,
)

HERO = AGENTS[0]
HOME_WALK_S = 30
# a body that is one flat rectangle holds 1-2 colours; the sprite holds far more
MIN_BODY_COLOURS = 6
MAX_FLAT_SHARE = 0.70
# the fence band is art, not a solid block: several colours, none of them swamping the band
MIN_EDGE_COLOURS = 5
MIN_FENCE_SHARE = 0.05  # the fence is a thin line, most of the band is the grass behind it
GREEN = 'green'

# ---------------------------------------------------------------------------
# Scene readers (run inside the page)
# ---------------------------------------------------------------------------

READ_LOOK = """
(agentId) => {
  const scene = %s;
  const town = scene.building;
  const r = town.offices.get(agentId);
  if (!r) return null;
  const c = r.character;
  const s = c.sprite;
  const plate = r.nameplate;
  const win = r.window;
  const rugs = [];
  for (const obj of town.shell) {
    const key = obj && obj.texture && obj.texture.key;
    if (typeof key !== 'string' || !key.startsWith('interior-prop-rug_')) continue;
    rugs.push({
      key,
      x: obj.x, y: obj.y,
      w: obj.displayWidth, h: obj.displayHeight,
      depth: obj.depth, visible: obj.visible,
    });
  }
  const fences = {};
  for (const name of ['fence_h', 'fence_v', 'fence_post', 'fence_gate']) {
    const key = 'town-tile-' + name;
    let tag = null;
    if (scene.textures.exists(key)) {
      const image = scene.textures.get(key).getSourceImage();
      tag = image && image.tagName ? image.tagName : null;
    }
    fences[name] = { key, tag };
  }
  return {
    zoom: scene.cameras.main.zoom,
    kind: r.roomType,
    house: r.plot ? { tx: r.plot.house.x, ty: r.plot.house.y, w: r.plot.house.w, h: r.plot.house.h } : null,
    plot: r.plot ? { tx: r.plot.x, ty: r.plot.y, w: r.plot.w, h: r.plot.h } : null,
    door: r.plot ? { tx: r.plot.door.tx, ty: r.plot.door.ty } : null,
    tile: { tx: c.tile.x, ty: c.tile.y },
    sprite: {
      x: s.x, y: s.y, w: s.displayWidth, h: s.displayHeight,
      depth: s.depth, visible: s.visible,
      anim: s.anims && s.anims.currentAnim ? s.anims.currentAnim.key : null,
    },
    plate: plate ? {
      x: plate.x, y: plate.y, w: plate.width, h: plate.height,
      depth: plate.depth, text: plate.text, visible: plate.visible,
    } : null,
    window: win ? {
      x: win.x, y: win.y, w: win.width, h: win.height,
      depth: win.depth, alpha: win.alpha, fill: win.fillColor,
    } : null,
    rugs,
    fences,
  };
}
""" % SCENE

READ_VIEW = """
() => {
  const cam = %s.cameras.main;
  return { x: cam.worldView.x, y: cam.worldView.y, zoom: cam.zoom,
           width: cam.worldView.width, height: cam.worldView.height };
}
""" % SCENE


def look(page) -> dict:
    state = page.evaluate(READ_LOOK, HERO)
    if not state:
        raise Failure(f'2 the page has no resident {HERO}')
    return state


def town_tile_palette(name: str) -> set[tuple[int, int, int]]:
    path = os.path.join(REPO, 'frontend/v3/assets/town/tiles', f'{name}.png')
    colours_seen: set[tuple[int, int, int]] = set()
    with Image.open(path) as img:
        for r, g, b, a in img.convert('RGBA').getdata():
            if a > 200:
                colours_seen.add((r, g, b))
    if not colours_seen:
        raise Failure(f'5 the published tile {name}.png has no opaque pixels')
    return colours_seen


def world_clip(page, rect) -> dict:
    """A world-px rect as a screen clip, clamped to the viewport."""
    view = page.evaluate(READ_VIEW)
    zoom = view['zoom']
    clip = {
        'x': (rect['x'] - view['x']) * zoom,
        'y': (rect['y'] - view['y']) * zoom,
        'width': rect['w'] * zoom,
        'height': rect['h'] * zoom,
    }
    return clip_of(clip)


def crop(page, rect) -> Image.Image:
    png = page.screenshot(clip=world_clip(page, rect))
    return Image.open(io.BytesIO(png)).convert('RGB')


def colours(img: Image.Image) -> dict[tuple[int, int, int], int]:
    counts: dict[tuple[int, int, int], int] = {}
    for pixel in img.getdata():
        counts[pixel] = counts.get(pixel, 0) + 1
    return counts


def top_share(counts: dict) -> float:
    total = sum(counts.values())
    return (max(counts.values()) / total) if total else 1.0


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------

def run(workdir: str, headless: bool) -> None:
    backend, port, log = start_backend(workdir)
    base = f'http://127.0.0.1:{port}'
    try:
        wait_for(f'{base}/v3/')
        url = f'{base}/v3/?agents={",".join(AGENTS)}&season=summer'
        print(f'backend on {base}, page {url}')

        executable = chromium_executable()
        print(f'chromium: {executable}')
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

                # ---- step 1: the town is on screen -----------------------------------
                residents = page.evaluate(READ_HOUSES)['residents']
                if len(residents) != len(AGENTS):
                    raise Failure(f'1 the page has {len(residents)} residents, expected {len(AGENTS)}')
                print(f'step 1 ok: {len(residents)} residents, zoom {page.evaluate(READ_LOOK, HERO)["zoom"]}')

                before = look(page)
                index = page.evaluate(READ_HOUSES)['residents'][HERO]['index']
                rect = house_rect(page, before['house'])
                page.screenshot(path=os.path.join(workdir, '1-town.png'))
                clip = clip_of(rect)
                page.mouse.click(clip['x'] + clip['width'] / 2, clip['y'] + clip['height'] / 2)
                settle(page)
                page.wait_for_timeout(600)

                # ---- step 2: the house opens into its room ---------------------------
                state = look(page)
                alphas = {int(k): v['alpha'] for k, v in page.evaluate(READ_HOUSES)['houses'].items()}
                if alphas.get(index) != 0:
                    raise Failure(f'2 the clicked house is still at alpha {alphas.get(index)}: {alphas}')
                kind = state['kind']
                rect = house_rect(page, state['house'])
                room = crop(page, {'x': state['house']['tx'] * TILE + 2 * TILE,
                                   'y': state['house']['ty'] * TILE + 2 * TILE,
                                   'w': 6 * TILE, 'h': 6 * TILE})
                room.save(os.path.join(workdir, '2-room.png'))
                floor = tile_palette(f'floor_{kind}')
                wall = tile_palette(f'wall_{kind}')
                seen = colours(room)
                art = sum(n for colour, n in seen.items() if near(colour, floor) or near(colour, wall))
                share = art / max(1, sum(seen.values()))
                print(f'step 2: room {kind}, floor/wall share {share:.2f}')
                if share < 0.30:
                    raise Failure(f'2 only {share:.0%} of the open room is {kind} floor and wall art')
                print(f'step 2 ok: the clicked house opens into its own room (zoom {rect["zoom"]:.1f})')

                # the agent walks home now: everything the look check reads is around the room
                plate_before = state['plate']
                sprite_before = state['sprite']
                page.evaluate(
                    '([id]) => window.office.agent(id).do({ zone: "rest", activity: "resting",'
                    ' bubble: "at home" })',
                    [HERO],
                )
                deadline = time.time() + HOME_WALK_S
                arrived = None
                while time.time() < deadline:
                    page.wait_for_timeout(400)
                    me = page.evaluate(READ_HOUSES)['residents'][HERO]
                    if me['tile'] == me['target'] and me['anim'] and 'walk' not in me['anim']:
                        arrived = me
                        break
                if not arrived:
                    raise Failure(f'2 {HERO} never reached its home tile inside the open room')
                page.wait_for_timeout(400)
                state = look(page)
                if not state['sprite']['visible']:
                    raise Failure('2 the character sprite is hidden at home')

                # ---- step 3: the character body is visible ---------------------------
                sprite = state['sprite']
                if not sprite['visible']:
                    raise Failure('3 the character sprite is hidden')
                body = {'x': sprite['x'] - sprite['w'] / 2,
                        'y': sprite['y'] - sprite['h'] * 0.55,
                        'w': sprite['w'],
                        'h': sprite['h'] * 0.43}
                body_img = crop(page, body)
                body_img.save(os.path.join(workdir, '3-body.png'))
                body_colours = colours(body_img)
                flat = top_share(body_colours)
                print(f'step 3: body box {len(body_colours)} colours, top colour {flat:.0%}')
                if len(body_colours) < MIN_BODY_COLOURS or flat > MAX_FLAT_SHARE:
                    raise Failure(
                        f'3 the character body is a flat box: {len(body_colours)} colours, '
                        f'top colour {flat:.0%} of it (needs {MIN_BODY_COLOURS}+ colours, '
                        f'none over {MAX_FLAT_SHARE:.0%})')
                win = state['window']
                if win and win['alpha'] > 0.1 and win['depth'] > sprite['depth']:
                    raise Failure(
                        f'3 the window light (depth {win["depth"]}, alpha {win["alpha"]:.2f}) is drawn '
                        f'over the character (depth {sprite["depth"]})')
                print(f'step 3 ok: body art is visible in {sprite["anim"]}')

                # ---- step 4: the name label follows the character --------------------
                plate = state['plate']
                if not plate:
                    raise Failure('4 the resident has no nameplate')
                if not plate['visible']:
                    raise Failure('4 the nameplate is hidden')
                if abs(plate['x'] - sprite['x']) > TILE:
                    raise Failure(
                        f'4 the nameplate sits at x {plate["x"]:.0f}, the character at {sprite["x"]:.0f}: '
                        'the label did not follow it')
                if not (sprite['y'] - TILE <= plate['y'] <= sprite['y'] + TILE * 1.5):
                    raise Failure(
                        f'4 the nameplate y {plate["y"]:.0f} is not under the character at {sprite["y"]:.0f}')
                door_y = state['door']['ty'] * TILE + TILE + 2
                door_x = state['door']['tx'] * TILE + TILE / 2
                at_door = abs(plate['x'] - door_x) < 2 and abs(plate['y'] - door_y) < 2
                if at_door and abs(sprite['x'] - door_x) > TILE / 2:
                    raise Failure(
                        f'4 the nameplate is still on the door tile ({plate["x"]:.0f},{plate["y"]:.0f}) '
                        f'while the character stands in the room at ({sprite["x"]:.0f},{sprite["y"]:.0f})')
                if plate_before and abs(plate_before['x'] - sprite_before['x']) > TILE:
                    raise Failure(
                        f'4 the nameplate was at {plate_before["x"]:.0f} while the character stood at '
                        f'{sprite_before["x"]:.0f}: the label did not follow it')
                if plate_before and (plate['x'], plate['y']) == (plate_before['x'], plate_before['y']):
                    raise Failure(
                        f'4 the nameplate never moved from ({plate["x"]:.0f},{plate["y"]:.0f}) while the '
                        'character walked home')
                print(f'step 4 ok: the label followed the character from {plate_before["x"]:.0f} '
                      f'to {plate["x"]:.0f}')

                # ---- step 5: the room edge is art -----------------------------------
                state = look(page)
                flat_fences = {name: info for name, info in state['fences'].items()
                               if info['tag'] != 'IMG'}
                if flat_fences:
                    raise Failure(
                        f'5 these fence pieces are placeholders, not the published art: '
                        f'{sorted(flat_fences)}')
                plot = state['plot']
                edge = {'x': plot['tx'] * TILE,
                        'y': (plot['ty'] + plot['h'] - 1) * TILE,
                        'w': plot['w'] * TILE,
                        'h': TILE}
                edge_img = crop(page, edge)
                edge_img.save(os.path.join(workdir, '5-edge.png'))
                edge_colours = colours(edge_img)
                fence = town_tile_palette('fence_h')
                total = max(1, sum(edge_colours.values()))
                fence_share = sum(n for colour, n in edge_colours.items() if near(colour, fence)) / total
                print(f'step 5: edge band {len(edge_colours)} colours, '
                      f'{fence_share:.0%} of it fence art')
                if len(edge_colours) < MIN_EDGE_COLOURS or fence_share < MIN_FENCE_SHARE:
                    raise Failure(
                        f'5 the room edge is a flat colour block: {len(edge_colours)} colours, '
                        f'only {fence_share:.0%} of it fence art (needs {MIN_EDGE_COLOURS}+ colours '
                        f'and {MIN_FENCE_SHARE:.0%}+ fence art)')
                page.screenshot(path=os.path.join(workdir, '5-open-house.png'))
                print('step 5 ok: the open house is edged in fence art')

                # ---- step 6: the rug is flat and not green --------------------------
                house = state['house']
                left = house['tx'] * TILE
                right = (house['tx'] + house['w']) * TILE
                inside = {'y': (house['ty'] - 1) * TILE, 'h': (house['h'] + 2) * TILE}
                rugs = [rug for rug in state['rugs']
                        if rug['visible'] and left <= rug['x'] <= right
                        and inside['y'] <= rug['y'] <= inside['y'] + inside['h']]
                if len(rugs) != 1:
                    raise Failure(
                        f'6 the {state["kind"]} room holds {len(rugs)} rug props, expected exactly one')
                rug = rugs[0]
                name = rug['key'].replace('interior-prop-', '')
                print(f'step 6: rug {name} at depth {rug["depth"]}, character depth {state["sprite"]["depth"]}')
                if name not in ('rug_blue', 'rug_red'):
                    raise Failure(f'6 the room uses {name}: rugs are rug_blue or rug_red, never rug_green')
                if rug['depth'] >= state['sprite']['depth']:
                    raise Failure(
                        f'6 the rug is drawn at depth {rug["depth"]}, over the character at '
                        f'{state["sprite"]["depth"]}: a rug must lie flat under everything')
                rug_img = {'x': rug['x'], 'y': rug['y'] - rug['h'], 'w': rug['w'], 'h': rug['h']}
                rug_pixels = crop(page, rug_img)
                rug_pixels.save(os.path.join(workdir, '6-rug.png'))
                rug_colours = colours(rug_pixels)
                mean_r = sum(c[0] * n for c, n in rug_colours.items()) / max(1, sum(rug_colours.values()))
                mean_g = sum(c[1] * n for c, n in rug_colours.items()) / max(1, sum(rug_colours.values()))
                mean_b = sum(c[2] * n for c, n in rug_colours.items()) / max(1, sum(rug_colours.values()))
                print(f'step 6: rug mean colour ({mean_r:.0f},{mean_g:.0f},{mean_b:.0f})')
                if mean_g > mean_r + 15 and mean_g > mean_b + 15:
                    raise Failure(
                        f'6 the rug reads as {GREEN}: mean colour ({mean_r:.0f},{mean_g:.0f},{mean_b:.0f})')
                print('step 6 ok: the rug lies flat under the character and is not green')

                if errors:
                    print('page errors:')
                    for line in errors[:10]:
                        print('  ' + line)
                print(f'screenshots: {workdir}')
                print('INTERIOR-LOOK: PASS')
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
    headless = os.environ.get('INTERIOR_LOOK_HEADLESS') == '1'
    workdir = tempfile.mkdtemp(prefix='interior-look-')
    try:
        run(workdir, headless)
    except Failure as failure:
        print(f'INTERIOR-LOOK: FAIL {failure}')
        return 1
    except Exception as err:  # noqa: BLE001 - the tick box needs one line, whatever broke
        print(f'INTERIOR-LOOK: FAIL 0 {type(err).__name__}: {err}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
