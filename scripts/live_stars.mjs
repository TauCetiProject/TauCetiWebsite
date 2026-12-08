#!/usr/bin/env node
/* The open pull-request snapshot for the Atlas's live stars (atlas/src/live.js), made with a token by the scheduled
   workflow .github/workflows/live-stars.yml:

     GITHUB_TOKEN=… node scripts/live_stars.mjs OUT.json [--previous LAST.json] [--repo TauCetiProject/TauCeti]

   One GraphQL query, paged 100 at a time oldest first, lists every open pull request of a repository with only what
   the page needs to draw its star: number, title, author, creation time and the labels that name its roadmaps
   (those starting `roadmap/`). Its address on GitHub is https://github.com/<repo>/pull/<number>, so it is not kept.
   One more query lists the pull requests closed in the last RECENT minutes (15), each `merged` or `closed`, so the
   page can let a landed pull request flare and a closed one fade when it reads a newer snapshot. Tau Ceti lands
   pull requests through bors, which pushes the squashed commit to main and closes the pull request without GitHub
   marking it merged, so one whose number ends the first line of a recent commit on main ("… (#1234)") has landed,
   as src/live.js decides it.

     {"generated": "2026-12-06T18:30:00Z", "repo": "TauCetiProject/TauCeti", "count": 1497,
      "prs": [{"number": 123, "title": "…", "user": "login", "created": "2026-…Z", "labels": ["roadmap/Foo"]}, …],
      "recent": [{"number": 456, "state": "merged", "closed": "2026-12-06T18:21:07Z"}, …]}

   A list that is not whole is never written: a refused or failed page (after a retry), an error in GraphQL's
   answer, or a list much shorter than the count GitHub gave throws a SnapshotError, the command exits with status 1
   (2 for bad arguments) and the file stays as it was. Nor is a list that is empty, or under half the count of the
   last published file (--previous): that is more likely a fault than the repository. For a genuine mass closing,
   LIVE_STARS_ALLOW_DROP=1 publishes it. Node 20 or later, no dependencies; the functions are exported
   for tests/live_stars.test.mjs. 1,500 pull requests are ~285 KB of JSON, ~58 KB gzipped. */
import {readFileSync, writeFileSync, renameSync, realpathSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

export const GRAPHQL = 'https://api.github.com/graphql';
const OPEN = `query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 100, after: $after, orderBy: {field: CREATED_AT, direction: ASC}) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes { number title createdAt author { login } labels(first: 50) { nodes { name } } }
    }
  }
}`;
const CLOSED = `query($owner: String!, $name: String!, $branch: String!, $since: GitTimestamp!) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: [CLOSED, MERGED], first: 100, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes { number state closedAt }
    }
    ref(qualifiedName: $branch) { target { ... on Commit { history(first: 100, since: $since) { nodes { messageHeadline } } } } }
  }
}`;
export const RECENT = 15 * 60 * 1000;
const LANDED = 60 * 60 * 1000;      // bors closes a pull request some minutes after its commit lands (src/live.js)

export class SnapshotError extends Error {
  // kind: 'rate_limited' (resetAt says when to try again, ms), 'http', 'graphql', 'incomplete' or 'doubtful'.
  constructor(kind, message, extra = {}) { super(message); this.name = 'SnapshotError'; this.kind = kind; Object.assign(this, extra); }
}

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const iso = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, 'Z');

// One query's answer (its `data`); a 5xx or a network failure is tried once more, a refusal for the rate limit is not.
async function ask(options, query, variables) {
  const {token, fetch = globalThis.fetch, retryDelay = 2000} = options;
  for (let attempt = 0; ; attempt += 1) {
    let response;
    try {
      response = await fetch(GRAPHQL, {method: 'POST', body: JSON.stringify({query, variables}),
        headers: {Authorization: `bearer ${token}`, 'Content-Type': 'application/json', 'User-Agent': 'tauceti-live-stars'}});
    } catch (error) {
      if (attempt < 1) { await wait(retryDelay); continue; }
      throw new SnapshotError('http', `GitHub could not be reached: ${error.message}`);
    }
    const remaining = response.headers.get('x-ratelimit-remaining');
    const resetAt = Number(response.headers.get('x-ratelimit-reset')) * 1000 || 0;
    const retryAfter = Number(response.headers.get('retry-after')) * 1000 || 0;
    if (response.status === 429 || (response.status === 403 && (remaining === '0' || retryAfter))) {
      throw new SnapshotError('rate_limited', `GitHub answered ${response.status}: rate limited`,
                              {resetAt: resetAt || Date.now() + (retryAfter || 60 * 1000)});
    }
    if (response.status >= 500 && attempt < 1) { await wait(retryDelay); continue; }
    if (!response.ok) throw new SnapshotError('http', `GitHub answered ${response.status}`);
    const body = await response.json().catch(() => null);
    if (!body) throw new SnapshotError('http', 'GitHub answered with something that is not JSON');
    if (body.errors && body.errors.length) {
      const limited = body.errors.some(e => e.type === 'RATE_LIMITED');
      throw new SnapshotError(limited ? 'rate_limited' : 'graphql', `GraphQL: ${body.errors.map(e => e.message).join('; ')}`,
                              limited ? {resetAt: resetAt || Date.now() + 60 * 1000} : {});
    }
    const repository = body.data && body.data.repository;
    if (!repository) throw new SnapshotError('graphql', 'GraphQL answered without the repository');
    return repository;
  }
}

/* Every open pull request of options.repo ('owner/name'), with options.token, and those closed lately. Options:
   labelPrefix ('roadmap/'), branch ('main'), maxPages (50: 5,000 pull requests), fetch, now (a function giving the
   time, for the `generated` stamp). */
export async function openPulls(options) {
  const {labelPrefix = 'roadmap/', branch = 'main', maxPages = 50, now = () => Date.now()} = options;
  if (!options.token) throw new SnapshotError('http', 'no token');
  const [owner, name] = options.repo.split('/');
  const started = now();
  const byNumber = new Map();
  let after = null, total = 0, complete = false;
  for (let n = 0; n < maxPages; n += 1) {
    const list = (await ask(options, OPEN, {owner, name, after})).pullRequests;
    if (!list || !Array.isArray(list.nodes) || !list.pageInfo) throw new SnapshotError('graphql', 'GraphQL answered without the list');
    total = list.totalCount;
    for (const node of list.nodes) {
      if (!node || typeof node.number !== 'number') continue;
      byNumber.set(node.number, {number: node.number, title: node.title || '', user: node.author && node.author.login || '',
        created: node.createdAt, labels: ((node.labels && node.labels.nodes) || []).map(l => l && l.name)
          .filter(label => typeof label === 'string' && label.startsWith(labelPrefix)).sort()});
    }
    if (!list.pageInfo.hasNextPage) { complete = true; break; }
    after = list.pageInfo.endCursor;
    if (!after) break;
  }
  if (!complete) throw new SnapshotError('incomplete', `stopped after ${maxPages} pages with more to come`);
  // Pull requests open and close while the pages are read, so the count moves a little; a list well short of it
  // lost a page somewhere.
  const prs = [...byNumber.values()].sort((a, b) => a.number - b.number);
  if (prs.length < total - Math.max(10, Math.ceil(total * 0.02))) {
    throw new SnapshotError('incomplete', `read ${prs.length} of ${total} open pull requests`);
  }
  // Those closed in the last RECENT minutes, by number (so an unchanged list is the same text); one still listed open
  // (reopened) is left out. They are looked for among the 100 closed pull requests updated last: more than 100
  // closed ones updated (a comment counts) within RECENT minutes would push some out, which then fade as if closed.
  const closed = await ask(options, CLOSED, {owner, name, branch: `refs/heads/${branch}`, since: iso(started - LANDED)});
  const landed = new Set();
  const history = closed.ref && closed.ref.target && closed.ref.target.history;
  for (const commit of (history && history.nodes) || []) {
    const subject = (commit && commit.messageHeadline) || '';
    const match = /\(#(\d+)\)\s*$/.exec(subject) || /^Merge pull request #(\d+)\b/.exec(subject);
    if (match) landed.add(Number(match[1]));
  }
  const recent = ((closed.pullRequests && closed.pullRequests.nodes) || [])
    .filter(pr => pr && typeof pr.number === 'number' && pr.closedAt && Date.parse(pr.closedAt) >= started - RECENT && !byNumber.has(pr.number))
    .map(pr => ({number: pr.number, state: pr.state === 'MERGED' || landed.has(pr.number) ? 'merged' : 'closed', closed: pr.closedAt}))
    .sort((a, b) => a.number - b.number);
  return {generated: iso(started), repo: options.repo, count: prs.length, prs, recent};
}

// The snapshot as the page reads it, one line of JSON (`body`), and the same without the time it was read (`content`),
// which is what a reader would see change. The list is turned into text once, for both.
export function serialize(snapshot) {
  const {generated, ...rest} = snapshot;
  const content = JSON.stringify(rest);
  return {content, body: `{"generated":${JSON.stringify(generated)},${content.slice(1)}`};
}

// Error text with the token taken out, should GitHub or a network error ever echo it.
export const scrub = (text, secret) => secret ? String(text).split(secret).join('***') : String(text);

// Why a list that was read whole should still not be published, or null: none at all, or under half of the last
// published file's count, is more likely a fault than the repository (LIVE_STARS_ALLOW_DROP=1 publishes it anyway).
export function doubt(snapshot, previous) {
  if (!snapshot.count) return 'no open pull requests at all';
  const before = previous && Number.isSafeInteger(previous.count) ? previous.count : 0;
  if (before && snapshot.count < before / 2) return `${snapshot.count} open pull requests against ${before} in the last file`;
  return null;
}

// The command: run(args, {env, fetch, log, err}) gives the exit status.
export async function run(args, {env = process.env, fetch = globalThis.fetch, log = console.log, err = console.error, retryDelay} = {}) {
  let out = null, previousFile = null, repo = env.LIVE_REPO || 'TauCetiProject/TauCeti';
  for (let i = 0; i < args.length; i += 1) {
    if (args[i] === '--repo') repo = args[++i];
    else if (args[i] === '--previous') previousFile = args[++i];
    else if (!out) out = args[i];
    else { err(`unexpected argument ${args[i]}`); return 2; }
  }
  if (!out || !/^[\w.-]+\/[\w.-]+$/.test(repo || '')) {
    err('usage: live_stars.mjs OUT.json [--previous LAST.json] [--repo owner/name]');
    return 2;
  }
  const token = env.GITHUB_TOKEN || '';
  try {
    const snapshot = await openPulls({repo, token, fetch, ...(retryDelay ? {retryDelay} : {})});
    let previous = null;
    try { previous = previousFile ? JSON.parse(readFileSync(previousFile, 'utf8')) : null; } catch (error) { previous = null; }
    const why = doubt(snapshot, previous);
    if (why && env.LIVE_STARS_ALLOW_DROP !== '1') throw new SnapshotError('doubtful', `${why}; set LIVE_STARS_ALLOW_DROP=1 to publish it`);
    writeFileSync(out + '.part', serialize(snapshot).body);
    renameSync(out + '.part', out);
    log(`${snapshot.count} open pull requests of ${repo}, read at ${snapshot.generated}`);
    return 0;
  } catch (error) {
    err(scrub(`no snapshot written: ${error.message}`, token));
    return 1;
  }
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) process.exitCode = await run(process.argv.slice(2));
