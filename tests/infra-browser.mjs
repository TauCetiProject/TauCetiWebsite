// infra.html against a fixture snapshot, with GitHub answered by fixtures: what the page says changed
// since the snapshot, which of its two copies it shows, and what it does when the snapshot is stale or
// GitHub will answer no more.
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
  author: 'alice', draft: false, head: 'a'.repeat(40), created: '2026-12-01T00:00:00Z', updated: '2026-12-02T00:00:00Z', pushed: '2026-12-02T00:00:00Z',
  conflict: false, mergeable: 'MERGEABLE', ci: {state: 'green', failing: [], incomplete: [], flaky: []}, decision: null, labels: [],
  threads: {open: 0, current: 0}, ready: true, stacked_on: [], refs: [], group: null, note: null, rank: null,
  turn: {who: 'review', on: [], reason: 'no review yet', since: '2026-12-02T00:00:00Z', approved_by: [], stale_approval: [], changes_requested_by: [], reviewed: {}},
  action: {do: 'first_review', why: 'no review yet', links: {}}, ...over,
});
const snapshot = (over = {}) => ({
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
  ...over,
});
fs.writeFileSync(path.join(data, 'infra-prs.json'), JSON.stringify(snapshot()));
// What GitHub would answer to "updated since the snapshot" in the infrastructure repositories.
const item = (number, title, over = {}) => ({
  number, title, state: 'open', html_url: 'https://github.com/TauCetiProject/TauCetiWorker/pull/' + number, created_at: '2026-12-01T00:00:00Z',
  repository_url: 'https://api.github.com/repos/TauCetiProject/TauCetiWorker', user: {login: 'bob'}, pull_request: {merged_at: null},
  updated_at: '2026-12-07T13:00:00Z', ...over,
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
  let asked = null, singles = [], left = 50, refuse = false, answers = {}, searchFails = false, hold = null;
  // hold: a promise the next question about one pull request waits for, answered as things were when it was asked
  const later = () => { let open; const p = new Promise(r => { open = r; }); return {p, open}; };
  const cors = {'access-control-allow-origin': '*', 'access-control-expose-headers': 'X-RateLimit-Remaining, X-RateLimit-Reset, X-RateLimit-Resource'};
  await page.route('https://api.github.com/**', route => {
    const at = new URL(route.request().url());
    if (at.pathname === '/search/issues') {
      asked = at.searchParams.get('q');
      if (searchFails) return route.fulfill({status: 500, contentType: 'application/json', headers: {...cors, 'x-ratelimit-resource': 'search'}, body: '{}'});
      return route.fulfill({contentType: 'application/json', headers: {...cors, 'x-ratelimit-resource': 'search', 'x-ratelimit-remaining': '9', 'x-ratelimit-reset': '1'}, body: JSON.stringify(search)});
    }
    // One pull request: #2 has a new head, every other one is as the snapshot has it.
    const number = Number(at.pathname.split('/').pop());
    singles.push(number);
    const limits = {...cors, 'x-ratelimit-resource': 'core', 'x-ratelimit-remaining': String(refuse ? 0 : --left), 'x-ratelimit-reset': String(Math.floor(Date.now() / 1000) + 1800)};
    if (refuse) return route.fulfill({status: 403, contentType: 'application/json', headers: limits, body: '{"message":"API rate limit exceeded"}'});
    const body = JSON.stringify({
      number, state: 'open', merged_at: null, draft: false, updated_at: number === 2 ? '2026-12-07T13:00:00Z' : '2026-12-02T00:00:00Z',
      head: {sha: (number === 2 ? 'b' : 'a').repeat(40)}, ...(answers[number] || {})});
    if (hold) { const h = hold; hold = null; return h.p.then(() => route.fulfill({contentType: 'application/json', headers: limits, body})); }
    return route.fulfill({contentType: 'application/json', headers: limits, body});
  });
  await page.goto(url + '/infra.html');
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.details()['TauCetiWorker#2']);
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
  // Of the changed ones, the open one is asked about by itself: it has new commits. The merged one needs no question.
  assert.deepEqual(pills.sort(), [['Worker#1', []], ['Worker#2', ['new commits since']], ['Worker#3', ['merged since']], ['Worker#7', []], ['Worker#8', []], ['Worker#9', []]]);
  assert.deepEqual(singles, [2]);
  assert.equal(await page.$$eval('table.infra tr.moved .pr-id', ids => ids.map(i => i.textContent).sort().join()), 'Worker#2,Worker#3');
  // The snapshot is days old and there is no fresher copy: the page says so, and still shows every row.
  assert.match(box, /Read from GitHub .* ago, at 2026-12-07 12:00 UTC/);
  assert.match(box, /copy made when the site was last built/);
  assert.match(box, /older than it should be/);
  assert.equal(await page.$eval('#infra-age', b => b.className), 'callout stale');
  // "check now" asks about one pull request, in any repository.
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#1")) button.check-now');
  await page.waitForFunction(() => window.TCInfra.details()['TauCetiWorker#1']);
  assert.deepEqual(singles, [2, 1]);
  assert.equal(await page.$eval('table.infra tr:has(.pr-id:text-is("Worker#1")) .pills', p => [...p.querySelectorAll('.status-pill')].map(x => x.textContent).join()), 'ready,unchanged');

  // ----- the newer word wins: a later search over an earlier answer about one pull request, and a later answer over a lagging search -----
  const pillsOf = id => page.$eval(`table.infra tr:has(.pr-id:text-is("${id}")) .pills`, p => [...p.querySelectorAll('.status-pill')].map(x => x.textContent).join());
  // #2 merges after it was asked about: the next search says so, with no further question.
  search.items = [item(2, 'Shown and updated', {state: 'closed', pull_request: {merged_at: '2026-12-07T14:00:00Z'}, updated_at: '2026-12-07T14:00:00Z'})];
  search.total_count = 1;
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await pillsOf('Worker#2'), 'ready,merged since');
  assert.deepEqual(singles, [2, 1]);
  // "check now" finds it later still, reopened with new commits: that stands while the search lags behind it.
  answers[2] = {updated_at: '2026-12-07T15:00:00Z', head: {sha: 'c'.repeat(40)}};
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#2")) button.check-now');
  await page.waitForFunction(() => window.TCInfra.details()['TauCetiWorker#2'].updated === '2026-12-07T15:00:00Z');
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await pillsOf('Worker#2'), 'ready,new commits since');
  assert.deepEqual(singles, [2, 1, 2]);
  // A search that saw it updated after that answer has it asked about again.
  search.items = [item(2, 'Shown and updated', {updated_at: '2026-12-07T16:00:00Z'})];
  answers[2] = {updated_at: '2026-12-07T16:00:00Z', head: {sha: 'd'.repeat(40)}};
  await page.evaluate(() => window.TCInfra.again());
  assert.deepEqual(singles, [2, 1, 2, 2]);
  assert.equal(await page.evaluate(() => window.TCInfra.details()['TauCetiWorker#2'].head), 'd'.repeat(40));

  // ----- what is known stays known: a later search that fails or leaves a pull request out takes nothing back -----
  // #1 was asked about ("unchanged"); a search then sees it merged after that answer.
  search.items = [item(1, 'Shown and untouched', {state: 'closed', pull_request: {merged_at: '2026-12-07T17:00:00Z'}, updated_at: '2026-12-07T17:00:00Z'})];
  search.total_count = 1;
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await pillsOf('Worker#1'), 'ready,merged since');
  searchFails = true;
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await pillsOf('Worker#1'), 'ready,merged since');
  assert.match(await page.innerText('#infra-age'), /could not be asked what has changed since \(HTTP 500\); what is marked below is what was known before\. Since then, .*: 3 of these pull requests changed .*, and 2 opened or reopened/);
  searchFails = false;
  search.items = []; search.total_count = 150;   // a page of other changes: #1 is not on it
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await pillsOf('Worker#1'), 'ready,merged since');
  assert.equal(await pillsOf('Worker#2'), 'ready,new commits since');
  // An answer that arrives after a later one changes nothing: #9, asked about unprompted (the search
  // saw it updated) and answered only after "check now" has found it merged.
  search.items = [item(9, 'Reviewed clean, not approved', {updated_at: '2026-12-07T18:00:00Z'})];
  search.total_count = 1;
  answers[9] = {updated_at: '2026-12-07T18:00:00Z', head: {sha: 'e'.repeat(40)}};
  hold = later();
  const held = hold;
  await page.evaluate(() => { window.TCInfra.again(); });
  await page.waitForFunction(() => document.querySelector('table.infra tr.moved .pr-id') && [...document.querySelectorAll('table.infra tr.moved .pr-id')].some(i => i.textContent === 'Worker#9'));
  while (!singles.includes(9)) await page.waitForTimeout(20);
  answers[9] = {state: 'closed', merged_at: '2026-12-07T19:00:00Z', updated_at: '2026-12-07T19:00:00Z'};
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#9")) button.check-now');
  await page.waitForFunction(() => (window.TCInfra.details()['TauCetiWorker#9'] || {}).state === 'merged');
  assert.equal(await pillsOf('Worker#9'), 'ready,merged since');
  held.open();
  await page.evaluate(() => window.TCInfra.again());   // the round still running: the one the late answer belongs to
  assert.equal(await page.evaluate(() => window.TCInfra.details()['TauCetiWorker#9'].updated), '2026-12-07T19:00:00Z');
  assert.equal(await pillsOf('Worker#9'), 'ready,merged since');
  // The same at the same second: #8, asked about unprompted, is answered open only after "check now"
  // found it closed with the same updated_at. The question asked later stands.
  search.items = [item(8, 'Waits on a maintainer, never reviewed', {updated_at: '2026-12-07T20:00:00Z'})];
  answers[8] = {updated_at: '2026-12-07T20:00:00Z'};
  hold = later();
  const tied = hold;
  await page.evaluate(() => { window.TCInfra.again(); });
  while (!singles.includes(8)) await page.waitForTimeout(20);
  answers[8] = {state: 'closed', updated_at: '2026-12-07T20:00:00Z'};
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#8")) button.check-now');
  await page.waitForFunction(() => (window.TCInfra.details()['TauCetiWorker#8'] || {}).state === 'closed');
  tied.open();
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await page.evaluate(() => window.TCInfra.details()['TauCetiWorker#8'].state), 'closed');
  assert.equal(await pillsOf('Worker#8'), 'closed since');
  answers = {};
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

  // ----- the frequently refreshed copy: read from the address the site's copy names, shown when newer -----
  const site = path.join(output, 'data', 'infra-prs.json'), branch = path.join(output, 'live');
  fs.mkdirSync(branch);
  const minutesAgo = m => new Date(Date.now() - m * 60000).toISOString().replace(/\.\d+Z$/, 'Z');
  const fresh = snapshot({generated_at: minutesAgo(4), source: 'live', refresh_minutes: 10});
  fresh.prs = [row(1, 'Shown and untouched'), row(11, 'Opened since the site was built', {author: 'bob',
    threads: {open: 5, current: 2, unanswered: 2, replied: 2, pushed_since: 1, outdated: 0}, stacked_on: ['TauCetiWorker#1'], behind: ['TauCetiWorker#1'], dependents: [],
    ci: {state: 'awaiting_approval', failing: [], incomplete: [], flaky: [], unapproved: ['CI']}, ready: false})];
  fresh.prs[0].dependents = ['TauCetiWorker#11'];
  fresh.chores = {declared: [
    {id: 'progress-pins', text: 'Move the roadmap gate pin, then the worker pin', owner: 'roed-math', state: 'due', since: minutesAgo(90), done_when: [],
      after: [{id: 'TauCetiProgress#77', state: 'merged', url: 'https://github.com/TauCetiProject/TauCetiProgress/pull/77', at: minutesAgo(90)}]},
    // GitHub could not be asked about TauCeti#55156 this time: the chore shows its last answer
    {id: 'backfill', text: 'Dispatch the label backfill', owner: null, state: 'blocked', since: null, done_when: [],
      after: [{id: 'TauCeti#55156', state: 'open', url: 'https://github.com/TauCetiProject/TauCeti/pull/55156', at: null, last_read: minutesAgo(180)}]}],
    unread: [{kind: 'pull request', id: 'TauCeti#55156', last_read: minutesAgo(180)}, {kind: 'owner', id: 'cbirkbeck', last_read: null},
      {kind: 'pin', id: 'progress', last_read: minutesAgo(240)}],
    pins: [{id: 'progress', name: 'TauCetiProgress in the gate and the worker', pinned: 'TauCetiProgress', branch: 'main', state: 'due', due_days: 0,
      head: 'b'.repeat(40), head_at: minutesAgo(30), pinned_at: '2026-12-07T16:39:27Z', commits: 2, why: 'Move the gate first.', read_at: minutesAgo(240), last_read: minutesAgo(240),
      places: [{repo: 'TauCetiRoadmap', path: '.github/workflows/sync-main.yml', values: ['a'.repeat(40)]}, {repo: 'TauCetiWorker', path: 'tauceti_worker/constants.py', values: ['a'.repeat(40)]}]},
      {id: 'ci-tools', name: 'TauCetiTools in TauCetiCI', pinned: 'TauCetiTools', branch: 'main', state: 'unread', due_days: 30, head: null, head_at: null, commits: null,
        places: [{repo: 'TauCetiCI', path: '.github/workflows/tests.yml', values: []}]}]};
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(fresh));
  fs.writeFileSync(site, JSON.stringify(snapshot({live: url + '/live/', source: 'site', refresh_minutes: 180})));
  search.items = []; search.total_count = 0; singles = [];
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.data().source === 'live' && window.TCInfra.live() !== null);
  assert.deepEqual((await page.$$eval('table.infra tbody tr .pr-id', ids => ids.map(i => i.textContent))).sort(), ['Worker#1', 'Worker#11']);
  const freshBox = await page.innerText('#infra-age');
  assert.match(freshBox, /Read from GitHub [3-5] min ago/);
  assert.match(freshBox, /frequently refreshed copy, rewritten about every 10 minutes/);
  assert.doesNotMatch(freshBox, /older than it should be/);
  assert.equal(await page.$eval('#infra-age', b => b.className), 'callout teal');
  assert.match(asked, new RegExp('updated:>' + fresh.generated_at), 'GitHub is asked about the copy that is shown');
  const eleven = await page.$eval('table.infra tr:has(.pr-id:text-is("Worker#11"))', r => r.innerText);
  assert.match(eleven, /2 threads unanswered/);
  assert.match(eleven, /behind its base/);
  assert.match(eleven, /checks not run/);
  assert.match(eleven, /Stacked on Worker#1/);
  assert.match(await page.$eval('table.infra tr:has(.pr-id:text-is("Worker#1"))', r => r.innerText), /Stacked on it: Worker#11/);
  // Chores: what is due, what waits, and the pins.
  const chores = await page.innerText('#chores');
  assert.match(chores, /Due now \(1\)[\s\S]*Move the roadmap gate pin, then the worker pin \(roed-math\)[\s\S]*After Progress#77 \(merged\); due for 2 h/);
  assert.match(chores, /Waiting for a pull request to merge \(1\)[\s\S]*Dispatch the label backfill[\s\S]*Waits for TauCeti#55156 \(open when last read, 3 h ago\)/);
  assert.match(chores, /Pins to move \(2\)[\s\S]*behind\s+TauCetiProgress in the gate and the worker[\s\S]*GitHub could not be asked on the last read; this is as read 4 h ago\. Pinned at aaaaaaaaaa \(Dec 7\); Progress main is at bbbbbbbbbb, 2 commits later\. In Roadmap\/sync-main\.yml, Worker\/constants\.py\. Move the gate first\./);
  assert.match(chores, /rule needs mending\s+TauCetiTools in TauCetiCI[\s\S]*the rule matches nothing/);
  // What the chores could not read is said in their own section, as in the files.
  assert.match(await page.innerText('#chores-incomplete'), /^Incomplete: GitHub could not be asked about TauCeti#55156 \(as last read, 3 h ago\), how GitHub spells cbirkbeck \(never answered: as declared\), the pin TauCetiProgress in the gate and the worker \(as last read, 4 h ago\) this time/);
  await page.goto(url + '/infra.html#show=threads');
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.data().source === 'live');
  assert.deepEqual(await page.$$eval('table.infra tbody tr .pr-id', ids => ids.map(i => i.textContent)), ['Worker#11']);
  // A person in the URL whom only the fresher copy knows is chosen once that copy arrives.
  await page.goto(url + '/infra.html#person=bob');
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.data().source === 'live');
  assert.equal(await page.$eval('#f-person', s => s.value), 'bob');
  assert.deepEqual(await page.$$eval('table.infra tbody tr .pr-id', ids => ids.map(i => i.textContent)), ['Worker#11']);
  // A question asked about one copy and answered after a newer copy replaced it: the answer is older
  // than the newer copy's row, and says nothing about it.
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.data().source === 'live' && window.TCInfra.live() !== null);
  hold = later();
  const asked1 = hold;
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#1")) button.check-now');
  const newer = snapshot({generated_at: minutesAgo(1), source: 'live', refresh_minutes: 10});
  newer.prs = [row(1, 'Shown and untouched', {head: 'f'.repeat(40), updated: minutesAgo(2)}), fresh.prs[1]];
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(newer));
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await page.evaluate(() => window.TCInfra.data().generated_at), newer.generated_at);
  const answeredLate = page.waitForEvent('requestfinished', r => r.url().endsWith('/pulls/1'));
  asked1.open();
  await answeredLate;
  await page.waitForTimeout(200);
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await page.evaluate(() => window.TCInfra.details()['TauCetiWorker#1']), undefined);
  assert.equal(await pillsOf('Worker#1'), 'ready');
  // Chores that could not be worked out are not "nothing due", and a repository not read is said in the section too.
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(Object.assign({}, newer, {generated_at: minutesAgo(0), failed: ['TauCetiWorker'],
    collected: {TauCetiWorker: minutesAgo(120)}, chores: {declared: null, pins: [], unread: []}})));
  await page.evaluate(() => window.TCInfra.again());
  await page.waitForFunction(() => window.TCInfra.data().chores && window.TCInfra.data().chores.declared === null);
  const unworked = await page.innerText('#chores');
  // The table keeps Worker as the copy before read it; the chores are this copy's, from its older read of Worker.
  assert.match(unworked, /Incomplete: GitHub could not be asked about the pull requests of Worker \(rows as read 2 h ago; the table above has a later read\)[\s\S]*The declared chores could not be worked out this time\./);
  assert.doesNotMatch(unworked, /Due now|Nothing declared is due/);

  // ----- a closure the page knows is not a reopening -----
  // A run starts; the search sees #12 open after that; it merges and "check now" says so; the run reads
  // the repository after the merge and is published with its start time, #12 among the merged.
  const started = snapshot({generated_at: minutesAgo(3), source: 'live', refresh_minutes: 10});
  started.prs = [row(1, 'Shown and untouched'), row(12, 'Merged while the snapshot was read', {updated: minutesAgo(6)})];
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(started));
  search.items = [item(12, 'Merged while the snapshot was read', {updated_at: minutesAgo(1)})]; search.total_count = 1;
  answers[12] = {updated_at: minutesAgo(1)};
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(g => window.TCInfra && window.TCInfra.data().generated_at === g && window.TCInfra.live() !== null && window.TCInfra.details()['TauCetiWorker#12'], started.generated_at);
  const mergedAt = minutesAgo(0.5);
  answers[12] = {state: 'closed', merged_at: mergedAt, updated_at: mergedAt};
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#12")) button.check-now');
  await page.waitForFunction(() => window.TCInfra.details()['TauCetiWorker#12'].state === 'merged');
  const read = snapshot({generated_at: minutesAgo(2), source: 'live', refresh_minutes: 10});
  read.prs = [row(1, 'Shown and untouched')];
  read.resolved = [{id: 'TauCetiWorker#12', repo: 'TauCetiWorker', number: 12, url: 'u', author: 'alice', title: 'Merged while the snapshot was read', outcome: 'merged', at: mergedAt, updated: mergedAt}];
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(read));
  search.items = []; search.total_count = 0;
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await page.evaluate(() => window.TCInfra.data().generated_at), read.generated_at);
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened), []);
  assert.doesNotMatch(await page.innerText('#infra-age'), /opened or reopened/);
  answers = {};

  // ----- at one second, a run that began after it read it later than an answer from before -----
  // "check now" sees #13 open and #14 at one head, both updated at second `second`; in that same second
  // #13 closes and #14 gets new commits; a run that began after that second has #13 among the closed
  // and #14 at its new head. Nothing reopened, and #14's row is its newest word.
  const second = minutesAgo(5);
  const asked2 = snapshot({generated_at: minutesAgo(6), source: 'live', refresh_minutes: 10});
  asked2.prs = [row(1, 'Shown and untouched'), row(13, 'Closed in the second it was asked about', {updated: minutesAgo(10)}),
    row(14, 'Pushed to in the second it was asked about', {updated: minutesAgo(10)})];
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(asked2));
  answers[13] = {updated_at: second}; answers[14] = {updated_at: second, head: {sha: 'b'.repeat(40)}};
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(g => window.TCInfra && window.TCInfra.data().generated_at === g && window.TCInfra.live() !== null, asked2.generated_at);
  for (const n of [13, 14]) {
    await page.click(`table.infra tr:has(.pr-id:text-is("Worker#${n}")) button.check-now`);
    await page.waitForFunction(([id, t]) => (window.TCInfra.details()[id] || {}).updated === t, ['TauCetiWorker#' + n, second]);
  }
  assert.equal(await pillsOf('Worker#14'), 'ready,new commits since');
  const later2 = snapshot({generated_at: minutesAgo(4), source: 'live', refresh_minutes: 10});
  later2.prs = [row(1, 'Shown and untouched'), row(14, 'Pushed to in the second it was asked about', {updated: second, head: 'c'.repeat(40)})];
  later2.resolved = [{id: 'TauCetiWorker#13', repo: 'TauCetiWorker', number: 13, url: 'u', author: 'alice', title: 'Closed in the second it was asked about', outcome: 'closed', at: second, updated: second}];
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(later2));
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await page.evaluate(() => window.TCInfra.data().generated_at), later2.generated_at);
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened), []);
  assert.equal(await pillsOf('Worker#14'), 'ready');
  answers = {};

  // ----- a repository never read: what the search found there stays -----
  // Worker could not be read by the run before or this one, nor by the site's build; the search found #15 opened there.
  const never = gen => snapshot({generated_at: gen, source: 'live', refresh_minutes: 10, failed: ['TauCetiWorker'], collected: {TauCeti: gen}, prs: []});
  fs.writeFileSync(site, JSON.stringify(snapshot({live: url + '/live/', source: 'site', refresh_minutes: 180, failed: ['TauCetiWorker'], collected: {TauCeti: SNAPSHOT}, prs: [], hidden: []})));
  const cold1 = never(minutesAgo(8));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(cold1));
  search.items = [item(15, 'Opened while Worker could not be read', {created_at: minutesAgo(7), updated_at: minutesAgo(7)})]; search.total_count = 1;
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(g => window.TCInfra && window.TCInfra.data().generated_at === g && window.TCInfra.live() !== null, cold1.generated_at);
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened.map(o => o.id)), ['TauCetiWorker#15']);
  const cold2 = never(minutesAgo(3));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(cold2));
  search.items = []; search.total_count = 0;   // its window starts after #15 was last updated
  await page.evaluate(() => window.TCInfra.again());
  assert.equal(await page.evaluate(() => window.TCInfra.data().generated_at), cold2.generated_at);
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened.map(o => o.id)), ['TauCetiWorker#15']);
  assert.match(await page.innerText('#infra-age'), /Not read this time: Worker \(no rows\)[\s\S]*Opened while Worker could not be read/);

  // ----- two copies, each repository from the one that read it last -----
  // The site's build read Worker 40 minutes ago, after #1 merged; the data branch's run 3 minutes ago could
  // not read Worker and carries its own read of 50 minutes ago, #1 open. Worker stays as the site read it.
  const merged1 = at => ({id: 'TauCetiWorker#1', repo: 'TauCetiWorker', number: 1, url: 'u1', author: 'alice', title: 'Merged before the site read it', outcome: 'merged', at, updated: at});
  const fromSite = snapshot({generated_at: minutesAgo(40), live: url + '/live/', source: 'site', refresh_minutes: 180,
    prs: snapshot().prs.filter(p => p.number !== 1), resolved: [merged1(minutesAgo(41))]});
  const failedLive = snapshot({generated_at: minutesAgo(3), source: 'live', refresh_minutes: 10, failed: ['TauCetiWorker'], collected: {TauCetiWorker: minutesAgo(50)},
    prs: [row(1, 'Merged before the site read it', {updated: minutesAgo(55)})]});
  fs.writeFileSync(site, JSON.stringify(fromSite));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(failedLive));
  search.items = []; search.total_count = 0; searchFails = true;
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(g => window.TCInfra && window.TCInfra.data().generated_at === g && window.TCInfra.live() !== null, failedLive.generated_at);
  const ids = () => page.$$eval('table.infra tbody tr .pr-id', x => x.map(i => i.textContent).sort());
  assert.deepEqual(await ids(), ['Worker#2', 'Worker#3', 'Worker#7', 'Worker#8', 'Worker#9'], 'the older read of Worker does not come back');
  assert.match(await page.innerText('#resolved'), /Worker#1 Merged before the site read it/);
  assert.equal(await page.evaluate(() => window.TCInfra.view('TauCetiWorker#1').state), 'merged');
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened), []);
  const mixedBox = await page.innerText('#infra-age');
  assert.match(mixedBox, /Read from GitHub between 40 min and 3 min ago: Worker at \S+ \d\d:\d\d UTC, the others at (\S+ )?\d\d:\d\d UTC\./);
  assert.match(mixedBox, /This is the frequently refreshed copy, rewritten about every 10 minutes\. The rows of Worker are older than they should be/);
  assert.match(mixedBox, /Not read this time: Worker \(its rows are from \S+ \d\d:\d\d UTC, in the copy made when the site was last built\)\./);
  assert.equal(await page.$eval('#infra-age', b => b.className), 'callout stale', 'its oldest repository is older than three refreshes');
  // The other way round: the site's copy is the newer one and could not read Worker; the data branch's,
  // older, read it after #1 merged. Worker is taken from it, and the site's copy says so.
  fs.writeFileSync(site, JSON.stringify(snapshot({generated_at: minutesAgo(3), live: url + '/live/', source: 'site', refresh_minutes: 180, failed: ['TauCetiWorker'],
    collected: {TauCetiWorker: minutesAgo(50)}, prs: [row(1, 'Merged before the site read it', {updated: minutesAgo(55)})]})));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(snapshot({generated_at: minutesAgo(12), source: 'live', refresh_minutes: 10, prs: [row(2, 'Shown and updated')],
    resolved: [merged1(minutesAgo(13))]})));
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.held().TauCetiWorker.source === 'live');
  assert.deepEqual(await ids(), ['Worker#2']);
  const otherBox = await page.innerText('#infra-age');
  assert.match(otherBox, /This is the copy made when the site was last built, about every 3 hours \(the frequently refreshed copy is older, but read Worker later\)/);
  assert.match(otherBox, /Not read this time: Worker \(its rows are from \S+ \d\d:\d\d UTC, in the frequently refreshed copy\)/);
  assert.equal(await page.$eval('#infra-age', b => b.className), 'callout teal', 'twelve minutes is within three of the site\'s refreshes');
  // Two runs that overlap: the site's began 8 minutes ago and read Worker after #1 merged 6 minutes ago; the
  // data branch's began 7 minutes ago and read Worker before. Its rows are shown, and the merge still marks #1.
  fs.writeFileSync(site, JSON.stringify(snapshot({generated_at: minutesAgo(8), live: url + '/live/', source: 'site', refresh_minutes: 180,
    prs: [row(2, 'Shown and updated')], resolved: [merged1(minutesAgo(6))]})));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(snapshot({generated_at: minutesAgo(7), source: 'live', refresh_minutes: 10,
    prs: [row(1, 'Merged before the site read it', {updated: minutesAgo(30)}), row(2, 'Shown and updated')]})));
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.data().source === 'live');
  assert.deepEqual(await ids(), ['Worker#1', 'Worker#2']);
  assert.equal(await pillsOf('Worker#1'), 'ready,merged since');
  assert.equal(await page.$$eval('table.infra tr.moved .pr-id', x => x.map(i => i.textContent).join()), 'Worker#1');
  assert.deepEqual(await page.$eval('[data-stat="open"]', t => [t.querySelector('.v').textContent, t.querySelector('.d').textContent]),
    ['1', '0 drafts · 0 with conflicts · not counting 1 merged or closed since (marked below)'], 'the tiles count what is still open');

  // ----- a closed entry is listed under what its newest word says -----
  // The site's run began 10 minutes ago; #16 closed; the data branch's run began 9 minutes ago and read it
  // closed; it was reopened and merged 6 minutes ago, and then the site's run read it. Worker's entries are
  // the later-begun run's, and #16 is under Merged, marked, with what was read of it when it was closed.
  const closed16 = (outcome, t) => ({id: 'TauCetiWorker#16', repo: 'TauCetiWorker', number: 16, url: 'u16', author: 'alice', title: 'Closed, reopened and merged', outcome, at: t, updated: t,
    ...(outcome === 'closed' ? {last_comment: {by: 'bob', at: t, url: 'c', excerpt: 'Not like this'}} : {})});
  fs.writeFileSync(site, JSON.stringify(snapshot({generated_at: minutesAgo(10), live: url + '/live/', source: 'site', refresh_minutes: 180,
    prs: [row(2, 'Shown and updated')], resolved: [closed16('merged', minutesAgo(6))]})));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(snapshot({generated_at: minutesAgo(9), source: 'live', refresh_minutes: 10,
    prs: [row(2, 'Shown and updated')], resolved: [closed16('closed', minutesAgo(9.5))]})));
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.data().source === 'live');
  assert.equal(await page.evaluate(() => window.TCInfra.data().resolved[0].outcome), 'closed', 'the entry is the later-begun read\'s');
  assert.match(await page.innerText('#resolved'), /Closed without merging \(0\)\s*Merged \(1\)\s*Worker#16 Closed, reopened and merged \(alice, closed \d+ minutes ago\) reopened and merged since\s*bob: Not like this/);
  assert.equal(await page.$eval('[data-stat="resolved"] .v', v => v.textContent), '1');
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened), []);

  // ----- the newest copy's annotations, whichever copy's rows are shown -----
  // The site's run read Worker 20 minutes ago, #17 shown. Then #17 was annotated hidden and #2 placed in a
  // topic; the data branch's run 5 minutes ago could not read Worker and carries the same read. Its rows
  // are no newer, but its annotations are: #17 is hidden and #2 is in its topic, with its note.
  const read20 = minutesAgo(20);
  fs.writeFileSync(site, JSON.stringify(snapshot({generated_at: read20, live: url + '/live/', source: 'site', refresh_minutes: 180,
    prs: [row(2, 'Shown and updated'), row(17, 'Hidden since by an annotation')], hidden: []})));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(snapshot({generated_at: minutesAgo(5), source: 'live', refresh_minutes: 10,
    failed: ['TauCetiWorker'], collected: {TauCetiWorker: read20}, groups: [{id: 'tools', title: 'Tools', scope: 'The tools.'}],
    prs: [row(2, 'Shown and updated', {group: 'tools', note: 'Placed since', rank: 1})],
    hidden: [{id: 'TauCetiWorker#17', repo: 'TauCetiWorker', number: 17, title: 'Hidden since by an annotation', url: 'u17', author: 'alice', why: 'Not infrastructure'}]})));
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.data().source === 'live');
  assert.equal(await page.evaluate(() => window.TCInfra.held().TauCetiWorker.source), 'site', 'Worker\'s rows are the site\'s read');
  assert.deepEqual(await ids(), ['Worker#2']);
  assert.deepEqual(await page.evaluate(() => window.TCInfra.data().hidden.map(h => h.id + ': ' + h.why)), ['TauCetiWorker#17: Not infrastructure']);
  assert.match(await page.innerText('#infra'), /^1\. Tools \(1\)\s*The tools\.[\s\S]*Worker#2 Shown and updated\s*Placed since/);

  // ----- stacks under the newest annotations -----
  // The site's run read Worker 20 minutes ago with #20 hidden, so its rows name no stack on #20: #21,
  // stacked on it and behind it, says neither. Then #20 was shown again; the data branch's run 5 minutes
  // ago could not read Worker and carries the same read. #20 is shown, #21 is stacked on it and behind
  // it, and #20 has #21 stacked on it: from `stacking`, what the read says before anything was hidden.
  // In either order, and when the data branch's copy is of schema 1 (made before `stacking`).
  const stacking = {'TauCetiWorker#21': {stacked_on: ['TauCetiWorker#20'], behind: ['TauCetiWorker#20']}};
  const hid20 = snapshot({schema: 2, generated_at: read20, source: 'site', refresh_minutes: 180, stacking,
    prs: [row(21, 'Stacked on a hidden one', {stacked_on: [], behind: [], dependents: []})],
    hidden: [{id: 'TauCetiWorker#20', repo: 'TauCetiWorker', number: 20, title: 'Hidden, then shown again', url: 'u20', author: 'alice', why: 'Not infrastructure'}]});
  const shows20 = snapshot({schema: 2, generated_at: minutesAgo(5), source: 'live', refresh_minutes: 10, failed: ['TauCetiWorker'], collected: {TauCetiWorker: read20}, stacking,
    prs: [row(20, 'Hidden, then shown again', {dependents: ['TauCetiWorker#21']}), row(21, 'Stacked on a hidden one', {stacked_on: ['TauCetiWorker#20'], behind: ['TauCetiWorker#20'], dependents: []})],
    hidden: []});
  const schema1 = d => ({...d, schema: 1, stacking: undefined});
  const stackOf = id => page.$eval(`table.infra tr:has(.pr-id:text-is("${id}"))`, r => [[...r.querySelectorAll('td:first-child .muted.small')].map(d => d.textContent),
    [...r.querySelectorAll('.status-pill')].filter(p => p.textContent === 'behind its base').map(p => p.title)]);
  const behind20 = 'Worker#20 has commits this one does not contain: it needs them merged in';
  for (const [first, second] of [[hid20, shows20], [shows20, hid20], [hid20, schema1(shows20)]]) {
    fs.writeFileSync(site, JSON.stringify({...first, live: url + '/live/'}));
    fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(second));
    await page.reload();
    await page.waitForFunction(g => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.data().generated_at === g, shows20.generated_at);
    const order = first.generated_at === read20 ? 'the copy that hid #20 first' : 'the copy that shows #20 first';
    assert.deepEqual(await ids(), ['Worker#20', 'Worker#21'], order);
    assert.deepEqual(await page.evaluate(() => window.TCInfra.data().hidden), [], order);
    assert.deepEqual(await stackOf('Worker#21'), [['Stacked on Worker#20'], [behind20]], order + ', schema ' + second.schema);
    assert.deepEqual(await stackOf('Worker#20'), [['Stacked on it: Worker#21'], []], order + ', schema ' + second.schema);
  }
  // When the read held came in a copy of schema 1, which named no stack on #20, the page cannot say it either,
  // and neither row claims half of one.
  fs.writeFileSync(site, JSON.stringify({...schema1(hid20), live: url + '/live/'}));
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(shows20));
  await page.reload();
  await page.waitForFunction(g => window.TCInfra && window.TCInfra.live() !== null && window.TCInfra.data().generated_at === g, shows20.generated_at);
  assert.deepEqual([await ids(), await stackOf('Worker#21'), await stackOf('Worker#20')], [['Worker#20', 'Worker#21'], [[], []], [[], []]]);

  // ----- a repository the newest copy no longer lists -----
  // The site's copy lists Worker with #18 open, and "check now" asks about #18; the data branch's copy,
  // newer, lists only TauCeti. Nothing of Worker is shown, listed as opened, or offered as a filter.
  fs.writeFileSync(site, JSON.stringify(snapshot({generated_at: minutesAgo(10), live: url + '/live/', source: 'site', refresh_minutes: 180, prs: [row(18, 'Of a repository dropped since')], hidden: []})));
  fs.unlinkSync(path.join(branch, 'infra-prs.json'));
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null);
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#18")) button.check-now');
  await page.waitForFunction(() => window.TCInfra.details()['TauCetiWorker#18']);
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(snapshot({generated_at: minutesAgo(2), source: 'live', refresh_minutes: 10,
    repos: ['TauCeti'], collected: {TauCeti: minutesAgo(2)}, prs: [], hidden: []})));
  await page.evaluate(() => window.TCInfra.again());
  await page.waitForFunction(() => window.TCInfra.data().repos.join() === 'TauCeti' && window.TCInfra.live() !== null);
  assert.deepEqual(await page.evaluate(() => window.TCInfra.live().opened), []);
  assert.doesNotMatch(await page.innerText('#infra-age'), /Worker/);
  assert.equal(await page.$$eval('#f-repo option', o => o.map(x => x.value).filter(Boolean).join()), 'TauCeti');
  assert.equal((await page.$$('table.infra tbody tr')).length, 0);
  searchFails = false;

  fs.writeFileSync(site, JSON.stringify(snapshot({live: url + '/live/', source: 'site', refresh_minutes: 180})));

  // A fresher copy that is older than the site's, or cannot be read, leaves the site's copy up and says why.
  fs.writeFileSync(path.join(branch, 'infra-prs.json'), JSON.stringify(snapshot({generated_at: '2026-12-01T00:00:00Z', source: 'live'})));
  await page.goto(url + '/infra.html');
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null);
  assert.match(await page.innerText('#infra-age'), /site was last built, about every 3 hours \(the frequently refreshed copy is older still\)/);
  fs.unlinkSync(path.join(branch, 'infra-prs.json'));
  await page.reload();
  await page.waitForFunction(() => window.TCInfra && window.TCInfra.live() !== null);
  assert.match(await page.innerText('#infra-age'), /\(the frequently refreshed copy could not be read\)/);
  assert.equal((await page.$$('table.infra tbody tr')).length, 6, 'the site\'s snapshot is all there');
  // A snapshot from before chores were tracked says nothing about them, which is not "nothing due".
  assert.equal(await page.innerText('#chores'), 'This snapshot was made before chores were tracked: it says nothing about them.');

  // ----- GitHub answers no more: the page says until when, and the rows stay -----
  refuse = true;
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#7")) button.check-now');
  await page.waitForSelector('#infra-limited');
  assert.match(await page.innerText('#infra-limited'), /GitHub answers no more questions from your address until \d\d:\d\d UTC/);
  assert.equal(await page.$eval('table.infra tr:has(.pr-id:text-is("Worker#7")) .pills', p => [...p.querySelectorAll('.status-pill')].map(x => x.textContent).join()), 'ready,approved,not checked');
  assert.equal((await page.$$('table.infra tbody tr')).length, 6);
  // and it does not go on asking
  const before = singles.length;
  await page.click('table.infra tr:has(.pr-id:text-is("Worker#8")) button.check-now');
  await page.waitForFunction(() => window.TCInfra.details()['TauCetiWorker#8']);
  assert.equal(singles.length, before, 'no question is sent while GitHub refuses them');
  assert.deepEqual(errors, []);
  console.log('infra-browser: ok');
} finally {
  await browser.close();
  server.close();
  fs.rmSync(temp, {recursive: true, force: true});
}
