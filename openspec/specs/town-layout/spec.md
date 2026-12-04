# town-layout Specification

## Purpose

Where things are in the town: plots, houses, roads and the cowork, as data. Code:
`frontend/v3/src/town.js` (pure, no Phaser), drawn by `src/town-view.js`. Positions are tile
coordinates (`TILE = 32`, `src/config.js`); pixel maths stays inside the renderer.

The GUL-2572 plan replaces the street grid with a plaza, a fountain, one dirt ring road, houses
outside the ring, tree clumps and a pond (work order GUL-2629, re-filed from GUL-2612). Until it
merges, the requirements below describe master.

## Requirements

### Requirement: Layout is pure data
The town layout SHALL be computed by pure functions (`layoutTown`, `buildTownGrid`, `townPath`)
from the list of agents alone: no Phaser, no DOM, no clock and no randomness, so the renderer and
the Node tests get the same answer.

#### Scenario: Same agents, same town
- **WHEN** `layoutTown` runs twice with the same agents
- **THEN** both results are identical

### Requirement: One plot per agent, stable for life
Each agent SHALL get one plot with one house whose kind comes from its room. A plot MUST be
decided by the agent's index alone, so adding agents never moves an existing house; the town
grows by adding plots, in rings around the centre (8, then 16, then 24 plots).

#### Scenario: A new agent arrives
- **WHEN** a ninth agent joins a town of eight
- **THEN** the first eight houses keep their tiles and the new house is added in the next ring

### Requirement: One cowork at the centre with a desk per agent
The centre of the town SHALL hold the plaza and the one cowork building, with one desk and seat
per agent and four shared spots (coffee bar, server rack, build bay, bookshelf). A desk MUST never
move once it exists.

#### Scenario: Desks for residents
- **WHEN** the town has five agents
- **THEN** the cowork has a desk with a seat for each of them

### Requirement: Walkable roads and doors
Every house door SHALL face the town centre and connect to a road, and `townPath` MUST find a
walkable path from any door to any cowork seat or shared spot.

#### Scenario: Walking to work
- **WHEN** a character needs to go from its door to its desk
- **THEN** `townPath` returns a path of walkable tiles from the door to the seat
