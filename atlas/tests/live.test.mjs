// The live galaxy's look-ups (src/live.js) against a stand-in GitHub and snapshot, on a fake clock:
//   node --test atlas/tests/live.test.mjs
// With no snapshot address the requests must be exactly those of live.js before snapshots
// (atlas/tests/fixtures/live/live-before-snapshots.js, a frozen copy of main's at 50ecd28).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SOURCE = readFileSync(join(ROOT, 'atlas/src/live.js'), 'utf8');
const REPO = 'TauCetiProject/TauCeti', SNAPSHOT = 'https://snapshots.example/open-prs.json';
const T0 = Date.parse('2026-12-06T18:30:00Z');
const iso = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, 'Z');
const settle = async () => { for (let i = 0; i < 20; i += 1) await new Promise(resolve => setImmediate(resolve)); };
// A kept list cut to search's first thousand and marked not whole, as the page kept one after a fallback look before
// that look learned to keep what search could not give.
const cutKept = storage => { const kept = JSON.parse(storage.get('tauceti-live-v1'));
  storage.set('tauceti-live-v1', JSON.stringify({...kept, whole: false, prs: kept.prs.slice(0, 1000)})); };

// A stand-in GitHub: pull requests with their state and times, search (open list, or updated since), main's commits,
// and the snapshot a job would have written at a given time.
class GitHub {
  constructor(count, now) {
    this.prs = new Map();
    this.commits = [];
    this.later = [];                  // changes to make when their time comes: {at, fn}
    this.lag = new Map();             // number -> what search still says of it (an older state), while it lags
    for (let n = 1; n <= count; n += 1) this.open(n, now - (count - n + 10) * 60e3, now - (count - n + 10) * 60e3);
  }
  open(number, at, created = at) {
    this.prs.set(number, {number, title: `Pull request ${number}`, user: `user${number % 9}`, created, updated: at, state: 'open',
                          closed: null, merged: false, labels: [`roadmap/R${number % 3}`, 'awaiting-review']});
  }
  close(number, at, {merged = false, bors = false} = {}) {
    Object.assign(this.prs.get(number), {state: 'closed', closed: at, updated: at, merged});
    if (bors) this.commits.push({at, message: `Land pull request ${number} (#${number})\n\nbody`});
  }
  reopen(number, at) { Object.assign(this.prs.get(number), {state: 'open', reopened: at, updated: at}); }
  edit(number, at, title) { Object.assign(this.prs.get(number), {title, updated: at}); }
  item(pr) {
    return {number: pr.number, title: pr.title, html_url: `https://github.com/${REPO}/pull/${pr.number}`, user: {login: pr.user},
            created_at: iso(pr.created), updated_at: iso(pr.updated), closed_at: pr.state === 'closed' ? iso(pr.closed) : null, state: pr.state,
            labels: pr.labels.map(name => ({name})), pull_request: {merged_at: pr.merged ? iso(pr.closed) : null}};
  }
  snapshot(at) {
    const prs = [...this.prs.values()].filter(pr => pr.created <= at && !(pr.closed && pr.closed <= at && !(pr.reopened && pr.reopened <= at))).sort((a, b) => a.number - b.number)
      .map(pr => ({number: pr.number, title: pr.title, user: pr.user, created: iso(pr.created), labels: pr.labels.filter(l => l.startsWith('roadmap/'))}));
    const landed = new Set(this.commits.map(c => Number(/\(#(\d+)\)/.exec(c.message)[1])));
    const recent = [...this.prs.values()].filter(pr => pr.closed && pr.closed <= at && pr.closed >= at - 15 * 60e3)
      .map(pr => ({number: pr.number, state: pr.merged || landed.has(pr.number) ? 'merged' : 'closed', closed: iso(pr.closed)}));
    return {generated: iso(at), repo: REPO, count: prs.length, prs, recent};
  }
}

// `perMinute` updates a minute to pull requests numbered from 1, from `from` to `to` (ms): comments, pushes, labels.
// Each is made when its time comes (before the stand-in answers a request), so search never sees one early.
function churn(github, from, to, perMinute) {
  let n = 0;
  for (let at = from; at < to; at += 60e3 / perMinute) { const k = n++; github.later.push({at, fn: () => github.edit(1 + (k % 1400), at, `Edited ${k}`)}); }
}

// live.js in a page of its own: fake clock and timers, the stand-in fetch, storage, visibility.
function page(source, {github, snapshot = '', snapshotAt = () => T0, snapshotStatus = () => 200, storage = new Map(),
                        skew = 0, dateHeader = false, body = null, roadmapIds = new Set(['R0', 'R1', 'R2'])}) {
  const clock = {now: T0};
  const timers = [];
  let seq = 0;
  class FakeDate extends Date {
    constructor(...args) { if (args.length) super(...args); else super(clock.now); }
    static now() { return clock.now; }
  }
  const requests = [], changes = [];
  const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), {status, headers: {'Content-Type': 'application/json', ...headers}});
  const fetch = async (url, init = {}) => {
    requests.push({url, at: clock.now, cache: init.cache});
    github.later = github.later.filter(change => change.at > clock.now || (change.fn(), false));
    if (url === snapshot) {
      const status = snapshotStatus(clock.now);
      if (status !== 200) return new Response('', {status});
      const server = clock.now - skew;      // the browser's clock is `skew` ahead of the server's
      const content = body ? body(server) : github.snapshot(snapshotAt(server));
      return json(content, 200, dateHeader ? {Date: new Date(server).toUTCString()} : {});
    }
    const u = new URL(url);
    if (u.pathname === '/search/issues') {
      if (github.hold) await github.hold;    // a search that answers only when the test says so
      if (github.refuse) return json({message: 'rate limited'}, 403, {'x-ratelimit-reset': String(Math.ceil(clock.now / 1000) + 30)});
      const q = u.searchParams.get('q'), page = Number(u.searchParams.get('page')), per = Number(u.searchParams.get('per_page'));
      if (github.blank && q.includes('updated:')) return json({total_count: 0, incomplete_results: true, items: []});   // timed out, nothing found
      let list = [...github.prs.values()]
        .filter(pr => pr.created <= clock.now - skew)   // by GitHub's clock
        .map(pr => ({...pr, ...github.lag.get(pr.number)}));
      let partial = false;
      if (q.includes('is:open')) list = list.filter(pr => pr.state === 'open').sort((a, b) => a.created - b.created);
      else {
        const from = Date.parse(/updated:>=(\S+)/.exec(q)[1]);
        list = list.filter(pr => pr.updated >= from).sort((a, b) => b.updated - a.updated);
      }
      // Search timed out on some: it counts and gives only what it found.
      if (github.partial) { list = list.filter(pr => pr.number % 10); partial = true; }
      return json({total_count: list.length, incomplete_results: partial, items: list.slice((page - 1) * per, page * per).map(pr => github.item(pr))});
    }
    if (u.pathname.endsWith('/commits')) {
      const from = Date.parse(u.searchParams.get('since'));
      return json(github.commits.filter(c => c.at >= from).map(c => ({commit: {message: c.message}})));
    }
    throw new Error(`unexpected request ${url}`);
  };
  const listeners = {};
  const document = {visibilityState: 'visible', addEventListener: (type, fn) => { listeners[type] = fn; }};
  const context = vm.createContext({
    window: {}, document, fetch, Date: FakeDate, console, Response, URL, Map, Set, JSON, Math, Number, Object, Promise, Error, Array, encodeURIComponent, TextEncoder,
    setTimeout: (fn, ms) => { const id = ++seq; timers.push({id, at: clock.now + Math.max(0, ms || 0), fn}); return id; },
    clearTimeout: id => { const i = timers.findIndex(t => t.id === id); if (i >= 0) timers.splice(i, 1); },
    localStorage: {getItem: k => storage.has(k) ? storage.get(k) : null, setItem: (k, v) => storage.set(k, v)},
  });
  vm.runInContext(source, context);
  const live = context.window.TauLive.create({repo: REPO, labelPrefix: 'roadmap/', idPrefix: '', roadmapIds,
    ...(snapshot ? {snapshot} : {}),
    onChange: (items, status) => changes.push({at: clock.now, items: JSON.parse(JSON.stringify(items)), status: JSON.parse(JSON.stringify(status))})});
  return {
    clock, requests, changes, live, storage, document, window: context.window,
    // Run every timer due within `ms`, in order, letting each one's requests finish.
    async advance(ms) {
      const end = clock.now + ms;
      await settle();
      for (;;) {
        timers.sort((a, b) => a.at - b.at || a.id - b.id);
        if (!timers.length || timers[0].at > end) break;
        const t = timers.shift();
        clock.now = Math.max(clock.now, t.at);
        t.fn();
        await settle();
      }
      clock.now = end;
    },
    async visibility(state) { document.visibilityState = state; listeners.visibilitychange(); await settle(); },
    last: () => changes[changes.length - 1],
    stars: () => new Set(changes[changes.length - 1].items.filter(i => i.state === 'open').map(i => i.number)),
    kinds: () => requests.map(r => r.url === snapshot ? 'snapshot' : r.url.includes('/commits') ? 'commits'
                                   : r.url.includes('is%3Aopen') ? 'open' : r.url.includes('updated%3A') ? 'changes' : r.url),
  };
}

// The same story for two versions of live.js: open, a pull request opened, one landing through bors, one closed,
// a page hidden and shown, a refusal.
async function story(source, snapshot) {
  const github = new GitHub(250, T0);
  const p = page(source, {github, snapshot});
  p.live.start();
  await p.advance(30e3);
  github.open(300, T0 + 40e3);
  github.close(5, T0 + 50e3, {bors: true});
  github.close(6, T0 + 60e3);
  await p.advance(100e3);
  await p.visibility('hidden');
  await p.advance(200e3);
  await p.visibility('visible');
  await p.advance(30e3);
  github.refuse = true;
  await p.advance(200e3);
  github.refuse = false;
  await p.advance(400e3);
  return p;
}

test('a roadmap whose name is too long for a GitHub label is found by its shortened label', async () => {
  // TauCetiTools' tauceti_tools/roadmap_labels.py: over 42 characters, the first 33, "-" and a 32-bit FNV-1a hash.
  const long = 'PadicHodgeParametersInLocallyAnalyticRepresentations';
  const github = new GitHub(3, T0);
  github.prs.get(1).labels = ['roadmap/PadicHodgeParametersInLocallyAnal-bfc80791'];
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, roadmapIds: new Set(['R1', 'R2', long])});
  assert.equal(p.window.TauLive.labelKey(long), 'PadicHodgeParametersInLocallyAnal-bfc80791');
  assert.equal(p.window.TauLive.labelKey('R1'), 'R1');
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.last().items.filter(i => i.number === 1).map(i => i.roadmapId), [long]);
});

test('without a snapshot address, the requests and the stars are exactly those of main before snapshots', async () => {
  // The reference: live.js as it was before snapshots, kept beside the tests (fixtures/live/).
  const main = readFileSync(join(ROOT, 'atlas/tests/fixtures/live/live-before-snapshots.js'), 'utf8');
  const before = await story(main, ''), after = await story(SOURCE, '');
  assert.ok(before.requests.length >= 10);
  assert.deepEqual(after.requests, before.requests);
  assert.deepEqual(after.changes, before.changes);
  assert.deepEqual([...after.storage], [...before.storage]);
});

test("the snapshot, then one search a look for what changed", async () => {
  const github = new GitHub(1500, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 6 * 60e3});
  github.open(1600, T0 - 3 * 60e3);           // opened after the snapshot was written
  github.close(20, T0 - 2 * 60e3);            // and one closed
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes']);
  assert.match(decodeURIComponent(p.requests[1].url), /q=repo:TauCetiProject\/TauCeti is:pr updated:>=2026-12-06T18:22:00Z&sort=updated&order=desc&per_page=100&page=1$/);
  assert.equal(p.changes.length, 2, 'the snapshot at once, then with what search found since');
  const first = new Set(p.changes[0].items.map(i => i.number));
  assert.ok(first.has(20) && !first.has(1600), 'the snapshot as it was written');
  assert.equal(p.stars().size, 1500, '1,500 less one closed plus one opened');
  assert.ok(p.stars().has(1600) && !p.stars().has(20));
  assert.ok(!p.last().items.some(i => i.fresh || i.state !== 'open'), 'quietly: nothing flares at the start');
  github.open(1601, T0 + 30e3);
  github.close(21, T0 + 40e3, {bors: true});
  github.close(22, T0 + 45e3);
  await p.advance(90e3);
  assert.deepEqual(p.kinds().slice(2), ['changes', 'commits'], 'one search, and main\'s commits as a pull request left');
  assert.match(decodeURIComponent(p.requests[2].url), /updated:>=2026-12-06T18:2[0-9]:00Z/);
  const by = n => p.changes.find(c => c.items.some(i => i.number === 1601)).items.find(i => i.number === n);
  assert.equal(by(1601).fresh, true);
  assert.equal(by(21).state, 'merged');
  assert.equal(by(22).state, 'closed');
  await p.advance(3 * 90e3);
  assert.deepEqual(p.kinds().slice(4), ['changes', 'changes', 'changes'], 'one search a look');
  // Ten minutes after the first read the snapshot is read again; a newer one is caught up from.
  await p.advance(4 * 90e3);
  assert.ok(p.kinds().slice(7).includes('snapshot'));
  assert.ok(p.stars().has(1601) && !p.stars().has(21));
});

test('the snapshot is shown and kept at once, however long search takes to answer', async () => {
  const github = new GitHub(1500, T0);
  github.close(20, T0 - 30e3);                 // after the snapshot was written: search will say so
  let answer;
  github.hold = new Promise(resolve => { answer = resolve; });
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 60e3, storage});
  p.live.start();
  await p.advance(30e3);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes'], 'search asked, and not answered in thirty seconds');
  assert.ok(p.changes.length >= 1 && p.changes[0].at === T0, 'shown when the snapshot arrived');
  assert.equal(p.stars().size, 1500);
  assert.ok(p.stars().has(20), 'as the snapshot has it, until search says otherwise');
  const kept = JSON.parse(storage.get('tauceti-live-v1'));
  assert.equal(kept.prs.length, 1500);
  assert.equal(kept.at, T0 - 60e3, 'kept as of the snapshot\'s time');
  answer();
  github.hold = null;
  await p.advance(0);
  assert.equal(p.stars().size, 1499);
  assert.ok(!p.stars().has(20));
  assert.equal(JSON.parse(storage.get('tauceti-live-v1')).at, T0 + 30e3, 'and kept again as of search\'s answer');
});

test('a snapshot is shown and kept when search refuses, and a reload shows it as of its time', async () => {
  const github = new GitHub(1500, T0);
  github.refuse = true;
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 60e3, storage});
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes']);
  assert.equal(p.stars().size, 1500);
  assert.equal(p.last().status.error, 'GitHub asked us to wait');
  assert.equal(p.last().status.updated, iso(T0 - 60e3).replace('Z', '.000Z'));
  assert.equal(JSON.parse(storage.get('tauceti-live-v1')).at, T0 - 60e3);
  // Reloaded while the snapshot cannot be read: the kept list, saying when it was written.
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404, storage});
  q.live.start();
  assert.equal(q.changes[0].items.filter(i => i.state === 'open').length, p.last().items.length);
  assert.match(q.changes[0].status.error, /^Showing the pull requests open at /);
  assert.equal(q.changes[0].status.updated, iso(T0 - 60e3).replace('Z', '.000Z'));
});

test('a reload with an older snapshot, while search refuses, keeps the newer kept list and does not overwrite it', async () => {
  const github = new GitHub(1500, T0);
  github.close(20, T0 - 30e3);                 // after the snapshot was written
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);
  assert.equal(p.stars().size, 1499);
  const kept = storage.get('tauceti-live-v1');
  assert.equal(JSON.parse(kept).at, T0);
  github.refuse = true;
  // Reloaded with the same snapshot: the kept list stands, and so does the storage.
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  q.live.start();
  await q.advance(0);
  assert.deepEqual(q.kinds(), ['snapshot', 'changes']);
  assert.equal(q.stars().size, 1499);
  assert.ok(!q.stars().has(20));
  assert.equal(storage.get('tauceti-live-v1'), kept, 'not overwritten until search answers');
  assert.match(q.last().status.error, /^Showing the pull requests open at .*; GitHub asked us to wait$/);
  assert.equal(q.last().status.updated, iso(T0).replace('Z', '.000Z'));
  // Reloaded with a snapshot newer than the kept one's but older than the close: what search said stands.
  const r = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 45e3, storage});
  r.live.start();
  await r.advance(0);
  assert.equal(r.stars().size, 1499);
  assert.ok(!r.stars().has(20));
  assert.ok(!JSON.parse(storage.get('tauceti-live-v1')).prs.some(pr => pr.number === 20));
  assert.equal(JSON.parse(storage.get('tauceti-live-v1')).at, T0, 'kept as of what search confirmed, not the snapshot');
  assert.equal(r.last().status.updated, iso(T0).replace('Z', '.000Z'));
  // Search answers again: caught up, and kept as of then.
  github.refuse = false;
  await r.advance(10 * 60e3);
  assert.equal(r.stars().size, 1499);
  assert.ok(JSON.parse(storage.get('tauceti-live-v1')).at > T0);
});

test('a kept list from a fallback look may lack open pull requests: a reload applies the snapshot over it', async () => {
  const github = new GitHub(1500, T0);
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);
  cutKept(storage);
  github.refuse = true;
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  q.live.start();
  await q.advance(0);
  assert.equal(q.stars().size, 1500, 'the same snapshot, older than the kept list, fills in what it lacked');
});

test('a reload keeps a pull request search saw reopened after the snapshot', async () => {
  const github = new GitHub(1500, T0);
  github.close(25, T0 - 90e3);                 // closed before the snapshot,
  github.reopen(25, T0 - 30e3);                // reopened after it: search says so
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);
  assert.ok(p.stars().has(25));
  github.refuse = true;
  const r = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 45e3, storage});
  r.live.start();
  await r.advance(0);
  assert.ok(r.stars().has(25), 'a newer snapshot, written before it reopened, does not take it away');
  assert.equal(r.stars().size, 1500);
});

test('a reload of a whole kept list with a snapshot that would take most stars away keeps the list and searches', async () => {
  const github = new GitHub(1500, T0);
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);
  const truncated = server => { const s = github.snapshot(server - 30e3); s.prs = s.prs.slice(0, 100); s.count = 100; return s; };
  github.close(10, T0 + 10e3);
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, body: truncated, storage});
  q.clock.now = T0 + 60e3;
  q.live.start();
  await q.advance(0);
  assert.deepEqual(q.kinds(), ['snapshot', 'changes'], 'no paging over the whole list');
  assert.equal(q.stars().size, 1499);
  assert.ok(!q.stars().has(10), 'search says it closed');
  assert.equal(q.last().status.limited, true, 'a file it does not believe yet: not known whole');
  assert.equal(JSON.parse(storage.get('tauceti-live-v1')).prs.length, 1499);
});

test('a kept list that cannot be used is not half recalled, and a bad snapshot time in it is not believed', async () => {
  const github = new GitHub(1500, T0);
  github.refuse = true;
  const one = {number: 1, title: 'Pull request 1', url: `https://github.com/${REPO}/pull/1`, user: 'u', created: T0 - 1e6, roadmaps: ['R1'], fresh: false};
  const broken = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404,
    storage: new Map([['tauceti-live-v1', JSON.stringify({repo: REPO, at: T0, prs: [one, null]})]])});
  broken.live.start();
  await broken.advance(0);
  assert.equal(broken.last().items.length, 0, 'nothing from a list that could not be read');
  github.refuse = false;
  for (const kept of [{based: 1e16, prs: [one]}, {based: T0 + 60 * 60e3, prs: [one]}, {based: T0 - 60e3, prs: []}]) {
    const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3,
      storage: new Map([['tauceti-live-v1', JSON.stringify({repo: REPO, at: T0, whole: true, seen: [], closed: [], ...kept})]])});
    q.live.start();
    await q.advance(0);
    assert.deepEqual(q.kinds(), ['snapshot', 'changes'], JSON.stringify(kept.based));
    assert.equal(q.stars().size, 1500, JSON.stringify(kept));
  }
});

test('the snapshot read again does not set the time shown back when search then refuses', async () => {
  const github = new GitHub(1500, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3});
  p.live.start();
  await p.advance(9 * 60e3 + 30e3);
  const confirmed = p.last().status.updated;
  assert.ok(Date.parse(confirmed) >= T0 + 9 * 60e3);
  github.refuse = true;
  await p.advance(2 * 60e3);
  assert.equal(p.requests.filter(r => r.url === SNAPSHOT).length, 2);
  assert.equal(p.last().status.error, 'GitHub asked us to wait');
  assert.equal(p.last().status.updated, confirmed);
});

test('a snapshot that cannot be read, or an older one, leaves the list whole, and search goes on', async () => {
  const github = new GitHub(1500, T0);
  let reads = 0;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => (reads++ === 1 ? 404 : 200),
                          snapshotAt: () => reads === 3 ? T0 - 10 * 60e3 : T0 - 5 * 60e3});
  p.live.start();
  await p.advance(17 * 60e3);
  assert.equal(reads, 3, 'the snapshot, not found, then an older one');
  await p.advance(3 * 60e3);
  assert.ok(!p.kinds().includes('open'), 'no paging');
  assert.equal(p.stars().size, 1500);
  assert.equal(p.last().status.limited, false, 'the list was whole less than an hour ago');
  await p.advance(10 * 60e3);
  assert.equal(reads, 4);
  assert.equal(p.stars().size, 1500);
});

test('a kept list that is not whole, reloaded with an older snapshot, pages until the one it came from is back', async () => {
  const github = new GitHub(1500, T0);
  let written = T0 - 5 * 60e3;
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, storage});
  p.live.start();
  await p.advance(0);
  cutKept(storage);
  written = T0 - 10 * 60e3;
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, storage});
  q.live.start();
  await q.advance(3 * 60e3);
  assert.ok(q.kinds().slice(1).length && q.kinds().slice(1).every(k => k === 'open'), 'still paging');
  assert.equal(q.stars().size, 1000);
  written = T0 - 5 * 60e3;
  await q.advance(5 * 60e3);
  assert.equal(q.stars().size, 1500, 'the one it came from');
});

test('a reload of a fallback list does not take an older snapshot than the one it came from', async () => {
  const github = new GitHub(1500, T0);
  github.close(20, T0 - 90e3);                 // 18:28:30: after the older snapshot, before the newer
  let reads = 0;
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);                          // the 18:29 snapshot
  cutKept(storage);
  const kept = storage.get('tauceti-live-v1');
  github.refuse = true;
  let written = T0 - 120e3;                    // the host serves an older file, from 18:28, with pull request 20
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, storage});
  q.live.start();
  await q.advance(0);
  assert.deepEqual(q.kinds(), ['snapshot', 'open'], 'passed over: paging, which search refuses');
  assert.ok(!q.stars().has(20));
  assert.equal(q.stars().size, 1000);
  assert.equal(storage.get('tauceti-live-v1'), kept);
  assert.match(q.last().status.error, /^Showing the pull requests open at .*; GitHub asked us to wait$/);
  github.refuse = false;
  written = T0 - 60e3;                         // the file it came from again: applied over the list
  await q.advance(6 * 60e3);
  assert.equal(q.stars().size, 1499);
  assert.ok(!q.stars().has(20));
});

test('which pull requests an open list from search shows gone: all it lacks, or only before its cut, or none', () => {
  const context = vm.createContext({window: {}, Map, Set, Math, Number, Date, Object, Array, JSON, Promise, Error});
  vm.runInContext(SOURCE, context);
  const goneFrom = context.window.TauLive.goneFrom;
  const at = minutes => T0 + minutes * 60e3;
  const held = new Map([[1, {created: at(1)}], [2, {created: at(2)}], [3, {created: at(3)}], [4, {created: at(3)}],
                        [5, {created: at(4)}], [6, {created: 0}]]);
  const answer = (numbers, flags) => Object.assign(numbers.map(n => ({number: n, created_at: iso(held.get(n).created || at(9))})), flags);
  const sorted = list => [...list].sort((a, b) => a - b);  // (and an array of this realm, for deepEqual)
  assert.deepEqual(sorted(goneFrom(held, answer([1, 3], {}))), [2, 4, 5, 6], 'a whole answer: all it lacks');
  assert.deepEqual(sorted(goneFrom(held, answer([1, 3], {truncated: true}))), [2], 'cut short: only before the last it holds,' +
                   ' not one opened in the same second (4), after it (5), or at no known time (6)');
  assert.deepEqual(sorted(goneFrom(held, answer([1, 3], {truncated: true, partial: true}))), [], 'partial: none');
  assert.deepEqual(sorted(goneFrom(held, answer([1, 3], {partial: true}))), []);
  assert.deepEqual(sorted(goneFrom(held, answer([], {truncated: true}))), []);
});

test('a partial answer from search, paging without a snapshot, takes nothing away and is not whole', async () => {
  const github = new GitHub(600, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404});
  p.live.start();
  await p.advance(0);
  assert.equal(p.stars().size, 600);
  assert.equal(p.last().status.limited, false);
  github.partial = true;                       // every tenth pull request missing, and search says so
  await p.advance(90e3);
  assert.ok(p.kinds().filter(k => k === 'open').length > 6);
  assert.equal(p.stars().size, 600);
  assert.ok(p.changes.every(c => c.items.every(i => i.state === 'open')), 'none fades');
  assert.equal(p.last().status.limited, true);
});

test('paging without a snapshot says so at once when search gives less than it holds', async () => {
  const github = new GitHub(990, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404});
  p.live.start();
  await p.advance(0);
  assert.equal(p.last().status.limited, false);
  for (let n = 2000; n < 2040; n += 1) github.open(n, T0 + 10e3);
  await p.advance(90e3);
  assert.equal(p.stars().size, 1000);
  assert.equal(p.last().status.limited, true);
});

test('a snapshot that turns an hour old says so without waiting for the next read', async () => {
  const github = new GitHub(300, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 55 * 60e3});
  p.live.start();
  await p.advance(0);
  assert.equal(p.last().status.limited, false);
  await p.advance(6.5 * 60e3);
  assert.equal(p.requests.filter(r => r.url === SNAPSHOT).length, 1, 'not read again yet');
  assert.equal(p.last().status.limited, true);
});

test('a catch-up passed over is not whole until a newer snapshot, across a reload too', async () => {
  const github = new GitHub(1500, T0);
  github.close(1000, T0 - 55e3);               // after the snapshot, older than the eight hundred changes after it
  for (let n = 1; n <= 900; n += 1) github.edit(n, T0 - 50e3 + n * 50, `Renamed ${n}`);
  let written = T0 - 60e3;
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, storage});
  p.live.start();
  await p.advance(0);
  assert.ok(p.stars().has(1000));
  assert.equal(p.last().status.limited, true);
  await p.advance(25 * 60e3);                  // the same file read again, more than once
  assert.ok(p.requests.filter(r => r.url === SNAPSHOT).length >= 3);
  assert.equal(p.last().status.limited, true);
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, storage});
  q.clock.now = p.clock.now;
  q.live.start();
  await q.advance(0);
  assert.equal(q.last().status.limited, true, 'nor after a reload');
  written = q.clock.now - 60e3;
  await q.advance(12 * 60e3);
  assert.ok(!q.stars().has(1000));
  assert.equal(q.last().status.limited, false);
});

test('a passed-over catch-up with no usable snapshot stays limited, never pages, and holds to the snapshot', async () => {
  const github = new GitHub(950, T0);
  github.close(900, T0 - 90e3);                // 18:28:30, before the 18:29 snapshot
  github.lag.set(900, {state: 'open', closed: null, updated: T0 - 95e3});   // search still has it open
  for (let n = 1; n <= 850; n += 1) github.edit(n, T0 - 50e3 + n * 50, `Renamed ${n}`);   // more than a catch-up holds
  let fresh = false;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => fresh ? now - 60e3 : T0 - 60e3,
                          snapshotStatus: now => fresh || now < T0 + 90e3 ? 200 : 404});
  p.live.start();
  await p.advance(0);
  assert.equal(p.stars().size, 949);
  assert.equal(p.last().status.limited, true, 'passed over');
  await p.advance(3 * 60e3);                   // the snapshot is gone
  github.lag.clear();                          // and search catches up
  await p.advance(20 * 60e3);
  assert.ok(!p.kinds().includes('open'), 'no paging over the list from the snapshot');
  assert.ok(!p.stars().has(900), 'the snapshot\'s closing stands');
  assert.equal(p.stars().size, 949);
  assert.equal(p.last().status.limited, true);
  fresh = true;                                // a newer file
  await p.advance(6 * 60e3);
  assert.equal(p.last().status.limited, false);
  assert.equal(p.stars().size, 949);
});

test('a kept search position that cannot be right is not used', async () => {
  const github = new GitHub(300, T0);
  for (const bad of [-1e20, 1, T0 + 60 * 60e3, 'x']) {
    const storage = new Map();
    const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
    p.live.start();
    await p.advance(0);
    const kept = JSON.parse(storage.get('tauceti-live-v1'));
    storage.set('tauceti-live-v1', JSON.stringify({...kept, since: bad}));
    const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404, storage});
    q.live.start();
    await q.advance(0);
    assert.deepEqual(q.kinds(), ['snapshot', 'changes'], String(bad));
    assert.match(decodeURIComponent(q.requests[1].url), /updated:>=2026-12-06T18:27:00Z/, String(bad));
    assert.equal(q.last().status.error, null);
  }
  // A good one later than the snapshot is used even when the same snapshot is read: no catch-up from the snapshot.
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);
  storage.set('tauceti-live-v1', JSON.stringify({...JSON.parse(storage.get('tauceti-live-v1')), since: T0 + 60e3}));
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  q.clock.now = T0 + 3 * 60e3;
  q.live.start();
  await q.advance(0);
  assert.match(decodeURIComponent(q.requests[1].url), /updated:>=2026-12-06T18:31:00Z/);
});

test('search saying a pull request closed long ago removes it quietly', async () => {
  const github = new GitHub(300, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  github.later.push({at: T0 + 60 * 60e3, fn: () => github.close(30, T0 + 60 * 60e3, {bors: true})});
  await p.advance(10 * 60 * 60e3);
  github.close(31, p.clock.now - 60e3);
  const before = p.changes.length;
  await p.visibility('visible');
  await p.advance(0);
  assert.ok(!p.stars().has(30) && !p.stars().has(31));
  const after = p.changes.slice(before).flatMap(c => c.items);
  assert.ok(!after.some(i => i.number === 30), 'landed nine hours ago: no fade');
  assert.ok(after.some(i => i.number === 31 && i.state === 'closed'), 'closed a minute ago: fades');
});

test('a snapshot applied long after a pull request closed removes it quietly, with or without its note', async () => {
  const github = new GitHub(300, T0);
  let written = T0 - 60e3;
  // Pull request 32's note is left out of the recent list, as when more than a hundred closed ones were updated since.
  const body = () => { const s = github.snapshot(written); s.recent = s.recent.filter(r => r.number !== 32); return s; };
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, body});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  github.later.push({at: T0 + 60e3, fn: () => { github.close(30, T0 + 60e3); github.close(32, T0 + 60e3); }});
  await p.advance(65 * 60e3);
  written = T0 + 14 * 60e3;                    // 51 minutes old, fifteen after the one before, its recent list naming 30
  github.refuse = true;                        // so only the file says it
  const before = p.changes.length;
  await p.visibility('visible');
  await p.advance(0);
  assert.ok(!p.stars().has(30) && !p.stars().has(32));
  const after = p.changes.slice(before).flatMap(c => c.items);
  assert.ok(!after.some(i => i.number === 30), 'closed an hour ago: no fade');
  assert.ok(!after.some(i => i.number === 32), 'nor without its note');
});

test('under heavy churn with the publisher down, a list from a snapshot is never paged over, across a reload too', async () => {
  const github = new GitHub(1400, T0 - 2 * 60 * 60e3);
  churn(github, T0 - 60e3, T0 + 2 * 60 * 60e3, 200);   // 200 changes a minute: catch-ups pass over again and again
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(90 * 60e3);                  // the file is over an hour old after the first
  assert.ok(!p.kinds().includes('open'));
  assert.equal(p.last().status.limited, true);
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  q.clock.now = p.clock.now;
  q.live.start();
  await q.advance(15 * 60e3);
  assert.ok(!q.kinds().includes('open'), 'nor after a reload');
  assert.equal(q.last().status.limited, true);
});

test('an empty partial catch-up leaves a hole that the same snapshot read again does not fill', async () => {
  const github = new GitHub(300, T0);
  github.close(20, T0 - 30e3);                 // after the 18:29 snapshot
  github.blank = true;                         // every search for changes times out with nothing
  let written = T0 - 60e3;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written});
  p.live.start();
  const seen = [];
  for (let i = 0; i < 6; i += 1) { await p.advance(i ? 90e3 : 0); seen.push(p.last().status.limited); }
  assert.ok(p.requests.filter(r => r.url === SNAPSHOT).length >= 3, 'the same file read again');
  assert.deepEqual(seen, Array(6).fill(true), 'no flip');
  assert.ok(p.stars().has(20));
  github.blank = false;                        // search answers
  await p.advance(2 * 90e3);
  assert.ok(!p.stars().has(20));
  assert.equal(p.last().status.limited, true, 'until a newer file');
  written = p.clock.now - 60e3;
  await p.advance(11 * 60e3);
  assert.equal(p.last().status.limited, false);
});

test('a kept hole from before its snapshot (as an earlier page kept it) is held at the snapshot', async () => {
  const github = new GitHub(300, T0);
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  p.live.start();
  await p.advance(0);
  storage.set('tauceti-live-v1', JSON.stringify({...JSON.parse(storage.get('tauceti-live-v1')), hole: T0 - 3 * 60e3, repaired: T0 - 60e3}));
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  q.clock.now = T0 + 60e3;
  q.live.start();
  await q.advance(3 * 90e3);
  assert.equal(q.stars().size, 300);
  assert.equal(q.last().status.limited, true, 'the same snapshot read again does not fill it');
});

test('back after twelve hours hidden, a bors landing eleven hours old fades from no path', async () => {
  const github = new GitHub(950, T0);
  let written = T0 - 60e3;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  github.later.push({at: T0 + 60 * 60e3, fn: () => github.close(900, T0 + 60 * 60e3, {bors: true})});
  for (let n = 1; n <= 850; n += 1) github.later.push({at: T0 + 11 * 60 * 60e3 + n * 1000, fn: () => github.edit(n, T0 + 11 * 60 * 60e3 + n * 1000, `Renamed ${n}`)});
  await p.advance(12 * 60 * 60e3);
  await p.visibility('visible');
  await p.advance(30 * 60e3);
  written = p.clock.now - 60e3;
  await p.advance(11 * 60e3);
  assert.ok(!p.stars().has(900));
  assert.ok(!p.kinds().includes('open'));
  assert.ok(!p.changes.some(c => c.items.some(i => i.number === 900 && i.state !== 'open')), 'no fade');
});

test('a passed-over catch-up that found nothing holds its hole on GitHub\'s clock, not a fast browser\'s', async () => {
  const github = new GitHub(300, T0);
  github.blank = true;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: server => server - 60e3, skew: 2 * 60 * 60e3, dateHeader: true});
  p.live.start();
  await p.advance(0);
  assert.equal(p.last().status.limited, true, 'passed over');
  github.blank = false;
  await p.advance(3 * 90e3);
  assert.equal(p.last().status.limited, false, 'a newer file fills it in');
});

test('a hole is filled only by a snapshot written after it', async () => {
  const github = new GitHub(1500, T0);
  for (let n = 1; n <= 900; n += 1) github.edit(n, T0 - 50e3 + n * 50, `Renamed ${n}`);   // the newest at 18:29:55
  let written = T0 - 60e3;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written});
  p.live.start();
  await p.advance(0);
  assert.equal(p.last().status.limited, true);
  written = T0 - 5e3;                          // at the newest change read
  await p.advance(11 * 60e3);
  assert.equal(p.last().status.limited, true);
  written = T0 - 4e3;                          // a second after it
  await p.advance(11 * 60e3);
  assert.equal(p.last().status.limited, false);
});

test('a one-page answer search says is partial does not move on, and the snapshot is read again', async () => {
  const github = new GitHub(300, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3});
  p.live.start();
  await p.advance(0);
  github.edit(5, T0 + 30e3, 'Renamed');
  github.partial = true;                       // it counts only what it found, so it looks whole but for its flag
  await p.advance(90e3);
  github.partial = false;
  await p.advance(90e3);
  assert.deepEqual(p.kinds().slice(2, 4), ['changes', 'snapshot']);
  assert.match(decodeURIComponent(p.requests[4].url), /updated:>=2026-12-06T18:27:00Z/, 'from the snapshot again');
});

test('the fifteen minutes for a fade are judged by the server\'s clock where the snapshot gives it', async () => {
  const github = new GitHub(300, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: server => server - 60e3, skew: 10 * 60e3, dateHeader: true});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  await p.advance(20 * 60e3);
  github.close(30, p.clock.now - 10 * 60e3 - 14 * 60e3);   // fourteen minutes ago by the server's clock
  const before = p.changes.length;
  await p.visibility('visible');
  await p.advance(0);
  assert.ok(!p.stars().has(30));
  assert.ok(p.changes.slice(before).flatMap(c => c.items).some(i => i.number === 30 && i.state === 'closed'), 'fades');
});

test('paging without a snapshot: a pull request gone while the tab was long hidden leaves quietly', async () => {
  const github = new GitHub(250, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404});
  p.live.start();
  await p.advance(0);
  github.close(31, T0 + 30e3);
  await p.advance(90e3);
  assert.ok(p.changes.some(c => c.items.some(i => i.number === 31 && i.state === 'closed')), 'gone since the last look: fades');
  await p.visibility('hidden');
  github.close(30, T0 + 5 * 60e3);
  await p.advance(20 * 60e3);
  const before = p.changes.length;
  await p.visibility('visible');
  await p.advance(0);
  assert.ok(!p.stars().has(30));
  assert.ok(!p.changes.slice(before).some(c => c.items.some(i => i.number === 30)), 'gone while hidden: no fade');
});

test('paging without a snapshot: a partial answer after a long time hidden is no look at what it lacks', async () => {
  const github = new GitHub(250, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  github.later.push({at: T0 + 60 * 60e3, fn: () => github.close(30, T0 + 60 * 60e3, {bors: true})});
  await p.advance(12 * 60 * 60e3);
  github.partial = true;                       // the first answer back lacks every tenth, 30 among them
  await p.visibility('visible');
  await p.advance(0);
  assert.ok(p.stars().has(30), 'a partial answer shows nothing gone');
  github.partial = false;
  const before = p.changes.length;
  await p.advance(90e3);
  assert.ok(!p.stars().has(30));
  assert.ok(!p.changes.slice(before).some(c => c.items.some(i => i.number === 30 && i.state !== 'open')), 'landed eleven hours ago: no fade');
  github.close(31, p.clock.now + 10e3);
  await p.advance(90e3);
  assert.ok(p.changes.some(c => c.items.some(i => i.number === 31 && i.state === 'closed')), 'gone between two whole looks: fades');
});

// The harness's `skew` is how far the browser's clock is ahead of the server's.
test('a closing search saw is held against an older snapshot whatever the browser\'s clock says', async () => {
  for (const ahead of [90, -90]) for (const dateHeader of [true, false]) {
    const S = T0 - ahead * 60e3;               // the server's time when the page starts
    const github = new GitHub(300, S);
    let written = S - 60e3;
    const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, skew: ahead * 60e3, dateHeader});
    p.live.start();
    await p.advance(0);
    github.later.push({at: T0 + 30e3, fn: () => github.close(30, S + 30e3)});
    github.later.push({at: T0 + 5 * 60e3, fn: () => github.edit(5, S + 5 * 60e3, 'Renamed')});   // search moves on
    await p.advance(9 * 60e3);
    assert.equal(p.stars().size, 299, `${ahead} ${dateHeader}`);
    written = S + 15e3;                        // newer than the first, written before the closing
    await p.advance(3 * 60e3);
    assert.ok(!p.stars().has(30), `${ahead} ${dateHeader}: not brought back`);
    assert.equal(p.kinds().includes('open'), !dateHeader, `${ahead} ${dateHeader}: without the header the file looks too old or too new, so the page pages`);
  }
});

test('a browser ninety minutes slow keeps its hole, snapshot and the age of its whole list across a reload', async () => {
  const S = T0 + 90 * 60e3;
  const github = new GitHub(1500, S);
  for (let n = 1; n <= 900; n += 1) github.edit(n, S - 50e3 + n * 50, `Renamed ${n}`);   // more than a catch-up holds
  const storage = new Map();
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => S - 60e3, skew: -90 * 60e3, dateHeader: true, storage});
  p.live.start();
  await p.advance(0);
  assert.equal(p.last().status.limited, true, 'passed over');
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => S - 60e3, skew: -90 * 60e3, dateHeader: true, storage});
  q.live.start();
  await q.advance(0);
  assert.deepEqual(q.kinds(), ['snapshot', 'changes'], 'the kept snapshot holds: the same file read again is no catch-up from it');
  assert.equal(q.last().status.limited, true, 'the hole too');
  // A whole list kept, reloaded seventy minutes later with no file: no whole list for over an hour.
  const whole = new Map();
  const a = page(SOURCE, {github: new GitHub(300, S), snapshot: SNAPSHOT, snapshotAt: () => S - 60e3, skew: -90 * 60e3, dateHeader: true, storage: whole});
  a.live.start();
  await a.advance(0);
  assert.equal(a.last().status.limited, false);
  const b = page(SOURCE, {github: new GitHub(300, S), snapshot: SNAPSHOT, snapshotStatus: () => 404, skew: -90 * 60e3, dateHeader: true, storage: whole});
  b.clock.now = T0 + 70 * 60e3;
  b.live.start();
  await b.advance(0);
  assert.equal(b.last().status.limited, true);
});

test('a browser ninety minutes fast shows the snapshot\'s time on its own clock', async () => {
  const github = new GitHub(300, T0 - 90 * 60e3);
  github.refuse = true;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: server => server - 60e3, skew: 90 * 60e3, dateHeader: true});
  p.live.start();
  await p.advance(0);
  assert.equal(p.last().status.updated, iso(T0 - 60e3).replace('Z', '.000Z'));
  assert.equal(p.last().status.limited, false);
});

test('a pull request opened while the page is open flashes, and an old one reopened does not, whatever the browser\'s clock', async () => {
  for (const ahead of [90, -90]) {
    const S = T0 - ahead * 60e3;
    const github = new GitHub(300, S);
    github.open(450, S - 60 * 60e3);             // opened an hour before the page, closed before the snapshot
    github.close(450, S - 30 * 60e3);
    const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: server => server - 60e3, skew: ahead * 60e3, dateHeader: true});
    p.live.start();
    await p.advance(0);
    github.later.push({at: T0 + 30e3, fn: () => { github.open(400, S + 30e3); github.reopen(450, S + 30e3); }});
    await p.advance(90e3);
    const shown = p.changes.find(c => c.items.some(i => i.number === 400)).items;
    assert.equal(shown.find(i => i.number === 400).fresh, true, `${ahead}: new`);
    assert.equal(shown.find(i => i.number === 450).fresh, false, `${ahead}: reopened, not new`);
  }
});

test('a list kept by an older page (without what the snapshot was) is held as before', async () => {
  const github = new GitHub(1500, T0);
  github.close(20, T0 - 30e3);
  const prs = [...github.prs.values()].filter(pr => pr.state === 'open').map(pr => ({number: pr.number, title: pr.title,
    url: `https://github.com/${REPO}/pull/${pr.number}`, user: pr.user, created: pr.created, roadmaps: [`R${pr.number % 3}`], fresh: false}));
  const storage = new Map([['tauceti-live-v1', JSON.stringify({repo: REPO, at: T0, prs})]]);
  github.refuse = true;
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, storage});
  q.live.start();
  assert.equal(q.changes[0].items.length, 1499, 'the kept list is shown');
  await q.advance(0);
  assert.equal(q.stars().size, 1500, 'then the snapshot, as before');
  const kept = JSON.parse(storage.get('tauceti-live-v1'));
  assert.equal(kept.at, T0 - 60e3);
  assert.equal(kept.prs.length, 1500);
});

test('search lagging behind the snapshot does not undo it; a change after the snapshot, or a newer answer, does apply', async () => {
  const github = new GitHub(10, T0);
  // The snapshot is written at 18:29:00 and the first look, at 18:30:00, asks for what changed from 18:27:00.
  github.close(3, T0 - 95e3);                  // 18:28:25 closed,
  github.reopen(3, T0 - 70e3);                 // 18:28:50 reopened: open in the snapshot,
  github.lag.set(3, {state: 'closed', closed: T0 - 95e3, updated: T0 - 95e3});      // but search still has it closed
  github.close(5, T0 - 70e3);                  // 18:28:50 closed: not in the snapshot,
  github.lag.set(5, {state: 'open', closed: null, updated: T0 - 95e3});             // but search still has it open
  github.close(7, T0 - 30e3);                  // 18:29:30 closed, after the snapshot: in it, and search is right
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3});
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes']);
  assert.match(decodeURIComponent(p.requests[1].url), /updated:>=2026-12-06T18:27:00Z/);
  assert.deepEqual([...p.stars()].sort((a, b) => a - b), [1, 2, 3, 4, 6, 8, 9, 10]);
  // A search answer applied for a pull request is not undone by an older one that turns up later.
  github.lag.clear();
  github.edit(8, T0 + 20e3, 'Renamed at 18:30:20');
  await p.advance(90e3);
  assert.equal(p.last().items.find(i => i.number === 8).title, 'Renamed at 18:30:20');
  github.lag.set(8, {title: 'Renamed at 18:30:10', updated: T0 + 10e3});
  github.close(9, T0 + 100e3);                 // and a close search sees in time is applied
  await p.advance(90e3);
  assert.equal(p.last().items.find(i => i.number === 8).title, 'Renamed at 18:30:20');
  assert.ok(!p.stars().has(9) && p.stars().has(3));
});

test("more than a hundred changes read the snapshot again instead of paging", async () => {
  const github = new GitHub(1500, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 60e3});
  p.live.start();
  await p.advance(0);
  for (let n = 1; n <= 150; n += 1) github.edit(n, T0 + 10e3 + n * 100, `Renamed ${n}`);
  github.close(200, T0 + 30e3);
  await p.advance(90e3);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes', 'changes', 'commits'], 'the hundred newest, one request (and main\'s commits)');
  await p.advance(90e3);
  assert.deepEqual(p.kinds().slice(4), ['snapshot', 'changes', 'changes'], 'then the snapshot, and the changes since it, paged');
  const last = p.last().items;
  assert.equal(last.find(i => i.number === 1).title, 'Renamed 1');
  assert.ok(!p.stars().has(200));
  await p.advance(90e3);
  assert.deepEqual(p.kinds().slice(7), ['changes']);
});

test("a snapshot older than what search has seen does not bring a closed pull request back", async () => {
  const github = new GitHub(300, T0);
  let written = T0 - 60e3;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written});
  p.live.start();
  await p.advance(0);
  github.close(30, T0 + 20e3);
  await p.advance(90e3);
  assert.ok(!p.stars().has(30));
  written = T0 + 10e3;                         // written before it closed
  github.refuse = true;                        // and search refuses, so nothing corrects it
  await p.advance(11 * 60e3);
  assert.ok(p.kinds().includes('snapshot', 2));
  assert.ok(!p.stars().has(30));
});

test('back after a long time hidden, the snapshot is read again', async () => {
  const github = new GitHub(100, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 60e3});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  await p.advance(20 * 60e3);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes'], 'nothing asked while hidden');
  github.open(500, p.clock.now - 60e3);
  await p.visibility('visible');
  await p.advance(0);
  assert.deepEqual(p.kinds().slice(2), ['snapshot', 'changes']);
  assert.ok(p.stars().has(500));
});

test('a snapshot that is stale (over an hour old) or missing falls back to paging through search, and is tried again', async () => {
  const github = new GitHub(250, T0);
  let stale = true;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => stale ? now - 70 * 60e3 : now - 10 * 60e3});
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.kinds(), ['snapshot', 'open', 'open', 'open'], 'seventy minutes old: today\'s look instead');
  assert.equal(p.stars().size, 250);
  stale = false;
  await p.advance(10 * 60e3);
  const again = p.requests.findIndex((r, i) => i > 0 && r.url === SNAPSHOT);
  assert.ok(p.requests[again].at - T0 >= 5 * 60e3, 'not asked again within five minutes');
  assert.ok(p.kinds().slice(1, again).every(k => k === 'open'), 'paging meanwhile');
  assert.ok(p.kinds().slice(again + 1).every(k => k === 'changes'), 'then the snapshot is used, and search only for changes');
  assert.equal(p.stars().size, 250);
  const fifty = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 50 * 60e3});
  fifty.live.start();
  await fifty.advance(0);
  assert.deepEqual(fifty.kinds(), ['snapshot', 'changes'], 'fifty minutes old is still used');
  const missing = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotStatus: () => 404});
  missing.live.start();
  await missing.advance(0);
  assert.deepEqual(missing.kinds(), ['snapshot', 'open', 'open', 'open']);
  assert.equal(missing.stars().size, 250);
  assert.equal(missing.last().status.limited, false, 'search gave all it holds: the list is whole');
  const many = page(SOURCE, {github: new GitHub(1500, T0), snapshot: SNAPSHOT, snapshotStatus: () => 404});
  many.live.start();
  await many.advance(0);
  assert.equal(many.stars().size, 1000);
  assert.equal(many.last().status.limited, true, 'search gave a thousand of 1,500');
  assert.equal(many.last().status.complete, null);
});

test('a fresh tab, in requests: typical (a snapshot 5 minutes old) and late (25 minutes), at 13 changes a minute', async () => {
  const counts = {}, peaks = {};
  for (const [name, snapshot, age] of [['none', '', 0], ['typical', SNAPSHOT, 5], ['late', SNAPSHOT, 25]]) {
    const github = new GitHub(1450, T0 - 2 * 60 * 60e3);
    churn(github, T0 - 30 * 60e3, T0 + 5 * 60e3, 13);
    const p = page(SOURCE, {github, snapshot, snapshotAt: () => T0 - age * 60e3});
    p.live.start();
    await p.advance(5 * 60e3 - 1);
    counts[name] = p.kinds().reduce((c, k) => ({...c, [k]: (c[k] || 0) + 1}), {});
    const searches = p.requests.filter(r => r.url.includes('/search/')).map(r => r.at);
    peaks[name] = Math.max(...searches.map(at => searches.filter(b => b >= at && b < at + 60e3).length));
  }
  assert.deepEqual(counts, {none: {open: 40}, typical: {snapshot: 1, changes: 4}, late: {snapshot: 1, changes: 7}});
  assert.deepEqual(peaks, {none: 10, typical: 1, late: 4}, 'searches in any one minute: within the ten allowed');
});

test('a newer snapshot read in case keeps what search has said since it was written, and costs no catch-up', async () => {
  const github = new GitHub(300, T0);
  let written = T0 - 60e3;
  // The snapshot as written at `written`: pull request 40 keeps its old title until it was renamed.
  const body = () => { const s = github.snapshot(written);
    s.prs.forEach(pr => { if (pr.number === 40 && written < T0 + 100e3) pr.title = 'Pull request 40'; }); return s; };
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, body});
  p.live.start();
  await p.advance(0);
  github.edit(40, T0 + 100e3, 'Renamed after the snapshot');
  github.open(400, T0 + 110e3);
  // Other pull requests keep changing, so search's window moves on past that rename.
  for (let at = T0 + 200e3; at < T0 + 15 * 60e3; at += 30e3) github.later.push({at, fn: () => github.edit(200, at, `Busy ${at}`)});
  await p.advance(180e3);
  assert.equal(p.last().items.find(i => i.number === 40).title, 'Renamed after the snapshot');
  written = T0 + 50e3;                        // newer than the first, older than those changes
  await p.advance(9 * 60e3);
  const reread = p.requests.findIndex((r, i) => i > 0 && r.url === SNAPSHOT);
  assert.ok(reread > 0, 'read again after ten minutes');
  assert.equal(p.kinds()[reread + 1], 'changes');
  assert.ok(!decodeURIComponent(p.requests[reread + 1].url).includes('&page=2'));
  assert.equal(p.requests.filter(r => r.at === p.requests[reread].at && r.url !== SNAPSHOT).length, 1, 'one search, no catch-up pages');
  const after = p.changes.filter(c => c.at >= p.requests[reread].at);
  assert.ok(after.length && after.every(c => c.items.find(i => i.number === 40).title === 'Renamed after the snapshot'));
  assert.ok(p.stars().has(400));
});

test('a snapshot with entries of the wrong types keeps the good ones; an unusable one falls back to paging', async () => {
  const github = new GitHub(250, T0);
  const good = (n, labels = ['roadmap/R1']) => ({number: n, title: `Pull request ${n}`, user: 'someone', created: '2026-11-01T10:00:00Z', labels});
  const odd = server => ({generated: iso(server - 60e3), repo: REPO, count: 9, recent: [null, 7, {number: 'x'}, {number: 3, state: 'merged'}],
    prs: [null, 5, 'x', {number: 'x'}, {number: 0}, {number: -3}, {number: 2.5}, {number: 2 ** 60}, good(1), good(2, 123), good(3, [null, 7, {name: 1}, 'roadmap/R2']),
          {number: 4, title: 7, user: {}, created: null, labels: ['roadmap/R0']}]});
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, body: odd});
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.kinds(), ['snapshot', 'changes']);
  assert.equal(p.last().status.error, null);
  assert.ok([1, 3, 4].every(n => p.stars().has(n)) && !p.stars().has(2), 'good entries, those with a roadmap');
  assert.equal(p.last().items.find(i => i.number === 4).title, '');
  for (const bad of [server => ({generated: iso(server + 10 * 60e3), repo: REPO, prs: [good(1)]}),     // written in the future
                     server => ({generated: iso(server - 60e3), repo: REPO, prs: Array(20001).fill(good(1))}),
                     () => [1, 2, 3], () => 'text', () => null]) {
    const q = page(SOURCE, {github, snapshot: SNAPSHOT, body: bad});
    q.live.start();
    await q.advance(0);
    assert.deepEqual(q.kinds(), ['snapshot', 'open', 'open', 'open'], String(bad));
    assert.equal(q.stars().size, 250);
  }
});

test("the snapshot's age is judged by the server's clock when its Date header can be read", async () => {
  const github = new GitHub(250, T0 - 90 * 60e3);   // the server's clock is ninety minutes behind the browser's
  const ahead = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: server => server - 60e3, skew: 90 * 60e3, dateHeader: true});
  ahead.live.start();
  await ahead.advance(0);
  assert.deepEqual(ahead.kinds(), ['snapshot', 'changes'], 'a browser an hour and a half fast still uses it');
  const unread = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: server => server - 60e3, skew: 90 * 60e3});
  unread.live.start();
  await unread.advance(0);
  assert.deepEqual(unread.kinds(), ['snapshot', 'open', 'open', 'open'], 'without the header, the browser\'s clock decides');
});

test('a pull request closed and reopened while it fades is one star, not two', async () => {
  const github = new GitHub(1500, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 20e3});
  p.live.start();
  await p.advance(0);
  for (let n = 1; n <= 150; n += 1) github.edit(n, T0 + 10e3 + n * 100, `Renamed ${n}`);
  await p.advance(90e3);                       // more than a hundred changes: the snapshot is read next look
  github.close(200, T0 + 100e3);
  github.reopen(200, T0 + 170e3);
  await p.advance(90e3);                       // the snapshot (written at 160 s) lacks it; the catch-up finds it open
  assert.deepEqual(p.kinds().slice(-2), ['snapshot', 'changes']);
  for (const change of p.changes) {
    const keys = change.items.map(i => i.key);
    assert.equal(new Set(keys).size, keys.length, `no key twice at ${change.at - T0} ms`);
  }
  assert.ok(p.stars().has(200));
});

test("a catch-up that cannot read every change since the snapshot passes over the rest, and a newer snapshot fills it in", async () => {
  const github = new GitHub(1500, T0);
  github.close(1000, T0 - 55e3);              // after the snapshot, and older than the eight hundred changes after it
  for (let n = 1; n <= 900; n += 1) github.edit(n, T0 - 50e3 + n * 50, `Renamed ${n}`);
  let written = T0 - 60e3;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written});
  p.live.start();
  await p.advance(0);
  assert.deepEqual(p.kinds(), ['snapshot', ...Array(8).fill('changes')]);
  assert.ok(p.stars().has(1000), 'passed over');
  await p.advance(90e3);
  assert.deepEqual(p.kinds().slice(9), ['snapshot', 'changes'], 'the same snapshot again: one search, not a catch-up again');
  await p.advance(20 * 60e3);
  assert.ok(!p.kinds().includes('open'), 'no paging');
  assert.equal(p.stars().size, 1500);
  written = p.clock.now - 60e3;
  await p.advance(10 * 60e3);
  assert.ok(!p.stars().has(1000), 'a newer snapshot fills in what was passed over');
  assert.equal(p.stars().size, 1499);
});

test('a snapshot that cannot be read keeps the list, search goes on, and the same file read again is used', async () => {
  const github = new GitHub(1500, T0);
  let reads = 0;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 60e3, snapshotStatus: () => (reads++ === 1 ? 404 : 200)});
  p.live.start();
  await p.advance(0);
  assert.equal(p.stars().size, 1500);
  github.close(30, T0 + 12 * 60e3);
  await p.advance(14 * 60e3);                  // read again at ten minutes: not found; search still says what changes
  assert.ok(!p.kinds().includes('open'), 'no paging');
  assert.equal(p.stars().size, 1499);
  assert.ok(!p.stars().has(30));
  await p.advance(3 * 60e3);                   // tried again five minutes later: the same file
  assert.equal(reads, 3);
  assert.equal(p.stars().size, 1499);
  assert.equal(p.last().status.error, null);
  await p.advance(11 * 60e3);
  assert.equal(p.stars().size, 1499);
});

test('a snapshot that stops coming: search keeps the whole list, which says it may be out of date, until a fresh one', async () => {
  const github = new GitHub(1100, T0);        // more than search gives, and few: the test runs twelve hours of looks
  let written = T0 - 60e3;                     // the publisher stops after this file
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written});
  p.live.start();
  await p.advance(0);
  assert.equal(p.stars().size, 1100);
  assert.equal(p.last().status.limited, false);
  github.later.push({at: T0 + 30 * 60e3, fn: () => github.edit(7, T0 + 30 * 60e3, 'Renamed')});
  await p.advance(63 * 60e3);                  // the file is now over an hour old
  assert.equal(p.stars().size, 1100, 'no drop to search\'s thousand');
  assert.ok(!p.kinds().includes('open'), 'search only for changes, not paging');
  assert.ok(p.changes.every(c => c.items.every(i => i.state === 'open')), 'no pull request fades');
  let s = p.last().status;
  assert.equal(s.limited, true);
  assert.equal(s.complete, iso(T0 - 60e3).replace('Z', '.000Z'));
  assert.equal(s.error, null);
  assert.ok(Date.parse(s.updated) >= p.clock.now - 90e3, 'updated as of search\'s last answer');
  // A reload meanwhile asks search from where this page had got to, not from the old snapshot.
  const q = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => written, storage: p.storage});
  q.clock.now = p.clock.now;
  q.live.start();
  await q.advance(0);
  assert.deepEqual(q.kinds(), ['snapshot', 'changes']);
  const kept = JSON.parse(p.storage.get('tauceti-live-v1')).since;
  assert.ok(kept > T0, 'search has moved on since the file');
  assert.ok(decodeURIComponent(q.requests[1].url).includes(`updated:>=${iso(kept)}`));
  assert.equal(q.stars().size, 1100);
  assert.equal(q.last().status.limited, true);
  github.close(40, T0 + 6 * 60 * 60e3);        // a real closing, which search reports
  await p.advance(12 * 60 * 60e3);
  assert.equal(p.stars().size, 1099);
  assert.ok(!p.stars().has(40));
  const faded = new Set(p.changes.flatMap(c => c.items.filter(i => i.state !== 'open').map(i => i.number)));
  assert.deepEqual([...faded], [40]);
  s = p.last().status;
  assert.equal(s.limited, true);
  assert.ok(Date.parse(s.updated) >= p.clock.now - 90e3);
  const searches = p.requests.filter(r => r.url.includes('/search/')).length;
  assert.ok(searches < 13 * 60 * 60e3 / 90e3 * 1.2, `${searches} searches: about one a look`);
  written = p.clock.now - 60e3;                // the publisher is back
  await p.advance(6 * 60e3);
  assert.equal(p.stars().size, 1099);
  assert.equal(p.last().status.limited, false);
});

test('a snapshot after a long time hidden takes away quietly what went without its recent list saying how', async () => {
  const github = new GitHub(1500, T0);
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: now => now - 60e3});
  p.live.start();
  await p.advance(0);
  await p.visibility('hidden');
  github.close(30, T0 + 60 * 60e3, {bors: true});   // landed through bors nine hours before the next file
  await p.advance(10 * 60 * 60e3);
  github.close(31, p.clock.now - 5 * 60e3);         // closed in the file's recent list
  const before = p.changes.length;
  await p.visibility('visible');
  await p.advance(0);
  assert.ok(!p.stars().has(30) && !p.stars().has(31));
  const after = p.changes.slice(before).flatMap(c => c.items);
  assert.ok(!after.some(i => i.number === 30), 'no fade for the one that landed long before');
  assert.ok(after.some(i => i.number === 31 && i.state === 'closed'), 'the recent one fades as the file says');
});

test('every search counts toward one budget: never more than ten in any minute', async () => {
  const github = new GitHub(1500, T0 - 2 * 60 * 60e3);
  churn(github, T0 - 55 * 60e3, T0 + 10 * 60e3, 16);           // over 800 changes since the snapshot
  let reads = 0;
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, snapshotAt: () => T0 - 55 * 60e3, snapshotStatus: () => (reads++ ? 404 : 200)});
  p.live.start();
  await p.advance(20e3);
  assert.deepEqual(p.kinds(), ['snapshot', ...Array(8).fill('changes')], 'a catch-up that cannot finish');
  await p.visibility('hidden');
  await p.advance(10e3);
  await p.visibility('visible');                               // back within a minute: the snapshot is gone (404)
  await p.advance(10 * 60e3);
  assert.ok(p.kinds().filter(k => k === 'open').length <= 10, 'the list stays whole: search for changes, and one paging look to mend what a catch-up passed over');
  const searches = p.requests.filter(r => r.url.includes('/search/')).map(r => r.at);
  const peak = Math.max(...searches.map(at => searches.filter(b => b > at - 60e3 && b <= at).length));
  assert.ok(peak <= 10, `${peak} searches within one minute`);
});

test('a snapshot that would take away more than half the stars at once is believed only when a second one agrees', async () => {
  const github = new GitHub(1500, T0);
  let written = T0 - 60e3, truncated = false;
  const body = () => { const s = github.snapshot(written); if (truncated) { s.prs = s.prs.slice(0, 100); s.count = 100; } return s; };
  const p = page(SOURCE, {github, snapshot: SNAPSHOT, body});
  p.live.start();
  await p.advance(0);
  assert.equal(p.stars().size, 1500);
  truncated = true;                             // a bad file: only the first hundred
  written = T0 + 5 * 60e3;
  await p.advance(12 * 60e3);
  const reads = p.requests.filter(r => r.url === SNAPSHOT).length;
  assert.ok(reads >= 3, 'read again at each look while in doubt');
  assert.equal(p.stars().size, 1500, 'the same file again is not a second opinion');
  assert.ok(!p.kinds().includes('open'), 'and no fallback to paging meanwhile');
  written = T0 + 11 * 60e3;                     // a second, newer file says the same: they really went
  await p.advance(2 * 60e3);
  assert.equal(p.stars().size, 100);
});
