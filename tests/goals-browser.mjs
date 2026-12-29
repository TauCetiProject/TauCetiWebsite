// goals.html and goal.html against fixture data: what is shown for each state, the filters, the links into
// the READMEs, a large goal, a list that records no states, and a phone's width.
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createServer } from 'node:http';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'tauceti-goals-'));
const output = path.join(temp, 'site'), data = path.join(temp, 'data');
fs.mkdirSync(path.join(data, 'goals'), { recursive: true });
const commit = 'a'.repeat(40), blob = `https://github.com/TauCetiProject/TauCetiRoadmap/blob/${commit}/`;
const long = 'NoncommutativeAndEquivariantIwasawaTheoryOfEverythingElse';
const goal = (name, roadmaps, ready, over = {}) => {
  const counts = { done: 0, progress: 0, held: 0, open: 0, unrecorded: 0 };
  roadmaps.forEach(r => { r.counts = {}; r.items.forEach(i => { counts[i.state]++; r.counts[i.state] = (r.counts[i.state] || 0) + 1; }); });
  fs.writeFileSync(path.join(data, 'goals', name + '.json'), JSON.stringify({ name, commit, roadmaps, ready }));
  return { name, description: 'The theorem `' + name + '`', assignable: true, format: 1, items: roadmaps.flatMap(r => r.items).length, roadmaps: roadmaps.length,
    counts, archived: 1, ready: ready && ready.length, roots: [{ roadmap: 'Alpha', path: 'TauCetiRoadmap/Alpha' }], exclude: [], ...over };
};
const section = (id, state, over = {}) => ({ id, title: `§${id} Section ${id}`, state, ...over });
const small = goal('Small', [
  { id: 'Alpha', path: 'TauCetiRoadmap/Alpha', root: true, ready: 1, items: [section('1.1', 'open', { at: '11-section-11' }), section('1.2', 'open', { at: 42, waits: [0, 3] }), section('1.3', 'done')] },
  { id: long, path: 'TauCetiRoadmap/' + long, ready: 0, items: [section('2.1', 'held', { held: 'Dependencies line 7 names sections of the layer in more than one place' }), section('2.2', 'progress', { partial: '#17' })] },
], [0]);
const big = goal('Big', Array.from({ length: 200 }, (_, r) => ({ id: 'R' + r, path: 'TauCetiRoadmap/R' + r, ready: 5, items: Array.from({ length: 25 }, (_, i) => section(r + '.' + i, 'open', i < 5 ? {} : { waits: [r * 25] })) })),
  Array.from({ length: 1000 }, (_, i) => Math.floor(i / 5) * 25 + i % 5), { assignable: false });
const unrecorded = goal('Unrecorded', [{ id: 'Alpha', path: 'TauCetiRoadmap/Alpha', ready: 0, items: [section('1.1', 'unrecorded'), section('1.2', 'done'), section('1.3', 'unrecorded', { depends: [0] })] }], null, { format: 2 });
fs.writeFileSync(path.join(data, 'goals.json'), JSON.stringify({ generated_at: '2026-12-20T00:00:00Z', commit, as_of: '2026-12-20T00:00:00Z', basis: 'What the states rest on.', goals: [small, big, unrecorded] }));

const built = spawnSync('python3', ['scripts/build_site.py', '--out', output, '--data', data], { cwd: root, encoding: 'utf8' });
assert.equal(built.status, 0, built.stderr);
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };
const server = createServer((req, res) => {
  const file = path.join(output, decodeURIComponent(req.url.split('?')[0]));
  if (!fs.existsSync(file)) { res.statusCode = 404; return res.end(); }
  res.setHeader('content-type', types[path.extname(file)] || 'application/octet-stream');
  res.end(fs.readFileSync(file));
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const url = `http://127.0.0.1:${server.address().port}/`;
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.route(/fonts\.g/, route => route.abort());
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const tiles = () => page.locator('#goal-tiles .tile').evaluateAll(ts => Object.fromEntries(ts.map(t => [t.querySelector('.k').textContent, t.querySelector('.v').textContent])));
  const board = page.locator('#goal-board > details'), fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

  await page.goto(url + 'goals.html');
  await page.locator('.goal-cards .card').first().waitFor();
  assert.deepEqual(await page.locator('.goal-cards h3 a').allTextContents(), ['Small', 'Big', 'Unrecorded']);
  assert.match(await page.locator('#goals').textContent(), /What the states rest on\./);
  assert.match(await page.locator('#goals-asof').textContent(), /at aaaaaaa, published 20 Dec 2026/);

  await page.locator('.goal-cards h3 a').first().click();
  await board.first().waitFor();
  assert.match(await page.title(), /^Small — Goal/);
  assert.match(await page.locator('.nav-menu a[aria-current=page]').textContent(), /Goals/);
  assert.deepEqual(await tiles(), { sections: '5', done: '1', 'in progress': '1', held: '1', open: '2', 'ready to work on': '1' });
  assert.match(await page.locator('#goal-basis').textContent(), /What the states rest on\..*published 20 Dec 2026/);
  assert.equal(await page.locator('#goal-ready a').getAttribute('href'), blob + 'TauCetiRoadmap/Alpha/README.md#11-section-11');
  assert.equal(await page.locator('.goal-more').count(), 0);
  assert.equal(await page.locator('#goal-held .why a').getAttribute('href'), blob + `TauCetiRoadmap/${long}/README.md?plain=1#L7`);
  assert.equal(await board.locator('li').count(), 0, 'sections are drawn when their roadmap is opened');
  await board.first().locator('summary .rm-meta').click();
  await board.first().locator('li').first().waitFor();
  assert.deepEqual(await board.first().locator('.state').allTextContents(), ['ready', 'open', 'done']);
  assert.equal(await board.first().locator('li a').nth(1).getAttribute('href'), blob + 'TauCetiRoadmap/Alpha/README.md?plain=1#L42');
  assert.match(await board.first().locator('li').nth(1).textContent(), new RegExp(`Waits for §1\\.1, ${long} §2\\.1`));

  await page.selectOption('#goal-show', 'progress');
  assert.match(await board.textContent(), /in progress§2\.2 Section 2\.2Landed in part: #17/);
  await page.selectOption('#goal-show', 'all');
  await page.fill('#goal-q', 'alpha 1.3');
  assert.equal(await page.locator('#goal-shown').textContent(), '1 matching section in 1 roadmap.');
  await page.fill('#goal-q', 'nothing like it');
  assert.equal(await page.locator('#goal-shown').textContent(), 'No section matches.');

  await page.goto(url + 'goal.html?id=Big');
  await board.first().waitFor();
  assert.match(await page.locator('#goal-about').textContent(), /no worker takes work from it yet/);
  assert.equal(await page.locator('#goal-ready li').count(), 12);
  assert.ok(await page.locator('main *').count() < 5000, 'five thousand sections are not all drawn');
  await page.locator('.goal-more').click();
  assert.equal(await page.locator('#goal-show').inputValue(), 'ready');
  assert.equal(await page.locator('#goal-shown').textContent(), '1,000 matching sections in 200 roadmaps.');
  await board.nth(3).locator('summary .rm-meta').click();
  await board.nth(3).locator('li').first().waitFor();
  assert.equal(await board.nth(3).locator('li').count(), 5, 'only the ready ones');

  await page.goto(url + 'goal.html?id=Unrecorded');
  await board.first().waitFor();
  assert.equal((await tiles())['ready to work on'], '—');
  assert.equal((await tiles())['with no state recorded'], '2');
  assert.match(await page.locator('#ready-sub').textContent(), /not known here/);
  assert.equal(await page.locator('#goal-show option[value=ready]').count(), 0);
  await board.first().locator('summary .rm-meta').click();
  assert.match(await board.first().locator('li').nth(2).textContent(), /not recorded§1\.3 Section 1\.3Depends on §1\.1$/);

  await page.goto(url + 'goal.html?id=<b>None');
  assert.match(await page.locator('#goal-missing').textContent(), /There is no goal “<b>None”/);

  await page.setViewportSize({ width: 360, height: 780 });
  for (const at of ['goals.html', 'goal.html?id=Small', 'goal.html?id=Big']) {
    await page.goto(url + at);
    await page.locator('.goal-segs').first().waitFor();
    if (at !== 'goals.html') {
      await board.nth(1).locator('.rm-meta').click();
      await board.nth(1).locator('li').first().waitFor();
    }
    assert.ok(await fits(), at + ' fits a phone');
  }
  assert.deepEqual(errors, []);
  console.log('goal pages: ok');
} finally {
  await browser.close();
  server.close();
  fs.rmSync(temp, { recursive: true });
}
