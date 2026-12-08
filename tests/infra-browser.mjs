// infra.html against a fixture snapshot, with GitHub's search answered by a fixture: what the page
// says changed since the snapshot.
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createServer } from 'node:http';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'tauceti-infra-'));
const output = path.join(temp, 'site'), data = path.join(temp, 'data');
fs.mkdirSync(data);

const SNAPSHOT = '2026-12-07T12:00:00Z';
const row = (number, title, over = {}) => ({
  id: 'TauCetiWorker#' + number, repo: 'TauCetiWorker', number, title, url: 'https://github.com/TauCetiProject/TauCetiWorker/pull/' + number,
  author: 'alice', draft: false, created: '2026-12-01T00:00:00Z', updated: '2026-12-02T00:00:00Z', pushed: '2026-12-02T00:00:00Z',
  conflict: false, mergeable: 'MERGEABLE', ci: {state: 'green', failing: [], incomplete: [], flaky: []}, decision: null, labels: [],
  threads: {open: 0, current: 0}, ready: true, stacked_on: [], refs: [], group: null, note: null, rank: null,
  turn: {who: 'review', on: [], reason: 'no review yet', since: '2026-12-02T00:00:00Z', approved_by: [], stale_approval: [], changes_requested_by: [], reviewed: {}},
  action: {do: 'first_review', why: 'no review yet', links: {}}, ...over,
});
fs.writeFileSync(path.join(data, 'infra-prs.json'), JSON.stringify({
  schema: 1, generated_at: SNAPSHOT, owner: 'TauCetiProject', repos: ['TauCeti', 'TauCetiWorker'], mixed: ['TauCeti'], refresh_hours: 3,
  failed: [], collected: {}, groups: [], resolved: [], resolved_days: 3,
  prs: [row(1, 'Shown and untouched'), row(2, 'Shown and updated'), row(3, 'Shown and merged'),
    row(7, 'Approved, not merged', {turn: {who: 'review', on: [], reason: 'approved, not merged', since: '2026-12-02T00:00:00Z', approved_by: ['carol'],
      stale_approval: [], changes_requested_by: [], reviewed: {}}, action: {do: 'merge', why: 'approved, not merged', links: {}}}),
    row(8, 'Waits on a maintainer, never reviewed', {ready: false, turn: {who: 'review', on: [], reason: "needs a maintainer's approval (scope)",
      since: '2026-12-02T00:00:00Z', approved_by: [], stale_approval: [], changes_requested_by: [], reviewed: {}},
      action: {do: 'maintainer_approval', why: "needs a maintainer's approval (scope)", links: {}}}),
    row(9, 'Reviewed clean, not approved', {turn: {who: 'review', on: [], reason: 'reviewed without findings by bob, not approved',
      since: '2026-12-02T00:00:00Z', approved_by: [], stale_approval: [], changes_requested_by: [], reviewed: {}},
      action: {do: 'approve', why: 'reviewed without findings by bob, not approved', links: {}}})],
  hidden: [{id: 'TauCetiWorker#4', repo: 'TauCetiWorker', number: 4, title: 'Hidden and updated', url: 'u', author: 'alice', why: 'Not infrastructure'}],
}));
// What GitHub would answer to "updated since the snapshot" in the infrastructure repositories.
const item = (number, title, over = {}) => ({
  number, title, state: 'open', html_url: 'https://github.com/TauCetiProject/TauCetiWorker/pull/' + number, created_at: '2026-12-01T00:00:00Z',
  repository_url: 'https://api.github.com/repos/TauCetiProject/TauCetiWorker', user: {login: 'bob'}, pull_request: {merged_at: null}, ...over,
});
const search = {total_count: 5, items: [
  item(2, 'Shown and updated'),
  item(3, 'Shown and merged', {state: 'closed', pull_request: {merged_at: '2026-12-07T13:00:00Z'}}),
  item(4, 'Hidden and updated'),
  item(5, 'Opened after the snapshot', {created_at: '2026-12-07T14:00:00Z'}),
  item(6, 'Reopened after the snapshot', {created_at: '2026-11-01T00:00:00Z'}),
]};

const build = spawnSync('python3', ['scripts/build_site.py', '--out', output, '--data', data], {cwd: root, stdio: 'inherit'});
assert.equal(build.status, 0);
const server = createServer((request, response) => {
  let local = path.join(output, decodeURIComponent(new URL(request.url, 'http://localhost').pathname));
  if (!local.startsWith(output + path.sep)) { response.writeHead(403).end(); return; }
  try {
    if (fs.statSync(local).isDirectory()) local = path.join(local, 'index.html');
    response.setHeader('Content-Type', local.endsWith('.js') ? 'text/javascript' : local.endsWith('.css') ? 'text/css' : local.endsWith('.json') ? 'application/json' : 'text/html');
    fs.createReadStream(local).pipe(response);
  } catch { response.writeHead(404).end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const url = 'http://127.0.0.1:' + server.address().port;
const browser = await chromium.launch({headless: true});
try {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  let asked = null;
  await page.route('https://api.github.com/**', route => {
    asked = new URL(route.request().url()).searchParams.get('q');
    return route.fulfill({contentType: 'application/json', headers: {'access-control-allow-origin': '*'}, body: JSON.stringify(search)});
  });
  await page.goto(url + '/infra.html');
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null);
  const live = await page.evaluate(() => window.TCInfra.live());

  // The one question covers the infrastructure repositories only, since the snapshot.
  assert.match(asked, /updated:>2026-12-07T12:00:00Z/);
  assert.match(asked, /repo:TauCetiProject\/TauCetiWorker/);
  assert.doesNotMatch(asked, /repo:TauCetiProject\/TauCeti(\s|$)/, 'the mixed repository is not asked about');

  assert.deepEqual(live.changed, {'TauCetiWorker#2': 'updated', 'TauCetiWorker#3': 'merged'});
  // A hidden pull request that was merely updated is neither a change to a shown one nor news.
  assert.deepEqual(live.opened.map(o => [o.id, o.reopened]), [['TauCetiWorker#5', false], ['TauCetiWorker#6', true]]);

  const box = await page.innerText('#infra-age');
  assert.match(box, /2 of these pull requests changed/);
  assert.match(box, /2 opened or reopened/);
  assert.match(box, /Opened after the snapshot/);
  assert.match(box, /Reopened after the snapshot \(bob, reopened\)/);
  assert.doesNotMatch(box, /Hidden and updated/);

  const pills = await page.$$eval('table.infra tbody tr', rows => rows.map(r => [r.querySelector('.pr-id').textContent,
    [...r.querySelectorAll('.status-pill')].map(p => p.textContent).filter(t => /since/.test(t))]));
  assert.deepEqual(pills.sort(), [['Worker#1', []], ['Worker#2', ['changed since']], ['Worker#3', ['merged since']], ['Worker#7', []], ['Worker#8', []], ['Worker#9', []]]);
  const waits = await page.$$eval('table.infra tbody tr', rows => rows.map(r => [r.querySelector('.pr-id').textContent, r.querySelector('td.turn-review b')?.textContent]));
  assert.deepEqual(waits.find(w => w[0] === 'Worker#9'), ['Worker#9', 'an approval']);
  // "no review yet" leaves out a pull request someone has reviewed without findings.
  await page.goto(url + '/infra.html#show=unreviewed');
  await page.reload();
  await page.waitForSelector('#infra .panel, #infra p');
  assert.deepEqual((await page.$$eval('table.infra tbody tr .pr-id', ids => ids.map(i => i.textContent))).sort(), ['Worker#1', 'Worker#2', 'Worker#3']);
  // "approved, not merged" shows what someone approved, and not a pull request that only waits on a maintainer.
  await page.goto(url + '/infra.html#show=approved');
  await page.reload();
  await page.waitForSelector('#infra .panel, #infra p');
  const approved = await page.$$eval('table.infra tbody tr .pr-id', ids => ids.map(i => i.textContent));
  assert.deepEqual(approved, ['Worker#7']);
  assert.deepEqual(errors, []);
  console.log('infra-browser: ok');
} finally {
  await browser.close();
  server.close();
  fs.rmSync(temp, {recursive: true, force: true});
}
