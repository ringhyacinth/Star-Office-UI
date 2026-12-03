"""Red-stage tests for GUL-2601 - the Lodge town sprite generator (B-tool).

Runs the same on the M1 Air and in GitHub CI: no $HOME, no host paths, every
fixture is built here at check time, the repo root comes from `git rev-parse
--show-toplevel`.

The module contract these tests pin down (the green stage implements it):

  scripts/art/prompts.json
      {"camera": str, "roof": str, "prop_add": str,
       "houses": {kind: str},    # exactly the 11 HOUSE_KINDS of frontend/v3/src/town.js
       "props":  {name: str}}    # exactly 7 names out of TOWN_PROP_NAMES

  scripts/art/generate.py
      HOUSE_FOOTPRINT = (320, 256)          # (PLOT_W - 2) x (PLOT_H - 2) tiles x TILE
      load_prompts() -> dict                # reads prompts.json
      run(backend, kinds, out_root, batch, variants=1) -> list[dict]
          backend.name / backend.model / backend.generate(prompt, seed) -> jpeg bytes
          writes <out_root>/<batch>/<kind>_v<n>.png, <kind>_v<n>.raw.png and
          <kind>_v<n>.png.manifest.json per image, returns the manifests
          raises SystemExit(1) when the batch already holds output, before
          any generate() call
      CLI: --backend gemini|flux --kinds a,b --batch NAME --variants N
           --out-root DIR --dry-run

  scripts/art/postprocess.py
      fit(img, size) -> RGBA image of exactly size, scaled NEAREST
      postprocess(jpeg_bytes, size=HOUSE_FOOTPRINT) -> RGBA image
      check_sprite(img, size=HOUSE_FOOTPRINT) -> list[str]   ("size"/"border"/"colour")

  scripts/art/perspective.py
      perspective_faults(img) -> list[str]   ("bottom_edge"/"roof_skew")

  scripts/art/gemini_backend.py
      GeminiBackend(api_key, transport=None)
          .name / .model / .generate(prompt, seed) -> jpeg bytes
          transport(url, headers, body_bytes) -> (status, headers, body_bytes)

  scripts/art/flux_worker.py
      import flux_room_gen as frg           # module attribute, patchable
      _gen_size(w, h, long_side=640) -> (w, h)
      generate_image(prompt, seed, size=HOUSE_FOOTPRINT, out_path=None)
      the flux CLI backend runs the worker under $SOU_FLUX_PYTHON and fails
      clearly when that interpreter is not there
"""

from __future__ import annotations

import base64
import importlib
import inspect
import json
import os
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

HOUSE_SIZE = (320, 256)


# ---------------------------------------------------------------------------
# repo / module plumbing
# ---------------------------------------------------------------------------

def _repo_root() -> Path:
    out = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=Path(__file__).resolve().parent,
        capture_output=True, text=True, check=True,
    )
    return Path(out.stdout.strip()).resolve()


REPO = _repo_root()
ART = REPO / "scripts" / "art"


def _load(name: str):
    """Import a scripts/art module (and make scripts/ importable for flux_room_gen)."""
    for path in (str(ART), str(REPO / "scripts")):
        if path not in sys.path:
            sys.path.insert(0, path)
    return importlib.import_module(name)


def _cli(args, env_extra=None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, "scripts/art/generate.py", *args],
        cwd=REPO, capture_output=True, text=True, env=env,
    )


def _names_in(path: Path, const: str) -> list[str]:
    src = path.read_text()
    match = re.search(rf"export const {const} = \[(.*?)\];", src, re.S)
    assert match, f"{const} not found in {path.name}"
    return re.findall(r"'([a-z0-9_]+)'", match.group(1))


def _house_kinds() -> list[str]:
    return _names_in(REPO / "frontend" / "v3" / "src" / "town.js", "HOUSE_KINDS")


def _prop_names() -> list[str]:
    return _names_in(REPO / "frontend" / "v3" / "src" / "town-decor.js", "TOWN_PROP_NAMES")


def _set1_palette() -> dict[str, tuple[int, int, int]]:
    """The declared set-1 palette (scripts/v3/gen_office01_art.py), by name."""
    sys.path.insert(0, str(REPO / "scripts" / "v3"))
    base = importlib.import_module("gen_office01_art")
    return {name: rgb for (name, _hex), rgb in zip(base.PALETTE, base.PALETTE_RGB)}


# ---------------------------------------------------------------------------
# fixtures, built at check time
# ---------------------------------------------------------------------------

def _house_jpeg(w: int = 640, h: int = 512) -> bytes:
    """A JPEG on white: gable roof, front wall, dark door and one ENCLOSED white window.

    The window is white surrounded by a dark frame, so a flood fill from the border
    must stop at the frame and keep it (AC-2).
    """
    pal = _set1_palette()
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.polygon([(90, 230), (320, 120), (550, 230)], fill=pal["wood_dark"])
    draw.rectangle([110, 230, 530, 470], fill=pal["wood"])
    draw.rectangle([180, 290, 300, 400], fill=pal["outline"])      # window frame
    draw.rectangle([190, 300, 290, 390], fill=(255, 255, 255))     # enclosed white
    draw.rectangle([380, 360, 450, 470], fill=pal["wood_deep"])    # door
    buf = BytesIO()
    img.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def _persp_fixture(shape: str) -> Image.Image:
    """RGBA fixtures with a transparent background, as postprocess returns them.

    front     - flat front wall flush to the bottom, symmetric gable roof: the style
                the Lodge wants, so the guard must report nothing.
    diamond   - a rotated square (isometric base): its bottom is a single vertex, so
                the guard must flag the bottom edge.
    workshop  - the same straight wall, but the roof is an angled box: its ridge runs
                diagonally, so the guard must flag the roof skew and leave the bottom
                edge alone.
    """
    img = Image.new("RGBA", HOUSE_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if shape == "front":
        draw.rectangle([70, 150, 250, 245], fill=(138, 106, 69, 255))
        draw.polygon([(60, 150), (130, 95), (190, 95), (260, 150)], fill=(91, 67, 41, 255))
    elif shape == "diamond":
        draw.polygon([(160, 60), (255, 160), (160, 250), (65, 160)], fill=(138, 106, 69, 255))
    elif shape == "workshop":
        draw.rectangle([70, 150, 250, 245], fill=(138, 106, 69, 255))
        draw.polygon([(60, 150), (110, 95), (250, 120), (260, 150)], fill=(91, 67, 41, 255))
    else:  # pragma: no cover - a typo in the test itself
        raise AssertionError(f"unknown fixture {shape}")
    return img


# ---------------------------------------------------------------------------
# AC-1: prompts are data; the dry run prints every prompt and the estimate
# ---------------------------------------------------------------------------

def test_artgen_ac1_prompts_are_data_and_dry_run(tmp_path):
    prompts_path = ART / "prompts.json"
    assert prompts_path.is_file(), "scripts/art/prompts.json is missing"
    data = json.loads(prompts_path.read_text())

    camera = data.get("camera")
    assert isinstance(camera, str) and len(camera.split()) >= 25, (
        "prompts.json needs the verbatim strict-geometric camera block under 'camera'"
    )
    roof = data.get("roof")
    prop_add = data.get("prop_add")
    assert isinstance(roof, str) and len(roof.split()) >= 5, (
        "prompts.json needs the roof nudge under 'roof'"
    )
    assert isinstance(prop_add, str) and len(prop_add.split()) >= 5, (
        "prompts.json needs the props add under 'prop_add'"
    )

    kinds = _house_kinds()
    assert len(kinds) == 11, f"town.js should hold 11 house kinds, found {kinds}"
    houses = data.get("houses") or {}
    assert sorted(houses) == sorted(kinds), (
        f"houses must be exactly the 11 HOUSE_KINDS of town.js, got {sorted(houses)}"
    )
    for kind, text in houses.items():
        assert isinstance(text, str) and text.strip(), f"house prompt {kind} is empty"
        assert camera in text, f"house prompt {kind} does not carry the camera block verbatim"
        assert roof in text, f"house prompt {kind} does not carry the roof nudge"

    props = data.get("props") or {}
    known = set(_prop_names())
    assert len(props) == 7, f"expected 7 prop prompts, got {len(props)}: {sorted(props)}"
    for name, text in props.items():
        assert name in known, f"prop {name} is not one of TOWN_PROP_NAMES: {sorted(known)}"
        assert isinstance(text, str) and text.strip(), f"prop prompt {name} is empty"
        assert camera in text, f"prop prompt {name} does not carry the camera block verbatim"
        assert prop_add in text, f"prop prompt {name} does not carry the props add"

    out = tmp_path / "out"
    before = sorted(p for p in (REPO / "assets" / "generated").rglob("*") if p.is_file())
    proc = _cli([
        "--backend", "gemini", "--kinds", "cottage,manor,workshop",
        "--batch", "b0", "--variants", "2", "--dry-run", "--out-root", str(out),
    ])
    assert proc.returncode == 0, f"dry run failed:\n{proc.stdout}\n{proc.stderr}"
    assert "ESTIMATE: 6 images, 0.40 USD" in proc.stdout, (
        f"dry run did not print the estimate:\n{proc.stdout}"
    )
    for kind in ("cottage", "manor", "workshop"):
        assert houses[kind] in proc.stdout, f"dry run did not print the {kind} prompt"
    assert not out.exists() or not any(out.rglob("*")), "dry run wrote files"
    after = sorted(p for p in (REPO / "assets" / "generated").rglob("*") if p.is_file())
    assert before == after, "dry run wrote under assets/generated"

    # the estimate follows kinds x variants, it is not a constant
    proc = _cli([
        "--backend", "gemini", "--kinds", "cottage,manor",
        "--batch", "b1", "--variants", "1", "--dry-run", "--out-root", str(out),
    ])
    assert proc.returncode == 0, proc.stderr
    assert "ESTIMATE: 2 images" in proc.stdout, (
        f"the estimate does not follow kinds x variants:\n{proc.stdout}"
    )


# ---------------------------------------------------------------------------
# AC-2: post-process (key, fit, palette) and check_sprite
# ---------------------------------------------------------------------------

def test_artgen_ac2_postprocess_and_check_sprite():
    post = _load("postprocess")
    palette = set(_set1_palette().values())

    sprite = post.postprocess(_house_jpeg(), size=HOUSE_SIZE)
    assert sprite.mode == "RGBA", f"postprocess returned {sprite.mode}, want RGBA"
    assert sprite.size == HOUSE_SIZE, f"expected {HOUSE_SIZE}, got {sprite.size}"

    w, h = HOUSE_SIZE
    for x in range(w):
        for y in (0, h - 1):
            assert sprite.getpixel((x, y))[3] == 0, f"border pixel ({x}, {y}) is not transparent"
    for y in range(h):
        for x in (0, w - 1):
            assert sprite.getpixel((x, y))[3] == 0, f"border pixel ({x}, {y}) is not transparent"

    # background removed: a point outside the house in the source
    assert sprite.getpixel((300, 60))[3] == 0, "white background was not removed"
    # enclosed white kept: the window centre of the fixture, halved by the fit
    assert sprite.getpixel((120, 172))[3] == 255, "the enclosed white window was flooded away"

    opaque = {
        sprite.getpixel((x, y))[:3]
        for x in range(0, w, 3) for y in range(0, h, 3)
        if sprite.getpixel((x, y))[3] > 0
    }
    assert opaque, "the sprite came out fully transparent"
    off = sorted(c for c in opaque if c not in palette)
    assert not off, f"{len(off)} colour(s) outside the set-1 palette, e.g. {off[:4]}"

    # nearest-neighbour fit: a 2x black/white pair stays two colours, never a blend
    halves = Image.new("RGBA", (w * 2, h), (0, 0, 0, 255))
    halves.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (w, 0))
    fitted = post.fit(halves, HOUSE_SIZE)
    assert fitted.size == HOUSE_SIZE, f"fit returned {fitted.size}"
    colours = {
        fitted.getpixel((x, y))[:3]
        for x in range(0, w, 5) for y in range(0, h, 5)
    }
    assert colours <= {(0, 0, 0), (255, 255, 255)}, (
        f"fit is not nearest-neighbour, it blended: {sorted(colours)[:6]}"
    )

    assert post.check_sprite(sprite, size=HOUSE_SIZE) == [], "check_sprite flagged a good sprite"

    wrong = Image.new("RGBA", (w, h - 6), (0, 0, 0, 255))
    faults = [str(f).lower() for f in post.check_sprite(wrong, size=HOUSE_SIZE)]
    assert any("size" in f for f in faults), f"a wrong-size sprite passed: {faults}"

    border = sprite.copy()
    border.putpixel((0, 0), (255, 255, 255, 255))
    faults = [str(f).lower() for f in post.check_sprite(border, size=HOUSE_SIZE)]
    assert any("border" in f for f in faults), f"an opaque border passed: {faults}"

    offpal = sprite.copy()
    offpal.putpixel((160, 128), (255, 0, 255, 255))
    faults = [str(f).lower() for f in post.check_sprite(offpal, size=HOUSE_SIZE)]
    assert any("colour" in f or "color" in f for f in faults), (
        f"an off-palette colour passed: {faults}"
    )


# ---------------------------------------------------------------------------
# AC-3: the perspective guard
# ---------------------------------------------------------------------------

def test_artgen_ac3_perspective_guard():
    persp = _load("perspective")

    front = [str(f).lower() for f in persp.perspective_faults(_persp_fixture("front"))]
    assert front == [], f"the front-view fixture was flagged: {front}"

    diamond = [str(f).lower() for f in persp.perspective_faults(_persp_fixture("diamond"))]
    assert any("bottom_edge" in f for f in diamond), (
        f"the diamond fixture was not flagged on its bottom edge: {diamond}"
    )

    workshop = [str(f).lower() for f in persp.perspective_faults(_persp_fixture("workshop"))]
    assert any("roof_skew" in f for f in workshop), (
        f"the workshop fixture (straight wall, angled-box roof) was not flagged on roof skew: {workshop}"
    )
    assert not any("bottom_edge" in f for f in workshop), (
        f"the workshop fixture has a straight wall, its bottom edge should pass: {workshop}"
    )


# ---------------------------------------------------------------------------
# AC-4: a fake-backend run, its manifests, and the overwrite guard
# ---------------------------------------------------------------------------

MANIFEST_KEYS = [
    "kind", "variant", "backend", "model", "prompt", "seed",
    "size", "raw", "png", "palette", "created_at",
]


def test_artgen_ac4_fake_backend_run_and_overwrite_guard(tmp_path):
    gen = _load("generate")
    jpeg = _house_jpeg()
    calls = []

    class FakeBackend:
        name = "fake"
        model = "fake-model-1"

        def generate(self, prompt, seed):
            calls.append((prompt, seed))
            return jpeg

    out = tmp_path / "out"
    manifests = gen.run(FakeBackend(), kinds=["cottage", "manor"], out_root=out, batch="b1", variants=2)
    assert len(manifests) == 4, f"expected 4 manifests (2 kinds x 2 variants), got {len(manifests)}"

    batch = out / "b1"
    for kind in ("cottage", "manor"):
        for n in (1, 2):
            png = batch / f"{kind}_v{n}.png"
            raw = batch / f"{kind}_v{n}.raw.png"
            manifest = batch / f"{kind}_v{n}.png.manifest.json"
            assert png.is_file(), f"missing {png.name} in {sorted(p.name for p in batch.iterdir())}"
            assert raw.is_file(), f"missing {raw.name}"
            assert manifest.is_file(), f"missing {manifest.name}"
            meta = json.loads(manifest.read_text())
            missing = [k for k in MANIFEST_KEYS if k not in meta]
            assert not missing, f"{manifest.name} is missing {missing}"
            assert meta["kind"] == kind and meta["variant"] == n
            assert meta["backend"] == "fake" and meta["model"] == "fake-model-1"
            assert list(meta["size"]) == list(HOUSE_SIZE), f"{manifest.name} size {meta['size']}"
            assert Path(meta["raw"]).name == raw.name
            assert Path(meta["png"]).name == png.name
            assert meta["palette"], f"{manifest.name} does not name its palette"

    before = {p.name: p.read_bytes() for p in batch.iterdir() if p.is_file()}
    generated = len(calls)

    with pytest.raises(SystemExit) as exc:
        gen.run(FakeBackend(), kinds=["cottage", "manor"], out_root=out, batch="b1", variants=2)
    assert exc.value.code == 1, f"a second run into the same batch exited {exc.value.code}, want 1"
    assert len(calls) == generated, "the second run called generate() before refusing to overwrite"
    after = {p.name: p.read_bytes() for p in batch.iterdir() if p.is_file()}
    assert before == after, "the second run changed bytes in the batch"


# ---------------------------------------------------------------------------
# AC-5: the Gemini backend and the key
# ---------------------------------------------------------------------------

def test_artgen_ac5_gemini_backend(tmp_path, capsys):
    gb = _load("gemini_backend")
    gen = _load("generate")
    key = "AIzaSENTINEL-not-a-real-secret-0000"
    jpeg = _house_jpeg()
    seen = {}

    def transport(url, headers, body):
        seen["url"] = url
        seen["headers"] = dict(headers)
        seen["body"] = body
        payload = {"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/jpeg",
                            "data": base64.b64encode(jpeg).decode()}},
        ]}}]}
        return 200, {"Content-Type": "application/json"}, json.dumps(payload).encode()

    backend = gb.GeminiBackend(key, transport=transport)
    assert backend.name == "gemini"
    assert "gemini-3.1-flash-image" in backend.model, f"model is {backend.model}"

    data = bytes(backend.generate("a cottage", 5))
    assert data[:2] == b"\xff\xd8", "the backend did not return the decoded JPEG"
    assert Image.open(BytesIO(data)).format == "JPEG"

    url = seen["url"]
    assert "gemini-3.1-flash-image" in url, f"wrong endpoint: {url}"
    assert "generateContent" in url, f"wrong endpoint: {url}"
    assert key not in url, "the key is in the URL"

    headers = {k.lower(): v for k, v in seen["headers"].items()}
    assert headers.get("x-goog-api-key") == key, "the key is not in the x-goog-api-key header"
    for name, value in headers.items():
        if name == "x-goog-api-key":
            continue
        assert key not in str(value), f"the key leaked into the {name} header"

    body = json.loads(seen["body"])
    config = body.get("generationConfig") or {}
    modalities = [str(m).upper() for m in (config.get("responseModalities") or [])]
    assert "TEXT" in modalities and "IMAGE" in modalities, (
        f"responseModalities must ask for TEXT and IMAGE, got {config.get('responseModalities')}"
    )
    parts = body.get("contents", [{}])[0].get("parts")
    assert parts == [{"text": "a cottage"}], (
        f"the request must carry the prompt and no reference image, got {parts}"
    )
    assert "inlineData" not in json.dumps(body) and "inline_data" not in json.dumps(body)

    out = tmp_path / "gem"
    gen.run(backend, kinds=["cottage"], out_root=out, batch="g1", variants=1)
    captured = capsys.readouterr()
    assert key not in captured.out and key not in captured.err, "the key reached stdout/stderr"
    for path in out.rglob("*"):
        if path.is_file():
            assert key.encode() not in path.read_bytes(), f"the key was written to {path.name}"

    def failing(url, headers, body):
        return 500, {}, b'{"error": {"message": "backend exploded"}}'

    broken = gb.GeminiBackend(key, transport=failing)
    with pytest.raises(Exception) as excinfo:
        broken.generate("a cottage", 1)
    assert key not in str(excinfo.value), "the key is in the error message"


# ---------------------------------------------------------------------------
# AC-6: the FLUX worker, its dimensions, its interpreter, no duplicated code
# ---------------------------------------------------------------------------

def test_artgen_ac6_flux_worker(monkeypatch, tmp_path):
    fw = _load("flux_worker")
    frg = _load("flux_room_gen")

    quantise = "def " + "quantise"
    palette_hex = "#" + "141" + "61f"
    for path in ART.rglob("*.py"):
        text = path.read_text()
        assert not re.search(rf"^\s*{quantise}", text, re.M), f"{path.name} copies quantise"
        assert palette_hex not in text.lower(), f"{path.name} copies the set-1 palette"

    assert fw._gen_size(320, 256) == (640, 512), (
        f"_gen_size(320, 256) is {fw._gen_size(320, 256)}, want (640, 512)"
    )
    gw, gh = fw._gen_size(320, 256)
    assert gw % 16 == 0 and gh % 16 == 0, f"_gen_size must stay on a 16 px grid, got {(gw, gh)}"
    assert fw._gen_size(256, 320) == (512, 640), "aspect is not preserved"

    recorded = {}

    class FakeFlux:
        @staticmethod
        def load_pipe(*args, **kwargs):
            return object(), object()

        @staticmethod
        def generate(*args, **kwargs):
            recorded["call"] = inspect.signature(frg.generate).bind(*args, **kwargs)
            return Image.new("RGB", (64, 64), (255, 255, 255))

    monkeypatch.setattr(fw, "frg", FakeFlux)
    image = fw.generate_image("a cottage", 11, size=HOUSE_SIZE)
    assert image.size == (64, 64), "generate_image did not return the pipeline's image"
    args = recorded["call"].arguments
    assert args["prompt"] == "a cottage"
    assert args["width"] == 640 and args["height"] == 512, (
        f"the worker generated at {args['width']}x{args['height']}, want the _gen_size dimensions"
    )

    out = tmp_path / "flux"
    proc = _cli(
        ["--backend", "flux", "--kinds", "cottage", "--batch", "f1",
         "--variants", "1", "--out-root", str(out)],
        env_extra={"SOU_FLUX_PYTHON": "/nonexistent/sou-flux/bin/python"},
    )
    message = (proc.stdout + proc.stderr).lower()
    assert proc.returncode != 0, "the flux backend ran without its interpreter"
    assert "interpreter" in message, f"no clear interpreter error:\n{proc.stdout}\n{proc.stderr}"
    assert "/nonexistent/sou-flux/bin/python" in message, (
        f"the error does not name the missing interpreter:\n{proc.stdout}\n{proc.stderr}"
    )
    assert not out.exists() or not any(out.rglob("*")), "the failed flux run wrote files"
