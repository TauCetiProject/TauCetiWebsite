/* Tau Ceti Review: the data the build wrote (scripts/site_data.py), fetched as pages need it and
   kept. Nothing is computed here that the build could have: this only finds and unpacks. */
(function () {
  'use strict';
  const cache = new Map();
  /* Where the build's data/ is: beside the page, unless the page names another place. The website serves
     this app and reads the data/ the review data repository's Pages publish (<meta name="tau-review-data">). */
  const BASE = (document.querySelector('meta[name="tau-review-data"]') || {}).content || 'data/';
  /* The files the review data repository's build gzips (its scripts/build_site.py, PACKED: GitHub Pages serves at
     most 1 GB) are asked for at `<path>.gz`; its meta.json lists them (`packed`: a directory ends with `/`), and one
     written before it did packed the module files alone. Every other file is plain JSON. A file that is not there
     under the name asked for (404) is asked for under the other, so that this app and that build still meet if they
     disagree. */
  const PACKED_BEFORE = ['m/', 'u/'];
  function json(path) {
    if (path === 'meta.json' || path.endsWith('.gz')) return file(path);
    return meta().then(m => file((m.packed || PACKED_BEFORE).some(p => p.endsWith('/') ? path.startsWith(p) : path === p)
      ? path + '.gz' : path));
  }
  function file(name) {
    if (!cache.has(name)) {
      cache.set(name, read(name).catch(e => { cache.delete(name); throw e; }));
    }
    return cache.get(name);
  }
  async function read(name) {
    let r = await fetch(BASE + name);
    if (r.status === 404) {
      const other = await fetch(BASE + (name.endsWith('.gz') ? name.slice(0, -3) : name + '.gz'));
      if (other.ok) r = other;
    }
    if (!r.ok) throw new Error(`${BASE}${name}: ${r.status}`);
    return unpacked(r);
  }
  /* A packed file is served as a file, not as an encoding, so it is unpacked here. The bytes say which they are: a
     server that does send it as an encoding, a test that answers with plain JSON, or a file that is plain, has left
     JSON text. */
  async function unpacked(r) {
    const bytes = new Uint8Array(await r.arrayBuffer());
    if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) return JSON.parse(new TextDecoder().decode(bytes));
    if (typeof DecompressionStream !== 'function') throw new Error('this browser cannot unpack the site\'s data (no DecompressionStream)');
    return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
  }
  const KINDS = {t: 'theorem', d: 'definition', s: 'structure', c: 'class', n: 'inductive', i: 'instance', a: 'axiom', o: 'opaque'};
  const FLAG = Object.freeze({PROJECT: 1, NAMED: 2, BASIC: 4, ROUTINE: 8, DOCUMENTED: 16, AUX: 32, SORRY: 64});
  const STATES = ['unreviewed', 'covered', 'uncounted', 'stale', 'problem', 'disputed'];
  let META = null;

  /* FNV-1a over UTF-16 code units: the shard of a name in data/names/ (scripts/common.py, fnv_shard). */
  function fnv(name, shards) {
    let h = 0x811C9DC5;
    for (let i = 0; i < name.length; i++) { h ^= name.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
    return h % shards;
  }
  async function meta() { if (!META) META = await json('meta.json'); return META; }
  function unpack(id, r) {
    return {id, name: r[0], kind: KINDS[r[1]] || 'definition', flags: r[2], mod: r[3], title: r[4],
            state: [STATES[r[5]] || 'unreviewed', STATES[r[6]] || 'unreviewed'], m: r[7], p: r[8], nm: r[9], np: r[10],
            brief: r[11] || '', ml: r[12] || 0, nd: r[13] || 0};
  }
  async function node(id) {
    const m = await meta();
    const rows = await json(`nodes/${Math.floor(id / m.shards.nodes)}.json`);
    const r = rows[id % m.shards.nodes];
    return r ? unpack(id, r) : null;
  }
  const nodes = async ids => (await Promise.all([...new Set(ids)].map(node))).filter(Boolean);
  async function idOf(name) {
    const m = await meta();
    const rows = await json(`names/${fnv(name, m.shards.names)}.json`);
    const hit = rows.find(r => r[1] === name);
    return hit ? hit[0] : null;
  }
  /* A declaration: its node, its entry and its module's file (data/m/<n>.json.gz for one of the library's,
     data/u/<n>.json.gz for one outside it). */
  async function decl(name) {
    const id = await idOf(name);
    if (id == null) return null;
    const n = await node(id);
    if (n.mod < 0) return {node: n, entry: null, module: null};
    // One outside the library is in its module's file in data/u/, with its signature only.
    const module = await json(`${n.flags & FLAG.PROJECT ? 'm' : 'u'}/${n.mod}.json.gz`);
    return {node: n, entry: module.decls.find(e => e.id === id) || null, module};
  }
  /* A declaration's standard review: its entry in the shard of its name in data/standard/, or null while it has
     none. Only the current text is there, with its approvers; the history stays in the store. Null too when the
     shard cannot be had, or a meta.json kept from before the shards names none: the page then shows no standard
     review, rather than failing. */
  async function standard(name) {
    const m = await meta();
    if (!(m.shards && m.shards.standard)) return null;
    let shard;
    try {
      shard = await json(`standard/${fnv(name, m.shards.standard)}.json`);
    } catch (e) {
      return null;
    }
    return Object.hasOwn(shard, name) ? shard[name] : null;
  }
  /* The library's `example`s that test a declaration, which are those whose statement names it (the build reads
     them from the sources: scripts/examples.py), from the shard of its id in data/examples/: how many there are
     (`n`), the first of them as the page lists them (`list`: each its `file`, `line`, `end`, `statement` and, when
     it has one, `doc`), and the commit their lines are of. Null when it has none; and null, with nothing asked
     for, when the data is of a build from before the examples were read (its meta.json names no such shards), or
     when the shard cannot be had: the page then lists none, rather than failing. */
  async function examples(id) {
    const m = await meta();
    if (id == null || !(m.shards && m.shards.examples)) return null;
    let shard;
    try {
      shard = await json(`examples/${Math.floor(id / m.shards.examples)}.json`);
    } catch (e) {
      return null;
    }
    const hit = shard && shard.decls && Object.hasOwn(shard.decls, id) ? shard.decls[id] : null;
    return hit && Array.isArray(hit.x) && hit.x.length
      ? {commit: shard.commit || m.library.commit, n: hit.n || hit.x.length, list: hit.x, targets: Array.isArray(hit.targets) ? hit.targets : [],
         possible: Array.isArray(hit.possible) ? hit.possible : []} : null;
  }
  /* The roadmaps' tagged Checks (data/checks.json: the build reads them from TauCetiProject/TauCetiRoadmap, its
     scripts/roadmap_checks.py), by target: each Check's tag, where it is, whether an example of the library carries
     its tag (`passes`) or none does (`missing`), and those examples. Null, with nothing asked for, when the data
     names no roadmaps (a build from before, or one made without them), or when the file cannot be had. */
  async function checks() {
    const m = await meta();
    if (!m.roadmaps) return null;
    try {
      const file = await json('checks.json');
      return file && file.targets ? file : null;
    } catch (e) {
      return null;
    }
  }
  async function moduleByName(name) {
    const rows = await json('modules.json');
    const n = rows.findIndex(r => r[0] === name);
    return n < 0 ? null : {index: n, row: rows[n], file: n < (await meta()).counts.modules ? await json(`m/${n}.json.gz`) : null};
  }
  window.TauData = Object.freeze({
    json, meta, node, nodes, idOf, decl, standard, examples, checks, moduleByName, fnv, KINDS, FLAG, STATES,
    modules: () => json('modules.json'), named: () => json('named.json'), search: () => json('search.json'),
    titles: () => json('titles.json'), activity: () => json('activity.json'), upstream: () => json('upstream.json'),
    reviewed: () => json('reviewed.json'),
  });
})();
