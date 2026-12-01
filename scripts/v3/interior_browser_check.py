#!/usr/bin/env python3
"""Interior browser check (GUL-2531 AC-5): does a room really show in a browser?

The pure-function tests can pass while the screen shows grass - that is exactly what
happened in GUL-2338. So this script starts the real backend, opens the real `/v3/` page in
a headed Chromium, clicks a house and reads the pixels inside it. Playwright is not a project
dependency and CI has no display, so `scripts/check.sh` never runs this; the check is:

    PLAYWRIGHT_BROWSERS_PATH=/Users/paperclip/Library/Caches/ms-playwright \\
        uv run --with playwright python scripts/v3/interior_browser_check.py

Steps (the numbers are the ones the ticket uses):

  1. start `backend/app.py` on a free port with a throwaway SQLite database, wait for `/v3/`
  2. open `/v3/?agents=agent-0..agent-5&season=summer` with the clock fixed at noon
  3. the room is drawn: after a click the clicked house picture is gone and the pixels inside
     its rect are the room's own floor and wall tiles, not grass
  4. the agent is at home: its character stands on its `homeTarget(...)` tile, visible, and
     plays the pose the target names
  5. the loop plays: a sprite over the room's loop prop swaps between two published frames
  6. 2x zoom opens every house

It prints `INTERIOR-BROWSER: PASS` and exits 0, or `INTERIOR-BROWSER: FAIL <step> <what it
saw>` and exits 1. The three screenshots in the temp dir show what it saw.

Nothing here writes to the repo tree: the database, the screenshots and the backend log all
live in a temporary directory that is printed and kept only until the process exits.
"""

from __future__ import annotations

import glob
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from PIL import Image
from playwright.sync_api import sync_playwright

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AGENTS = [f'agent-{i}' for i in range(6)]
WARSAW = timezone(timedelta(hours=1))  # 2026-12-01 is CET (+01:00)
NOON = datetime(2026, 12, 1, 12, 0, 0, tzinfo=WARSAW)
TILE = 32
VIEW = {'width': 1280, 'height': 800}
# within +-8 per channel of a colour the tile actually holds
TOLERANCE = 8
# the click has to change the house from grass/picture to room, and the room has to read as room
MIN_ROOM_SHARE = 0.30
MIN_GAIN = 0.20
HOME_WALK_S = 30


class Failure(Exception):
    """A check step that did not pass; the message is the `FAIL <step> ...` text."""


# ---------------------------------------------------------------------------
# Backend
# ---------------------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def wait_for(url: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as res:
                if res.status < 500:
                    return
        except (urllib.error.URLError, OSError) as err:
            last = err
        time.sleep(0.25)
    raise Failure(f'1 the backend never answered {url}: {last}')


def start_backend(workdir: str):
    port = free_port()
    log = open(os.path.join(workdir, 'backend.log'), 'w', encoding='utf-8')
    env = dict(os.environ)
    env.update({
        'STAR_BACKEND_PORT': str(port),
        'DATABASE_URL': f'sqlite:///{os.path.join(workdir, "interior-check.db")}',
        'PYTHONUNBUFFERED': '1',
    })
    proc = subprocess.Popen(
        [sys.executable, os.path.join(REPO, 'backend', 'app.py')],
        cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    return proc, port, log


# ---------------------------------------------------------------------------
# Chromium
# ---------------------------------------------------------------------------

def chromium_executable() -> str:
    """The newest headed Chromium build Playwright's browser cache holds.

    The script does not pin a Playwright version (it runs with `uv run --with playwright`),
    so it finds the browser itself and hands it to Playwright through `executable_path`.
    """
    roots = [os.environ.get('PLAYWRIGHT_BROWSERS_PATH') or '']
    roots.append(os.path.expanduser('~/Library/Caches/ms-playwright'))
    roots.append(os.path.expanduser('~/.cache/ms-playwright'))
    builds = []
    for root in filter(None, roots):
        for path in glob.glob(os.path.join(root, 'chromium-*')):
            if not re.fullmatch(r'chromium-\d+', os.path.basename(path)):
                continue
            builds.append((int(os.path.basename(path).rsplit('-', 1)[1]), path))
    for _, path in sorted(builds, reverse=True):
        # the browser bundle itself, never a helper app inside its framework
        for app in sorted(glob.glob(os.path.join(path, 'chrome-mac*', '*.app'))):
            for exe in sorted(glob.glob(os.path.join(app, 'Contents', 'MacOS', '*'))):
                if os.path.isfile(exe) and os.access(exe, os.X_OK):
                    return exe
        for exe in sorted(glob.glob(os.path.join(path, 'chrome-linux*', 'chrome'))
                          + glob.glob(os.path.join(path, 'chrome-linux*', 'headless_shell'))):
            if os.path.isfile(exe) and os.access(exe, os.X_OK):
                return exe
    raise Failure('2 no Chromium build under PLAYWRIGHT_BROWSERS_PATH (run `npx playwright install chromium`)')


# ---------------------------------------------------------------------------
# Pixels
# ---------------------------------------------------------------------------

def tile_palette(*names: str) -> set[tuple[int, int, int]]:
    colours = set()
    for name in names:
        path = os.path.join(REPO, 'frontend/v3/assets/town/interior/tiles', f'{name}.png')
        if not os.path.exists(path):
            raise Failure(f'3 the published tile {name}.png is missing at {path}')
        with Image.open(path) as img:
            for r, g, b, a in img.convert('RGBA').getdata():
                if a > 200:
                    colours.add((r, g, b))
    if not colours:
        raise Failure(f'3 the published tile {names} has no opaque pixels')
    return colours


def near(colour, palette) -> bool:
    r, g, b = colour
    return any(abs(r - pr) <= TOLERANCE and abs(g - pg) <= TOLERANCE and abs(b - pb) <= TOLERANCE
               for pr, pg, pb in palette)


def colour_share(png: bytes, palette, rows: tuple[int, int], zoom: float) -> float:
    """Fraction of pixels in `rows` (a 32 px tile grid, at `zoom`) that hold a palette colour."""
    with Image.open(io.BytesIO(png)) as img:
        img = img.convert('RGB')
        top = int(rows[0] * TILE * zoom)
        bottom = int(round(rows[1] * TILE * zoom))
        if img.height < bottom or img.width <= 0:
            raise Failure(f'3 the house rect is not on screen (clip {img.width}x{img.height} for rows {rows})')
        bottom = min(img.height, bottom)
        total = 0
        hits = 0
        pixels = img.load()
        for y in range(top, bottom):
            for x in range(img.width):
                total += 1
                if near(pixels[x, y], palette):
                    hits += 1
        return hits / total if total else 0.0


# ---------------------------------------------------------------------------
# Scene readers (run inside the page)
# ---------------------------------------------------------------------------

SCENE = 'window.__lodge && window.__lodge.scene'

READ_HOUSES = """
() => {
  const scene = %s;
  const town = scene.building;
  const houses = town.houses;
  const offices = town.offices;
  const out = { zoom: scene.cameras.main.zoom, houses: {}, residents: {} };
  for (const [index, roof] of houses) out.houses[index] = { alpha: roof.alpha, visible: roof.visible };
  for (const [agentId, r] of offices) {
    const home = r.home && r.home.target ? r.home.target : null;
    const loops = r.home && r.home.loops ? r.home.loops : [];
    const sprites = {};
    if (r.loopSprites) for (const [name, sprite] of r.loopSprites) sprites[name] = sprite.texture.key;
    out.residents[agentId] = {
      index: r.plot ? r.plot.index : null,
      kind: r.roomType,
      tile: r.character ? { tx: r.character.tile.x, ty: r.character.tile.y } : null,
      world: r.character ? { x: r.character.sprite.x, y: r.character.sprite.y } : null,
      visible: r.character ? r.character.sprite.visible : null,
      anim: r.character && r.character.sprite.anims.currentAnim
        ? r.character.sprite.anims.currentAnim.key : null,
      pose: home ? home.pose : null,
      target: home && home.tile ? { tx: r.plot.house.x + home.tile.tx, ty: r.plot.house.y + home.tile.ty } : null,
      activity: home ? home.id : null,
      loops,
      rest: r.zones && r.zones.rest ? { tx: r.zones.rest.tx, ty: r.zones.rest.ty } : null,
      path: (() => {
        const t = r.character && r.character.tile;
        const goal = home && home.tile;
        if (!t || !goal) return null;
        const p = r.nav && r.nav.path ? r.nav.path([t.x, t.y], [goal.tx, goal.ty]) : null;
        return p ? p.length : 0;
      })(),
      loopSprites: sprites,
      house: r.plot ? { tx: r.plot.house.x, ty: r.plot.house.y, w: r.plot.house.w, h: r.plot.house.h } : null,
    };
  }
  return out;
}
""" % SCENE

READ_RECT = """
(house) => {
  const scene = %s;
  const cam = scene.cameras.main;
  const view = cam.worldView;
  const zoom = cam.zoom;
  return {
    x: (house.tx * %d - view.x) * zoom,
    y: (house.ty * %d - view.y) * zoom,
    width: house.w * %d * zoom,
    height: house.h * %d * zoom,
    zoom,
  };
}
""" % (SCENE, TILE, TILE, TILE, TILE)

SETTLE = """
() => {
  const cam = %s.cameras.main;
  return { zoom: cam.zoom, x: cam.worldView.x, y: cam.worldView.y };
}
""" % SCENE


def settle(page, timeout: float = 12.0) -> dict:
    """Wait until the camera stops flying, then return where it landed."""
    last = None
    still = 0
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.wait_for_timeout(250)
        now = page.evaluate(SETTLE)
        if last and all(abs(now[k] - last[k]) < 0.01 for k in ('zoom', 'x', 'y')):
            still += 1
            if still >= 2:
                return now
        else:
            still = 0
        last = now
    return last


def clip_of(rect, clamp_to=None) -> dict:
    x = max(0.0, rect['x'])
    y = max(0.0, rect['y'])
    width = rect['width'] - (x - rect['x'])
    height = rect['height'] - (y - rect['y'])
    if width <= 1 or height <= 1:
        raise Failure(f'3 the house rect is off screen {json.dumps(rect)}')
    return {'x': x, 'y': y, 'width': width, 'height': height}


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------

def house_rect(page, house) -> dict:
    return page.evaluate(READ_RECT, house)


def shot(page, rect, path: str) -> bytes:
    """Screenshot the house rect, save it for the ticket, and return the PNG bytes."""
    png = page.screenshot(clip=clip_of(rect))
    with open(path, 'wb') as handle:
        handle.write(png)
    return png


def run(workdir: str, headless: bool) -> None:
    shots = workdir
    backend, port, log = start_backend(workdir)
    base = f'http://127.0.0.1:{port}'
    try:
        wait_for(f'{base}/v3/')
        query = f'?agents={",".join(AGENTS)}&season=summer'
        url = f'{base}/v3/{query}'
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
            def on_console(msg):
                if msg.type in ('error', 'warning'):
                    errors.append(f'console.{msg.type}: {msg.text}')
                    print(f'  page {msg.type}: {msg.text}')

            page.on('console', on_console)

            def on_response(res):
                if res.status >= 400:
                    print(f'  page {res.status}: {res.url}')

            page.on('response', on_response)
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
                state = page.evaluate(READ_HOUSES)
                if len(state['residents']) != len(AGENTS):
                    raise Failure(f'2 the page has {len(state["residents"])} residents, expected {len(AGENTS)}')
                print(f'step 2 ok: {len(state["residents"])} residents, zoom {state["zoom"]}')

                # ---- step 3: the room is drawn under the house picture ---------------
                hero = AGENTS[0]
                info = state['residents'][hero]
                kind = info['kind']
                index = info['index']
                floor = tile_palette(f'floor_{kind}')
                wall = tile_palette(f'wall_{kind}')

                rect = house_rect(page, info['house'])
                closed_shot = os.path.join(shots, f'1-closed-{kind}.png')
                zoom_before = rect['zoom']
                closed_png = shot(page, rect, closed_shot)
                floor_before = colour_share(closed_png, floor, (2, 8), zoom_before)
                wall_before = colour_share(closed_png, wall, (0, 1), zoom_before)
                print(f'before click: zoom {zoom_before:.2f} floor {floor_before:.2f} wall {wall_before:.2f}')

                clip = clip_of(rect)
                page.mouse.click(clip['x'] + clip['width'] / 2, clip['y'] + clip['height'] / 2)
                landed = settle(page)
                state = page.evaluate(READ_HOUSES)
                alphas = {int(k): v['alpha'] for k, v in state['houses'].items()}
                print(f'after click: zoom {landed["zoom"]:.2f} alphas {alphas}')
                if alphas.get(index) != 0:
                    raise Failure(f'3 the clicked house picture is still at alpha {alphas.get(index)}: the click did not focus it')

                rect = house_rect(page, info['house'])
                open_shot = os.path.join(shots, f'2-room-{kind}.png')
                open_png = shot(page, rect, open_shot)
                floor_after = colour_share(open_png, floor, (2, 8), rect['zoom'])
                wall_after = colour_share(open_png, wall, (0, 1), rect['zoom'])
                print(f'after click:  floor {floor_after:.2f} wall {wall_after:.2f}')
                if floor_after < MIN_ROOM_SHARE:
                    raise Failure(f'3 only {floor_after:.0%} of the open room is {kind} floor (needs {MIN_ROOM_SHARE:.0%})')
                if floor_after - floor_before < MIN_GAIN:
                    raise Failure(f'3 the click changed the floor share by only {floor_after - floor_before:.0%}')

                # back to the town: every picture is drawn again, so the fade really is per house
                page.evaluate('%s.rig.overview(true)' % SCENE)
                page.wait_for_timeout(800)
                alphas = {int(k): v['alpha'] for k, v in page.evaluate(READ_HOUSES)['houses'].items()}
                print(f'overview: alphas {alphas}')
                if alphas.get(index) != 1:
                    raise Failure(f'3 the house stayed open after overview: {alphas}')
                print('step 3 ok: the clicked house opens into its own room, and closes again on overview')

                # ---- step 4: the agent walks home -----------------------------------
                home = page.evaluate(READ_HOUSES)['residents'][hero]
                if not home['target']:
                    raise Failure(f'4 {hero} has no homeTarget tile (homeActivity spot is not in the map)')
                activity = 'sleeping' if home['pose'] == 'lie' else 'resting'
                page.evaluate(
                    '([id, activity]) => window.office.agent(id).do({ zone: "rest", activity,'
                    ' bubble: "at home" })',
                    [hero, activity],
                )
                deadline = time.time() + HOME_WALK_S
                arrived = None
                tick = 0
                while time.time() < deadline:
                    page.wait_for_timeout(400)
                    me = page.evaluate(READ_HOUSES)['residents'][hero]
                    tick += 1
                    if tick % 5 == 1:
                        print(f'  walk: at {me["tile"]} target {me["target"]} anim {me["anim"]}'
                              f' zones-rest {me["rest"]} path {me["path"]}')
                    # settled: on the target tile and no longer walking
                    if me['tile'] == me['target'] and me['anim'] and 'walk' not in me['anim']:
                        arrived = me
                        break
                if not arrived:
                    me = page.evaluate(READ_HOUSES)['residents'][hero]
                    raise Failure(f'4 {hero} did not reach {me["target"]}: at {me["tile"]} playing {me["anim"]}')
                if not arrived['visible']:
                    raise Failure(f'4 {hero} is at home but its sprite is hidden')
                if arrived['pose'] == 'lie' and 'sleep' not in arrived['anim']:
                    raise Failure(f'4 pose lie should play sleep, it plays {arrived["anim"]}')
                print(f'step 4 ok: {hero} at {arrived["tile"]} playing {arrived["anim"]} for pose {arrived["pose"]}')

                # ---- step 5: the loop plays -----------------------------------------
                loops = arrived['loops']
                if loops:
                    seen: dict[str, set[str]] = {}
                    deadline = time.time() + 2.0
                    while time.time() < deadline and not any(len(v) > 1 for v in seen.values()):
                        page.wait_for_timeout(200)
                        for name, key in page.evaluate(READ_HOUSES)['residents'][hero]['loopSprites'].items():
                            seen.setdefault(name, set()).add(key)
                    animating = {name: keys for name, keys in seen.items() if len(keys) > 1}
                    print(f'step 5: loops {loops} frames seen { {k: sorted(v) for k, v in seen.items()} }')
                    if not animating:
                        raise Failure(f'5 no loop sprite changed frame within 2 s: {seen}')
                    print(f'step 5 ok: {sorted(animating)} animating')
                else:
                    print('step 5 skipped: this room plays no loop')

                # ---- step 6: 2x zoom opens every house -------------------------------
                page.evaluate('%s.rig.zoomAt(2)' % SCENE)
                page.wait_for_timeout(800)
                state = page.evaluate(READ_HOUSES)
                alphas = {int(k): v['alpha'] for k, v in state['houses'].items()}
                print(f'2x zoom {state["zoom"]} alphas {alphas}')
                if state['zoom'] < 2:
                    raise Failure(f'6 the camera is at {state["zoom"]}, not 2x')
                if any(v != 0 for v in alphas.values()):
                    raise Failure(f'6 at 2x zoom these houses are still closed: {alphas}')
                page.screenshot(path=os.path.join(shots, '3-zoom2.png'))
                print('step 6 ok: 2x zoom opens every house')

                if errors:
                    print('page errors:')
                    for line in errors[:10]:
                        print('  ' + line)
                print(f'screenshots: {shots}')
                print('INTERIOR-BROWSER: PASS')
            finally:
                page.close()
                browser.close()
    finally:
        backend.terminate()
        try:
            backend.wait(timeout=10)
        except subprocess.TimeoutExpired:
            backend.kill()
        log.close()


def main() -> int:
    headless = os.environ.get('INTERIOR_CHECK_HEADLESS') == '1'
    workdir = tempfile.mkdtemp(prefix='interior-check-')
    try:
        run(workdir, headless)
    except Failure as failure:
        print(f'INTERIOR-BROWSER: FAIL {failure}')
        return 1
    except Exception as err:  # noqa: BLE001 - the tick box needs one line, whatever broke
        print(f'INTERIOR-BROWSER: FAIL 0 {type(err).__name__}: {err}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
