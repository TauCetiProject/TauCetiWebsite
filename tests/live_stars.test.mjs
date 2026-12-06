// The live stars' snapshot generator (scripts/live_stars.mjs), against a stand-in GraphQL endpoint:
//   node --test tests/live_stars.test.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, writeFileSync, readFileSync, rmSync, existsSync} from 'node:fs';
import {join, dirname} from 'node:path';
import {tmpdir} from 'node:os';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {openPulls, serialize, run, scrub, SnapshotError, GRAPHQL} from '../scripts/live_stars.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const node = n => ({number: n, title: `Pull request ${n}`, createdAt: `2026-11-${String(1 + n % 28).padStart(2, '0')}T10:00:00Z`,
  author: n % 7 ? {login: `user${n % 5}`} : null,
  labels: {nodes: [{name: `roadmap/R${n % 3}`}, {name: 'awaiting-review'}, ...(n % 4 ? [] : [{name: 'roadmap/none'}])]}});

// A GraphQL endpoint holding the open pull requests `nodes`, a page at a time, and the closed ones `closed` with the
// first lines of main's recent commits `commits`; `answer(index, variables)` may replace a reply.
function endpoint(nodes, {answer, total, closed = [], commits = []} = {}) {
  const asked = [];
  const fetch = async (url, init) => {
    const {variables, query} = JSON.parse(init.body);
    asked.push({url, auth: init.headers.Authorization, variables, query});
    const special = answer && answer(asked.length - 1, variables);
    if (special) return special;
    if (variables.branch) {
      return Response.json({data: {repository: {pullRequests: {nodes: closed},
        ref: {target: {history: {nodes: commits.map(messageHeadline => ({messageHeadline}))}}}}}});
    }
    const start = variables.after ? Number(variables.after) : 0;
    const slice = nodes.slice(start, start + 100);
    return Response.json({data: {repository: {pullRequests: {totalCount: total ?? nodes.length,
      pageInfo: {hasNextPage: start + 100 < nodes.length, endCursor: String(start + 100)}, nodes: slice}}}});
  };
  return {fetch, asked};
}
const read = (fetch, extra = {}) => openPulls({repo: 'TauCetiProject/TauCeti', token: 'ghs_x', fetch, retryDelay: 1,
                                               now: () => Date.parse('2026-12-06T18:30:00.123Z'), ...extra});

test('pages through every open pull request, keeping what a star needs', async () => {
  const nodes = Array.from({length: 250}, (_, i) => node(i + 1));
  const {fetch, asked} = endpoint(nodes);
  const s = await read(fetch);
  assert.equal(asked.length, 4, 'three pages and the recently closed');
  assert.deepEqual(asked.slice(0, 3).map(a => a.variables.after), [null, '100', '200']);
  assert.equal(asked[0].url, GRAPHQL);
  assert.equal(asked[0].auth, 'bearer ghs_x');
  assert.deepEqual(asked[0].variables, {owner: 'TauCetiProject', name: 'TauCeti', after: null});
  assert.match(asked[0].query, /pullRequests\(states: OPEN, first: 100/);
  assert.equal(s.generated, '2026-12-06T18:30:00Z', 'when the reading started');
  assert.equal(s.repo, 'TauCetiProject/TauCeti');
  assert.equal(s.count, 250);
  assert.deepEqual(s.prs[6], {number: 7, title: 'Pull request 7', user: '', created: '2026-11-08T10:00:00Z', labels: ['roadmap/R1']});
  assert.deepEqual(s.prs[7].labels, ['roadmap/R2', 'roadmap/none'], 'only roadmap labels, sorted');
  assert.deepEqual(Object.keys(s), ['generated', 'repo', 'count', 'prs', 'recent']);
  assert.deepEqual(s.recent, []);
});

test('lists the pull requests closed in the last fifteen minutes, landed or not', async () => {
  const {fetch, asked} = endpoint([node(1), node(2)], {
    closed: [{number: 12, state: 'CLOSED', closedAt: '2026-12-06T18:16:00Z'},   // closed without landing
             {number: 10, state: 'CLOSED', closedAt: '2026-12-06T18:25:00Z'},   // bors: its commit is on main
             {number: 11, state: 'MERGED', closedAt: '2026-12-06T18:20:00Z'},   // merged on GitHub
             {number: 2, state: 'CLOSED', closedAt: '2026-12-06T18:26:00Z'},    // reopened since: listed open
             {number: 13, state: 'CLOSED', closedAt: '2026-12-06T18:10:00Z'},   // too long ago
             {number: 14, state: 'CLOSED', closedAt: null}],
    commits: ['Add the thing (#10)', 'Merge pull request #99 from someone/branch', 'Mention #12 in a note']});
  const s = await read(fetch);
  assert.deepEqual(s.recent, [{number: 10, state: 'merged', closed: '2026-12-06T18:25:00Z'},
                              {number: 11, state: 'merged', closed: '2026-12-06T18:20:00Z'},
                              {number: 12, state: 'closed', closed: '2026-12-06T18:16:00Z'}]);
  assert.match(asked[1].query, /states: \[CLOSED, MERGED\], first: 100, orderBy: \{field: UPDATED_AT, direction: DESC\}/);
  assert.deepEqual(asked[1].variables, {owner: 'TauCetiProject', name: 'TauCeti', branch: 'refs/heads/main', since: '2026-12-06T17:30:00Z'});
  // A failure there fails the snapshot too: the previous one, with its own recent list, stays.
  const failing = endpoint([node(1)], {answer: i => i === 1 ? new Response('{}', {status: 403, headers: {'x-ratelimit-remaining': '0'}}) : null});
  await assert.rejects(read(failing.fetch), e => e.kind === 'rate_limited');
});

test('the same list is the same text, whatever order GitHub gives labels and closed pull requests in', async () => {
  const a = endpoint([{...node(1), labels: {nodes: [{name: 'roadmap/B'}, {name: 'roadmap/A'}]}}],
    {closed: [{number: 5, state: 'CLOSED', closedAt: '2026-12-06T18:25:00Z'}, {number: 4, state: 'CLOSED', closedAt: '2026-12-06T18:26:00Z'}]});
  const b = endpoint([{...node(1), labels: {nodes: [{name: 'roadmap/A'}, {name: 'roadmap/B'}]}}],
    {closed: [{number: 4, state: 'CLOSED', closedAt: '2026-12-06T18:26:00Z'}, {number: 5, state: 'CLOSED', closedAt: '2026-12-06T18:25:00Z'}]});
  const sa = await read(a.fetch), sb = await read(b.fetch);
  assert.deepEqual(sa.prs[0].labels, ['roadmap/A', 'roadmap/B']);
  assert.deepEqual(sa.recent.map(r => r.number), [4, 5]);
  assert.equal(serialize(sa).body, serialize(sb).body);
  assert.equal(serialize(sa).body, JSON.stringify(sa), 'the body is the snapshot as JSON');
  assert.equal(serialize(sa).content, JSON.stringify({repo: sa.repo, count: sa.count, prs: sa.prs, recent: sa.recent}));
});

test('a pull request seen on two pages (the list moved) is kept once', async () => {
  const nodes = Array.from({length: 150}, (_, i) => node(i + 1));
  const {fetch} = endpoint(nodes, {answer: (i, v) => v.after === '100'
    ? Response.json({data: {repository: {pullRequests: {totalCount: 150, pageInfo: {hasNextPage: false, endCursor: null},
                                                        nodes: nodes.slice(99)}}}}) : null});
  const s = await read(fetch);
  assert.equal(s.count, 150);
  assert.deepEqual(s.prs.map(p => p.number), nodes.map(n => n.number));
});

test('never returns a truncated list', async () => {
  const nodes = Array.from({length: 450}, (_, i) => node(i + 1));
  await assert.rejects(read(endpoint(nodes).fetch, {maxPages: 3}), e => e instanceof SnapshotError && e.kind === 'incomplete');
  // GitHub said 450 but the pages held 300: a page was lost.
  await assert.rejects(read(endpoint(nodes.slice(0, 300), {total: 450}).fetch), e => e.kind === 'incomplete' && /300 of 450/.test(e.message));
  // A few opened or closed while reading is not a loss.
  assert.equal((await read(endpoint(nodes.slice(0, 445), {total: 450}).fetch)).count, 445);
  // A page whose answer lacks the list.
  await assert.rejects(read(endpoint(nodes, {answer: i => i === 2 ? Response.json({data: {repository: null}}) : null}).fetch),
                       e => e.kind === 'graphql');
});

test('stops at the rate limit, saying when to try again', async () => {
  const nodes = Array.from({length: 250}, (_, i) => node(i + 1));
  const limited = endpoint(nodes, {answer: i => i === 1 ? new Response('{}', {status: 403,
    headers: {'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '1796583501'}}) : null});
  await assert.rejects(read(limited.fetch), e => e.kind === 'rate_limited' && e.resetAt === 1796583501000);
  assert.equal(limited.asked.length, 2, 'not asked again');
  const secondary = endpoint(nodes, {answer: () => new Response('{}', {status: 403, headers: {'retry-after': '60'}})});
  await assert.rejects(read(secondary.fetch), e => e.kind === 'rate_limited');
  const graphql = endpoint(nodes, {answer: i => i === 2 ? Response.json({errors: [{type: 'RATE_LIMITED', message: 'API rate limit exceeded'}]}) : null});
  await assert.rejects(read(graphql.fetch), e => e.kind === 'rate_limited');
  const other = endpoint(nodes, {answer: () => Response.json({errors: [{type: 'NOT_FOUND', message: 'no such repository'}]})});
  await assert.rejects(read(other.fetch), e => e.kind === 'graphql' && /no such repository/.test(e.message));
  await assert.rejects(read(endpoint(nodes).fetch, {token: ''}), e => e.kind === 'http', 'no token');
});

test('a failed page is tried once more, then the reading fails', async () => {
  const nodes = Array.from({length: 250}, (_, i) => node(i + 1));
  const once = endpoint(nodes, {answer: i => i === 1 ? new Response('bad gateway', {status: 502}) : null});
  assert.equal((await read(once.fetch)).count, 250);
  assert.equal(once.asked.length, 5);
  const always = endpoint(nodes, {answer: i => i >= 1 ? new Response('bad gateway', {status: 502}) : null});
  await assert.rejects(read(always.fetch), e => e.kind === 'http' && /502/.test(e.message));
  assert.equal(always.asked.length, 3);
  let calls = 0;
  const down = async () => { calls += 1; throw new TypeError('fetch failed'); };
  await assert.rejects(read(down), e => e.kind === 'http');
  assert.equal(calls, 2);
});

test('the command leaves the previous file when it cannot read the whole list', () => {
  const dir = mkdtempSync(join(tmpdir(), 'live-stars-'));
  try {
    const out = join(dir, 'open-prs.json');
    writeFileSync(out, '{"previous":true}');
    const r = spawnSync(process.execPath, [join(HERE, '..', 'scripts', 'live_stars.mjs'), out], {env: {...process.env, GITHUB_TOKEN: ''}, encoding: 'utf8'});
    assert.equal(r.status, 1);
    assert.match(r.stderr, /no snapshot written/);
    assert.equal(readFileSync(out, 'utf8'), '{"previous":true}');
    assert.equal(spawnSync(process.execPath, [join(HERE, '..', 'scripts', 'live_stars.mjs')], {encoding: 'utf8'}).status, 2);
  } finally {
    rmSync(dir, {recursive: true, force: true});
  }
});

// The command, run in-process with the stand-in endpoint: what it writes, refuses and prints.
async function command(args, {nodes, env = {}, fetch} = {}) {
  const lines = [];
  const status = await run(args, {env: {GITHUB_TOKEN: 'ghs_secret123', ...env}, fetch: fetch || endpoint(nodes).fetch, retryDelay: 1,
                                  log: line => lines.push(line), err: line => lines.push(line)});
  return {status, text: lines.join('\n')};
}

test('the command refuses an empty list, and one under half the last published, unless told to', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'live-stars-'));
  try {
    const out = join(dir, 'open-prs.json'), previous = join(dir, 'previous.json');
    const many = Array.from({length: 300}, (_, i) => node(i + 1));
    assert.equal((await command([out], {nodes: []})).status, 1, 'none at all');
    assert.ok(!existsSync(out));
    assert.equal((await command([out], {nodes: many})).status, 0, 'no previous file: accepted');
    writeFileSync(previous, readFileSync(out));
    rmSync(out);
    const fewer = await command([out, '--previous', previous], {nodes: many.slice(0, 120)});
    assert.equal(fewer.status, 1);
    assert.match(fewer.text, /120 open pull requests against 300/);
    assert.ok(!existsSync(out));
    assert.equal((await command([out, '--previous', previous], {nodes: many.slice(0, 160)})).status, 0, 'a smaller drop is real');
    assert.equal((await command([out, '--previous', previous], {nodes: many.slice(0, 120), env: {LIVE_STARS_ALLOW_DROP: '1'}})).status, 0);
    assert.equal(JSON.parse(readFileSync(out, 'utf8')).count, 120, 'told to: written');
    assert.equal((await command([out, '--previous', join(dir, 'missing.json')], {nodes: many.slice(0, 10)})).status, 0);
  } finally {
    rmSync(dir, {recursive: true, force: true});
  }
});

test('the command never prints the token', async () => {
  const leaky = async () => Response.json({errors: [{type: 'FORBIDDEN', message: 'token ghs_secret123 cannot read this'}]});
  const r = await command([join(tmpdir(), 'never-written.json')], {fetch: leaky});
  assert.equal(r.status, 1);
  assert.match(r.text, /token \*\*\* cannot read this/);
  assert.ok(!r.text.includes('ghs_secret123'));
  assert.equal(scrub('a ghs_x b ghs_x', 'ghs_x'), 'a *** b ***');
  assert.equal(scrub('nothing', ''), 'nothing');
});
