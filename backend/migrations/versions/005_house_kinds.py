"""house kinds replace room types in the agent registry (GUL-2337)

Revision ID: 005_house_kinds
Revises: 004_agent_registry
Create Date: 2026-11-30

``agents.room_type`` now holds one of the renderer's 11 **house kinds**
(``frontend/v3/src/town.js HOUSE_KINDS``), not one of the old room types. The
column keeps its name: 004 created it and every read path (``/events/agents``,
``/public/agents``) passes the value straight to the renderer.

The old values map onto the house that room is drawn as, so an existing row does
not lose its look:

============================  ==========================  =======================
old room type                 house kind                  downgrades back to
============================  ==========================  =======================
garage                        workshop                    garage
serverroom                    ops                         serverroom
factory                       cottage                     factory
tokenden                      cottage                     factory
mystery / career / writer     unchanged                   unchanged
spaceship, anything else      NULL                        NULL
============================  ==========================  =======================

A house kind that has no room of its own (manor, watchtower, library, atelier,
sandstone) becomes NULL on the way down. Hoodies are untouched in both
directions. Values are data, so this is an UPDATE, not a schema change.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005_house_kinds"
down_revision: Union[str, None] = "004_agent_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The 11 kinds of town.js HOUSE_KINDS: what a row may hold at head.
HOUSE_KINDS = (
    "manor", "mystery", "ops", "workshop", "watchtower",
    "library", "writer", "career", "atelier", "sandstone", "cottage",
)

# room type (004) -> house kind (head)
UPGRADE = {
    "garage": "workshop",
    "serverroom": "ops",
    "factory": "cottage",
    "tokenden": "cottage",
    "mystery": "mystery",
    "career": "career",
    "writer": "writer",
    "spaceship": None,
}

# house kind (head) -> room type (004)
DOWNGRADE = {
    "workshop": "garage",
    "ops": "serverroom",
    "cottage": "factory",
    "manor": None,
    "watchtower": None,
    "library": None,
    "atelier": None,
    "sandstone": None,
    "mystery": "mystery",
    "career": "career",
    "writer": "writer",
}


def _map(bind, mapping: dict, keep: Sequence[str], default=None) -> None:
    """Run ``mapping`` over ``agents.room_type``, then NULL everything outside ``keep``."""
    for old, new in mapping.items():
        bind.execute(
            sa.text("UPDATE agents SET room_type = :new WHERE room_type = :old"),
            {"new": new, "old": old},
        )
    params = {f"k{i}": value for i, value in enumerate(keep)}
    params["default"] = default
    placeholders = ", ".join(f":k{i}" for i in range(len(keep)))
    bind.execute(
        sa.text(
            "UPDATE agents SET room_type = :default "
            f"WHERE room_type IS NOT NULL AND room_type NOT IN ({placeholders})"
        ),
        params,
    )


def upgrade() -> None:
    _map(op.get_bind(), UPGRADE, HOUSE_KINDS)


def downgrade() -> None:
    _map(op.get_bind(), DOWNGRADE, ("garage", "serverroom", "factory", "mystery",
                                    "tokenden", "career", "writer"))
