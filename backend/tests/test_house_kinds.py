"""GUL-2337 (red): the agent registry speaks house kinds, not room types.

The renderer already names 11 house kinds (``frontend/v3/src/town.js``
``HOUSE_KINDS``). This suite pins the registry to that same list and pins the
004 -> 005 data mapping in both directions. The renderer half of the contract
lives in ``frontend/v3/tests/house-kinds.test.mjs``.

Run:  uv run pytest backend/tests/test_house_kinds.py -q
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(BACKEND_DIR)
ALEMBIC_INI = os.path.join(BACKEND_DIR, "alembic.ini")
TOWN_JS = os.path.join(REPO_ROOT, "frontend", "v3", "src", "town.js")
sys.path.insert(0, BACKEND_DIR)

import tokens  # noqa: E402

# The 11 house kinds of GUL-2330's spec, in the order town.js lists them.
KINDS = [
    "manor", "mystery", "ops", "workshop", "watchtower",
    "library", "writer", "career", "atelier", "sandstone", "cottage",
]


def town_house_kinds():
    """HOUSE_KINDS as town.js declares it — the list the registry has to match."""
    with open(TOWN_JS, encoding="utf-8") as fh:
        src = fh.read()
    block = re.search(r"export const HOUSE_KINDS\s*=\s*\[(.*?)\]", src, re.S)
    assert block, "town.js has no HOUSE_KINDS array"
    return re.findall(r"['\"]([a-z-]+)['\"]", block.group(1))


class _Db(unittest.TestCase):
    """A scratch SQLite database of its own, driven through Alembic."""

    def setUp(self) -> None:
        import db

        self.db = db
        self.workdir = tempfile.mkdtemp(prefix="gul2337-")
        self.url = f"sqlite:///{os.path.join(self.workdir, 'registry.db')}"
        self._env = mock.patch.dict(
            os.environ, {"DATABASE_URL": self.url, "ALEMBIC_SKIP_FILECONFIG": "1"}
        )
        self._env.start()
        db.shutdown()

    def tearDown(self) -> None:
        self.db.shutdown()
        self._env.stop()
        shutil.rmtree(self.workdir, ignore_errors=True)

    def config(self) -> "Config":
        config = Config(ALEMBIC_INI)
        config.set_main_option("sqlalchemy.url", self.url)
        return config

    def alembic(self, action: str, revision: str) -> None:
        getattr(command, action)(self.config(), revision)

    def insert_agent(self, name: str, room_type, hoodie) -> None:
        engine = sa.create_engine(self.url)
        try:
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "INSERT INTO agents (name, agent_type, room_type, hoodie) "
                        "VALUES (:n, 'guest', :r, :h)"
                    ),
                    {"n": name, "r": room_type,
                     "h": None if hoodie is None else json.dumps(hoodie)},
                )
        finally:
            engine.dispose()

    def rooms(self) -> dict:
        engine = sa.create_engine(self.url)
        try:
            with engine.connect() as conn:
                rows = conn.execute(
                    sa.text("SELECT name, room_type, hoodie FROM agents ORDER BY name")
                ).fetchall()
        finally:
            engine.dispose()
        return {
            name: (room, json.loads(hoodie) if isinstance(hoodie, str) else hoodie)
            for name, room, hoodie in rows
        }

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            code = tokens.main(list(argv), out=out)
        return code, out.getvalue(), err.getvalue()


class RegistryKindsTest(_Db):
    def test_ac1_registry_accepts_the_house_kinds(self) -> None:
        self.assertEqual(
            list(tokens.HOUSE_KINDS), town_house_kinds(),
            "tokens.HOUSE_KINDS is not town.js HOUSE_KINDS in the same order",
        )
        self.assertEqual(list(tokens.HOUSE_KINDS), KINDS, "the 11 house kinds")
        self.assertFalse(hasattr(tokens, "ROOM_TYPES"), "tokens.py still exports ROOM_TYPES")

        self.alembic("upgrade", "head")

        code, _out, err = self.cli("register", "agent-0", "--room", "workshop")
        self.assertEqual(code, 0, f"register --room workshop exited {code}: {err.strip()}")

        code, _out, err = self.cli("set-room", "agent-1", "--room", "MANOR")
        self.assertEqual(code, 0, f"set-room --room MANOR exited {code}: {err.strip()}")

        rooms = self.rooms()
        self.assertEqual(rooms["agent-0"][0], "workshop", "register stored the wrong kind")
        self.assertEqual(rooms["agent-1"][0], "manor", "set-room stored the wrong kind")

        for old in ("garage", "serverroom", "factory", "tokenden", "spaceship"):
            with self.subTest(room=old):
                code, _out, err = self.cli("set-room", "agent-1", "--room", old)
                self.assertEqual(code, 1, f"set-room --room {old} was accepted")
                for kind in KINDS:
                    self.assertIn(
                        kind, err, f"rejecting {old!r} does not list the kind {kind!r}"
                    )
                self.assertEqual(
                    self.rooms()["agent-1"][0], "manor",
                    f"a rejected --room {old} changed the stored value",
                )


class UpgradeMappingTest(_Db):
    def test_ac2_upgrade_maps_stored_room_types(self) -> None:
        self.alembic("upgrade", "004_agent_registry")

        cases = [
            ("garage", "workshop"),
            ("serverroom", "ops"),
            ("factory", "cottage"),
            ("tokenden", "cottage"),
            ("mystery", "mystery"),
            ("career", "career"),
            ("writer", "writer"),
            ("spaceship", None),
            (None, None),
        ]
        hoodies = {}
        for i, (old, _expected) in enumerate(cases):
            name = f"agent-{i}"
            hoodies[name] = {"h": 10 + i, "s": 0.8, "v": 0.9}
            self.insert_agent(name, old, hoodies[name])

        self.alembic("upgrade", "head")

        rooms = self.rooms()
        for i, (old, expected) in enumerate(cases):
            name = f"agent-{i}"
            self.assertEqual(
                rooms[name][0], expected,
                f"room_type {old!r} became {rooms[name][0]!r}, expected {expected!r}",
            )
            self.assertEqual(rooms[name][1], hoodies[name], f"{name} lost its hoodie")

        heads = ScriptDirectory.from_config(self.config()).get_heads()
        self.assertEqual(heads, ["005_house_kinds"], f"head is {heads}")


class DowngradeMappingTest(_Db):
    def test_ac3_downgrade_maps_back_to_room_types(self) -> None:
        self.alembic("upgrade", "head")

        # kind at head -> room_type after downgrade -> kind after a second upgrade
        cases = [
            ("workshop", "garage", "workshop"),
            ("ops", "serverroom", "ops"),
            ("cottage", "factory", "cottage"),
            ("manor", None, None),
            ("watchtower", None, None),
            ("mystery", "mystery", "mystery"),
            (None, None, None),
        ]
        for i, (kind, _down, _up) in enumerate(cases):
            self.insert_agent(f"agent-{i}", kind, None)

        self.alembic("downgrade", "004_agent_registry")
        rooms = self.rooms()
        for i, (kind, expected, _up) in enumerate(cases):
            self.assertEqual(
                rooms[f"agent-{i}"][0], expected,
                f"head value {kind!r} became {rooms[f'agent-{i}'][0]!r} on downgrade, "
                f"expected {expected!r}",
            )

        self.alembic("upgrade", "head")
        rooms = self.rooms()
        for i, (kind, _down, expected) in enumerate(cases):
            self.assertEqual(
                rooms[f"agent-{i}"][0], expected,
                f"second upgrade gave {rooms[f'agent-{i}'][0]!r}, expected {expected!r}",
            )


if __name__ == "__main__":
    unittest.main()
