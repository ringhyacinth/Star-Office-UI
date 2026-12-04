"""scripts/openspec_check.py: the offline OpenSpec gate (GUL-2572 baseline).

Run: uv run pytest scripts/tests -q
"""

from __future__ import annotations

import importlib.util
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("openspec_check", REPO / "scripts" / "openspec_check.py")
oc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oc)

SPEC = """\
# town Specification

## Purpose

The town.

## Requirements

### Requirement: Houses
Each agent SHALL have one house.

#### Scenario: One agent
- **WHEN** one agent joins
- **THEN** the town has one house

### Requirement: Roads
Roads MUST connect every door.

#### Scenario: A door
- **WHEN** a house is placed
- **THEN** its door touches a road
"""

ADDED = """\
### Requirement: Fountain
The plaza SHALL hold one fountain.

#### Scenario: Any town
- **WHEN** the town is laid out
- **THEN** it has one fountain
"""


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text), encoding="utf-8")


def change(root: Path, where: str, delta: str) -> None:
    write(root, f"{where}/proposal.md", "# x\n\n## Why\nGUL-1.\n\n## What Changes\n- a fountain\n")
    write(root, f"{where}/tasks.md", "- [x] AC-1 fountain\n")
    write(root, f"{where}/specs/town/spec.md", delta)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    write(tmp_path, "openspec/specs/town/spec.md", SPEC)
    return tmp_path


def run(root: Path, *args: str, capsys=None) -> tuple[int, str]:
    rc = oc.main(["--root", str(root), *args])
    return rc, capsys.readouterr().out if capsys else ""


def test_the_repo_baseline_is_valid(capsys):
    rc, out = run(REPO, capsys=capsys)
    assert rc == 0, out
    assert "openspec: OK" in out


def test_the_owner_only_capabilities_exist():
    for cap in ("lodge-vision", "delivery-process"):
        assert (REPO / "openspec" / "specs" / cap / "spec.md").is_file()


def test_a_valid_tree_passes(tree, capsys):
    assert run(tree, capsys=capsys)[0] == 0


def test_a_requirement_without_shall_or_must_fails(tree, capsys):
    write(tree, "openspec/specs/town/spec.md", SPEC.replace("Each agent SHALL have", "Each agent has"))
    rc, out = run(tree, capsys=capsys)
    assert rc == 1
    assert "'Houses' has no SHALL or MUST" in out


def test_a_requirement_without_a_scenario_fails(tree, capsys):
    text = SPEC.split("#### Scenario: One agent")[0] + SPEC.split("the town has one house\n")[1]
    write(tree, "openspec/specs/town/spec.md", text)
    rc, out = run(tree, capsys=capsys)
    assert rc == 1
    assert "'Houses' has no `#### Scenario:`" in out


def test_a_scenario_needs_when_and_then(tree, capsys):
    write(tree, "openspec/specs/town/spec.md", SPEC.replace("- **THEN** its door touches a road", "- it works"))
    rc, out = run(tree, capsys=capsys)
    assert rc == 1
    assert "needs a **WHEN** and a **THEN**" in out


def test_an_overlong_requirement_fails(tree, capsys):
    write(tree, "openspec/specs/town/spec.md", SPEC.replace("one house.", "one house. " + "x " * 260))
    rc, out = run(tree, capsys=capsys)
    assert rc == 1
    assert "over 500 characters" in out


def test_an_active_change_that_adds_an_existing_requirement_fails(tree, capsys):
    change(tree, "openspec/changes/gul-1-fountain", "## ADDED Requirements\n\n" + SPEC.split("## Requirements\n\n")[1])
    rc, out = run(tree, capsys=capsys)
    assert rc == 1
    assert "ADDED 'Houses' already exists" in out


def test_the_ac_fails_while_the_change_is_active(tree, capsys):
    change(tree, "openspec/changes/gul-1-fountain", "## ADDED Requirements\n\n" + ADDED)
    rc, out = run(tree, "--change", "gul-1-fountain", "--ac", "AC-3", capsys=capsys)
    assert rc == 1
    assert out.startswith("AC-3: FAIL change gul-1-fountain is still active")


def test_the_ac_fails_when_the_change_is_missing(tree, capsys):
    rc, out = run(tree, "--change", "gul-1-fountain", "--ac", "AC-3", capsys=capsys)
    assert rc == 1
    assert out.startswith("AC-3: FAIL no change gul-1-fountain")


def test_the_ac_fails_when_archived_but_not_applied(tree, capsys):
    change(tree, "openspec/changes/archive/2026-12-04-gul-1-fountain", "## ADDED Requirements\n\n" + ADDED)
    rc, out = run(tree, "--change", "gul-1-fountain", "--ac", "AC-3", capsys=capsys)
    assert rc == 1
    assert "ADDED 'Fountain' is not in openspec/specs/town/spec.md" in out


def test_the_ac_passes_when_archived_and_applied(tree, capsys):
    change(tree, "openspec/changes/archive/2026-12-04-gul-1-fountain", "## ADDED Requirements\n\n" + ADDED)
    write(tree, "openspec/specs/town/spec.md", SPEC + "\n" + ADDED)
    rc, out = run(tree, "--change", "gul-1-fountain", "--ac", "AC-3", capsys=capsys)
    assert (rc, out) == (0, "AC-3: PASS\n")


def test_a_modified_requirement_must_match_word_for_word(tree, capsys):
    modified = "## MODIFIED Requirements\n\n### Requirement: Roads\nRoads MUST connect every door twice.\n\n" \
               "#### Scenario: A door\n- **WHEN** a house is placed\n- **THEN** its door touches a road\n"
    change(tree, "openspec/changes/archive/2026-12-04-gul-2-roads", modified)
    rc, out = run(tree, "--change", "gul-2-roads", "--ac", "AC-1", capsys=capsys)
    assert rc == 1
    assert "MODIFIED 'Roads' in openspec/specs/town/spec.md differs" in out


def test_a_removed_requirement_must_be_gone(tree, capsys):
    change(tree, "openspec/changes/archive/2026-12-04-gul-3-noroads",
           "## REMOVED Requirements\n\n### Requirement: Roads\n**Reason**: plaza only\n")
    rc, out = run(tree, "--change", "gul-3-noroads", "--ac", "AC-1", capsys=capsys)
    assert rc == 1
    assert "REMOVED 'Roads' is still in" in out


def test_an_archive_folder_needs_a_date(tree, capsys):
    change(tree, "openspec/changes/archive/gul-1-fountain", "## ADDED Requirements\n\n" + ADDED)
    rc, out = run(tree, capsys=capsys)
    assert rc == 1
    assert "name it <YYYY-MM-DD>-<change-id>" in out
