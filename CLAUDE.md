# Star Office UI fork (SOU) — agent instructions

`AGENTS.md` is a symlink to this file. Every agent working here reads the same text. Only
the owner edits it: it is a never-path (`.github/never-paths.json`) and the factory guard
refuses it to stage agents, so a work order spec never lists it in `allowedPaths`.

## What we are building

**The Lodge**: a pixel-art town that shows what the owner's AI agents are doing right now.
Agents `POST` events to the backend; a Phaser 4 scene turns them into little characters who
live in their own houses and walk to a shared cowork building to work.

It is a fun project, not a product. Judge every change by one question: does the screen
look more alive and more like the target picture?

### The target picture

- **Target:** Matejko's concept `ov-v2` (Paperclip GUL-2314, attachment
  `lodge-overview-v2`), as reinterpreted by the current plan on GUL-2572. A visual change is
  done when a screenshot of the real page in Chromium, next to `ov-v2`, moves toward it.
- **Two things must be visible:** the inside of each agent's house (cut-away or fading
  roof) and the agents working at desks in the shared cowork.
- **Camera:** isometric and top-down 3/4 are both allowed (owner, 2026-12-03); visibility of
  the interiors and the cowork matters more than the angle. One projection per town: every
  house, prop and tile in a scene shares it. Older docs that call isometric "closed"
  (`docs/v3-art-contract.md`, SOU-122) are superseded by this line.
- **One house per agent.** Its kind is the agent's registered room (`backend/tokens.py`,
  `docs/public-lodge.md`; the 11 kinds are `HOUSE_KINDS` in `frontend/v3/src/town.js`).
  The repo holds no agent names: an unregistered agent gets a `cottage`.
- **Activity is visible:** tool calls move the character between home and cowork, with a
  speech bubble saying what it is doing; idle agents live their home life
  (`frontend/v3/src/homelife.js`).

## OpenSpec is the contract

`openspec/specs/` is the written-down truth: `lodge-vision` says what the Lodge must become,
`delivery-process` says how work on it is done, and the other capabilities say what master
does today. When a plan, a spec document, a comment or your own idea disagrees with it, the
spec wins. That disagreement is **drift**: stop, and name the requirement it breaks on the
Paperclip issue.

- **Owner-only:** `lodge-vision`, `delivery-process`, `openspec/config.yaml` and
  `scripts/openspec_check.py` are never-paths. Changing them is the owner's call.
- **Every work order is traced.** Its `spec` document has an `OpenSpec` section naming each
  requirement it serves as `<capability>: <requirement title>`, at least one from
  `lodge-vision`. Work no requirement covers gets a change that ADDs one, so the owner sees it
  at the spec gate before any code exists.
- **A behaviour change carries one change**, id `gul-<n>-<slug>` (the branch slug):
  `proposal.md`, `tasks.md` and one delta `specs/<capability>/spec.md` per touched capability.
  The PM writes the delta in the spec document and the builder copies it word for word. The
  PR leaves it archived as `openspec/changes/archive/<YYYY-MM-DD>-gul-<n>-<slug>/` with
  `openspec/specs/` updated (`npx -y @fission-ai/openspec@2.3.0 archive gul-<n>-<slug> --yes`,
  or the same edit by hand). The spec then has:
  - AC: `python3 scripts/openspec_check.py --change gul-<n>-<slug> --ac AC-<k>`
  - `allowedPaths`: `openspec/changes/archive/*-gul-<n>-<slug>/**` and
    `openspec/specs/<capability>/spec.md` for each touched capability.
- **A pure fix** (code catching up with a requirement that exists) carries no change; its
  `OpenSpec` section names the scenario its checks prove.
- **Review checks scope:** the PR does what its requirements and deltas say, all of it and
  nothing else. Extra behaviour goes back as a change request, however nice it looks.
- **Format:** `### Requirement:` stating SHALL or MUST, then `#### Scenario:` with **WHEN** and
  **THEN** lines. `scripts/check.sh` validates every spec and change offline.

Work orders whose spec card was accepted before 2026-12-04 finish under their own spec; the
next work order touching the same capability brings `openspec/specs/` up to date.

## How work flows

The Paperclip board, company "Gulasz101 Homelab", prefix `GUL`, project **Star Office UI**
(`https://paperclip.voitech.dev`), is the record. It and this repo are public: no secrets,
tokens or keys in an issue, comment, commit or file.

- **Every code change is a factory work order** (homelab-2nd `agents/factory/CONTRACT.md`,
  `ENGINE.md`): a top-level issue in the Star Office UI project with a `spec` document, a
  spec-gate card the owner accepts, then the engine runs librarian, red, green, review,
  verify and gate, and opens the PR from a `gul-<n>-<slug>` branch. Every spec is traced to
  `openspec/specs/` (above).
- **Claude Code** (the Paperclip PM) plans against `openspec/specs/`, writes specs, reviews
  each PR in a real browser against `ov-v2` and against its OpenSpec deltas, merges SOU PRs and
  tags releases (GUL-2312). It holds every agent working on SOU to OpenSpec and files no work
  order that drifts.
- **The owner** merges any PR touching a never-path (`.github/never-paths.json`,
  `.github/CODEOWNERS`) and edits this file.
- **Andrzej** runs paid art batches and anything on the cluster or in `homelab-2nd`.
- **Matejko** makes concept art.

## If you are a factory stage agent

Your stage issue is the whole job. What saves your turns:

- **The turn cap is 40.** Read the files the spec names, then edit; skip surveying the repo.
- **Build exactly the requirements your spec names.** Read them in `openspec/specs/` first.
  Anything else you notice goes in your stage comment, for the PM to file; it stays out of the diff.
- **Write logs and scratch files inside the worktree.** The guard refuses `/tmp` and every
  path outside it, including inside an AC command (`tee /tmp/...` fails the stage).
- **Tests run with no network, no GPU and no display.** Browser checks (`scripts/v3/*_check.py`,
  headed Chromium via `uv run --with playwright`) stay out of `scripts/check.sh`.
- **`scripts/check.sh` is the gate** for every stage and for CI job `check`; run it before
  you hand off.

## Architecture

| Part | Where |
|---|---|
| Backend (Flask, port 19000) | `backend/app.py`, `backend/db.py`; Postgres in prod, SQLite locally |
| Event ingest and feed | `POST /events` (schema `backend/schemas/event_v1.json`, extra fields allowed), `GET /events/recent`. Types in use (new ones need no schema change): `session_start`, `session_end`, `tool_call`, `file_edit`, `command_run`, `code_completion`, `state_change`, `background_start`, `background_end` |
| Agent registry | `backend/tokens.py` (`register`, `set-room`, `list`, `revoke`), migrations 004-005; `/events/agents` and `/public/agents` carry `room` = house kind |
| Renderer | `frontend/v3/` — Phaser **4.2.1**, vendored, plain ES modules, served by Flask at `/v3/` |
| Town | `src/town.js` (layout as data: plots, roads, cowork, `HOUSE_KINDS`), `src/town-view.js` (drawing), `src/interiors.js` + `maps/interiors/` (rooms), `src/camera.js` (framing, zoom), `src/town-life.js` / `src/homelife.js` (who goes where) |
| Specs | `openspec/specs/<capability>/spec.md` (10 capabilities), `openspec/changes/archive/`, gate `scripts/openspec_check.py` |
| Art generator | `scripts/art/generate.py --backend gemini\|flux` (`--dry-run` prints prompts and cost, calls nothing); key from env `GEMINI_API_KEY` only |
| Reporters | `reporter/` (OpenChamber/OpenCode, Paperclip Claude Code); external: Hermes plugin, Claude Code plugin, Pi extension |

Renderer conventions: positions are tile coordinates (`TILE = 32`, `src/config.js`) and
pixel maths stays inside the renderer; depth sorts by feet y; `pixelArt: true`, integer
zoom. Event to activity mapping is plain data. Phaser 4 is not Phaser 3: check the vendored
skills in `.opencode/skills/` (also `.claude/skills`) or the docs MCP before using an API.

## Art rules

- **Engines:** paid image APIs are allowed when their terms let us ship the output (official
  Gemini API is the main engine; Ideogram's API is a candidate). FLUX.2-klein-4B (Apache-2.0)
  on the M1 Max is the fallback. Generate through `scripts/art/generate.py` so prompts,
  palette, size checks and manifests stay in one place.
- **Coherence beats detail:** one palette (`assets/generated/town/set1/palette.json`), one
  pixel scale, one light direction, one projection per town. Generate as sets.
- **Clean provenance:** prompts describe the object in our own words, with no game, anime or
  vehicle names and no brand marks or readable text; reference images come only from our
  own generated art. Never Qwen-Image-2.1 (research licence), non-commercial weights,
  Star-Office or LimeZu art as input, or the unofficial Gemini web bridge.
- **Files:** generated art lives under `assets/generated/` with a manifest next to each file
  (model, prompt, seed, post-process). New batches go in new files; shipped files stay.

## Running it

```bash
uv sync                      # the whole Python setup (pyproject.toml + uv.lock)
backend/run.sh               # backend on :19000, SQLite; / redirects to /v3/
scripts/check.sh             # the full gate: container contract, backend, art, renderer, reporter tests
curl -s -X POST http://127.0.0.1:19000/events -H 'Content-Type: application/json' \
  -d '{"version":1,"agent":"claude","event_type":"tool_call","timestamp":"2026-10-16T12:00:00Z","payload":{"tool":"Edit","status":"ok"}}'
```

`http://127.0.0.1:19000/v3/?agents=ada,bo,cy` shows a town with fake agents. Postgres legs:
`scripts/dev_postgres.sh start`, then `TEST_POSTGRES_URL=<printed url> uv run pytest backend/tests`.
Run the node tests as `node --test frontend/v3/tests/*.test.mjs` (a glob, not the directory).

## Releasing

Public read-only at https://lodge.voitech.dev; agents post to the private ingest with their
own token. Releasing is tagging `vX.Y.Z` on master: the tag CI publishes the image and Flux
deploys it. Announce a release only once the tag CI is green, with a screenshot next to
`ov-v2`. Cluster and gitops changes go to Andrzej; this repo never pushes to `homelab-2nd`.
