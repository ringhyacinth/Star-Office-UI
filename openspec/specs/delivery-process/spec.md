# delivery-process Specification

## Purpose

How work on the Lodge is planned, built, reviewed and released, and how OpenSpec keeps it
on course. Owner-only (`.github/never-paths.json`). The factory itself is defined in homelab-2nd
`agents/factory/CONTRACT.md` and `ENGINE.md`; this spec says how SOU uses it.

## Requirements

### Requirement: Every code change is a factory work order
Every change to this repo SHALL be a factory work order: a top-level issue in the Paperclip
project "Star Office UI" (company "Gulasz101 Homelab", prefix `GUL`) with a `spec` document and a
spec-gate card the owner accepts. The engine runs librarian, red, green, review, verify and gate
and opens the pull request from a `gul-<n>-<slug>` branch. The only exceptions MUST be changes
the owner makes or asks for directly in a session, which still go through a pull request.

#### Scenario: A stage agent finds work outside its order
- **WHEN** a stage agent notices a bug or improvement its spec does not name
- **THEN** it does not change it, and says so in its stage comment so the PM can file a work order

### Requirement: Work orders are traced to requirements
Every work order spec SHALL have an `OpenSpec` section that names the requirements it serves, as
`<capability>: <requirement title>`, and at least one `lodge-vision` requirement. A work order
that serves no existing requirement MUST carry a change that adds one, or it is drift and MUST
NOT be filed.

#### Scenario: Filing a work order
- **WHEN** the PM writes the `spec` document for a new SOU work order
- **THEN** its `OpenSpec` section lists the capabilities and requirement titles from `openspec/specs/` that the work serves

#### Scenario: Work with no requirement behind it
- **WHEN** a planned change matches no requirement in `openspec/specs/`
- **THEN** the PM writes a change with an ADDED requirement and the owner sees it on the spec-gate card before any code is written

### Requirement: Behaviour changes carry an OpenSpec change
A work order that adds, modifies or removes behaviour SHALL carry one OpenSpec change with id
`gul-<n>-<slug>` (the work order's number and branch slug): `proposal.md`, `tasks.md` and one delta
`specs/<capability>/spec.md` per capability it touches. The PM MUST write the delta text in the
spec document, and the builder MUST copy it into the repo word for word.

#### Scenario: A pure fix needs no change
- **WHEN** a work order only makes the code meet a requirement that already exists (a bug fix, a test, a refactor)
- **THEN** it carries no change, and its `OpenSpec` section names the requirement and scenario its checks prove

### Requirement: Changes are archived in the same pull request
The pull request of a work order with a change SHALL leave the change archived as
`openspec/changes/archive/<YYYY-MM-DD>-gul-<n>-<slug>/` with `openspec/specs/` updated to match
its deltas, so master's specs always describe master's code. No active change MUST be left behind.

#### Scenario: The standard OpenSpec acceptance criterion
- **WHEN** a work order carries a change
- **THEN** its spec has an AC whose check is `python3 scripts/openspec_check.py --change gul-<n>-<slug> --ac AC-<k>`
- **AND** its `allowedPaths` include `openspec/changes/archive/*-gul-<n>-<slug>/**` and `openspec/specs/<capability>/spec.md` for each touched capability

### Requirement: Owner-only specs
The `lodge-vision` and `delivery-process` capabilities and `openspec/config.yaml` SHALL change only
by the owner's hand: they MUST stay in `.github/never-paths.json`, so the factory gate refuses any
pull request that touches them. A work order that would need to change them MUST stop and ask the
owner on its Paperclip issue.

#### Scenario: A work order contradicts the vision
- **WHEN** a work order's plan conflicts with a `lodge-vision` requirement (a second projection, two houses for one agent, an interior drawn outside a house)
- **THEN** the PM does not file it and asks the owner on GUL-2572 or the issue instead

### Requirement: The gate checks the specs
`scripts/check.sh` SHALL run `python3 scripts/openspec_check.py`, which validates every spec,
active change and archived change offline (no network). A pull request MUST NOT merge while it fails.

#### Scenario: A malformed requirement
- **WHEN** a pull request adds a requirement with no SHALL or MUST, or with no scenario
- **THEN** `scripts/check.sh` fails and the `check` job is red

### Requirement: Review in a real browser
The PM SHALL review every SOU pull request in Chromium against `ov-v2` before merging, and MUST
check that the diff does what the change's deltas say and nothing else. A pull request whose code
does more than its spec, or less, MUST go back with concrete notes.

#### Scenario: Scope creep in a pull request
- **WHEN** a pull request changes behaviour that no delta of its change describes
- **THEN** the PM requests changes instead of merging

### Requirement: Releases
A release SHALL be a `vX.Y.Z` tag on master; the tag CI publishes the image and Flux deploys it
to https://lodge.voitech.dev. A release MUST be announced only once the tag CI is green, with a
screenshot next to `ov-v2`.

#### Scenario: Tagging a release
- **WHEN** the PM tags `vX.Y.Z` on master and the tag CI is green
- **THEN** the release comment carries a screenshot of the live page next to `ov-v2`

### Requirement: Public and secret-free
The repo and the Paperclip board are public. No artifact (issue, comment, spec, change, commit or
file) SHALL contain a secret, token, key or agent name.

#### Scenario: Writing a change
- **WHEN** an agent writes a proposal or delta
- **THEN** it contains no token, key, hostname of a private service or agent name
