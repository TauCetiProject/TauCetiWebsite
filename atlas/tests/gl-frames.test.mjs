// The GL renderer's frame loop (atlas/src/gl/context.js, FrameLoop) in plain Node, with a stub
// requestAnimationFrame: two kinds of request, a top-only frame never losing a pending map request. Then the map copy, and
// the renderer's state given back (graph-gl.js, captureState and restoreState).
//   node --test atlas/tests/gl-frames.test.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
function loop() {
  const queued = [], c = vm.createContext({requestAnimationFrame: f => { queued.push(f); return queued.length; }, cancelAnimationFrame: h => { queued[h - 1] = null; }});
  c.window = c;
  vm.runInContext(readFileSync(join(ROOT, 'atlas/src/gl/context.js'), 'utf8'), c);
  const drawn = [], L = new c.TauGL.FrameLoop(part => { drawn.push(part); L.drawn(part !== 'top'); });
  const tick = () => { const f = queued.shift(); if (f) f(); };
  return {L, drawn, tick, queued};
}

test('a map request draws the map; a top request only the top', () => {
  const {L, drawn, tick} = loop();
  L.request(); assert.ok(L.pending); tick(); assert.deepEqual(drawn, ['map']); assert.ok(!L.pending);
  L.request('top'); tick(); assert.deepEqual(drawn, ['map', 'top']);
});

test('a map request made while a top frame is queued is drawn in that same callback', () => {
  const {L, drawn, tick, queued} = loop();
  L.request('top'); L.request(); assert.equal(queued.length, 1, 'one frame asked for'); tick();
  assert.deepEqual(drawn, ['map']);
  L.request(); L.request('top'); tick(); assert.deepEqual(drawn, ['map', 'map']);
});

test('a top-only draw leaves a pending map request; a direct draw satisfies both', () => {
  const {L} = loop();
  L.request(); L.drawn(false); assert.ok(L.map, 'map still due'); assert.ok(!L.top);
  L.drawn(); assert.ok(!L.map && !L.top && !L.dirty);
  L.request('top'); assert.ok(!L.map && L.top);
});

test('stop cancels the frame and the requests; nothing is drawn after', () => {
  const {L, drawn, tick} = loop();
  L.request(); L.stop(); tick(); assert.deepEqual(drawn, []); assert.ok(!L.dirty);
  L.request(); tick(); assert.deepEqual(drawn, [], 'stopped: no frame asked for');
  // A request made while stopped is remembered: the first frame after start draws the map.
  L.start(); L.request('top'); tick(); assert.deepEqual(drawn, ['map']);
});

// ----- the corners mutation testing found -----
test('a map request asks for the top too; dirty follows either flag', () => {
  const {L, tick} = loop();
  assert.ok(!L.dirty);
  L.request(); assert.ok(L.map && L.top, 'map and top');
  tick(); assert.ok(!L.dirty);
  L.request('top'); assert.ok(L.dirty && !L.map, 'a top request alone is dirty');
  tick(); assert.ok(!L.dirty);
});

test('stop cancels the queued frame; a request while stopped asks for none; start lets requests through again', () => {
  const {L, drawn, tick, queued} = loop();
  L.request(); assert.equal(queued.length, 1);
  L.stop(); assert.equal(queued[0], null, 'cancelAnimationFrame called'); assert.ok(!L.pending);
  queued.length = 0;
  L.request(); L.request('top'); assert.equal(queued.length, 0, 'nothing asked for while stopped'); assert.ok(!L.pending);
  L.start(); L.request(); assert.equal(queued.length, 1); tick(); assert.deepEqual(drawn, ['map']);
});

test('a frame already handed out when stop came (its cancel too late) draws nothing', () => {
  const queued = [], c = vm.createContext({requestAnimationFrame: f => { queued.push(f); return queued.length; }, cancelAnimationFrame: () => {}});
  c.window = c;
  vm.runInContext(readFileSync(join(ROOT, 'atlas/src/gl/context.js'), 'utf8'), c);
  const drawn = [], L = new c.TauGL.FrameLoop(part => drawn.push(part));
  // A request while stopped sets its flags (start draws them) but the late frame still draws nothing.
  L.request(); L.stop(); L.request(); assert.ok(L.map); queued.shift()();
  assert.deepEqual(drawn, []);
});

test('a top request then a map request while queued: one frame, the map; then a top request alone: the top', () => {
  const {L, drawn, tick, queued} = loop();
  L.request('top'); assert.ok(L.top && !L.map);
  L.request(); assert.equal(queued.length, 1); assert.ok(L.map && L.top);
  tick(); assert.deepEqual(drawn, ['map']); assert.ok(!L.pending && !L.dirty);
  L.request('top'); tick(); assert.deepEqual(drawn, ['map', 'top']);
});

// The map copy (context.js, mapCopy) against a stub WebGL2 context that records its calls: the quad by default on every
// platform (the blit onto the canvas copied nothing on ANGLE/Direct3D 11's top-only frames, with no error), the blit
// only when a check asks for it.
function copier(error) {
  const calls = [], c = vm.createContext({});
  c.window = c;
  vm.runInContext(readFileSync(join(ROOT, 'atlas/src/gl/context.js'), 'utf8'), c);
  const gl = new Proxy({}, {get: (o, name) => typeof name !== 'string' ? undefined
    : /^[A-Z_0-9]+$/.test(name) ? name
    : (...args) => { calls.push(name); return name === 'getError' ? (calls.includes('blitFramebuffer') ? error : 'NO_ERROR') : name === 'isContextLost' ? false : {}; }});
  const copy = c.TauGL.mapCopy(gl), target = {width: 8, height: 4, fbo: {}, texture: {}};
  calls.length = 0;
  return {copy, target, calls};
}

test('the map copy: the quad by default, never a blit', () => {
  const {copy, target, calls} = copier('NO_ERROR');
  for (const how of [undefined, null, 'quad']) {
    calls.length = 0;
    assert.equal(copy.copy(target, how), 'quad');
    assert.ok(calls.includes('drawArrays') && !calls.includes('blitFramebuffer'), String(how));
  }
  calls.length = 0;
  assert.equal(copy.copy(target, 'linear'), 'quad');
  assert.ok(calls.includes('texParameteri') && !calls.includes('blitFramebuffer'));
});

test('the map copy: the blit when a check asks for it; a refused blit reported, not replaced', () => {
  let {copy, target, calls} = copier('NO_ERROR');
  assert.equal(copy.copy(target, 'blit'), 'blit');
  assert.ok(calls.includes('blitFramebuffer') && !calls.includes('drawArrays'));
  ({copy, target, calls} = copier('INVALID_OPERATION'));
  assert.equal(copy.copy(target, 'blit'), 'refused');
  calls.length = 0;
  assert.equal(copy.copy(target, 'blit'), 'refused');
  assert.ok(!calls.includes('blitFramebuffer') && !calls.includes('drawArrays'));
  assert.equal(copy.copy(target), 'quad');
});

// The renderer's state (graph-gl.js, captureState, restoreState) on a graph with no canvas: its own methods over the few
// fields they read, drawing nothing.
function stateful() {
  const c = vm.createContext({performance: {now: () => 1000}}), diskAt = [];
  c.window = c;
  for (const file of ['context', 'camera', 'disk', 'graph-gl']) vm.runInContext(readFileSync(join(ROOT, `atlas/src/gl/${file}.js`), 'utf8'), c);
  const g = Object.create(c.TauGraphGL.prototype);
  Object.assign(g, {
    universe: {byId: new Map([['a', {}]]), starEdges: [{}, {}], constellationEdges: [{}], disk: {outer: 50}, guides: {inner: 20}},
    selectedId: 'a', selectedLinkId: 'star:1', hoveredId: 'a', hoveredLinkId: 'roadmap:0', diskState: 'closed', ruleInner: 20,
    landedCounts: new Map(), liveItems: [], liveClocks: new Map(), testClock: 1000,
    captureCamera: () => ({k: 1}), restoreCamera() {}, scheduleRender() {}, render() { diskAt.push(this.ruleInnerAt(this.now())); }
  });
  return {g, diskAt};
}

test('restoreState gives back the hovered and the selected link; a link this universe lacks is dropped', () => {
  const {g} = stateful(), held = JSON.parse(JSON.stringify(g.captureState()));
  assert.equal(held.hoveredLinkId, 'roadmap:0');
  g.hoveredLinkId = null; g.selectedLinkId = null;
  g.restoreState(held);
  assert.equal(g.hoveredLinkId, 'roadmap:0'); assert.equal(g.selectedLinkId, 'star:1');
  g.restoreState({...held, hoveredLinkId: 'roadmap:1', selectedLinkId: 'star:2'});
  assert.equal(g.hoveredLinkId, null); assert.equal(g.selectedLinkId, null);
});

test('the open pull requests\' clocks are kept from setLive on: a state\'s age survives a repeated list, a change starts it, a restore gives it back', () => {
  const {g} = stateful(), item = (key, state, fresh = false) => ({key, roadmapId: 'a', number: 1, state, fresh});
  const stars = () => JSON.parse(JSON.stringify(g.captureState().stars));
  g.setLive([item('p', 'open'), item('q', 'open', true), {...item('r', 'open'), roadmapId: 'not here'}]);
  assert.deepEqual(stars(), {p: {state: 'open', age: 0, born: 0}, q: {state: 'new', age: 0, born: 0}});
  g.testClock = 3000; g.setLive([item('p', 'closed'), item('q', 'open')]);
  g.testClock = 9000; g.setLive([item('p', 'closed'), item('q', 'open')]);
  const held = JSON.parse(JSON.stringify(g.captureState()));
  assert.deepEqual(held.stars, {p: {state: 'closed', age: 6000, born: 8000}, q: {state: 'open', age: 6000, born: 8000}});
  g.setLive([]); assert.deepEqual(stars(), {});
  g.testClock = 20000; g.restoreState(held);
  assert.deepEqual(stars(), held.stars);
});

test('a closed disk restored while it opens is closed at once and stays closed, its sector rules too', () => {
  const {g, diskAt} = stateful(), held = JSON.parse(JSON.stringify(g.captureState()));
  g.setDisk('open', true); g.testClock = 1200;
  assert.ok(g.ruleInnerAt(g.now()) > 20 && g.diskTween && g.diskAnimating, 'under way');
  g.restoreState(held);
  assert.deepEqual(diskAt, [20]); assert.equal(g.diskState, 'closed'); assert.ok(!g.diskTween && !g.ruleTween && !g.diskAnimating);
  g.testClock = 9000; assert.equal(g.ruleInnerAt(g.now()), 20);
});
