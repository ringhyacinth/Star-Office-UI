// AC-6 of GUL-2336: the renderer loads in Node and the page uses it. town-view.js must
// not touch Phaser at the top level, so Node can import it without a browser.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('AC-6: town-view.js imports in Node and exports a Town with the Building members', async () => {
  delete globalThis.Phaser;

  let mod;
  try {
    mod = await import('../src/town-view.js');
  } catch (err) {
    assert.fail(`importing frontend/v3/src/town-view.js in Node (no Phaser global) threw: ${err.message}`);
  }

  assert.equal(typeof mod.Town, 'function', 'town-view.js exports a class Town');
  assert.equal(typeof mod.Town.prototype.addOffice, 'function', 'Town.prototype.addOffice is a method');

  for (const name of ['bounds', 'worldBounds']) {
    const desc = Object.getOwnPropertyDescriptor(mod.Town.prototype, name);
    assert.ok(desc && typeof desc.get === 'function', `Town.prototype has a ${name} getter`);
  }
});

test('AC-6: main.js builds a Town by default and keeps the corridor fallback', () => {
  const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
  assert.ok(main.includes('new Town('), "main.js contains 'new Town('");
  assert.ok(main.includes('corridor'), "main.js contains 'corridor' (the ?layout=corridor fallback)");
  assert.ok(main.includes('new Building('), "main.js still contains 'new Building('");
});
