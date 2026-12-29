import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createServer } from 'node:http';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'tauceti-migration-'));
const output = path.join(temp, 'site'), data = path.join(temp, 'data');
fs.mkdirSync(data);
const dates = Array.from({length: 60}, (_, i) => new Date(Date.UTC(2026, 9, i + 1)).toISOString().slice(0, 10));
fs.writeFileSync(path.join(data, 'library-loc.json'), JSON.stringify({dates, lines: dates.map((_, i) => 5000000 + i * 1000), generated_at: '2026-11-30T00:00:00Z'}));
fs.writeFileSync(path.join(data, 'mathlib-baseline.json'), JSON.stringify({ref: 'a'.repeat(40), lines: 1000000}));
fs.mkdirSync(path.join(data, 'static'));
const prStats = {
  snapshot: '2026-11-17T00:34:40Z',
  rolling_seven_day: [
    {date: '2026-11-14', merges: 9000, active_authors: 40, median_merge_hours: 24},
    {date: '2026-11-15', merges: 8485, active_authors: 40, median_merge_hours: 26},
    {date: '2026-11-16', merges: 8600, active_authors: 41, median_merge_hours: 25},
  ],
};
fs.writeFileSync(path.join(data, 'static/pr-stats.json'), JSON.stringify(prStats));
// The news section is built by scripts/build_blog.sh, which needs Lean; CI builds it first.
assert.ok(process.env.TAUCETI_BLOG, 'set TAUCETI_BLOG to the output of scripts/build_blog.sh');
const build = spawnSync('python3', ['scripts/build_site.py', '--out', output, '--data', data, '--blog', path.resolve(root, process.env.TAUCETI_BLOG)], {cwd: root, stdio: 'inherit'});
assert.equal(build.status, 0);
const server = createServer((request, response) => {
  let relative = decodeURIComponent(new URL(request.url, 'http://localhost').pathname);
  let local = path.join(output, relative);
  if (!local.startsWith(output + path.sep)) { response.writeHead(403).end(); return; }
  try {
    if (fs.statSync(local).isDirectory()) local = path.join(local, 'index.html');
    response.setHeader('Content-Type', local.endsWith('.js') ? 'text/javascript' : local.endsWith('.css') ? 'text/css' : local.endsWith('.json') ? 'application/json' : 'text/html');
    fs.createReadStream(local).pipe(response);
  } catch { response.writeHead(404).end(fs.readFileSync(path.join(output, '404.html'))); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const url = 'http://127.0.0.1:' + server.address().port;
const browser = await chromium.launch({headless: true});
try {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  await page.route('https://fonts.googleapis.com/**', route => route.abort());
  await page.goto(url + '/blog/2026-10-28-simple-quality-indicators-for-lean-libraries/');
  const rows = page.getByRole('row').filter({has: page.getByRole('rowheader', {name: 'AxiomMath Stacks', exact: true})});
  assert.equal(await rows.count(), 3);
  assert.match(await rows.nth(0).innerText(), /103\/1,000.*10.3%/);
  assert.match(await rows.nth(1).innerText(), /64\/1,000.*6.4%/);
  assert.match(await rows.nth(2).innerText(), /118\/372.*31.7%/);

  await page.goto(url + '/growth.html');
  // Daily rolling counts match the headline, including across Sunday/Monday, without progress.json.
  const mergesHit = page.locator('#merges rect[tabindex="0"]');
  const mergesTooltip = page.locator('#merges .tooltip');
  await mergesHit.focus();
  assert.match(await mergesTooltip.innerText(), /16 Nov 2026.*8,600.*PRs merged in trailing 7 days/s);
  assert.equal(await page.locator('[data-stat="merges7"] .v').innerText(), '8,600');
  await mergesHit.press('ArrowLeft');
  assert.match(await mergesTooltip.innerText(), /15 Nov 2026.*8,485/s);
  await mergesHit.press('ArrowLeft');
  assert.match(await mergesTooltip.innerText(), /14 Nov 2026.*9,000/s);
  assert.doesNotMatch(await mergesTooltip.innerText(), /Partial|Complete/);
  const hit = page.locator('#loc rect[tabindex="0"]');
  await hit.focus();
  const tooltip = page.locator('#loc .tooltip');
  assert.match(await tooltip.innerText(), /5,059,000/);
  assert.match(await tooltip.innerText(), /\+1,000.*change since yesterday/s);
  assert.match(await tooltip.innerText(), /\+1,000.*LOC\/day, trailing 7 days/s);
  assert.match(await tooltip.innerText(), /5.06.*× Mathlib/s);
  assert.match(await tooltip.innerText(), /1,000,000 LOC at pinned aaaaaaaaaaaa/);
  await hit.press('ArrowLeft');
  assert.match(await tooltip.innerText(), /5,058,000/);
  await page.locator('#loc').getByRole('button', {name: '30 days'}).click();
  await hit.focus();
  assert.match(await tooltip.innerText(), /\+1,000.*LOC\/day, trailing 7 days/s);
  await page.setViewportSize({width: 390, height: 844});
  await page.locator('#loc svg').waitFor();
  await hit.dispatchEvent('pointermove', {clientX: 210, clientY: 150, pointerType: 'touch'});
  assert.ok(await page.locator('#loc .tooltip').evaluate(n => n.getBoundingClientRect().right <= innerWidth));

  // A retained data build predating the baseline still has usable growth tooltips.
  fs.unlinkSync(path.join(output, 'data/mathlib-baseline.json'));
  await page.reload();
  await hit.focus();
  assert.match(await tooltip.innerText(), /Mathlib baseline unavailable/);
  assert.match(await tooltip.innerText(), /change since yesterday/);

  // Old entry points are real HTTP 200 pages, and preserve bookmarks when moving.
  for (const old of ['Statistics', 'statistics']) {
    assert.equal((await fetch(url + '/' + old + '/')).status, 200);
    await page.goto(url + '/' + old + '/?range=30#loc');
    await page.waitForURL(url + '/growth.html?range=30#loc');
  }
  assert.equal((await fetch(url + '/docs/')).status, 200);
  await page.route('https://taucetiproject.github.io/TauCeti/docs/**', route =>
    route.fulfill({status: 200, contentType: 'text/html', body: '<h1>API docs</h1>'}));
  await page.goto(url + '/docs/?q=group#result');
  await page.waitForURL('https://taucetiproject.github.io/TauCeti/docs/?q=group#result');

  assert.deepEqual(errors, []);

  // Forced colours drop the gradient and the shadow of an unassessed segment: its outline must stay, and add no width.
  await page.goto(url + '/structure.html');
  const unassessed = () => page.evaluate(() => {
    const strip = document.createElement('div');
    strip.className = 'segs';
    strip.style.width = '300px';
    strip.innerHTML = '<span class="seg done"></span><span class="seg unassessed"></span>';
    document.body.append(strip);
    const segment = strip.lastElementChild, style = getComputedStyle(segment);
    const result = {outline: style.outlineStyle, thickness: style.outlineWidth, width: segment.getBoundingClientRect().width};
    strip.remove();
    return result;
  });
  const normal = await unassessed();
  assert.equal(normal.outline, 'none');
  await page.emulateMedia({forcedColors: 'active'});
  assert.deepEqual(await unassessed(), {outline: 'solid', thickness: '1px', width: normal.width});

  console.log('browser: migrated audit rows, trailing seven-day merges, keyboard/touch tooltips, range selection and unavailable baseline passed');
} finally {
  await browser.close();
  await new Promise(resolve => server.close(resolve));
  fs.rmSync(temp, {recursive: true, force: true});
}
