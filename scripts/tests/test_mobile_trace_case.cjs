'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {tapVisible} = require('../../backend/scripts/browser_trace_case_check.cjs');

const viewport = {width: 360, height: 800};

test('mobile finding action scrolls before measuring and taps once', async () => {
  const events = [];
  await tapVisible({
    scrollIntoViewIfNeeded() { events.push('scroll'); },
    boundingBox() {
      events.push('measure');
      return {x: 16, y: 752, width: 328, height: 48};
    },
    tap() { events.push('tap'); }
  }, viewport);
  assert.deepEqual(events, ['scroll', 'measure', 'tap']);
});

test('hidden, empty or clipped controls cannot submit a finding', async () => {
  const box = {x: 0, y: 0, width: 120, height: 44};
  for (const bounds of [null, {...box, width: 0}, {...box, x: -10},
    {...box, x: 250}, {...box, y: -8}, {...box, y: 770}]) {
    await assert.rejects(tapVisible({
      scrollIntoViewIfNeeded() {},
      boundingBox() { return bounds; },
      tap() { assert.fail('unexpected tap'); }
    }, viewport), /must fit on screen/);
  }
});
