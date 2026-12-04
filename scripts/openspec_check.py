#!/usr/bin/env python3
"""Offline OpenSpec gate for the Lodge (GUL-2572 baseline, delivery-process spec).

Two uses:

    python3 scripts/openspec_check.py
        Validate the whole openspec/ tree: every spec in openspec/specs/, every active
        change in openspec/changes/ and every archived one. scripts/check.sh runs this.

    python3 scripts/openspec_check.py --change gul-2650-plaza --ac AC-3
        The standard acceptance criterion of a factory work order that carries a change.
        Prints `AC-3: PASS` only when the whole tree is valid, the change is archived as
        openspec/changes/archive/<YYYY-MM-DD>-gul-2650-plaza/, and openspec/specs/ already
        holds what its deltas say (ADDED and MODIFIED blocks present word for word, REMOVED
        and renamed-from requirements gone). Otherwise `AC-3: FAIL <reason>`, exit 1.

The format is OpenSpec's (schema spec-driven), checked strictly: a requirement says SHALL or
MUST and has at least one `#### Scenario:` with WHEN and THEN. Stdlib only, no network, so it
runs inside factory stages. The upstream CLI (`npx -y @fission-ai/openspec@2.3.0 validate
--all --strict`) checks the same shape; this script is the gate.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CAPABILITY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
CHANGE_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ARCHIVED = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)$")
REQ_HEAD = re.compile(r"^### Requirement:[ \t]*(.*?)[ \t]*$")
SCEN_HEAD = re.compile(r"^#### Scenario:[ \t]*(.*?)[ \t]*$")
NORMATIVE = re.compile(r"\b(SHALL|MUST)\b")
DELTA_HEAD = re.compile(r"^## (ADDED|MODIFIED|REMOVED|RENAMED) Requirements[ \t]*$")
MAX_STATEMENT = 500  # the upstream CLI's strict limit for a requirement's text
RENAME_LINE =re.compile(r"^\s*-\s*(FROM|TO):\s*`?### Requirement:[ \t]*(.*?)`?[ \t]*$")


# ---------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------

def sections(text: str, level: str) -> list[tuple[str, list[str]]]:
    """Split text into (heading line, body lines) at headings of exactly `level` (`## `)."""
    out: list[tuple[str, list[str]]] = []
    head, body = "", []
    for line in text.splitlines():
        if line.startswith(level) and not line.startswith(level + "#"):
            out.append((head, body))
            head, body = line.rstrip(), []
        else:
            body.append(line)
    out.append((head, body))
    return out


def requirement_blocks(lines: list[str]) -> list[tuple[str, list[str]]]:
    """(name, block lines including the heading) for each `### Requirement:` in lines."""
    blocks: list[tuple[str, list[str]]] = []
    for line in lines:
        m = REQ_HEAD.match(line)
        if m:
            blocks.append((m.group(1), [line.rstrip()]))
        elif line.startswith("### ") or line.startswith("## "):
            blocks.append(("", [line]))  # a foreign heading ends the block
        elif blocks:
            blocks[-1][1].append(line.rstrip())
    return [b for b in blocks if b[0] or REQ_HEAD.match(b[1][0])]


def normalise(block: list[str]) -> str:
    return "\n".join(line.rstrip() for line in block).strip()


def requirement_problems(where: str, name: str, block: list[str]) -> list[str]:
    problems = []
    if not name:
        return [f"{where}: a `### Requirement:` heading has no name"]
    body: list[str] = []
    scenarios: list[tuple[str, list[str]]] = []
    for line in block[1:]:
        m = SCEN_HEAD.match(line)
        if m:
            scenarios.append((m.group(1), []))
        elif scenarios:
            scenarios[-1][1].append(line)
        else:
            body.append(line)
    statement = " ".join(line.strip() for line in body if line.strip())
    if not NORMATIVE.search(statement):
        problems.append(f"{where}: requirement {name!r} has no SHALL or MUST before its first scenario")
    if len(statement) > MAX_STATEMENT:
        problems.append(f"{where}: requirement {name!r} is over {MAX_STATEMENT} characters; split it "
                        "(upstream `openspec validate --strict` refuses it too)")
    if not scenarios:
        problems.append(f"{where}: requirement {name!r} has no `#### Scenario:`")
    for scen, lines in scenarios:
        text = "\n".join(lines)
        if not scen:
            problems.append(f"{where}: requirement {name!r} has a scenario with no name")
        if "**WHEN**" not in text or "**THEN**" not in text:
            problems.append(f"{where}: scenario {scen!r} of {name!r} needs a **WHEN** and a **THEN** line")
    return problems


def duplicate_problems(where: str, names: list[str]) -> list[str]:
    seen, out = set(), []
    for n in names:
        if n in seen:
            out.append(f"{where}: requirement {n!r} appears twice")
        seen.add(n)
    return out


# ---------------------------------------------------------------------------
# specs
# ---------------------------------------------------------------------------

def parse_spec(path: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Requirements of a main spec by name, and the problems found."""
    where = str(path.relative_to(path.parents[3])) if len(path.parents) > 3 else str(path)
    text = path.read_text(encoding="utf-8")
    problems = []
    if not text.startswith("# "):
        problems.append(f"{where}: must start with a `# <capability> Specification` title")
    parts = {head: body for head, body in sections(text, "## ")}
    purpose = parts.get("## Purpose")
    if purpose is None or not "\n".join(purpose).strip():
        problems.append(f"{where}: needs a non-empty `## Purpose` section")
    reqs_body = parts.get("## Requirements")
    if reqs_body is None:
        problems.append(f"{where}: needs a `## Requirements` section")
        return {}, problems
    blocks = requirement_blocks(reqs_body)
    if not blocks:
        problems.append(f"{where}: `## Requirements` holds no `### Requirement:`")
    problems += duplicate_problems(where, [n for n, _ in blocks])
    reqs = {}
    for name, block in blocks:
        problems += requirement_problems(where, name, block)
        reqs[name] = block
    return reqs, problems


def load_specs(root: Path) -> tuple[dict[str, dict[str, list[str]]], list[str]]:
    specs_dir = root / "openspec" / "specs"
    specs, problems = {}, []
    if not specs_dir.is_dir():
        return {}, [f"openspec/specs/ is missing under {root}"]
    for d in sorted(p for p in specs_dir.iterdir() if p.is_dir()):
        if not CAPABILITY.match(d.name):
            problems.append(f"openspec/specs/{d.name}: a capability name is kebab-case")
        f = d / "spec.md"
        if not f.is_file():
            problems.append(f"openspec/specs/{d.name}: has no spec.md")
            continue
        reqs, probs = parse_spec(f)
        specs[d.name] = reqs
        problems += probs
    if not specs:
        problems.append("openspec/specs/ holds no capability")
    return specs, problems


# ---------------------------------------------------------------------------
# changes
# ---------------------------------------------------------------------------

def parse_delta(path: Path, where: str) -> tuple[dict[str, list], list[str]]:
    """{'ADDED': [(name, block)], 'MODIFIED': [...], 'REMOVED': [name], 'RENAMED': [(from, to)]}."""
    text = path.read_text(encoding="utf-8")
    delta: dict[str, list] = {"ADDED": [], "MODIFIED": [], "REMOVED": [], "RENAMED": []}
    problems = []
    found = False
    for head, body in sections(text, "## "):
        if not head:
            continue
        m = DELTA_HEAD.match(head)
        if not m:
            problems.append(f"{where}: unknown section {head!r}; use ## ADDED|MODIFIED|REMOVED|RENAMED Requirements")
            continue
        found = True
        kind = m.group(1)
        if kind == "RENAMED":
            pending = None
            for line in body:
                rm = RENAME_LINE.match(line)
                if not rm:
                    continue
                if rm.group(1) == "FROM":
                    pending = rm.group(2)
                elif pending is None:
                    problems.append(f"{where}: a RENAMED `TO:` line has no `FROM:` before it")
                else:
                    delta["RENAMED"].append((pending, rm.group(2)))
                    pending = None
            if pending is not None:
                problems.append(f"{where}: RENAMED {pending!r} has no `TO:` line")
            continue
        blocks = requirement_blocks(body)
        if not blocks:
            problems.append(f"{where}: `## {kind} Requirements` holds no `### Requirement:`")
        problems += duplicate_problems(where, [n for n, _ in blocks])
        for name, block in blocks:
            if kind == "REMOVED":
                delta["REMOVED"].append(name)
            else:
                problems += requirement_problems(where, name, block)
                delta[kind].append((name, block))
    if not found:
        problems.append(f"{where}: holds no ## ADDED|MODIFIED|REMOVED|RENAMED Requirements section")
    return delta, problems


def check_change(cdir: Path, specs: dict, active: bool) -> tuple[dict[str, dict], list[str]]:
    """Validate one change directory. Active changes are also checked against the main specs."""
    rel = f"openspec/changes/{'archive/' if not active else ''}{cdir.name}"
    problems = []
    proposal = cdir / "proposal.md"
    if not proposal.is_file():
        problems.append(f"{rel}: has no proposal.md")
    else:
        text = proposal.read_text(encoding="utf-8")
        for head in ("## Why", "## What Changes"):
            if not re.search(rf"^{re.escape(head)}[ \t]*$", text, re.M):
                problems.append(f"{rel}/proposal.md: needs a `{head}` section")
    tasks = cdir / "tasks.md"
    if not tasks.is_file():
        problems.append(f"{rel}: has no tasks.md")
    elif not re.search(r"^\s*- \[[ xX]\] ", tasks.read_text(encoding="utf-8"), re.M):
        problems.append(f"{rel}/tasks.md: lists no `- [ ]` task")
    deltas: dict[str, dict] = {}
    sdir = cdir / "specs"
    files = sorted(sdir.glob("*/spec.md")) if sdir.is_dir() else []
    if not files:
        problems.append(f"{rel}: has no delta specs/<capability>/spec.md")
    for f in files:
        cap = f.parent.name
        where = f"{rel}/specs/{cap}/spec.md"
        if not CAPABILITY.match(cap):
            problems.append(f"{where}: a capability name is kebab-case")
        delta, probs = parse_delta(f, where)
        deltas[cap] = delta
        problems += probs
        if not active:
            continue
        main = specs.get(cap, {})
        for name, _ in delta["ADDED"]:
            if name in main:
                problems.append(f"{where}: ADDED {name!r} already exists in openspec/specs/{cap}")
        for name, _ in delta["MODIFIED"]:
            if name not in main:
                problems.append(f"{where}: MODIFIED {name!r} is not in openspec/specs/{cap}")
        for name in delta["REMOVED"]:
            if name not in main:
                problems.append(f"{where}: REMOVED {name!r} is not in openspec/specs/{cap}")
        for old, _new in delta["RENAMED"]:
            if old not in main:
                problems.append(f"{where}: RENAMED {old!r} is not in openspec/specs/{cap}")
    return deltas, problems


def change_dirs(root: Path) -> tuple[list[Path], list[Path]]:
    cdir = root / "openspec" / "changes"
    if not cdir.is_dir():
        return [], []
    active = sorted(p for p in cdir.iterdir() if p.is_dir() and p.name != "archive")
    adir = cdir / "archive"
    archived = sorted(p for p in adir.iterdir() if p.is_dir()) if adir.is_dir() else []
    return active, archived


def validate_tree(root: Path) -> tuple[dict, list[str]]:
    specs, problems = load_specs(root)
    active, archived = change_dirs(root)
    for d in active:
        if not CHANGE_ID.match(d.name):
            problems.append(f"openspec/changes/{d.name}: a change id is kebab-case")
        problems += check_change(d, specs, active=True)[1]
    for d in archived:
        if not ARCHIVED.match(d.name):
            problems.append(f"openspec/changes/archive/{d.name}: name it <YYYY-MM-DD>-<change-id>")
        problems += check_change(d, specs, active=False)[1]
    return specs, problems


def applied_problems(change_id: str, root: Path, specs: dict) -> list[str]:
    """The archived change's deltas, compared with the main specs they were merged into."""
    active, archived = change_dirs(root)
    hits = [d for d in archived if (m := ARCHIVED.match(d.name)) and m.group(2) == change_id]
    if not hits:
        if any(d.name == change_id for d in active):
            return [f"change {change_id} is still active: archive it into openspec/changes/archive/"]
        return [f"no change {change_id} in openspec/changes/archive/"]
    if len(hits) > 1:
        return [f"change {change_id} is archived twice: {', '.join(d.name for d in hits)}"]
    deltas, problems = check_change(hits[0], specs, active=False)
    for cap, delta in deltas.items():
        main = specs.get(cap)
        if main is None:
            problems.append(f"openspec/specs/{cap}/spec.md is missing; the change's deltas were not applied")
            continue
        for kind in ("ADDED", "MODIFIED"):
            for name, block in delta[kind]:
                if name not in main:
                    problems.append(f"{kind} {name!r} is not in openspec/specs/{cap}/spec.md")
                elif normalise(main[name]) != normalise(block):
                    problems.append(f"{kind} {name!r} in openspec/specs/{cap}/spec.md differs from the change's delta")
        for name in delta["REMOVED"]:
            if name in main:
                problems.append(f"REMOVED {name!r} is still in openspec/specs/{cap}/spec.md")
        for old, new in delta["RENAMED"]:
            if old in main:
                problems.append(f"RENAMED-from {old!r} is still in openspec/specs/{cap}/spec.md")
            if new not in main:
                problems.append(f"RENAMED-to {new!r} is not in openspec/specs/{cap}/spec.md")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=ROOT, help="repo root (default: this repo)")
    ap.add_argument("--change", help="change id gul-<n>-<slug> that must be archived and applied")
    ap.add_argument("--ac", help="acceptance criterion id to report, e.g. AC-3 (with --change)")
    args = ap.parse_args(argv)
    if args.ac and not re.match(r"^AC-[1-9][0-9]*$", args.ac):
        ap.error("--ac must look like AC-3")
    if args.ac and not args.change:
        ap.error("--ac needs --change")

    specs, problems = validate_tree(args.root)
    if args.change:
        if not CHANGE_ID.match(args.change):
            ap.error("--change must be a kebab-case change id like gul-2650-plaza")
        problems += applied_problems(args.change, args.root, specs)

    if args.ac:
        if problems:
            print(f"{args.ac}: FAIL {problems[0]}" + (f" (+{len(problems) - 1} more)" if len(problems) > 1 else ""))
            for p in problems:
                print(f"  - {p}", file=sys.stderr)
            return 1
        print(f"{args.ac}: PASS")
        return 0

    for p in problems:
        print(f"openspec: {p}")
    if problems:
        print(f"openspec: FAILED ({len(problems)} problem{'s' if len(problems) != 1 else ''})")
        return 1
    n = sum(len(r) for r in specs.values())
    print(f"openspec: OK ({len(specs)} capabilities, {n} requirements)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
