# lodge-vision Specification

## Purpose

What the Lodge is and what it must look like. Owner-only (`.github/never-paths.json`): every
other capability serves these requirements, and a work order that contradicts one is drift.
Source: AGENTS.md, the GUL-2572 plan (revision 5) and the owner's decisions of 2026-12-03.

This spec states the target. The other capabilities state what master does today, so a gap
between the two (for example, the cowork still has a roof) is planned work, not a contradiction.
A work order closes a gap; it never widens one.

## Requirements

### Requirement: A town of the owner's agents
The Lodge SHALL show the owner's AI agents as small pixel-art characters living in a town:
one house per agent around one shared cowork building where they work. It MUST stay a fun
project judged by one question: does the screen look more alive and more like the target picture.

#### Scenario: Agents appear as residents
- **WHEN** the page `/v3/` loads while agents have posted events
- **THEN** each agent appears as a character with its own house in the town
- **AND** the town has exactly one cowork building

#### Scenario: Fake agents for a local look
- **WHEN** a person opens `/v3/?agents=ada,bo,cy` on a local backend
- **THEN** the town shows three residents named ada, bo and cy without any posted event

### Requirement: The target picture
Visual work SHALL move the page toward Matejko's concept `ov-v2` (GUL-2314, attachment
`lodge-overview-v2`) as reinterpreted by the GUL-2572 plan. A visual change MUST be judged by a
Chromium screenshot of the real page next to `ov-v2`; passing tests or numeric checks alone
MUST NOT count as done.

#### Scenario: Reviewing a visual pull request
- **WHEN** a pull request changes what the town looks like
- **THEN** the reviewer opens the page in Chromium, takes a screenshot and puts it next to `ov-v2`
- **AND** the pull request is merged only if the screenshot moves toward `ov-v2`

### Requirement: House interiors are visible
Each agent's house SHALL let a person see inside it: a cut-away, or a roof or facade that fades
when the camera zooms into that house, showing the room with the agent in it. Interiors MUST
never be drawn outside a house.

#### Scenario: Zooming into a house
- **WHEN** the camera focuses one house or reaches the interior zoom
- **THEN** that house's roof or facade is gone and its room, furniture and resident show

#### Scenario: A closed house hides its room
- **WHEN** a house is viewed from outside at overview zoom
- **THEN** its room is not drawn through the house picture

### Requirement: Agents work at desks in the cowork
The cowork building SHALL show the agents working at desks: no roof at any zoom, desks facing
the camera, and a working agent seated at its own desk. At overview it MUST be the main picture.

#### Scenario: An agent starts working
- **WHEN** an agent posts a `tool_call` event
- **THEN** its character goes to the cowork and works at its desk, visible from the overview

### Requirement: One projection per town
Every house, prop, tile and interior in one town SHALL share one projection. Isometric and
top-down 3/4 are both allowed (owner, 2026-12-03); being able to see the interiors and the
cowork matters more than the angle. The GUL-2572 plan picks top-down 3/4; switching to
isometric MUST be an owner decision recorded as a change to this requirement.

#### Scenario: Adding art to the town
- **WHEN** a work order adds a house, prop, tile or interior
- **THEN** it is drawn in the town's projection, never in a second one

### Requirement: One house per agent
Every agent SHALL get exactly one house. Its kind MUST be the agent's registered room, one of
the 11 house kinds (`manor`, `mystery`, `ops`, `workshop`, `watchtower`, `library`, `writer`,
`career`, `atelier`, `sandstone`, `cottage`). An agent with no registered room MUST get a
`cottage`. The repo MUST hold no agent names: who the agents are is data in the database.

#### Scenario: An unregistered agent
- **WHEN** an agent with no registered room posts its first event
- **THEN** it gets a `cottage` house

### Requirement: Activity is visible
What an agent is doing SHALL be visible: tool calls move its character between home and the
cowork with a speech bubble saying what it is doing, and an idle agent lives its home life.

#### Scenario: A tool call shows in a bubble
- **WHEN** an agent posts a `tool_call` event for a file edit
- **THEN** its character moves to the cowork with a short bubble naming the action

#### Scenario: An idle agent goes home
- **WHEN** an agent has posted nothing for a while
- **THEN** its character ends up at home doing a home activity, not standing still at a desk

### Requirement: Coherent pixel art
The town SHALL look like one pixel-art set: one palette (`assets/generated/town/set1/palette.json`),
one pixel scale, one light direction, one projection. Coherence MUST beat detail: a better-looking
single asset that breaks the set is rejected.

#### Scenario: A new art batch
- **WHEN** a new art batch is wired into the renderer
- **THEN** it uses the set palette and the town projection and sits next to the existing art without a visible seam
