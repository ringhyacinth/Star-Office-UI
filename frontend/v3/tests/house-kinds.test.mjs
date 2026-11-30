// GUL-2337 (red): the renderer keeps the house kind and still names a room type.
// rooms.js holds one personality per agent (workshop, manor, … from the registry);
// houseKindOf is what a plot is drawn as, roomTypeFor is the room map a house stands in,
// and town-view builds its town from townAgentsFor(names) instead of bare names.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import {
  houseKindOf, roomTypeFor, setPersonalities, clearPersonalities, ROOM_TYPES, townAgentsFor,
} from '../src/rooms.js';
import { layoutTown } from '../src/town.js';

const TOWN_VIEW = readFileSync(new URL('../src/town-view.js', import.meta.url), 'utf8');

test('AC-4: rooms.js keeps the house kind and only maps it to a room type', () => {
  clearPersonalities();
  setPersonalities([
    { agent: 'agent-0', room: { type: 'workshop' } },
    { agent: 'agent-1', room: { type: 'garage' } },
    { agent: 'agent-2', room: { type: 'manor' } },
    { agent: 'agent-3', room: { type: 'spaceship' } },
    { agent: 'agent-4', room: null },
    { agent: 'agent-5', room: { type: 'ops' } },
    { agent: 'agent-6', room: { type: 'cottage' } },
    { agent: 'agent-7', room: { type: 'mystery' } },
    { agent: 'agent-8', room: { type: 'writer' } },
  ]);

  // houseKindOf: the new name wins, an old room name still maps, anything else is a cottage.
  assert.equal(houseKindOf('agent-0'), 'workshop', 'a workshop stays a workshop');
  assert.equal(houseKindOf('agent-1'), 'workshop', 'a garage is drawn as a workshop');
  assert.equal(houseKindOf('agent-2'), 'manor', 'a manor stays a manor');
  assert.equal(houseKindOf('agent-3'), 'cottage', 'an unknown kind is a cottage');
  assert.equal(houseKindOf('agent-4'), 'cottage', 'a null room is a cottage');
  assert.equal(houseKindOf('never-seen'), 'cottage', 'an unseen agent is a cottage');

  // roomTypeFor: the room whose prop set and zones a house uses.
  assert.equal(roomTypeFor('agent-0'), 'garage', 'workshop uses the garage room');
  assert.equal(roomTypeFor('agent-1'), 'garage', 'garage uses the garage room');
  assert.equal(roomTypeFor('agent-2'), 'factory', 'manor uses the factory room');
  assert.equal(roomTypeFor('agent-3'), 'factory', 'unknown uses the factory room');
  assert.equal(roomTypeFor('agent-4'), 'factory', 'null uses the factory room');

  assert.equal(roomTypeFor('agent-5'), 'serverroom', 'ops uses the server room');
  assert.equal(roomTypeFor('agent-6'), 'factory', 'cottage uses the factory room');
  assert.equal(roomTypeFor('agent-7'), 'mystery', 'mystery keeps its own room');
  assert.equal(roomTypeFor('agent-8'), 'writer', 'writer keeps its own room');

  for (const name of ['agent-0', 'agent-1', 'agent-2', 'agent-3', 'agent-4',
    'agent-5', 'agent-6', 'agent-7', 'agent-8', 'never-seen']) {
    const room = roomTypeFor(name);
    assert.ok(ROOM_TYPES.includes(room), `${name}: ${room} is not in ROOM_TYPES`);
  }

  // townAgentsFor carries the kind into the layout, from the personalities only.
  assert.deepEqual(
    townAgentsFor(['agent-0', 'agent-2']),
    [{ name: 'agent-0', room: 'workshop' }, { name: 'agent-2', room: 'manor' }],
  );
  assert.deepEqual(
    layoutTown(townAgentsFor(['agent-0', 'agent-2'])).plots.map((p) => p.kind),
    ['workshop', 'manor'],
  );

  // and the town view is where that list is fed to the layout.
  assert.ok(
    TOWN_VIEW.includes('layoutTown(townAgentsFor('),
    "town-view.js does not build its town with layoutTown(townAgentsFor(...))",
  );
});
