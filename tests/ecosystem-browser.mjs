// ecosystem.html against fixture data: outlines and marks follow the needs, the card shows each prompt,
// by pointer, keyboard, list and address, and it stays reachable on a narrow screen.
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createServer } from 'node:http';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'tauceti-ecosystem-'));
const output = path.join(temp, 'site'), data = path.join(temp, 'data');
fs.mkdirSync(data);
const lib = (id, box, needs = [], over = {}) => ({ size: 'cell', state: needs.includes('adopt') ? 'away' : needs.includes('moving') ? 'moving' : 'home', lines: 1234567, outdated: needs.includes('outdated'), id, repo: 'org/' + id, name: id, area: 'Area of ' + id, box, toolchain: 'v4.37.0', stars: 5, pushed: '2026-12-01',
  reports: [], needs: needs.map(kind => ({ kind, text: 'Text ' + kind, prompt: `/goal ${kind} org/${id}` })), ...over });
fs.writeFileSync(path.join(data, 'ecosystem.json'), JSON.stringify({
  generated_at: new Date().toISOString(), lean: { latest: 'v4.37.1', oldest_supported: 'v4.36.0', target: 'v4.37.0' }, report_max_age_days: 30, size: [2400, 900], view_width: 1400, frontier_x: 1400,
  signpost: [1200, 26], views: [{ id: 'on', label: 'On', x: 0 }, { id: 'off', label: 'Off', x: 1000 }],
  libraries: [lib('base', [0, 800, 2400, 90], [], { size: 'base', state: 'foundation' }), lib('late', [20, 650, 280, 100], ['outdated', 'adopt'], { size: 'large', builds_on: ['far'] }), lib('far', [2000, 650, 300, 100], ['adopt'], { size: 'large' }),
    lib('told', [320, 650, 300, 100], ['reported'], { size: 'large', reports: [{ url: 'https://example.org/report', date: '2026-12-10', by: 'alice' }] }),
    lib('going', [700, 650, 200, 100], ['outdated', 'moving'], { needs: ['outdated', 'moving'].map(kind => ({ kind, text: kind, prompt: '/goal ' + kind, pulls: kind === 'moving' ? [{ url: 'https://github.com/org/going/pull/7', title: 'move to Tau Ceti', updated: '2026-12-20', conflicts: false }] : undefined })) }), lib('cell', [640, 530, 140, 66], ['unreported'], { uses: ['base', 'other'], feet: [['base', 0.25], ['other', 0.75]] }),
    lib('n1', [55, 200, 90, 27], [], { size: 'node', group: 'o', outdated: true, note: 'Someone is on it.' }), lib('n2', [55, 90, 90, 27], ['outdated'], { size: 'node', group: 'o' }),
    lib('2024', [700, 40, 60, 40], [], { size: 'tiny', papers: 4084 }), lib('pre1500', [770, 40, 60, 40], [], { size: 'tiny', papers: 1 })],
  orgs: [{ id: 'o', name: 'Org', org: 'Org', count: 2, state: 'away', all_outdated: true, outdated: true, box: [0, 40, 600, 300], needs: [{ kind: 'outdated', text: 'All', prompt: '/goal all' }],
    edges: [{ from: 'n1', to: 'n2', points: [[100, 100], [100, 200]] }] }],
}));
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
const url = `http://127.0.0.1:${server.address().port}/ecosystem.html`;
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  await page.route(/fonts\.g/, route => route.abort());
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(url);
  const at = id => page.locator(`.lib[data-id="${id}"]`), card = page.locator('.eco-card');
  await at('late').waitFor();
  assert.equal(await at('late').locator('.edge').count(), 1);
  assert.equal(await at('far').locator('.edge').count(), 0, 'not being on Tau Ceti is no outline');
  assert.equal(await at('base').locator('.edge').count(), 0);
  assert.equal(await at('cell').locator('.mark.unreported').count(), 1);
  assert.equal(await at('told').locator('.mark.reported').count(), 1);
  assert.equal(await at('o').locator('.edge').count(), 1, 'the organization is outlined');
  assert.equal(await at('n1').locator('.edge').count(), 0, 'and not each library, when all need the same');
  assert.deepEqual(await at('going').locator('.edge').evaluateAll(es => es.map(e => e.getAttribute('class'))), ['edge outdated', 'edge moving'], 'both outlines, one inside the other');
  assert.equal(await at('2024').locator('.area').textContent(), '4,084 papers');
  assert.equal(await at('pre1500').locator('.area').textContent(), '1 paper');
  assert.match(await page.locator('.nav-menu a[aria-current=page]').textContent(), /Library Ecosystem/);

  const tip = page.locator('.eco-legend .tip');
  assert.ok(await tip.isHidden());
  await page.locator('.eco-legend .defined').hover();
  assert.ok(await tip.isVisible(), 'the legend defines an outdated Lean');
  await page.mouse.move(1390, 5);

  await at('late').hover();
  await card.waitFor({ state: 'visible' });
  assert.deepEqual(await card.locator('pre code').allTextContents(), ['/goal outdated org/late', '/goal adopt org/late']);
  assert.match(await card.textContent(), /1\.2MLOC/);
  await card.hover();
  await page.waitForTimeout(400);
  assert.ok(await card.isVisible(), 'the card stays while the pointer is on it, to copy from');
  await page.mouse.move(1390, 5);
  await card.waitFor({ state: 'hidden' });

  assert.deepEqual(await at('cell').locator('.foot').evaluateAll(es => es.map(e => [e.getAttribute('class'), +e.getAttribute('width')])), [['foot on-base', 35], ['foot on-other', 105]]);
  await at('cell').hover();
  await card.waitFor({ state: 'visible' });
  assert.equal(await page.locator('.lit').getAttribute('data-id'), 'base', 'what a library stands on is lit');
  await page.mouse.move(1390, 5);
  await card.waitFor({ state: 'hidden' });
  assert.equal(await page.locator('.lit').count(), 0);

  await at('n1').hover();
  await card.waitFor({ state: 'visible' });
  assert.match(await card.textContent(), /Someone is on it\./);
  assert.equal(await card.locator('pre').count(), 0, 'a note asks for nothing');
  await page.mouse.move(1390, 5);
  await card.waitFor({ state: 'hidden' });

  await at('going').hover();
  await card.waitFor({ state: 'visible' });
  assert.equal(await card.locator('.need.moving a').getAttribute('href'), 'https://github.com/org/going/pull/7');
  await page.mouse.move(1390, 5);
  await card.waitFor({ state: 'hidden' });

  await at('told').focus();
  await page.keyboard.press('Enter');
  assert.equal(await card.locator('.need a').getAttribute('href'), 'https://example.org/report');
  await page.keyboard.press('Escape');
  assert.ok(await card.isHidden());
  assert.equal(await page.evaluate(() => document.activeElement.dataset.id), 'told');

  const inside = async id => { const b = await at(id).boundingBox(), w = await page.locator('.eco-window').boundingBox(); return b.x >= w.x - 1 && b.x + b.width <= w.x + w.width + 1; };
  assert.ok(!await inside('far'));
  assert.equal(await at('base').locator('.name').count(), 2, 'the foundation is named in both views');
  await page.locator('.eco-switch button', { hasText: 'Off' }).click();
  const passed = new Set();
  for (let i = 0; i < 12; i++) { passed.add(Math.round(await page.evaluate(() => new DOMMatrix(getComputedStyle(document.querySelector('.eco-slide')).transform).m41))); await page.waitForTimeout(90); }
  assert.ok(passed.size >= 4, 'the map slides across: ' + [...passed]);
  assert.ok(await inside('far') && !await inside('late'), 'the switch moves to the other view');
  await page.locator('#eco-list button', { hasText: 'org/late' }).click();
  assert.ok(await inside('late'), 'and a library chosen from the list brings its own view');
  assert.match(await at('late').textContent(), /uses far/);
  assert.deepEqual(await page.locator('.lit').evaluateAll(es => es.map(e => e.dataset.id)), ['far']);
  await card.locator('.related button').click();
  assert.ok(await inside('far'), 'a library it uses is a click away, in the other view');
  assert.match(await card.textContent(), /Used by late/);
  await page.keyboard.press('Escape');
  await page.locator('#eco-list button', { hasText: 'org/late' }).click();
  assert.ok(await card.isVisible());
  await page.goto('about:blank');
  await page.goto(url + '#cell');
  await card.waitFor({ state: 'visible' });
  assert.match(await card.textContent(), /unreported org\/cell/);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('about:blank');
  await page.goto(url + '#late');
  await card.waitFor({ state: 'visible' });
  const box = await card.boundingBox();
  assert.ok(box.x >= 0 && box.x + box.width <= 390, 'the card fits a phone: ' + JSON.stringify(box));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'only the map scrolls sideways');
  // What everything rests on is on a laptop's screen without scrolling, in both views, whatever the drawing's own height.
  const drawn = JSON.parse(fs.readFileSync(path.join(data, 'ecosystem.json'), 'utf8'));
  const foundation = (id, box) => lib(id, box, [], { size: 'base', state: 'foundation' });
  fs.writeFileSync(path.join(output, 'data', 'ecosystem.json'), JSON.stringify({ ...drawn, size: [2536, 660], views: [drawn.views[0], { ...drawn.views[1], x: 1136 }],
    orgs: [], libraries: [foundation('mathlib', [0, 592, 2536, 68]), foundation('tauceti', [362, 450, 828, 132])] }));
  await page.setViewportSize({ width: 1440, height: 800 });
  await page.goto('about:blank');
  await page.goto(url);
  const seen = async id => { const b = await at(id).locator('.box').boundingBox(); return b.y >= 0 && b.y + b.height <= 800; };
  await at('mathlib').waitFor();
  assert.ok(await seen('mathlib') && await seen('tauceti') && await inside('tauceti'), 'Mathlib and Tau Ceti show at once');
  await page.locator('.board.off').click();
  assert.ok(await seen('mathlib'), 'and Mathlib in the other view');
  assert.equal(await page.locator('.eco-switch [aria-pressed=true]').getAttribute('data-view'), 'off', 'the signpost switches too');
  assert.deepEqual(errors, []);
  console.log('ecosystem page: ok');
} finally {
  await browser.close();
  server.close();
  fs.rmSync(temp, { recursive: true });
}
