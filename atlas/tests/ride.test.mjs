// A ride along a selected link (src/graph.js, rideLink): which end it goes to, and the camera's path there.
//   node --test atlas/tests/ride.test.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';

const SOURCE = join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'graph.js');
const sandbox = {window: {}, d3: {}};
vm.runInNewContext(readFileSync(SOURCE, 'utf8'), sandbox, {filename: 'graph.js'});
const {rideEnd, ridePath} = sandbox.window.TauGraph;

const view = {x0: 0, y0: 0, x1: 100, y1: 100}, centre = [50, 50];
const a = {id: 'a', x: 40, y: 50}, b = {id: 'b', x: 90, y: 50}, far = {id: 'far', x: 900, y: 50};

test('both ends in view: the end that is not the object whose links are shown', () => {
  assert.equal(rideEnd([a, b], view, centre, 'a').id, 'b');
  assert.equal(rideEnd([a, b], view, centre, 'b').id, 'a');
  // Neither is the owner (a link of a pinned list): the farther from the centre.
  assert.equal(rideEnd([a, b], view, centre, 'c').id, 'b');
});

test('an end out of view: the one farther from the centre, even the owner', () => {
  assert.equal(rideEnd([a, far], view, centre, 'a').id, 'far');
  assert.equal(rideEnd([far, a], view, centre, 'far').id, 'far');
});

test('the path ends at the far end at the starting scale, and dips no further than a quarter of it', () => {
  for (const length of [50, 800, 8000, 80000]) {
    const k = 2, side = 800, path = ridePath([0, 0], [length, 0], k, side), go = path.interpolate([0, 0, side / k], [length, 0, side / k]);
    const near = (got, want) => want.forEach((v, i) => assert.ok(Math.abs(got[i] - v) <= 1e-9 * Math.max(1, Math.abs(v)), `${got} for ${want}`));
    near(go(0), [0, 0, side / k]);
    near(go(1), [length, 0, side / k]);
    assert.ok(path.kMid <= k && path.kMid >= k / 4, `kMid ${path.kMid}`);
    // The widest view, mid-way, is the dip's: k / kMid times the start's.
    assert.ok(Math.abs(go(.5)[2] - side / k * k / path.kMid) < 1e-9);
    assert.ok(path.duration >= 600 && path.duration <= 1800);
  }
  // A ride within the chart hardly zooms out; a long one dips to a quarter.
  assert.equal(ridePath([0, 0], [100, 0], 1, 800).kMid, 1);
  assert.equal(ridePath([0, 0], [100000, 0], 1, 800).kMid, .25);
});
