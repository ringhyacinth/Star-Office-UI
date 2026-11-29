/**
 * homelife.test.mjs — red-stage contract tests for frontend/v3/src/homelife.js
 * (GUL-2331, Lodge v4 T10: what an agent does at home, random but repeatable).
 *
 * homelife.js is pure logic/data: no Phaser, no DOM, no Math.random(), no
 * Date.now(). Time is always an argument, so everything here runs under bare
 * `node --test` in any process time zone.
 *
 * Every test name starts with its AC id so the factory checks can select it
 * with --test-name-pattern="^AC-n:".
 */
'use strict';

import test from 'node:test';
import assert from 'node:assert/strict';

import {
  HOME_KINDS,
  SHARED_ACTIVITIES,
  SPOTS,
  activitiesFor,
  dayScheduleFor,
  homeActivity,
  layoutVariant,
} from '../src/homelife.js';

const WARSAW_TZ = 'Europe/Warsaw';
const MIN = 60 * 1000;
const HOUR = 60 * MIN;

// The table in the spec, in order (tokenden is dropped).
const EXPECTED_KINDS = [
  'manor',
  'mystery',
  'ops',
  'workshop',
  'watchtower',
  'library',
  'writer',
  'career',
  'atelier',
  'sandstone',
  'cottage',
];

const EXPECTED_SHARED_IDS = [
  'sleep',
  'nap',
  'read',
  'cook',
  'eat',
  'cat',
  'plants',
  'tv',
];

const POSES = new Set(['stand', 'sit', 'lie', 'walk']);
const DATE = '2027-05-12';
const DAYS = ['2027-05-11', '2027-05-12', '2027-05-13'];

// ---------------------------------------------------------------------------
// Helpers. Warsaw wall-clock <-> UTC via Intl only, so the result is the same
// under TZ=UTC, TZ=America/New_York or any other process time zone.
// ---------------------------------------------------------------------------

const partsFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: WARSAW_TZ,
  hourCycle: 'h23',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

function warsawParts(ms) {
  const out = {};
  for (const part of partsFmt.formatToParts(new Date(ms))) {
    if (part.type !== 'literal') out[part.type] = Number(part.value);
  }
  return out;
}

function offsetAt(ms) {
  const wholeSecond = Math.floor(ms / 1000) * 1000;
  const p = warsawParts(wholeSecond);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - wholeSecond;
}

/** UTC instant of a Warsaw wall-clock time on a 'YYYY-MM-DD' date. */
function warsawWallToUtc(dateStr, hour = 0, minute = 0) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const wall = Date.UTC(y, m - 1, d, hour, minute, 0);
  let utc = wall - offsetAt(wall);
  utc = wall - offsetAt(utc);
  return utc;
}

function warsawDateOf(ms) {
  const p = warsawParts(ms);
  return `${String(p.year).padStart(4, '0')}-${String(p.month).padStart(2, '0')}-${String(p.day).padStart(2, '0')}`;
}

function addDays(dateStr, n) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d) + n * 86400000);
  return `${String(t.getUTCFullYear()).padStart(4, '0')}-${String(t.getUTCMonth() + 1).padStart(2, '0')}-${String(t.getUTCDate()).padStart(2, '0')}`;
}

function names(count) {
  return Array.from({ length: count }, (_, i) => `agent-${i}`);
}

function idOf(activity) {
  return typeof activity === 'string' ? activity : activity.id;
}

function idsOf(list) {
  assert.ok(Array.isArray(list), `expected an array of activities, got ${typeof list}`);
  return list.map(idOf);
}

function ownIdsFor(kind) {
  const shared = new Set(EXPECTED_SHARED_IDS);
  return idsOf(activitiesFor(kind)).filter((id) => !shared.has(id));
}

function assertScheduleShape(schedule, dateStr, ctx) {
  assert.ok(Array.isArray(schedule) && schedule.length > 0, `${ctx}: expected a non-empty schedule`);
  const expectedStart = warsawWallToUtc(dateStr, 0, 0);
  const expectedEnd = warsawWallToUtc(addDays(dateStr, 1), 0, 0);
  assert.equal(schedule[0].startMs, expectedStart, `${ctx}: schedule must start at Warsaw midnight`);
  assert.equal(
    schedule[schedule.length - 1].endMs,
    expectedEnd,
    `${ctx}: schedule must end at the next Warsaw midnight`,
  );
  for (let i = 0; i < schedule.length; i++) {
    const seg = schedule[i];
    assert.ok(Number.isFinite(seg.startMs) && Number.isFinite(seg.endMs), `${ctx}[${i}]: finite startMs/endMs`);
    assert.ok(seg.startMs < seg.endMs, `${ctx}[${i}]: segment ${seg.id} has startMs >= endMs`);
    const duration = seg.endMs - seg.startMs;
    if (i === schedule.length - 1) {
      assert.ok(duration > 0 && duration <= 20 * MIN, `${ctx}[last]: last segment lasts ${duration / MIN} min, expected >0 and <=20`);
    } else {
      assert.ok(duration >= 5 * MIN && duration <= 20 * MIN, `${ctx}[${i}]: segment ${seg.id} lasts ${duration / MIN} min, expected 5..20`);
    }
    if (i > 0) {
      assert.equal(seg.startMs, schedule[i - 1].endMs, `${ctx}[${i}]: gap/overlap after segment ${i - 1}`);
    }
  }
}

// ---------------------------------------------------------------------------
// AC-1 — activity data
// ---------------------------------------------------------------------------

test('AC-1: home kinds, shared activities, per-kind activities and spots', () => {
  assert.deepEqual([...HOME_KINDS], EXPECTED_KINDS, 'HOME_KINDS must be the 11 table kinds in order');
  assert.deepEqual(idsOf(SHARED_ACTIVITIES), EXPECTED_SHARED_IDS, 'SHARED_ACTIVITIES must be the 8 shared ids');

  const spots = new Set(SPOTS);
  for (const kind of EXPECTED_KINDS) {
    const activities = activitiesFor(kind);
    assert.ok(Array.isArray(activities) && activities.length > 0, `${kind}: activitiesFor returned no array`);
    for (const activity of activities) {
      assert.ok(activity && typeof activity === 'object', `${kind}: activity is not an object`);
      const id = idOf(activity);
      assert.equal(typeof id, 'string', `${kind}: activity id must be a string`);
      assert.ok(POSES.has(activity.pose), `${kind}/${id}: pose ${JSON.stringify(activity.pose)} not in stand/sit/lie/walk`);
      assert.ok(spots.has(activity.spot), `${kind}/${id}: spot ${JSON.stringify(activity.spot)} not listed in SPOTS`);
      assert.ok(
        activity.prop === null || typeof activity.prop === 'string',
        `${kind}/${id}: prop must be a string or null, got ${typeof activity.prop}`,
      );
    }

    const ids = idsOf(activities);
    assert.equal(new Set(ids).size, ids.length, `${kind}: activity ids are not unique`);
    for (const sharedId of EXPECTED_SHARED_IDS) {
      assert.ok(ids.includes(sharedId), `${kind}: missing shared activity ${sharedId}`);
    }
    const own = ids.filter((id) => !EXPECTED_SHARED_IDS.includes(id));
    assert.ok(own.length >= 2 && own.length <= 3, `${kind}: has ${own.length} own activities, expected 2 or 3`);
    assert.equal(activities.length, EXPECTED_SHARED_IDS.length + own.length, `${kind}: unexpected duplicate/shared activity count`);
  }

  assert.deepEqual(
    activitiesFor('spaceship'),
    activitiesFor('cottage'),
    "an unknown kind must fall back to cottage's activities",
  );
});

// ---------------------------------------------------------------------------
// AC-2 — schedule shape and determinism
// ---------------------------------------------------------------------------

test('AC-2: schedule covers the Warsaw day, segments are 5..20 minutes, and it is deterministic', () => {
  for (const name of names(10)) {
    for (const kind of EXPECTED_KINDS) {
      const ctx = `${name}/${kind}`;
      const schedule = dayScheduleFor(name, kind, DATE);
      assertScheduleShape(schedule, DATE, ctx);
      assert.deepEqual(dayScheduleFor(name, kind, DATE), schedule, `${ctx}: second call must be deep-equal`);
    }
  }

  const instant = warsawWallToUtc(DATE, 12, 37);
  for (const name of names(3)) {
    for (const kind of EXPECTED_KINDS) {
      const a = homeActivity(name, kind, instant);
      const b = homeActivity(name, kind, instant);
      assert.deepEqual(b, a, `${name}/${kind}: homeActivity must be deterministic for the same instant`);
      assert.ok(a.startMs <= instant && instant < a.endMs, `${name}/${kind}: homeActivity must contain the instant`);
      assert.equal(warsawDateOf(a.startMs), DATE, `${name}/${kind}: schedule day must be the Warsaw date of the instant`);
    }
  }
});

// ---------------------------------------------------------------------------
// AC-3 — no repeated activity back to back
// ---------------------------------------------------------------------------

test('AC-3: no consecutive repeat across days (sleep may repeat at night)', () => {
  for (const name of names(20)) {
    for (const kind of EXPECTED_KINDS) {
      for (const day of DAYS) {
        const schedule = dayScheduleFor(name, kind, day);
        const ctx = `${name}/${kind}/${day}`;
        for (let i = 1; i < schedule.length; i++) {
          const prev = schedule[i - 1];
          const cur = schedule[i];
          if (prev.id === cur.id) {
            assert.equal(cur.id, 'sleep', `${ctx}[${i}]: repeated activity ${JSON.stringify(cur.id)} (only sleep may repeat)`);
          }
        }
        const previousDay = addDays(day, -1);
        const previous = dayScheduleFor(name, kind, previousDay);
        const last = previous[previous.length - 1];
        const first = schedule[0];
        if (last.id === first.id) {
          assert.equal(first.id, 'sleep', `${ctx}: first activity repeats the previous day's last (${JSON.stringify(first.id)})`);
        }
      }
    }
  }
});

// ---------------------------------------------------------------------------
// AC-4 — same kind, different life
// ---------------------------------------------------------------------------

test('AC-4: agents of the same kind rarely act in sync during the day', () => {
  const agents = names(5);
  const from = warsawWallToUtc(DATE, 7, 0);
  const to = warsawWallToUtc(DATE, 22, 0);
  const samples = [];
  for (let t = from; t < to; t += MIN) samples.push(t);

  for (const kind of EXPECTED_KINDS) {
    const schedules = new Map();
    const idsByAgent = new Map();
    for (const agent of agents) {
      schedules.set(agent, dayScheduleFor(agent, kind, DATE));
      const ids = samples.map((t) => idOf(homeActivity(agent, kind, t)));
      idsByAgent.set(agent, ids);
    }

    for (let i = 0; i < agents.length; i++) {
      for (let j = i + 1; j < agents.length; j++) {
        const a = agents[i];
        const b = agents[j];
        const ctx = `${kind}: ${a} vs ${b}`;
        assert.notDeepEqual(schedules.get(a), schedules.get(b), `${ctx}: day schedules must not be deep-equal`);
        let same = 0;
        const idsA = idsByAgent.get(a);
        const idsB = idsByAgent.get(b);
        for (let k = 0; k < samples.length; k++) if (idsA[k] === idsB[k]) same++;
        const ratio = same / samples.length;
        assert.ok(ratio <= 0.35, `${ctx}: same activity in ${(ratio * 100).toFixed(1)}% of samples (max 35%)`);
      }
    }
  }
});

// ---------------------------------------------------------------------------
// AC-5 — time-of-day weights
// ---------------------------------------------------------------------------

test('AC-5: nights sleep, mornings cook/eat, days are awake, evenings are cosy', () => {
  const windows = {
    night: { fromHour: 1, toHour: 5, stepMin: 5 },
    morning: { fromHour: 7, toHour: 9, stepMin: 5 },
    day: { fromHour: 10, toHour: 17, stepMin: 5 },
    evening: { fromHour: 19, toHour: 22, stepMin: 5 },
  };

  const counts = {
    night: { total: 0, sleep: 0 },
    morning: { total: 0, cookEat: 0 },
    day: { total: 0, sleepNap: 0 },
    evening: { total: 0, good: 0 },
  };

  for (const kind of EXPECTED_KINDS) {
    const own = new Set(ownIdsFor(kind));
    for (const agent of names(50)) {
      for (const [windowName, w] of Object.entries(windows)) {
        const from = warsawWallToUtc(DATE, w.fromHour, 0);
        const to = warsawWallToUtc(DATE, w.toHour, 0);
        for (let t = from; t < to; t += w.stepMin * MIN) {
          const id = idOf(homeActivity(agent, kind, t));
          const c = counts[windowName];
          c.total++;
          if (windowName === 'night' && id === 'sleep') c.sleep++;
          if (windowName === 'morning' && (id === 'cook' || id === 'eat')) c.cookEat++;
          if (windowName === 'day' && (id === 'sleep' || id === 'nap')) c.sleepNap++;
          if (windowName === 'evening' && (id === 'tv' || id === 'read' || own.has(id))) c.good++;
        }
      }
    }
  }

  const night = counts.night.sleep / counts.night.total;
  assert.ok(night >= 0.75, `01:00-05:00 sleep ${(night * 100).toFixed(1)}%, expected >=75%`);

  const morning = counts.morning.cookEat / counts.morning.total;
  assert.ok(morning >= 0.35, `07:00-09:00 cook/eat ${(morning * 100).toFixed(1)}%, expected >=35%`);

  const day = counts.day.sleepNap / counts.day.total;
  assert.ok(day <= 0.1, `10:00-17:00 sleep/nap ${(day * 100).toFixed(1)}%, expected <=10%`);

  const evening = counts.evening.good / counts.evening.total;
  assert.ok(evening >= 0.5, `19:00-22:00 tv/read/own ${(evening * 100).toFixed(1)}%, expected >=50%`);
});

// ---------------------------------------------------------------------------
// AC-6 — Warsaw clock and DST
// ---------------------------------------------------------------------------

test('AC-6: DST days have 23/25 hours and 00:30 Warsaw belongs to the new day', () => {
  for (const kind of EXPECTED_KINDS) {
    for (const name of names(5)) {
      const spring = dayScheduleFor(name, kind, '2027-03-28');
      const springStart = warsawWallToUtc('2027-03-28', 0, 0);
      assert.equal(spring[0].startMs, springStart, `${name}/${kind}: spring schedule start`);
      assert.equal(
        spring[spring.length - 1].endMs - spring[0].startMs,
        23 * HOUR,
        `${name}/${kind}: 2027-03-28 must cover 23 hours`,
      );

      const autumn = dayScheduleFor(name, kind, '2027-10-31');
      const autumnStart = warsawWallToUtc('2027-10-31', 0, 0);
      assert.equal(autumn[0].startMs, autumnStart, `${name}/${kind}: autumn schedule start`);
      assert.equal(
        autumn[autumn.length - 1].endMs - autumn[0].startMs,
        25 * HOUR,
        `${name}/${kind}: 2027-10-31 must cover 25 hours`,
      );
    }
  }

  // 2027-05-11T22:30:00Z == 2027-05-12 00:30 Europe/Warsaw.
  const instant = Date.parse('2027-05-11T22:30:00Z');
  assert.equal(warsawDateOf(instant), '2027-05-12', 'sanity: the instant is on the Warsaw 12th');
  for (const kind of EXPECTED_KINDS) {
    for (const name of names(5)) {
      const ctx = `${name}/${kind}`;
      const activity = homeActivity(name, kind, instant);
      const newDay = dayScheduleFor(name, kind, '2027-05-12');
      const match = newDay.find(
        (seg) => seg.id === activity.id && seg.startMs === activity.startMs && seg.endMs === activity.endMs,
      );
      assert.ok(match, `${ctx}: 00:30 Warsaw must return a segment of 2027-05-12, not 2027-05-11`);
      assert.ok(activity.startMs <= instant && instant < activity.endMs, `${ctx}: segment must contain the instant`);
      assert.equal(warsawDateOf(activity.startMs), '2027-05-12', `${ctx}: segment starts on the new Warsaw day`);
    }
  }
});

// ---------------------------------------------------------------------------
// AC-7 — layout variants
// ---------------------------------------------------------------------------

test('AC-7: layoutVariant is deterministic, in range, and spreads every kind over 0..2', () => {
  for (const kind of EXPECTED_KINDS) {
    for (const name of names(30)) {
      const v = layoutVariant(name, kind, 3);
      assert.ok(Number.isInteger(v), `${name}/${kind}: layoutVariant must return an integer, got ${v}`);
      assert.ok(v >= 0 && v < 3, `${name}/${kind}: variant ${v} outside 0..2`);
      assert.equal(layoutVariant(name, kind, 3), v, `${name}/${kind}: layoutVariant must be deterministic`);
    }

    const seen = new Set();
    for (const name of names(30)) seen.add(layoutVariant(name, kind, 3));
    assert.deepEqual([...seen].sort((a, b) => a - b), [0, 1, 2], `${kind}: expected every variant 0,1,2 to be used`);

    for (const name of names(5)) {
      for (const count of [1, 2, 5]) {
        const v = layoutVariant(name, kind, count);
        assert.ok(Number.isInteger(v) && v >= 0 && v < count, `${name}/${kind}: variant ${v} outside 0..${count - 1}`);
      }
    }
  }
});
