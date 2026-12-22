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
const lib = (id, box, needs = [], over = {}) => ({ id, repo: 'org/' + id, name: id, area: 'Area of ' + id, box, toolchain: 'v4.37.0', stars: 5, pushed: '2026-12-01',
  reports: [], needs: needs.map(kind => ({ kind, text: 'Text ' + kind, prompt: `/goal ${kind} org/${id}` })), ...over });
fs.writeFileSync(path.join(data, 'ecosystem.json'), JSON.stringify({
  generated_at: new Date().toISOString(), lean: { latest: 'v4.37.1', oldest_supported: 'v4.36.0', target: 'v4.37.0' }, report_max_age_days: 30, size: [2400, 900], view_width: 1400, frontier_x: 1400,
  views: [{ id: 'on', label: 'On', x: 0 }, { id: 'off', label: 'Off', x: 1000 }],
  libraries: [lib('base', [0, 800, 2400, 90], [], { style: 'gold', role: 'foundation' }), lib('late', [20, 650, 280, 100], ['outdated', 'adopt']), lib('far', [2000, 650, 300, 100], ['adopt']),
    lib('told', [320, 650, 300, 100], ['reported'], { reports: [{ url: 'https://example.org/report', date: '2026-12-10', by: 'alice' }] })],
  panels: [{ id: 'p', title: 'Panel', box: [640, 500, 300, 200], columns: 2, libraries: [lib('cell', null, ['unreported'])] },
    { id: 'o', title: 'Org', org: 'Org', box: [0, 40, 600, 300], needs: [{ kind: 'outdated', text: 'All', prompt: '/goal all' }],
      edges: [{ from: 'n1', to: 'n2', points: [[100, 100], [100, 200]] }],
      libraries: [lib('n1', null, ['outdated'], { at: [55, 200, 90, 27] }), lib('n2', null, ['outdated'], { at: [55, 90, 90, 27] })] }],
  years: { box: [700, 40, 300, 160], libraries: [lib('2024', null), lib('pre1500', null)] },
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
  assert.match(await page.locator('.nav-menu a[aria-current=page]').textContent(), /Library Ecosystem/);

  await at('late').hover();
  await card.waitFor({ state: 'visible' });
  assert.deepEqual(await card.locator('pre code').allTextContents(), ['/goal outdated org/late', '/goal adopt org/late']);
  await card.hover();
  await page.waitForTimeout(400);
  assert.ok(await card.isVisible(), 'the card stays while the pointer is on it, to copy from');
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
  await page.waitForTimeout(900);
  assert.ok(await inside('far') && !await inside('late'), 'the switch moves to the other view');
  await page.locator('#eco-list button', { hasText: 'org/late' }).click();
  assert.ok(await inside('late'), 'and a library chosen from the list brings its own view');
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
  // The real drawing: what everything rests on is on a laptop's screen without scrolling, in both views.
  const drawing = JSON.parse(fs.readFileSync(path.join(root, 'ecosystem', 'libraries.json'), 'utf8'));
  const { size, views, view_width, frontier_x } = drawing;
  fs.writeFileSync(path.join(output, 'data', 'ecosystem.json'), JSON.stringify({ ...JSON.parse(fs.readFileSync(path.join(data, 'ecosystem.json'), 'utf8')),
    size, views, view_width, frontier_x, panels: [], years: { box: drawing.years.box, libraries: [lib('2024', null), lib('pre1500', null)] },
    libraries: drawing.libraries.map(l => lib(l.id, l.box, [], { style: l.style, role: l.role })) }));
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
