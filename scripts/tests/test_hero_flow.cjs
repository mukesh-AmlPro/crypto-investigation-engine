'use strict';
const test = require('node:test'); const assert = require('node:assert/strict'); const fs = require('node:fs'); const path = require('node:path');
require('../../frontend/heroflow.js');
const {project, start} = globalThis.amlproHeroFlow;
const html = fs.readFileSync(path.join(__dirname, '../../frontend/home.html'), 'utf8');
const points = [...html.matchAll(/class="hf-n [a-z]" data-id="([a-z]+)" data-p="([^"]+)"/g)].map(m => [m[1], m[2].split(',').map(Number)]);

test('the drawing in the page is exactly the flat view', () => {
  assert.equal(points.length, 7);
  for (const [id, p] of points) {
    const q = project(p, start(true));
    assert.ok(html.includes(`transform="translate(${Math.round(q.x)} ${Math.round(q.y)})"`) || Math.abs(q.x % 1) === 0.5 || Math.abs(q.y % 1) === 0.5, id);
  }
});

test('every point stays inside the frame in both views and at each end of the rotation', () => {
  for (const view of [start(true), start(false), {...start(false), yaw: 1.25}, {...start(false), yaw: -1.25}]) {
    for (const [id, p] of points) { const q = project(p, view); assert.ok(q.x > 20 && q.x < 620 && q.y > 20 && q.y < 385, `${id} ${JSON.stringify(q)}`); }
  }
});

test('nearer points are drawn larger in 3D only', () => {
  const near = project([0, 0, 5], start(false)), far = project([0, 0, -5], start(false));
  assert.ok(near.k > far.k); assert.equal(project([0, 0, 5], start(true)).k, 1);
});
