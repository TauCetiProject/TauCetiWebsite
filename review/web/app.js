/* Tau Ceti Review: the pages: a hash router (#/…) and one function per page. Everything shown
   comes from TauData (what the build wrote), laid out with TauRender and TauMap. */
(function () {
  'use strict';
  const {el, link, ext, md, mdInline, kindClass, kindPill, KIND_WORD, stateBadge, STATE_TEXT, URLS, FORMS, issueBody, ANSWERS, SUGGEST,
         SUGGEST_TEST, questionWord, date, plural, who, shortName, plain} = TauRender;
  const {FLAG, STATES} = TauData;
  const CARD_FIELDS = 8;  // the fields a name's hover card lists; its page lists them all
  const $ = id => document.getElementById(id);
  const main = $('main');
  let generation = 0, ready = false, current = '';
  // A declaration's review state with people's reviews counted: one that AI agents alone reviewed says so ("AI only").
  const stateOf = n => n.state[0];
  const rowState = r => STATES[r.s[0]] || 'unreviewed';
  const count = n => Number(n).toLocaleString('en');

  /* --- addresses ---------------------------------------------------------------------------------- */
  function parse(hash) {
    const h = (hash || '').replace(/^#/, '');
    if (h && !h.startsWith('/') && h.includes('=')) {          // the old site's addresses: #d=…&m=…&q=…
      const p = new URLSearchParams(h);
      if (p.get('d')) return ['decl', p.get('d')];
      if (p.get('m')) return ['module', p.get('m')];
      if (p.get('q')) return ['search', p.get('q')];
      if (p.get('area')) return ['area', p.get('area')];
      return ['home'];
    }
    const [head, ...rest] = h.replace(/^\//, '').split('/');
    const arg = decodeURIComponent(rest.join('/'));
    return ({'': ['home'], named: ['named'], reviewed: ['reviewed'], d: ['decl', arg], m: ['module', arg], area: ['area', arg],
             search: ['search', arg], browse: ['browse'], activity: arg ? ['activity', arg] : ['activity'], help: ['help']})[head] || ['missing', h];
  }
  const address = r => {
    const base = {home: '#/', named: '#/named', reviewed: '#/reviewed', decl: '#/d/', module: '#/m/', area: '#/area/',
                  search: '#/search/', browse: '#/browse', activity: '#/activity', help: '#/help'}[r[0]];
    return r[1] != null ? base.replace(/\/?$/, '/') + encodeURIComponent(r[1]) : base;
  };

  /* --- frame ---------------------------------------------------------------------------------------- */
  function show(...nodes) { main.replaceChildren(...nodes.filter(Boolean)); window.scrollTo(0, 0); }
  function setNav(which) { document.querySelectorAll('[data-nav]').forEach(a => a.classList.toggle('on', a.dataset.nav === which)); }
  function crumbs(trail) {
    const c = el('div', 'crumbs');
    trail.forEach(([text, href], i) => {
      if (i) c.append(el('span', 'sep', '›'));
      c.append(href ? link(href, text) : el('span', null, text));
    });
    return c;
  }
  /* A section: its title, a count beside it, and what it holds. */
  function section(title, n, ...body) {
    const s = el('section', 'section'), h = el('h2', null, title);
    if (n != null && n !== '') h.append(el('span', 'count', typeof n === 'number' ? count(n) : n));
    s.append(h, ...body.filter(Boolean));
    return s;
  }
  const hint = text => el('p', 'hint', text);
  const areaOf = module => { const p = module.split('.'); return p.length > 1 ? p[1] : p[0]; };
  async function moduleTrail(module) {
    const meta = await TauData.meta();
    const tail = module.split('.').slice(1).join('.') || module, area = areaOf(module);
    return [[meta.library.name, '#/browse'], [area, '#/area/' + encodeURIComponent(area)],
            ...(tail !== area ? [[tail, '#/m/' + encodeURIComponent(module)]] : [])];
  }

  /* --- lists ---------------------------------------------------------------------------------------- */
  /* A declaration in a list: what it is called or says, what it states, its Lean name, and its review
     state when it has been reviewed. Its colour is its kind's. */
  function nodeItem(n, extra) {
    const li = el('li'), a = link(URLS.decl(n.name), null, 'k-' + kindClass(n.kind)), body = el('span', 'item-body');
    a.dataset.id = n.id;
    // An untitled result is shown by what it states; an untitled notion by its name, then its type.
    if (n.title) body.append(mdInline(n.title, 'item-title', true));
    else body.append(el('span', 'item-title formula', kindClass(n.kind) === 'concept' || !n.brief ? shortName(n.name) : n.brief));
    if (n.brief && (n.title || kindClass(n.kind) === 'concept')) body.append(el('span', 'item-stmt', n.brief));
    body.append(el('span', 'item-sub', n.name));
    a.append(body);
    const st = stateOf(n), side = el('span', 'item-side');
    if (st !== 'unreviewed') side.append(stateBadge(st));
    if (extra) side.append(extra);
    if (side.childNodes.length) a.append(side);
    a.title = `${KIND_WORD[n.kind] || 'Declaration'} · ${STATE_TEXT[st]}`;
    li.append(a);
    return li;
  }
  /* A named declaration: Voyager's name and sentence, its Lean name, its state, and how much of what it
     rests on is reviewed. */
  function namedItem(r) {
    const li = el('li'), a = link(URLS.decl(r.decl), null, 'k-' + (r.what === 'result' ? 'result' : 'concept'));
    const body = el('span', 'item-body'), facts = el('span', 'item-meta');
    body.append(mdInline(r.name, 'item-title', true));
    if (r.text) body.append(mdInline(r.text, 'item-text', true));
    facts.append(el('span', 'item-sub', r.decl), stateBadge(rowState(r)));
    const [members, people, withAi, problems] = r.cov;
    if (members > 1) facts.append(coverageBar(members, people, withAi, problems));
    facts.append(el('span', null, date(r.at)));
    body.append(facts);
    a.append(body);
    li.append(a);
    return li;
  }
  /* What a named declaration rests on in the library, and how much of it is reviewed. */
  function coverageBar(members, people, withAi, problems) {
    const wrap = el('span', 'cov'), bar = el('span', 'bar');
    const part = (n, cls) => { if (n > 0) { const i = el('i', cls); i.style.width = (100 * n / members).toFixed(1) + '%'; bar.append(i); } };
    part(people, 'b-done'); part(withAi - people, 'b-ai'); part(problems, 'b-problem');
    wrap.append(bar, `${people}/${members}`);
    wrap.title = `Rests on ${plural(members, 'declaration')} of Tau Ceti: ${people} reviewed by people` +
      (withAi > people ? `, ${withAi - people} more by AI agents only` : '') + (problems ? `, ${problems} with an open problem` : '');
    return wrap;
  }
  function itemList(items, render, first, empty) {
    const box = el('div');
    if (!items.length) { if (empty) box.append(el('p', 'faint', empty)); return box; }
    const list = el('ul', 'list');
    const fill = k => list.replaceChildren(...items.slice(0, k).map(x => render(x)));
    fill(first);
    box.append(list);
    if (items.length > first) {
      const b = el('button', 'btn small list-more', `Show all ${count(items.length)}`);
      b.type = 'button';
      b.addEventListener('click', () => { fill(items.length); b.remove(); });
      box.append(b);
    }
    return box;
  }
  /* A ranked list of declarations: the first dozen, all the data keeps on a click, and a count of the rest. */
  async function nodeList(ids, total, empty) {
    const all = ids && ids.length ? await TauData.nodes(ids) : [];
    const box = itemList(all, n => nodeItem(n), 12, empty);
    if (ids && total > ids.length) box.append(el('p', 'faint small', `and ${plural(total - ids.length, 'more')} not listed`));
    return box;
  }

  /* --- records -------------------------------------------------------------------------------------- */
  function verdictBadge(v) {
    const words = {review: {accept: 'Correctly stated', problem: 'Not correctly stated', question: 'What could be better'}[v.verdict] || 'Review',
                   test: 'Test', challenge: 'Suggested test', named: 'Named', comment: 'Reply'};
    return el('span', 'verdict ' + (v.kind === 'review' ? v.verdict : v.kind), words[v.kind] || v.kind);
  }
  /* A review carried to this version (S3's carry, by the store's carrier): made on an earlier version, whose
     declaration reads the same and differs only where Mathlib rewrote definitions that bridges prove equal to
     their old versions. `defeq`: the old and new versions are definitionally equal; `eq`: proved equal; `up-to`:
     through a structure's bridge, a structure rewritten with the same data and equivalent axioms (re-bundled, say),
     which is weaker than an equation. The site counts an `up-to` carry only when its settings say so
     (`carries.up_to`); otherwise a review such a carry would make current says so (`upTo`) and stays as it was. */
  function bridgesWhat(c) {
    const bridges = ((c.via || {}).bridges || []).map(b => b.split('.bridge.').pop());
    const theorem = (c.via || {}).theorem;
    return theorem ? `the bridge ${theorem.split('.bridge.').pop()}`
      : `${plural(bridges.length, 'bridge')} (${bridges.slice(0, 3).join(', ')}${bridges.length > 3 ? ', …' : ''})`;
  }
  const UP_TO_WORDS = 'a structure Mathlib rewrote underneath has the same data as its old version and equivalent axioms';
  function carriedNote(v) {
    const c = v.carried;
    if (!c) return '';
    if (c.relation === 'up-to')
      return `Made on an earlier version and carried to this one up to a repackaging: ${UP_TO_WORDS}, as ` +
             `${bridgesWhat(c)} proves. That is weaker than an equation.`;
    return `Made on an earlier version and carried to this one: what Mathlib rewrote underneath is proved ` +
           `${c.relation === 'defeq' ? 'definitionally equal' : 'equal'} to its old version by ${bridgesWhat(c)}.`;
  }
  function upToNote(v) {
    return `A structure bridge would carry it to this version up to a repackaging: ${UP_TO_WORDS}, as ` +
           `${bridgesWhat(v.upTo)} proves. The site does not count such carries.`;
  }
  function statusNote(v) {
    if (v.carried && v.status === 'current') return carriedNote(v);
    if (v.upTo && v.status === 'stale-underneath') return `Something it rests on has changed since. ${upToNote(v)}`;
    return ({'stale-underneath': 'Something it rests on has changed since.', stale: 'The declaration has changed since.',
             renamed: `Written about ${v.renamedFrom}, renamed since.`, unavailable: 'Its module did not build at this commit.',
             orphaned: 'The declaration is gone.', incomparable: 'Made with another hasher: cannot be compared.'})[v.status] || '';
  }
  const STATE_WORDS = {fixed: 'Fixed', intended: 'Behaves as intended', invalid: 'Not a problem', answered: 'Answered',
                       met: 'Met', failed: 'Failed', declined: 'Declined', withdrawn: 'Withdrawn', open: 'Open'};
  /* A record of the standard review (`std`: wrote, edited, restored or approved it) as one line, who did what and when,
     with a link to its comment; the declaration's link goes before it, as before any record. A reader sees it called
     the AI review, as in the review box. No text: the review is the review box's, and the page keeps one version of it. */
  function standardLine(v) {
    const box = el('article', 'thread std' + (applies(v) ? '' : ' old')), head = el('div', 'thread-head'), did = el('span');
    did.append(who(v.by), ` ${v.std} the AI review`);
    head.append(did, el('span', 'faint', date(v.at)));
    if (v.url) head.append(ext(v.url, 'comment', 'faint'));
    box.append(head);
    return box;
  }
  function thread(v, byId) {
    if (v.std) return standardLine(v);
    const box = el('article', 'thread' + (v.applies === false || !v.inForce ? ' old' : ''));
    const head = el('div', 'thread-head');
    head.append(verdictBadge(v), who(v.by), el('span', 'faint', date(v.at)));
    if (v.url) head.append(ext(v.url, 'issue', 'faint'));
    box.append(head);
    if (v.source) box.append(el('div', 'from', `From the ${v.source.name} store`));
    const note = statusNote(v);
    if (note) box.append(el('div', 'status-note', note));
    if (v.state && !['stands', 'open'].includes(v.state))
      box.append(el('div', 'state-word' + (resolved(v) ? ' resolved' : ''), (resolved(v) ? '✓ ' : '') + (STATE_WORDS[v.state] || v.state)));
    else if (v.state === 'open' && v.kind !== 'review' || (v.kind === 'review' && v.verdict !== 'accept' && v.state === 'open')) box.append(el('div', 'state-word open', 'Open'));
    if (v.kind === 'named') box.append(el('div', 'named-name', v.name));
    if (v.kind === 'test' && v.test) box.append(link(URLS.decl(v.test), v.test, 'mono small'));
    if (v.category && v.category !== 'other') box.append(el('div', 'faint small', 'What is wrong: ' + v.category));
    const checked = Object.entries(v.checked || {}).filter(([, s]) => s === 'checked').map(([axis]) => axis);
    if (checked.length) { const axes = el('div', 'axes'); checked.forEach(a => axes.append(el('span', 'chip', a))); box.append(axes); }
    if (v.reference && (v.reference.text || v.reference.url)) {
      const ref = el('div', 'faint small');
      ref.append(v.kind === 'named' ? 'From: ' : 'Compared with: ');
      ref.append(v.reference.url ? ext(v.reference.url, v.reference.text || v.reference.url) : v.reference.text);
      box.append(ref);
    }
    if (v.text) box.append(md(v.text));
    if (v.statement) { const pre = el('pre', 'small-code'); pre.textContent = v.statement; box.append(pre); }
    if (v.fix) box.append(el('div', 'faint small', 'Suggested fix:'), md(v.fix));
    // The pull request that addresses it, then each answer, each in a box of its own, as on its declaration's page.
    if (v.kind === 'review' && v.verdict !== 'accept') {
      for (const p of pullsOf(v, byId)) box.append(pullBox(p, v.verdict === 'question'));
      for (const b of answerBoxes(v, byId)) box.append(b);
    } else {
      for (const id of v.replies || []) {
        const r = byId.get(id);
        if (!r) continue;
        const reply = el('div', 'reply'), rh = el('div', 'thread-head');
        rh.append(who(r.by), el('span', 'faint', date(r.at)));
        reply.append(rh, md(r.text));
        box.append(reply);
      }
      for (const b of answerBoxes({statuses: v.statuses}, byId)) box.append(b);
    }
    if (v.actions && v.actions.length && v.url) {
      const acts = el('div', 'record-actions');
      acts.append('On its issue: ');
      v.actions.forEach((a, i) => { if (i) acts.append(' · '); acts.append(ext(v.url, '/' + a)); });
      box.append(acts);
    }
    // A no or a suggestion once answered (a reply, or a decision) folds into a twisty: its head, where it
    // stands and its first line, opening to the rest.
    if (v.kind === 'review' && v.verdict !== 'accept' && answered(v)) {
      const word = box.querySelector(':scope > .state-word'), rest = [...box.childNodes].slice(1).filter(x => x !== word);
      box.replaceChildren(twisty('fold', [head, word, el('span', 'gist', gist(v.text))].filter(Boolean), ...rest));
    }
    return box;
  }

  /* A docstring after its first sentence, when it starts with the sentence a page has as its title; else all of
     it. Whitespace is compared loosely, the title being the sentence on one line. */
  function afterTitle(doc, title) {
    let i = 0, j = 0;
    const space = c => /\s/.test(c);
    while (i < doc.length && space(doc[i])) i++;
    while (j < title.length) {
      if (space(title[j])) { j++; while (i < doc.length && space(doc[i])) i++; continue; }
      if (doc[i] !== title[j]) return doc;
      i++; j++;
    }
    return doc.slice(i).replace(/^\s+/, '');
  }

  /* A docstring less its bold opening, when the opening is a sentence or a heading of its own and only says the
     title, or part of it: "**Strassmann's theorem.** Let f be …" under "Strassmann's theorem" goes on from "Let
     f be …", "**Molien's formula**: the image …" from "The image …". An opening that its sentence goes on from
     ("**X**, in Baker's form.") or that says more than the title stays. */
  function afterLead(doc, title) {
    const m = /^\s*\*\*([^*]+?)\*\*(?:(\.)|(:))?(?=\s|$)/.exec(doc);
    if (!m || !(m[2] || m[3] || /\.$/.test(m[1]))) return doc;
    const words = t => ' ' + plain(t).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim().replace(/^(the|a|an) /, '') + ' ';
    const lead = words(m[1]);
    if (lead.trim().split(' ').length < 2 || !words(title).includes(lead)) return doc;
    const rest = doc.slice(m[0].length).replace(/^\s+/, '');
    return m[3] ? rest.charAt(0).toUpperCase() + rest.slice(1) : rest;
  }

  /* A signature as the docs show it: the keyword, then each name a link to its declaration (hover over
     it to see what it is), `names` the module's table of them. Positions are code points (S2), hence
     Array.from. */
  function signature(kw, text, refs, names) {
    const pre = el('pre'), cps = Array.from(text);
    if (kw) pre.append(el('span', 'kw', kw + ' '));
    let at = 0;
    [...refs].sort((a, b) => a[0] - b[0]).forEach(([a, b, k]) => {
      if (a < at || !names[k]) return;
      if (a > at) pre.append(cps.slice(at, a).join(''));
      const l = link(URLS.decl(names[k]), cps.slice(a, b).join(''), 'ref');
      l.dataset.name = names[k];
      pre.append(l);
      at = b;
    });
    if (at < cps.length) pre.append(cps.slice(at).join(''));
    pre.sig = {text, refs, names};
    markVars(pre, text);
    return pre;
  }
  /* The variables a signature binds, `(n m : ℕ)`, `{x : α}`, `⦃x : α⦄`, `[inst : C]`, each with where its type
     is in the text (code points), read from the binders before the colon that starts the conclusion. */
  const CLOSE = {'(': ')', '{': '}', '⦃': '⦄', '[': ']'}, CLOSERS = new Set(Object.values(CLOSE));
  function binders(text) {
    const cps = Array.from(text), found = [];
    for (let i = 0; i < cps.length; i++) {
      if (cps[i] === ':' && cps[i - 1] === ' ' && cps[i + 1] === ' ') break;
      if (!(cps[i] in CLOSE)) continue;
      let depth = 0, j = i;
      for (; j < cps.length; j++) {
        if (cps[j] in CLOSE) depth++;
        else if (CLOSERS.has(cps[j]) && --depth === 0) break;
      }
      let colon = -1, end = j;
      for (let k = i + 1, d = 0; k < j; k++) {
        if (cps[k] in CLOSE) d++;
        else if (CLOSERS.has(cps[k])) d--;
        else if (d === 0 && cps[k] === ':' && cps[k + 1] === '=' && colon > 0) { end = k; break; }
        else if (d === 0 && cps[k] === ':' && cps[k + 1] !== '=' && colon < 0) colon = k;
      }
      if (colon > 0) {
        const a = colon + (cps[colon + 1] === ' ' ? 2 : 1);
        cps.slice(i + 1, colon).join('').trim().split(/\s+/).filter(x => IDENT_ONLY.test(x))
          .forEach(name => found.push({name, a, b: end}));
      }
      i = j;
    }
    return found;
  }
  const IDENT = /[\p{L}_][\p{L}\p{N}_'!?\u2080-\u209c]*/gu, IDENT_ONLY = /^[\p{L}_][\p{L}\p{N}_'!?\u2080-\u209c]*$/u;
  /* Each use of a bound variable as a span to hover: it shows the variable's type and its other uses. */
  function markVars(pre, text) {
    const vars = new Map(binders(text).map(v => [v.name, v]));
    if (!vars.size) return;
    const walker = document.createTreeWalker(pre, NodeFilter.SHOW_TEXT), nodes = [];
    while (walker.nextNode()) if (!walker.currentNode.parentElement.closest('a, .kw')) nodes.push(walker.currentNode);
    nodes.forEach(node => {
      const s = node.nodeValue, frag = document.createDocumentFragment();
      let at = 0;
      for (const m of s.matchAll(IDENT)) {
        const v = vars.get(m[0]);
        if (!v) continue;
        if (m.index > at) frag.append(s.slice(at, m.index));
        const span = el('span', 'var', m[0]);
        Object.assign(span.dataset, {var: m[0], a: v.a, b: v.b});
        frag.append(span);
        at = m.index + m[0].length;
      }
      if (!at) return;
      if (at < s.length) frag.append(s.slice(at));
      node.replaceWith(frag);
    });
  }
  /* A piece of a signature, its names linked: a variable's type. */
  function sigSlice(src, a, b) {
    const text = Array.from(src.text).slice(a, b).join('').trimEnd();
    return signature(null, text, src.refs.filter(r => r[0] >= a && r[1] <= b).map(r => [r[0] - a, r[1] - a, r[2]]), src.names);
  }
  /* A definition's value, a structure's fields or an inductive type's constructors, as the source has them,
     the names of what it rests on linked: by full name, else by last component when only one fits. */
  /* A structure's or class's fields as the docs list them under its header (`e.fields`): its parents' first, in
     grey, then its own; each `name binders : type` with its names linked, then its docstring (`docs`). */
  function fieldsBlock(fields, names, docs) {
    const box = el('div', 'fields');
    fields.forEach(f => {
      const row = el('div', f.i ? 'field inherited' : 'field'), pre = signature('', f.t, f.r || [], names);
      if (f.i) pre.title = 'From what it extends';
      row.append(pre);
      if (docs && f.d) row.append(md(f.d, 'field-doc'));
      box.append(row);
    });
    return box;
  }
  function fieldsSummary(fields) {
    const own = fields.filter(f => !f.i).length, from = fields.length - own;
    return `Fields: ${own} of its own` + (from ? `, ${from} from what it extends` : '');
  }

  async function valueBlock(rest, n) {
    const deps = await TauData.nodes((n.m || []).concat(n.p || []));
    const byName = new Set(deps.map(x => x.name)), byLast = new Map();
    deps.forEach(x => { const last = x.name.slice(x.name.lastIndexOf('.') + 1); byLast.set(last, byLast.has(last) && byLast.get(last) !== x.name ? null : x.name); });
    const pre = el('pre');
    let at = 0;
    for (const m of rest.matchAll(/[\p{L}_][\p{L}\p{N}_'!?\u2080-\u209c.]*/gu)) {
      const word = m[0].replace(/\.+$/, ''), dot = word.lastIndexOf('.');
      let target = byName.has(word) ? word : null, from = m.index, text = word;
      if (!target && byLast.get(word.slice(dot + 1))) { target = byLast.get(word.slice(dot + 1)); from = m.index + dot + 1; text = word.slice(dot + 1); }
      if (!target) continue;
      if (from > at) pre.append(rest.slice(at, from));
      const l = link(URLS.decl(target), text, 'ref');
      l.dataset.name = target;
      pre.append(l);
      at = from + text.length;
    }
    if (at < rest.length) pre.append(rest.slice(at));
    return pre;
  }

  /* --- pages ---------------------------------------------------------------------------------------- */
  const VIEWS = {};

  VIEWS.home = async (arg, gen) => {
    const [meta, rows] = await Promise.all([TauData.meta(), TauData.named()]);
    if (gen !== generation) return;
    const c = meta.counts, lib = meta.library.name;
    const lede = el('p', 'lede', `${lib} is a library of formalized mathematics, in Lean. Here people and AI agents review it: ` +
      'read each declaration as its documentation shows it, see what it rests on, and answer one question: is it correctly stated? ' +
      `Yes, or no and why. Nothing is written into ${lib}: an answer is kept against the declaration's hash, and says so when the declaration changes.`);
    const stats = el('div', 'stats');
    [[c.declarations, 'declarations'], [c.named, 'named by Voyager'], [c.reviewed || 0, 'reviewed', '#/reviewed'],
     [c.accepts.people, 'yes from people'], [c.accepts.ai, 'yes from AI agents'], [c.problems, 'no, still open', '#/activity/open']]
      .forEach(([n, t, href]) => {
        const s = href ? link(href, null, 'stat') : el('div', 'stat');
        s.append(el('b', null, count(n)), el('span', null, t));
        stats.append(s);
      });
    const card = (href, title, text) => { const a = link(href, null, 'card'); a.append(el('h3', null, title), el('p', null, text)); return a; };
    const cards = el('div', 'cards');
    cards.append(
      card('#/named', 'Named results', `The ${count(c.named)} theorems and definitions Voyager announced on the Lean Zulip: the ones to read first.`),
      card('#/reviewed', 'Reviewed', `The ${plural(c.reviewed || 0, 'declaration')} someone has answered for, yes or no, newest first.`),
      card('#/browse', 'Browse', `${lib} area by area: ${plural(meta.areas.length, 'area')}, ${plural(c.modules, 'file')}.`),
      card('#/activity', 'Activity', 'The latest answers, every no still open, and what to review next.'),
      card('#/help', 'How to review', 'One question, yes or no, answered on the page. No pull request.'));
    const areas = el('div', 'chips');
    meta.areas.forEach(([a, n]) => {
      const chip = link('#/area/' + encodeURIComponent(a), null, 'chip');
      chip.append(a + ' ', el('span', 'faint', count(n)));
      areas.append(chip);
    });
    setNav('');
    show(el('h1', null, `Review the mathematics in ${lib}`), lede, stats, cards,
         section('Latest named', null, itemList(rows.slice(0, 8), namedItem, 8, 'Nothing announced yet.'),
                 rows.length > 8 ? link('#/named', `All ${count(rows.length)} named results →`, 'more-link') : null),
         section('Areas', meta.areas.length, areas));
  };

  VIEWS.named = async (arg, gen) => {
    const [meta, rows] = await Promise.all([TauData.meta(), TauData.named()]);
    if (gen !== generation) return;
    const lib = meta.library.name;
    const lede = el('p', 'lede', `What Voyager has announced on the Lean Zulip as new in ${lib}: its named theorems and notable ` +
      'definitions, the declarations to read first. Open one to read it, see what it rests on, and review it.');
    const results = rows.filter(r => r.what === 'result').length;
    const by = st => rows.filter(r => rowState(r) === st).length;
    const summary = el('p', 'summary', [`${count(rows.length)} named`, plural(results, 'result'), plural(rows.length - results, 'definition'),
      `${count(by('covered') + by('disputed'))} reviewed by people`, `${count(by('uncounted'))} by AI agents only`,
      `${count(by('unreviewed'))} not reviewed yet`].join(' · '));
    // Filters: kind, area, state, order, words; each area a list.
    const st = {what: 'all', area: '', state: '', sort: 'new', q: ''};
    const filters = el('div', 'filters'), seg = el('div', 'seg');
    [['all', 'All'], ['result', 'Results'], ['definition', 'Definitions']].forEach(([k, t]) => {
      const b = el('button', k === st.what ? 'on' : '', t);
      b.type = 'button'; b.dataset.what = k;
      b.addEventListener('click', () => { st.what = k; seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); draw(); });
      seg.append(b);
    });
    const select = (options, key, label) => {
      const s = el('select', 'select'); s.setAttribute('aria-label', label);
      options.forEach(([v, t]) => { const o = el('option', null, t); o.value = v; s.append(o); });
      s.addEventListener('change', () => { st[key] = s.value; draw(); });
      return s;
    };
    const order = meta.areas.map(a => a[0]), place = a => (order.indexOf(a) + 1) || order.length + 1;
    const areas = [...new Set(rows.map(r => r.area))].sort((a, b) => place(a) - place(b) || a.localeCompare(b));
    const q = el('input', 'filter-input');
    q.type = 'search'; q.placeholder = 'Filter by name or words'; q.setAttribute('aria-label', 'Filter');
    let typing = null;
    q.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(() => { st.q = q.value.toLowerCase(); draw(); }, 150); });
    filters.append(seg, select([['', 'Every area'], ...areas.map(a => [a, a])], 'area', 'Area'),
                   select([['', 'Any review state'], ['covered', 'Reviewed'], ['unreviewed', 'Not reviewed yet'],
                           ['uncounted', 'Reviewed by AI only'], ['stale', 'Reviewed on an earlier version'], ['problem', 'Answered no']], 'state', 'Review state'),
                   select([['new', 'Newest first'], ['name', 'By name'], ['imp', 'Most built upon']], 'sort', 'Order'), q);
    const found = el('p', 'faint small'), groups = el('div');
    function draw() {
      let list = rows.filter(r => (st.what === 'all' || r.what === st.what) && (!st.area || r.area === st.area) &&
        (!st.state || rowState(r) === st.state || (st.state === 'problem' && rowState(r) === 'disputed')) &&
        (!st.q || (r.name + ' ' + r.decl + ' ' + r.text).toLowerCase().includes(st.q)));
      if (st.sort === 'name') list = [...list].sort((a, b) => plain(a.name).localeCompare(plain(b.name)));
      if (st.sort === 'imp') list = [...list].sort((a, b) => b.imp - a.imp);
      found.textContent = plural(list.length, 'declaration');
      const byArea = new Map(areas.map(a => [a, []]));
      list.forEach(r => byArea.get(r.area).push(r));
      groups.replaceChildren(...[...byArea].filter(([, xs]) => xs.length).map(([area, xs]) => {
        const sec = section(area, xs.length, itemList(xs, namedItem, st.area ? xs.length : 10));
        sec.querySelector('h2').append(link('#/area/' + encodeURIComponent(area), 'the area →', 'count'));
        return sec;
      }));
    }
    draw();
    setNav('named');
    show(el('h1', null, 'Named results and notable definitions'), lede, summary, filters, found, groups);
  };

  /* Every declaration someone has answered for, newest answer first, with its answers counted: the yeses of
     this version and the noes still open, people apart from AI agents, and how many no longer stand. Found by
     answer, by who answered (people, AI agents, or one AI model), by roadmap; those with most answers standing
     first on request. */
  VIEWS.reviewed = async (arg, gen) => {
    const [meta, rows] = await Promise.all([TauData.meta(), TauData.reviewed()]);
    const nodes = new Map((await TauData.nodes(rows.map(r => r.id))).map(n => [n.id, n]));
    if (gen !== generation) return;
    const lib = meta.library.name, sum = pair => pair[0] + pair[1];
    const outside = meta.review ? meta.review.outside : [];
    const lede = el('p', 'lede', `The declarations of ${[lib, ...outside].join(' and of ')} that someone has answered ` +
      '"is it correctly stated?" for, the latest answer first. Open one to read it and its answers, and to answer it yourself.');
    const summary = el('p', 'summary', [plural(rows.length, 'declaration'), `${count(rows.filter(r => sum(r.yes)).length)} with a yes`,
      `${count(rows.filter(r => sum(r.no)).length)} with a no still open`].join(' · '));
    const st = {answer: 'all', who: 'anyone', model: '', order: 'latest', roadmap: '', q: ''};
    // Its answers of a kind (yes, no, earlier) as [people, AI agents], one model's alone when one is chosen, and
    // how many of them count: people's, AI agents', or both.
    const SLOT = {yes: 0, no: 1, earlier: 2};
    const pairOf = (r, key) => st.model ? [0, ((r.models || {})[st.model] || [0, 0, 0])[SLOT[key]]] : r[key];
    const of = (r, key) => { const pair = pairOf(r, key); return st.who === 'people' ? pair[0] : st.who === 'ai' ? pair[1] : sum(pair); };
    const filters = el('div', 'filters'), seg = el('div', 'seg');
    [['all', 'All'], ['yes', 'Yes'], ['no', 'No']].forEach(([k, t]) => {
      const b = el('button', k === st.answer ? 'on' : '', t);
      b.type = 'button'; b.dataset.answer = k;
      b.addEventListener('click', () => { st.answer = k; seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); draw(); });
      seg.append(b);
    });
    const select = (options, label, change) => {
      const s = el('select', 'select'); s.setAttribute('aria-label', label);
      options.forEach(([v, t]) => { const o = el('option', null, t); o.value = v; s.append(o); });
      s.addEventListener('change', () => { change(s.value); draw(); });
      return s;
    };
    // How many of these declarations each AI model answered for, and how many each roadmap has.
    const among = keys => { const m = new Map(); rows.forEach(r => keys(r).forEach(k => m.set(k, (m.get(k) || 0) + 1))); return m; };
    const models = among(r => Object.keys(r.models || {})), roadmaps = among(r => r.roadmap ? [r.roadmap] : []);
    // Who answered: anyone, people, AI agents, or one AI model, those that answered for most first.
    const whoSelect = select([['anyone', 'Answered by anyone'], ['people', 'By people'], ['ai', 'By AI agents']], 'Answered by', v => {
      st.model = v.startsWith('model:') ? v.slice(6) : '';
      st.who = st.model ? 'ai' : v;
    });
    if (models.size) {
      const group = el('optgroup');
      group.label = 'By one AI model';
      [...models].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).forEach(([m, n]) => {
        const o = el('option', null, `${m} (${count(n)})`); o.value = 'model:' + m; group.append(o);
      });
      whoSelect.append(group);
    }
    // The latest answer first, or those with most answers standing first: this version's yeses and the noes
    // still open, of those counted; among as many, the latest first.
    const orderSelect = select([['latest', 'Latest answer first'], ['most', 'Most answers first']], 'Order', v => { st.order = v; });
    // The roadmap a declaration of the library belongs to (scripts/roadmaps.py), when the dataset says.
    const roadmapSelect = roadmaps.size ? select([['', 'Every roadmap'], ...[...roadmaps].sort((a, b) => a[0].localeCompare(b[0]))
      .map(([m, n]) => [m, `${m} (${count(n)})`])], 'Roadmap', v => { st.roadmap = v; }) : null;
    const q = el('input', 'filter-input');
    q.type = 'search'; q.placeholder = 'Filter by name or words'; q.setAttribute('aria-label', 'Filter');
    let typing = null;
    q.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(() => { st.q = q.value.toLowerCase(); draw(); }, 150); });
    filters.append(...[seg, whoSelect, roadmapSelect, orderSelect, q].filter(Boolean));
    // Its answers, beside it: ✓ for the yeses, ✗ for the noes, and the date of the latest.
    const tallies = r => {
      const box = el('span', 'answers');
      if (r.from) box.append(el('span', 'badge', r.from));  // outside the library: Mathlib
      const part = (answer, key) => {
        if (!of(r, key)) return;
        const [people, agents] = pairOf(r, key), s = el('span', 'answer ' + answer);
        s.append(sign(answer), [people && st.who !== 'ai' ? plural(people, 'person', 'people') : '',
                                agents && st.who !== 'people' ? `${agents} AI` : ''].filter(Boolean).join(' · '));
        box.append(s);
      };
      part('yes', 'yes');
      part('no', 'no');
      if (of(r, 'earlier')) box.append(el('span', 'answer earlier', plural(of(r, 'earlier'), 'earlier answer')));
      box.append(el('span', null, date(r.at)));
      return box;
    };
    const found = el('p', 'faint small'), listBox = el('div');
    function draw() {
      const standing = r => of(r, 'yes') + of(r, 'no');
      const list = rows.filter(r => {
        if (!nodes.has(r.id) || (st.roadmap && r.roadmap !== st.roadmap)) return false;
        return (st.answer === 'yes' ? of(r, 'yes') : st.answer === 'no' ? of(r, 'no') : standing(r) + of(r, 'earlier')) &&
          (!st.q || (r.name + ' ' + (nodes.get(r.id).title || '')).toLowerCase().includes(st.q));
      });
      // The rows come latest first, and a sort keeps that order among those with as many answers.
      if (st.order === 'most') list.sort((a, b) => standing(b) - standing(a));
      found.textContent = plural(list.length, 'declaration');
      listBox.replaceChildren(itemList(list, r => nodeItem(nodes.get(r.id), tallies(r)), 50,
                                       rows.length ? 'None of them, with these filters.' : 'Nothing has been answered yet.'));
    }
    draw();
    setNav('reviewed');
    show(el('h1', null, 'Reviewed'), lede, summary, filters, found, listBox);
  };

  VIEWS.decl = async (name, gen) => {
    const [meta, d, named, std] = await Promise.all([TauData.meta(), TauData.decl(name), TauData.named(), TauData.standard(name)]);
    if (gen !== generation) return;
    if (!d) return VIEWS.missing(name, gen, 'No declaration of that name is in this build.');
    const n = d.node, project = !!(n.flags & FLAG.PROJECT), lib = meta.library.name;
    const up = project ? {} : ((await TauData.upstream())[name] || {});
    // Outside the library: its signature from its module's file, its records and what rests on it from upstream.json.
    const e = project ? (d.entry || {}) : {...up, ...(d.entry || {})};
    const row = named.find(r => r.decl === name);
    const modName = d.module ? d.module.name : ((await TauData.modules())[n.mod] || [''])[0];
    const home = modName.split('.')[0] || 'Lean';
    // Outside the library, the site asks its question of the packages the settings name (Mathlib), read in
    // Mathlib's docs.
    const answerable = project || (meta.review ? meta.review.outside : []).some(p => modName === p || modName.startsWith(p + '.'));
    if (gen !== generation) return;
    const parts = [crumbs(project ? await moduleTrail(modName) : [[`Outside ${lib}`, null], [home, null]])];
    // Head: its kind, what it is called, its Lean name, where to read it.
    const kinds = el('div', 'kind-row');
    kinds.append(kindPill(n.kind));
    if (row) kinds.append(el('span', 'badge named', `★ Named by Voyager · ${date(row.at)}`));
    if (!project) kinds.append(el('span', 'badge', home === 'Mathlib' ? 'From Mathlib' : `From ${home}`));
    kinds.append(stateBadge(stateOf(n), true));
    // The title: Voyager's name, else the docstring's first sentence, else the Lean name. A first sentence cut
    // short (for lists) gives way to the Lean name, the docstring below saying it in full.
    const cut = !row && (n.title || '').endsWith(' …');
    const h1 = el('h1');
    h1.append(row ? mdInline(row.name) : n.title && !cut ? mdInline(n.title) : el('span', 'mono', shortName(name)));
    const leanName = el('div', 'leanname'), copy = el('button', null, 'copy');
    copy.type = 'button'; copy.title = 'Copy the Lean name';
    copy.addEventListener('click', async () => { try { await navigator.clipboard.writeText(name); copy.textContent = 'copied'; } catch (x) { /* no clipboard */ } });
    leanName.append(name, copy);
    const links = el('div', 'badges links');
    if (project) {
      links.append(ext(URLS.docs(meta, name, modName), 'API docs ↗', 'badge'));
      if (e.line && d.module) links.append(ext(URLS.source(meta, d.module.path, e.line), 'Source ↗', 'badge'));
      if (row && row.post) links.append(ext(row.post, "Voyager's post ↗", 'badge'));
      if (row) row.prs.forEach(p => links.append(ext(`https://github.com/${meta.library.repo}/pull/${p}`, `PR #${p} ↗`, 'badge')));
    } else if (home === 'Mathlib') {
      links.append(ext(URLS.mathlib(name, modName), "Mathlib's docs ↗", 'badge'));
    }
    // Voyager's sentence is not repeated here: it can say more than this declaration does (another theorem of
    // the same pull request, say). Its post is a link above; the Named page lists the sentence.
    parts.push(kinds, h1, leanName, links.childNodes.length ? links : null);
    // The docstring, less what the title above already says: its first sentence when that is the title, its bold
    // opening when that only names what Voyager's title names.
    const doc = e.doc && (row ? afterLead(e.doc, row.name) : cut || !n.title ? e.doc : afterTitle(e.doc, n.title));
    if (doc && doc.trim()) parts.push(md(doc, 'prose'));
    if (e.sig || e.stmt) {
      // What the docs show: their own header where they have one (`docs`), else the signature Lean prints at
      // the pin, section variables included, its names linked; a definition's value folded (the docs'
      // Equations), a structure's fields; never a proof.
      const lean = el('div', 'lean');
      if (e.sig) lean.append(signature(e.kw, e.sig, e.sigRefs || [], d.module.names || []));
      else { const pre = el('pre'); pre.textContent = e.stmt; lean.append(pre); }
      if (e.fields) {
        const det = el('details');
        det.open = true;
        det.append(el('summary', null, fieldsSummary(e.fields)), fieldsBlock(e.fields, d.module.names || [], true));
        lean.append(det);
      } else if (e.rest) {
        const what = n.kind === 'inductive' ? 'Constructors' : (n.kind === 'structure' || n.kind === 'class') ? 'Fields' : 'Definition';
        const det = el('details'), body = await valueBlock(e.rest, n);
        det.open = what !== 'Definition';
        det.append(el('summary', null, what), body);
        lean.append(det);
      }
      if (e.cut && d.module) { const c = el('div', 'cut'); c.append('The text goes on: ', ext(URLS.source(meta, d.module.path, e.line), 'read it in the source')); lean.append(c); }
      const sec = el('section', 'section');
      // Outside the library, Mathlib's docs show its latest version: theirs only where it says what Lean prints
      // at the version the library uses (scripts/docs_signatures.py).
      const from = e.docs ? (project ? 'As the docs show it' : `As Mathlib's docs show it, the same as at the version ${lib} uses`)
        : (project ? 'As Lean prints it (the docs have no header for it)' : `As Lean prints it at the version ${lib} uses`);
      sec.append(el('h3', null, 'In Lean'), lean,
                 el('p', 'lean-note', `${from}, with no proof. Hover over a name to see what it is, then over the names in its card; hover over a variable to see its type. Click a name to open it.`));
      parts.push(sec);
    }
    // The review box.
    const records = project ? (e.records || []) : (up.records || []);
    const read = !answerable ? null : project ? {url: URLS.docs(meta, name, modName), label: 'Read it in the API docs ↗'}
      : {url: URLS.mathlib(name, modName), label: "Read it in Mathlib's docs ↗", from: home};
    // The library's examples whose statement names it: its tests too, though no record lists them.
    const examples = project ? await TauData.examples(n.id) : null;
    // And the roadmap targets whose tagged Checks its examples carry, with every tagged Check of those targets.
    if (examples && (examples.targets.length || examples.possible.length)) examples.checks = await TauData.checks();
    if (gen !== generation) return;
    parts.push(reviewCard(meta, name, read, records, e.tests || [], questionWord(n.kind, e.kw), std, examples));
    // The map; then, as lists, how it is proved and what rests on it beyond the map's first level.
    const mapHost = el('div');
    if (project) {
      const sec = section('What it rests on, and what rests on it', null,
        hint('Above it, what it rests on; below it, what rests on it. Click a box to open it; ↑ and ↓ unfold another level.'));
      if (row && row.cov[0] > 1) {
        const [members, people, withAi, problems] = row.cov, cov = el('div', 'coverage');
        cov.append(coverageBar(members, people, withAi, problems),
                   `Its meaning rests on ${plural(members, 'declaration')} of ${lib}: ${people} reviewed by people, ` +
                   `${withAi - people} only by AI agents, ${members - withAi - problems} by nobody` + (problems ? `, ${problems} with an open problem` : '') + '.');
        sec.append(cov);
      }
      sec.append(mapHost);
      parts.push(sec);
    }
    // What it is built from or about, and the results about it, are the map's: no lists of them (asked for on 2026-10-24).
    const lists = [];
    if (n.p.length || e.nRoutine) {
      const box = await nodeList(n.p, n.np, 'Only routine steps.');
      if (e.nRoutine) box.append(el('p', 'faint small', `and ${plural(e.nRoutine, 'routine step')} (arithmetic, logic and automation)`));
      lists.push(section(n.kind === 'theorem' ? 'How it is proved' : 'What the proofs in it use', n.np || null, box));
    }
    if (e.builtOn) lists.push(section('Built on it', e.nBuiltOn, await nodeList(e.builtOn, e.nBuiltOn)));
    if (e.examples) lists.push(section('Examples', e.nExamples, await nodeList(e.examples, e.nExamples)));
    if (e.usedIn) lists.push(section('Used to prove', e.nUsedIn, await nodeList(e.usedIn, e.nUsedIn)));
    if (gen !== generation) return;
    if (lists.length) { const two = el('div', 'two'); two.append(...lists); parts.push(two); }
    if (!project) parts.push(el('p', 'faint', `What it rests on is not followed outside ${lib}.`));
    setNav('');
    show(...parts);
    if (project) TauMap.draw(mapHost, n, d.entry, {lib});
  };

  /* The review box, as the site had it in September (scripts/build_site.py before the rebuild), asking one
     question: is it correctly stated? Yes, or no and why. Below it the reviews, people's first and then the AI
     agents', the latest first in each, each answer a twisty under its answerer's name that opens to what they said;
     then the AI review, the one text of the declaration, in a twisty; then what could be better, people's
     suggestions for it when it is correct; and what tests it, with a test to suggest (laid out so on 2026-11-02). */
  function reviewCard(meta, name, read, records, tests, word, std, examples) {
    const card = el('section', 'review'), open = !!read;
    card.id = 'review';
    if (open) {
      const ask = el('div', 'actions');
      ask.append(el('span', 'ask', `Is this ${word} correctly stated?`));
      const answers = ANSWERS.map(a => formFor(meta, name, a));
      answers.forEach(f => ask.append(f.button));
      ask.append(ext(read.url, read.label, 'btn docs'));
      card.append(ask, ...answers.flatMap(f => f.parts), howTo(meta), aiOffer(meta, name, read.from, std));
    } else {
      card.append(hint(records.length ? `Reviews of ${name} are kept in the stores that review it; they show here as they are.`
                                      : `Outside ${meta.library.name}: review it where it lives.`));
    }
    const byId = new Map(records.map(v => [v.id, v]));
    // The answers that are still someone's: one withdrawn, or superseded by its answerer's later one, is left
    // out, as on the Reviewed page (a relabelled answer, withdrawn under its old name, is not shown twice).
    const reviews = verdict => records.filter(v => v.kind === 'review' && v.verdict === verdict && v.inForce);
    // Voyager's announcement heads the page; anyone else's naming is said here.
    records.filter(v => v.kind === 'named' && !(v.by.agent && v.by.agent.tool === 'Voyager')).forEach(v => {
      const line = el('p', 'namedline');
      line.append('Named ', el('strong', null, v.name), ' by ', markWho(v.by), ', ' + date(v.at));
      if (v.url) line.append(' · ', ext(v.url, issueText(v.url)));
      card.append(line);
    });
    // The answers are people's yeses and every no. An AI agent's yes is not an answer of its own, and its reasons are
    // not on the page: it is among the reviews as an approver of the AI review (the store's standard review), or, greyed
    // after the approvers, as one that said yes earlier (`earlierYeses`; listed, not counted, since 2026-11-02). The AI
    // review belongs to the question the box asks: a declaration the site does not ask about has no section and lists no
    // AI agent's yes, whatever is on record for it (an imported store's, say).
    const yes = reviews('accept'), people = yes.filter(v => v.by.kind !== 'agent');
    const earlier = open ? earlierYeses(std, yes.filter(v => v.by.kind === 'agent' && !v.std)) : [];
    card.append(el('p', 'sub', 'Reviews'), reviewList([...people, ...reviews('problem')], open && std ? std.approvers : [], earlier, byId));
    if (open) card.append(aiReview(std));
    // A line offering a form: what it is for, and its button.
    const offer = (text, spec) => {
      const f = formFor(meta, name, spec), line = el('div', 'offer'), frag = document.createDocumentFragment();
      line.append(el('span', 'how', text), f.button);
      frag.append(line, ...f.parts);
      return frag;
    };
    // What could be better: suggestions, on the store's question form, which count as neither yes nor no.
    const suggestions = reviews('question');
    if (open || suggestions.length) {
      card.append(el('p', 'sub', 'What could be better'));
      if (open) card.append(offer('Correct, but could it be done better? More general, a better name or docstring, a cleaner statement.', SUGGEST));
      if (suggestions.length) card.append(...suggestions.map(v => report(v, byId)));
      else card.append(el('p', 'empty', 'No suggestions yet.'));
    }
    // Tests: those listed, those suggested, and a test to suggest, on the store's challenge form.
    const challenges = records.filter(v => v.kind === 'challenge' && v.state !== 'met');  // a met one is a listed test
    if (open || tests.length || challenges.length || examples) {
      card.append(el('p', 'sub', 'Tests'));
      if (open) card.append(offer('A property it should have, such as a value, an edge case or an agreement with another notion, for someone to prove?', SUGGEST_TEST));
      card.append(testMarks(tests, challenges, byId, examples, meta));
    }
    return card;
  }
  /* The AI review: the one text a declaration has, which AI agents write, edit and approve (the store's standard
     review; the page calls it the AI review, so that a reader knows it is AI's), as the build kept it (the current
     version only; the store keeps the history). One twisty, closed: its line says how many AI agents approved this
     text, and when it was written for an earlier version of the declaration; open, the text, rendered as Markdown and
     never as HTML, then its version, when and by whom it was written. Who approved it is among the reviews. Without
     one: that. */
  function aiReview(std) {
    if (!std) {
      const frag = document.createDocumentFragment();
      frag.append(el('p', 'sub', 'AI review'), el('p', 'empty', 'No AI review yet.'));
      return frag;
    }
    const n = std.approvers.length, version = el('p', 'std-version');
    version.append(`Version ${std.version.slice(0, 8)} · `, std.url ? ext(std.url, date(std.at)) : date(std.at), ' · ', markWho(std.by));
    // Its line flows as text, each "·" held to the words either side by no-break spaces: it wraps between words, and
    // never leaves a "·" at the end of a line (asked for on 2026-11-02).
    const dot = () => el('span', 'sep', ' · ');
    const line = [el('span', 'sub', 'AI review'), dot(), el('span', 'std-state', n ? `approved by ${plural(n, 'AI agent')}` : 'not yet approved')];
    if (!std.current) line.push(dot(), el('span', 'std-state stale', 'written for an earlier version of this declaration'));
    // A card, open: the reader sees the AI review and may close it (asked 2026-11-07); its badge and its Hide or Show
    // are the stylesheet's, so the line's text stays what it says.
    // Its words flow as one text inside the card, so that it wraps between words and never at a "·".
    const words = el('span', 'std-line');
    words.append(...line);
    const d = twisty('standard-box', [words], md(std.text, 'standard'), version);
    d.open = true;
    return d;
  }
  /* The AI agents that said yes earlier, and not to the AI review as it is now, each with a note saying how: from the
     build (`earlierApprovals`), an approval of an earlier version of the AI review, or of this one on an earlier version
     of the declaration; from the records (`form`), a yes of the earlier form of review (one that did nothing to a
     standard review, with no `std`), made before the AI review, or, with none yet or after it, of that form only. */
  function earlierYeses(std, form) {
    const approvals = ((std && std.earlierApprovals) || []).map(a =>
      ({...a, note: a.version === std.version ? 'on an earlier version of the declaration' : 'on an earlier version of the AI review'}));
    return [...approvals, ...form.map(v => ({...v, note: std && v.at <= std.at ? 'before the AI review' : 'earlier form'}))];
  }
  /* An AI agent that approved the AI review, as a mark (the tick of an AI agent's yes: blue), linking to the comment
     that approved it; on hover, the checks it made, those that did not apply to this declaration, and when. One that
     said yes earlier is greyed, as a yes of an earlier version is, and says how (`note`). */
  function approverMark(a, note) {
    const cls = 'mark yes ' + (a.by.kind === 'agent' ? 'agent' : 'person') + (note ? ' stale' : '');
    const m = a.url ? ext(a.url, null, cls) : el('span', cls);
    const axes = state => Object.entries(a.checked || {}).filter(([, s]) => s === state).map(([axis]) => axis);
    const [made, na] = [axes('checked'), axes('na')];
    m.append(sign('yes'), markWho(a.by));
    if (note) m.append(el('span', 'note', note));
    m.title = [made.length ? 'Checked: ' + made.join(', ') : '', na.length ? 'Not applicable: ' + na.join(', ') : '', date(a.at)]
      .filter(Boolean).join(' · ');
    return m;
  }
  /* What the answers do, under them; and, signed in with GitHub, as whom, with a way out. */
  function howTo(meta) {
    const how = el('p', 'how');
    const draw = () => {
      const s = TauSignin.configured(meta) && TauSignin.session();
      if (!TauSignin.configured(meta)) {
        how.replaceChildren('Yes and No open a short form here; a no asks you why. Send takes it to GitHub, filled in, where one click files it.');
      } else if (!s) {
        // Answering on GitHub comes first; signing in is for whoever answers several (asked for on 2026-10-25).
        const go = el('button', 'btn link', 'Sign in with GitHub');
        go.type = 'button';
        go.addEventListener('click', () => TauSignin.signIn(meta, null).catch(e => how.append(` Not signed in: ${e.message}.`)));
        how.replaceChildren('Yes and No open a short form here; a no asks you why. Send takes it to GitHub, filled in, where one ',
                            'click files it. Reviewing several declarations? ', go, ' once, and each answer is filed from here in one click.');
      } else {
        const out = el('button', 'btn link', 'Sign out');
        out.type = 'button';
        out.addEventListener('click', () => {
          TauSignin.signOut();
          how.closest('.review').querySelectorAll('.unfold').forEach(x => { x.hidden = true; });
          draw();
        });
        how.replaceChildren('Yes files your answer at once; No asks you why. Answering as ', ext(URLS.github(s.login), '@' + s.login), ' · ', out);
      }
    };
    draw();
    return how;
  }
  /* A short form that unfolds in the review box, by its template: what it asks for, and Send, which opens it on
     GitHub, filled in with the declaration, the commit and what was written, for one click there to file it. Signing
     in with GitHub (web/signin.js) is offered under it, for whoever reviews several declarations: signed in, Send files
     it from here, under the reader's account, and Yes needs no form at all: one click files it, with Undo, and Add why
     for a reason; it can still open on GitHub instead. */
  const FIELDS = {
    'evidence-review.yml': [{id: 'rationale', label: 'Why? (optional)', hint: 'What you compared it with, what you checked.'}],
    'evidence-problem.yml': [{id: 'rationale', label: 'Why is it not correctly stated?', hint: 'A case it gets wrong, a counterexample, or what it should say.', required: true}],
    'evidence-question.yml': [{id: 'question', label: 'What could be better?', hint: 'More general, a better name or docstring, a cleaner statement.', required: true}],
    'evidence-challenge.yml': [{id: 'property', label: 'What it should satisfy', hint: 'A value, an edge case, an agreement with another notion.', required: true},
                               {id: 'statement', label: 'As a Lean statement (optional)', mono: true},
                               {id: 'catches', label: 'What it would catch (optional)'}],
  };
  const WHAT = {'evidence-review.yml': 'yes', 'evidence-problem.yml': 'no', 'evidence-question.yml': 'suggestion',
                'evidence-challenge.yml': 'test'};
  const OPENED = 'Opened on GitHub, filled in: submit it there, and it shows here within minutes.';
  const live = [];  // the forms of the page shown, for what was to be done on return from signing in (start)
  let formSeq = 0;
  function formFor(meta, name, [label, template, cls]) {
    const signin = TauSignin.configured(meta), oneClick = signin && template === 'evidence-review.yml';
    const id = 'form-' + (++formSeq), button = el('button', 'btn ' + cls, label), form = el('form', 'unfold');
    const note = el('div', 'sent-note');
    const btn = (text, klass, type = 'button') => { const b = el('button', 'btn' + (klass ? ' ' + klass : ''), text); b.type = type; return b; };
    button.type = 'button';
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-controls', id);
    form.id = id;
    form.hidden = note.hidden = true;
    note.setAttribute('role', 'status');
    const fields = FIELDS[template].map(f => {
      const t = el('textarea', f.mono ? 'mono' : null), l = el('label', null, f.label);
      t.id = `${id}-${f.id}`;
      t.rows = f.mono ? 2 : 3;
      if (f.hint) t.placeholder = f.hint;
      l.htmlFor = t.id;
      form.append(l, t);
      return [f, t, l];
    });
    // After a yes, Add why: the same form, the reason now the point of it.
    let whyWanted = false, busy = false, filed = null, gh = null;
    const again = el('p', 'again', 'This files your yes again, with why: it takes the place of the first.');
    again.hidden = true;
    const send = btn('', 'send', 'submit'), cancel = btn('Cancel'), row = el('div', 'form-actions');
    row.append(cancel, send);
    // Signed out, Send goes to GitHub; signing in is offered for whoever answers several declarations.
    const offer = el('p', 'signin-offer');
    form.append(again, row, offer);
    const values = () => Object.fromEntries(fields.filter(([, t]) => t.value.trim()).map(([f, t]) => [f.id, t.value.trim()]));
    const sync = () => {
      const signedIn = signin && !!TauSignin.session();
      send.textContent = signedIn ? 'Send' : 'Send on GitHub ↗';
      offer.hidden = !signin || signedIn;
      if (gh) gh.hidden = !signedIn;
      send.disabled = busy || fields.some(([f, t]) => (f.required || whyWanted) && !t.value.trim());
      fields.forEach(([f, , l]) => { l.textContent = whyWanted ? 'Why is it correctly stated?' : f.label; });
      again.hidden = !whyWanted;
    };
    // One form open at a time in a review box.
    function closeAll() {
      const box = button.closest('.review');
      box.querySelectorAll('.unfold').forEach(x => { x.hidden = true; });
      box.querySelectorAll('[aria-controls^="form-"]').forEach(b => b.setAttribute('aria-expanded', 'false'));
      box.querySelectorAll('.sent-note').forEach(x => { x.hidden = true; });
    }
    function unfold(what) {
      closeAll();
      what.hidden = false;
      button.setAttribute('aria-expanded', 'true');
      if (what === form) { sync(); fields[0][1].focus(); }
    }
    const shut = () => { form.hidden = true; whyWanted = false; button.setAttribute('aria-expanded', 'false'); };
    const say = (...content) => { note.replaceChildren(...content); note.hidden = false; };
    const onGitHub = v => {
      window.open(URLS.form(meta, template, name, v), '_blank', 'noopener');
      form.reset();
      shut();
      say(OPENED);
      // What was written, on the clipboard as well, to paste should GitHub lose it.
      if (!Object.keys(v).length || !navigator.clipboard) return;
      navigator.clipboard.writeText(issueBody(template, {...v, decl: name, commit: meta.library.commit}))
        .then(() => say(OPENED + ' What you wrote is on your clipboard too, should it not be there.'), () => {});
    };
    const toGitHub = (text, v) => { const b = btn(text, 'link gh'); b.addEventListener('click', () => onGitHub(v())); return b; };
    // Signed out: off to GitHub to sign in, and back here to file it.
    const begin = v => {
      say('Off to GitHub to sign in…');
      TauSignin.signIn(meta, {decl: name, template, values: v})
        .catch(e => say(`Not signed in: ${e.message}. `, toGitHub('Send it on GitHub instead ↗', () => v)));
    };
    async function deliver(v) {
      if (busy) return;
      busy = true;
      sync();
      say('Sending…');
      try {
        filed = await TauSignin.file(meta, {title: FORMS[template].title + name, labels: [FORMS[template].label],
                                            body: issueBody(template, {...v, decl: name, commit: meta.library.commit})});
        form.reset();
        shut();
        sent(filed);
      } catch (e) {
        if (e.status === 401) {  // the sign-in ended meanwhile
          const back = btn('Sign in with GitHub and send', 'send');
          back.addEventListener('click', () => begin(v));
          say('Your GitHub sign-in has ended. ', back, ' ', toGitHub('or send it on GitHub ↗', () => v));
        } else say(`Not sent: ${e.message}. `, toGitHub('Send it on GitHub instead ↗', () => v));
      } finally {
        busy = false;
        sync();
      }
    }
    function sent(f) {
      const s = TauSignin.session(), undo = btn('Undo', 'link');
      undo.addEventListener('click', () => withdraw(f));
      const line = ['✓ Filed: your ' + WHAT[template] + ', ', ext(f.url, `issue #${f.number}`), s ? ` by @${s.login}` : '',
                    '. It shows here within minutes. '];
      if (template !== 'evidence-review.yml') return say(...line, undo);
      const why = btn('Add why', 'link');
      why.addEventListener('click', () => { whyWanted = true; unfold(form); });
      say(...line, why, ' · ', undo);
    }
    // Undo: the record's own command, on its issue.
    async function withdraw(f) {
      if (busy) return;
      busy = true;
      say('Taking it back…');
      try {
        await TauSignin.comment(meta, f.number, '/withdraw');
        filed = null;
        say('Taken back: ', ext(f.url, `issue #${f.number}`), ' says /withdraw, and the page shows it within minutes.');
      } catch (e) {
        say(`Not taken back: ${e.message}. Comment /withdraw on `, ext(f.url, `issue #${f.number}`), '.');
      } finally {
        busy = false;
      }
    }
    button.addEventListener('click', () => {
      if (busy) return;
      if (!form.hidden) return closeAll();
      if (oneClick && filed) { closeAll(); note.hidden = false; return; }  // filed already: say so again, not twice
      if (oneClick && TauSignin.session()) { closeAll(); return deliver({}); }
      unfold(form);
    });
    if (signin) {
      const go = btn('Sign in with GitHub', 'link');
      go.addEventListener('click', () => begin(values()));
      offer.append('Reviewing several declarations? ', go, ' once, and this answer and each one after it is filed from here in ',
                   'one click.');
      gh = toGitHub('or send it on GitHub ↗', values);
      row.prepend(gh);
    }
    form.addEventListener('input', sync);
    cancel.addEventListener('click', () => { form.reset(); shut(); });
    form.addEventListener('submit', ev => {
      ev.preventDefault();
      sync();
      if (send.disabled) return;
      const v = values();
      if (signin && TauSignin.session()) deliver(v);
      else onGitHub(v);
    });
    // Back from signing in: file what was written, or say why not and give it back to send another way.
    live.push({name, template, resume(v, error) {
      v = v || {};
      fields.forEach(([f, t]) => { t.value = v[f.id] || ''; });
      if (error) {
        unfold(form);
        say(error + ' ', toGitHub('Send it on GitHub instead ↗', () => v));
      } else deliver(v);
      note.scrollIntoView({block: 'center'});
    }});
    return {button, parts: [form, note]};
  }
  /* Instructions for an AI agent to review it as AI-REVIEWS.md says, for this declaration at this commit: copied
     with one click, and shown, to copy by hand where the browser will not. They name the version of its standard
     review and where the raw text is, in its shard of data/standard/: an agent edits Markdown, and the page shows
     it rendered. */
  function aiOffer(meta, name, from, std) {
    const at = from ? `, from the ${from} that ${meta.library.name} commit ${meta.library.commit} builds on`
                    : ` at ${meta.library.name} commit ${meta.library.commit}`;
    const review = std ? `Its standard review is version ${std.version}; its text is under its name in ` +
      `${meta.site.url}data/standard/${TauData.fnv(name, meta.shards.standard)}.json.` : 'It has no standard review yet.';
    const text = `Review ${name} for the ${meta.store.name} review site, following\n` +
      `https://github.com/${meta.store.repo}/blob/main/AI-REVIEWS.md\n` +
      `Read its Lean in depth and look for errors first; then approve, edit or write its standard review.\n` +
      `${review}\n` +
      `Give your exact model, as AI-REVIEWS.md says: GPT-6 Astra, not GPT-6.\n` +
      `The site shows it${at}: ${meta.site.url}#/d/${encodeURIComponent(name)}`;
    const box = el('div', 'ai-offer'), line = el('div', 'offer'), btn = el('button', 'btn offer', 'Copy instructions for your AI');
    const prompt = el('pre', 'ai-prompt');
    btn.type = 'button';
    prompt.textContent = text;
    prompt.hidden = true;
    btn.addEventListener('click', async () => {
      prompt.hidden = false;
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = 'Copied: paste them to your AI';
      } catch (e) {  // no clipboard here: select them, to copy by hand
        getSelection().selectAllChildren(prompt);
        btn.textContent = 'Selected: copy them for your AI';
      }
    });
    line.append(el('span', 'how', 'Or have an AI agent review it, under your GitHub account and marked AI:'), btn);
    box.append(line, prompt);
    return box;
  }
  /* Whether a record speaks for the declaration as it is now; and an answer, whether it still stands: a yes
     of this version, a no still open. */
  const applies = v => v.inForce && v.applies !== false;
  const stands = v => v.verdict === 'problem' ? v.state === 'open' : applies(v);
  /* A no decided in the declaration's favour: fixed since, behaving as intended, or not a problem. Its mark is
     a green tick, as a yes's is, saying which (asked for on 2026-10-25). */
  const RESOLVED = new Set(['fixed', 'intended', 'invalid']);
  const resolved = v => v.verdict === 'problem' && RESOLVED.has(v.state);
  const sign = answer => { const t = el('span', 'tick', answer === 'no' ? '✗' : '✓'); t.setAttribute('aria-hidden', 'true'); return t; };
  const issueText = url => { const m = /\/issues\/(\d+)$/.exec(url || ''); return m ? 'Issue #' + m[1] : 'issue'; };
  /* A pull request named as `owner/repo#123` (scripts/pr_links.py): its link, and how a line names it, TauCeti#123. */
  const prUrl = pr => { const [repo, n] = pr.split('#'); return `https://github.com/${repo}/pull/${n}`; };
  const prLink = pr => { const [repo, n] = pr.split('#'); return ext(prUrl(pr), `${repo.split('/').pop()}#${n}`); };
  /* When a review was given, as its line says it. */
  const when = at => { const t = el('time', 'when', date(at)); t.dateTime = at || ''; return t; };
  /* Who made a record, as a mark says it: @login, or the agent, AI, and the account it acted through. */
  function markWho(by) {
    const span = el('span', 'who');
    if (by.kind === 'agent') {
      const a = by.agent || {};
      span.append([a.tool || 'An AI agent', a.model].filter(Boolean).join(', ') + ' ', el('span', 'ai', 'AI'));
      if (by.login) span.append(' via @' + by.login);
    } else span.append(by.login ? '@' + by.login : by.label || 'someone');
    return span;
  }
  const MARK_NOTE = {stale: () => 'earlier version', 'stale-underneath': () => 'what it rests on has changed',
                     renamed: v => 'as ' + v.renamedFrom, unavailable: () => 'did not build', orphaned: () => 'gone',
                     incomparable: () => 'cannot be compared'};
  /* One answer, as its answerer's mark: a tick for a yes, and for a no since fixed (or found to be no problem),
     green for a person, blue for an AI agent (asked for on 2026-10-25); a cross for a no still open, a link to its issue (unless it heads a twisty, which holds the
     link), greyed when it no longer stands (a yes of an earlier version). */
  function mark(v, heading) {
    const settled = resolved(v), answer = v.verdict === 'problem' && !settled ? 'no' : 'yes';
    const cls = `mark ${answer} ` + (v.by.kind === 'agent' ? 'agent' : 'person') + (settled ? ' resolved' : stands(v) ? '' : ' stale');
    const m = v.url && !heading ? ext(v.url, null, cls) : el('span', cls);
    m.append(sign(answer), markWho(v.by));
    const note = !v.inForce && v.state === 'withdrawn' ? 'withdrawn'
      : v.verdict === 'problem' && v.state !== 'open' ? (STATE_WORDS[v.state] || v.state).toLowerCase()
      : !v.inForce ? 'superseded' : v.carried && v.status === 'current' ? (v.carried.relation === 'up-to' ? 'carried up to' : 'carried')
      : MARK_NOTE[v.status] && MARK_NOTE[v.status](v);
    if (note) m.append(el('span', 'note', note));
    if (v.upTo && v.inForce && v.status === 'stale-underneath') m.append(el('span', 'note', 'up to: not counted'));
    if (v.source) m.append(el('span', 'note', `from the ${v.source.name} store`));
    if ((v.replies || []).length) m.append(el('span', 'note', plural(v.replies.length, 'reply', 'replies')));
    m.title = [settled ? `Answered no; ${(STATE_WORDS[v.state] || v.state).toLowerCase()} since.`
               : answer === 'no' ? 'No: it is not correctly stated.' : 'Yes: it is correctly stated.',
               (v.hash ? `Version ${v.hash}, ` : '') + date(v.at) + '.', statusNote(v)].filter(Boolean).join(' ');
    return m;
  }
  /* What a text says, in a line: its first line, plain, cut at 90 characters, after a dash. */
  const gist = text => { const first = plain(String(text || '').split('\n')[0]); return first ? ' — ' + (first.length > 90 ? first.slice(0, 89) + '…' : first) : ''; };
  /* Whether a no or a suggestion has been answered: replied to, or decided. */
  const answered = v => (v.replies || []).length + (v.statuses || []).length > 0;
  /* A twisty: a line that opens to show more. */
  function twisty(cls, head, ...body) {
    const d = el('details', 'twisty ' + cls), s = el('summary'), b = el('div', 'twisty-body');
    s.append(...head);
    b.append(...body.filter(Boolean));
    d.append(s, b);
    return d;
  }
  /* One answer among the reviews, under its answerer's name: a twisty whose line is its mark (whose, yes or no, where
     it stands) and when, and which opens to what they said: a yes's reasons (an agent gives them only when they add to
     the answers already there), what it was compared with, what was checked, the Checks run, then its issue; a no in
     full, open while the no is. A yes with nothing more to say is just its line, its mark a link to its issue. */
  function answerRow(v, byId) {
    if (v.verdict === 'problem') {
      const d = twisty('no', [mark(v, true), when(v.at)], report(v, byId, true));
      d.open = v.state === 'open';
      return d;
    }
    const ref = v.reference && (v.reference.text || v.reference.url);
    const checked = Object.entries(v.checked || {}).filter(([, s]) => s === 'checked').map(([axis]) => axis);
    const caveats = (v.caveats || []).map(c => typeof c === 'string' ? c : [c.category, c.note || c.text].filter(Boolean).join(': '));
    if (!(v.text || ref || checked.length || caveats.length)) { const line = el('div', 'said'); line.append(mark(v), when(v.at)); return line; }
    const line = el('p', 'line');
    if (v.url) line.append(ext(v.url, issueText(v.url)));
    if (v.hash) line.append((v.url ? ' · ' : '') + 'version ' + v.hash.slice(0, 8));
    return twisty('why', [mark(v, true), when(v.at)],
                  ref ? el('p', 'line', `Compared with ${ref}.`) : null, checked.length ? el('p', 'line', `Checked: ${checked.join(', ')}.`) : null,
                  v.text ? md(v.text) : null, caveats.length ? el('p', 'line', 'What could be better: ' + caveats.join('; ')) : null,
                  line.childNodes.length ? line : null);
  }
  /* An AI agent that approved the AI review, among the reviews: its mark, what it checked on hover, and when; greyed,
     and saying how (`note`), one that said yes earlier. */
  function approvalRow(a, note) {
    const line = el('div', 'said');
    line.append(approverMark(a, note), when(a.at));
    return line;
  }
  /* A mark that counts the answers that stand (`now`, who gave each), people apart from AI agents, and says how many
     no longer do (`gone`, in words). */
  function tally(answer, words, now, gone) {
    const people = now.filter(by => by.kind !== 'agent').length, agents = now.length - people;
    const counts = [people ? plural(people, 'person', 'people') : '', agents ? `${agents} AI` : ''].filter(Boolean).join(' · ');
    const t = el('span', `mark tally ${answer} ` + (people ? 'person' : agents ? 'agent' : 'stale'));
    t.title = answer === 'no' ? 'Answered no: it is not correctly stated' : 'Answered yes: it is correctly stated';
    t.append(sign(answer), el('span', 'trailer', words));
    if (counts) t.append(' ', el('span', 'who', counts));
    if (gone) t.append(counts ? ' · ' : ' ', el('span', 'note', gone));
    return t;
  }
  /* The reviews: a mark for the yeses that stand (people's of this version, and the AI agents' that approved the AI
     review) and one for the noes still open; then each review on a line of its own, people's answers first, then the
     AI agents' approvals of the AI review (`approvals`) and their noes, the latest first in each, and after those,
     greyed, the AI agents that said yes earlier (`earlier`, each with its note), the latest first. With none of these,
     that. A declaration has had four of them at most, so they are not folded. */
  function reviewList(answers, approvals, earlier, byId) {
    const box = el('div');
    if (!answers.length && !approvals.length && !earlier.length) { box.append(el('p', 'empty', 'No reviews yet.')); return box; }
    const yes = answers.filter(v => v.verdict === 'accept'), no = answers.filter(v => v.verdict === 'problem');
    const row = el('div', 'marks'), old = yes.filter(v => !stands(v)).length, done = no.filter(v => !stands(v)).length;
    if (yes.length || approvals.length) {
      row.append(tally('yes', 'Correctly stated', [...yes.filter(stands), ...approvals].map(x => x.by),
                       old ? (old === 1 ? '1 on an earlier version' : `${old} on earlier versions`) : ''));
    }
    // The cross only while a no is open: one fixed (or found to be no problem) is a green tick below.
    if (no.some(stands)) row.append(tally('no', 'Not correctly stated', no.filter(stands).map(v => v.by), done ? `${done} resolved` : ''));
    const list = el('div', 'reviews-list'), newest = (a, b) => (b.at || '').localeCompare(a.at || ''), ai = x => x.by.kind === 'agent';
    const people = answers.filter(v => !ai(v)).sort(newest);
    if (people.length) list.append(peopleBox(people, byId));
    list.append(// An approval is not an answer of the box's: it has no verdict, and no reasons to open.
                ...[...answers.filter(ai), ...approvals].sort(newest).map(x => x.verdict ? answerRow(x, byId) : approvalRow(x)),
                ...[...earlier].sort(newest).map(x => approvalRow(x, x.note)));
    if (row.childNodes.length) box.append(row);
    box.append(list);
    return box;
  }
  /* People's answers, yes and no, together in one green card before the AI agents' and the AI review: open, which its
     reader may close (asked 2026-11-07), each answer in a box of its own under its answerer's name, a yes showing its
     reasons; a no open while it is, an answered no folded, as everywhere. */
  function peopleBox(people, byId) {
    const words = el('span', 'people-line');
    words.append(el('span', 'people-title', 'Reviews by people'), el('span', 'sep', '\u00a0·\u00a0'),
                 el('span', 'people-count', plural(people.length, 'review')));
    const rows = people.map(v => {
      const r = answerRow(v, byId);
      if (r.tagName === 'DETAILS' && v.verdict === 'accept') r.open = true;
      const box = el('div', 'person-review ' + (v.verdict === 'problem' ? 'no' : 'yes'));
      box.append(r);
      return box;
    });
    const d = twisty('people-box', [words], ...rows);
    d.open = true;
    return d;
  }
  const TEST_RESULT = {passes: 'passes', sorry: 'has sorry', missing: 'missing at this commit'};
  /* Tested by: a mark that counts the tests that pass, and the library's examples of it; then each listed test, a
     twisty that opens to what it checks and its statement as the docs show it, each suggested one, a twisty that
     opens to where it stands, and the examples (`exampleList`). An example counts as a test, and is counted apart:
     it is in the library, which builds, but no record lists it. */
  function testMarks(tests, challenges, byId, examples, meta) {
    const box = el('div'), total = tests.length + challenges.length, ex = examples ? examples.n : 0;
    if (!total && !ex) { box.append(el('p', 'empty', 'No tests yet.')); return box; }
    const passes = tests.filter(x => x.result === 'passes').length, failing = tests.length - passes;
    const open = challenges.filter(v => v.state === 'open').length;
    const parts = tests.length || !ex ? [passes ? (passes === 1 ? '1 test that passes' : `${passes} tests that pass`) : 'nothing that passes yet'] : [];
    if (failing) parts.push(`${failing} that ${failing === 1 ? 'does' : 'do'} not`);
    if (open) parts.push(`${open} suggested`);
    if (ex) parts.push(`${plural(ex, 'example')} in the library`);
    const t = el('span', 'mark tally ' + (passes || ex ? 'tested' : 'stale')), row = el('div', 'marks');
    t.title = 'Tested by: tests of it that pass, listed or suggested' + (ex ? ', and the examples in the library whose statement names it' : '');
    t.append(sign('yes'), el('span', 'trailer', 'Tested by'), ' ', el('span', 'who', parts.join(' · ')));
    row.append(t);
    const list = el('div', 'tests-list');
    // What it checks, in a line (its gist); the twisty holds the rest, if there is more.
    const more = text => { const t = String(text || '').trim(); return t.includes('\n') || plain(t).length > 90; };
    tests.forEach(x => {
      const stmt = el('div', 'lean'), line = el('p', 'line');
      line.append(link(URLS.decl(x.test), x.test, 'mono'), x.challenge ? ' · suggested and met; listed by ' : ' · listed by ',
                  markWho(x.by), ', ' + date(x.at));
      if (x.url) line.append(' · ', ext(x.url, issueText(x.url)));
      const d = twisty('test', [el('span', x.result === 'passes' ? 'pass' : 'fail', TEST_RESULT[x.result] || x.result), ' · ',
                                el('span', 'mono', shortName(x.test)), el('span', 'gist', gist(x.text))],
                       more(x.text) ? md(x.text) : null, stmt, line);
      // Its statement, as the docs show it, fetched the first time it is opened.
      let asked = false;
      d.addEventListener('toggle', async () => {
        if (!d.open || asked) return;
        asked = true;
        const found = await TauData.decl(x.test), e = found && found.entry;
        if (e && e.sig) stmt.append(signature(e.kw, e.sig, e.sigRefs || [], found.module.names || []));
        else if (e && e.stmt) { const pre = el('pre'); pre.textContent = e.stmt; stmt.append(pre); }
        else if (found) { const pre = el('pre'); pre.textContent = `${found.node.name} : ${found.node.brief}`; stmt.append(pre); }
      });
      list.append(d);
    });
    challenges.forEach(v => {
      const line = el('p', 'line');
      line.append(v.state === 'open' ? 'Suggested by ' : `${STATE_WORDS[v.state] || v.state} · suggested by `, markWho(v.by), ', ' + date(v.at));
      if (v.url) line.append(' · ', ext(v.url, issueText(v.url)));
      const pre = v.statement ? el('pre', 'small-code') : null;
      if (pre) pre.textContent = v.statement;
      const d = twisty('test suggested' + (v.state === 'open' ? '' : ' closed'),
                       [el('span', 'suggested', v.state === 'open' ? 'suggested' : (STATE_WORDS[v.state] || v.state).toLowerCase()),
                        el('span', 'gist', gist(v.text))],
                       v.text ? md(v.text) : null, pre, v.catches ? el('p', 'note', 'Would catch: ' + v.catches) : null, line);
      replies(d.lastChild, v, byId);
      list.append(d);
    });
    box.append(row, list);
    if (ex) box.append(exampleList(examples, meta));
    return box;
  }
  /* Examples in the library: the `example`s whose statement names the declaration, after its recorded tests and
     apart from them. Each is its statement as written, as Lean code, the docstring or comment that heads it, and a
     link to its lines in the source at the commit they were read at. The page is given the first of them (those of
     the declaration's own file, then of its folder, then the others) and says how many more there are. */
  function exampleList(examples, meta) {
    const at = {...meta, library: {...meta.library, commit: examples.commit}};
    const rows = examples.list.map(x => {
      const row = el('div', 'example'), lean = el('div', 'lean'), pre = el('pre'), line = el('p', 'line');
      pre.textContent = x.statement;
      lean.append(pre);
      if (x.doc) line.append(el('span', 'gist', x.doc), ' · ');
      line.append(ext(URLS.source(at, x.file, [x.line, x.end]),
                      `${x.file.split('/').pop()}, ${x.line === x.end ? 'line ' + x.line : `lines ${x.line}–${x.end}`} ↗`));
      line.lastChild.title = x.file;
      // The roadmap Check it is, when its docstring's tag is a Check's tag: the roadmap and the target, linked to
      // the Check's line in the roadmap's README at the commit the build read.
      const said = new Set();  // an example of two Checks of one target names the target once
      (x.checks || []).forEach(c => {
        const where = `${c.roadmap} §${c.target}`;
        if (said.has(where)) return;
        said.add(where);
        const a = ext(c.url, where + ' ↗');
        a.title = 'Check ' + x.checks.filter(k => `${k.roadmap} §${k.target}` === where).map(k => k.tag).join(', ');
        line.append(' · ', el('span', 'check', 'roadmap check: '), a);
      });
      // A Check a model suggested it is, where no tag ties it: said as a suggestion, for a reviewer to confirm, in
      // other words and another style than a tie, with the Check's text in short.
      (x.suggested || []).forEach(c => {
        const note = el('span', 'suggestion'), a = ext(c.url, `${c.roadmap} §${c.target} ↗`);
        note.title = 'A suggestion made by an AI model and accepted by a second one; nobody has confirmed it.' + (c.reason ? ' Its reason: ' + c.reason : '');
        note.append(el('span', 'maybe', 'possibly roadmap check: '), a, ' — ' + c.text, el('span', 'unconfirmed', ' (suggested, not confirmed)'));
        line.append(el('br'), note);
      });
      row.append(lean, line);
      return row;
    });
    const more = examples.n - examples.list.length;
    const words = el('span', 'std-line');
    words.append(el('span', 'group', 'Examples in the library'), el('span', 'sep', ' · '), el('span', 'std-state', String(examples.n)));
    const d = twisty('examples-box', [words],
                     hint(`Each example of ${meta.library.name} whose statement names this declaration, as it is written, read from the source. They are checked whenever the library builds; no record lists them.`),
                     ...rows, more > 0 ? el('p', 'faint small', `and ${plural(more, 'more example')}, not listed here`) : null);
    d.open = true;
    // The targets of its ties, in full; and those of its suggestions alone, of which only what is suggested is listed.
    const targets = examples.checks ? [
      ...examples.targets.map(k => examples.checks.targets[k]).filter(Boolean),
      ...examples.possible.map(k => examples.checks.targets[k]).filter(t => t && (t.suggested || []).length)
        .map(t => ({...t, checks: []}))] : [];
    if (!targets.length) return d;
    const frag = document.createDocumentFragment();
    frag.append(d, checkList(targets, at));
    return frag;
  }
  /* Roadmap Checks: for each roadmap target that an example of the declaration is a Check of (its docstring's tag is
     the Check's, letter for letter), the target's tagged Checks, each with where it stands in AI-REVIEWS.md's words:
     passes, an example of the library carries its tag (linked), or missing, none does. A target's Checks are about
     all it states, so some are about other declarations; and a Check with no tag is not listed, as nothing ties an
     example to it. */
  function checkList(targets, at) {
    const all = targets.flatMap(t => t.checks), passing = all.filter(c => c.state === 'passes').length;
    const maybe = targets.reduce((n, t) => n + (t.suggested || []).length, 0);
    const words = el('span', 'std-line');
    words.append(el('span', 'group', 'Roadmap Checks'), el('span', 'sep', ' · '),
                 el('span', 'std-state', [all.length ? `${passing} of ${plural(all.length, 'tagged Check')} ${passing === 1 ? 'has' : 'have'} an example` : '',
                                          maybe ? `${maybe} possibly covered` : ''].filter(Boolean).join(' · ')));
    const body = targets.map(t => {
      const box = el('div', 'target'), head = el('p', 'line');
      head.append(ext(t.url, `${t.roadmap} §${t.target} ↗`));
      box.append(head);
      t.checks.forEach(c => {
        const row = el('p', 'line check-row'), tag = ext(c.url, c.tag, 'mono');
        row.append(el('span', c.state === 'passes' ? 'pass' : 'fail', c.state), ' · ', tag);
        (c.examples || []).forEach(x => row.append(' · ', ext(URLS.source(at, x.file, [x.line, x.end]),
          `${x.file.split('/').pop()}, ${x.line === x.end ? 'line ' + x.line : `lines ${x.line}–${x.end}`} ↗`)));
        box.append(row);
      });
      // What a model suggested: a Check, tagged or not, possibly covered by an example. Never a state: a tagged
      // Check above that is missing stays missing.
      (t.suggested || []).forEach(c => {
        const row = el('p', 'line check-row suggestion');
        row.title = 'A suggestion made by an AI model and accepted by a second one; nobody has confirmed it.';
        row.append(el('span', 'maybe', 'possibly covered'), ' · ', ext(c.url, c.text), ' · by ');
        (c.examples || []).forEach((x, i) => row.append(i ? ', ' : '', ext(URLS.source(at, x.file, [x.line, x.end]),
          `${x.file.split('/').pop()}, ${x.line === x.end ? 'line ' + x.line : `lines ${x.line}–${x.end}`} ↗`)));
        row.append(el('span', 'unconfirmed', ' (suggested, not confirmed)'));
        box.append(row);
      });
      return box;
    });
    const d = twisty('checks-box', [words],
                     hint('The tagged Checks of the roadmap targets this declaration\'s examples are Checks of. Passes: an example of the library carries the Check\'s tag. Missing: none does. Some are about other declarations of the target. A Check with no tag is listed only where an AI model suggested an example for it: "possibly covered" is a suggestion for a reviewer to confirm, and counts for nothing.'),
                     ...body);
    return d;
  }
  /* A no or a suggestion (a question record): where it stands, who said it and when, what they said, the
     replies, and its issue with what was decided on it. Once answered (a reply, or a decision), it folds into a
     twisty: where it stands, who said it, and its first line, opening to the rest; unless it is in a twisty already
     (`whole`), as a no is among the reviews. */
  function report(v, byId, whole) {
    const open = v.state === 'open', question = v.verdict === 'question';
    const pulls = pullsOf(v, byId), merged = pulls.some(p => p.merged);
    const cls = 'report' + (question ? ' question' : '') + (open && !pulls.length ? '' : ' closed') +
      (resolved(v) || merged ? ' resolved' : '') + (pulls.length ? ' has-pr' : '');
    const word = merged ? (question ? 'Addressed' : 'Fixed') : pulls.length ? (question ? 'PR proposed' : 'Fix proposed')
      : open ? 'Open' : question && v.state === 'answered' ? 'Closed' : STATE_WORDS[v.state] || 'Closed';
    const head = [el('span', 'state', word), ' · ',
                  question ? 'suggested by ' : (v.category && v.category !== 'other' ? v.category + ' · ' : '') + 'answered no by ',
                  markWho(v.by), ', ' + date(v.at)];
    const note = v.status !== 'current' && statusNote(v);
    if (note) head.push(' · ', el('span', 'note', note));
    if (v.source) head.push(` · from the ${v.source.name} store`);
    // The pull request, on the line itself: seen without opening the thread.
    for (const p of pulls) {
      const chip = el('span', 'pr-chip' + (p.merged ? ' merged' : ''));
      chip.append(el('span', 'pr-glyph', '⇄'), prLink(p.pr), el('span', 'pr-chip-state', p.merged ? 'merged' : 'proposed'));
      head.push(' ', chip);
    }
    const body = el('div', 'thread-body');
    if (v.text) body.append(md(v.text, 'report-text'));
    if (v.fix) body.append(el('p', 'fix', 'Suggested fix'), md(v.fix));
    for (const p of pulls) body.append(pullBox(p, question));
    for (const b of answerBoxes(v, byId)) body.append(b);
    if (v.url) { const foot = el('p', 'line'); foot.append(ext(v.url, issueText(v.url))); body.append(foot); }
    if (answered(v) && !whole) {
      const n = (v.replies || []).length - pulls.filter(p => p.linked).length;
      return twisty(cls, [...head, n > 0 ? ' · ' + plural(n, 'reply', 'replies') : '', el('span', 'gist', gist(v.text))], body);
    }
    const box = el('div', cls), line = el('p', 'head');
    line.append(...head);
    box.append(line, body);
    return box;
  }
  /* The pull requests that address a no or a suggestion (scripts/pr_links.py), each once: linked by a reply that names
     it (its note: a title on the first line, then what it changes), and merged once a status names it. */
  function pullsOf(v, byId) {
    const found = new Map();
    for (const id of v.replies || []) {
      const r = byId.get(id);
      if (r && r.pr) found.set(r.pr, {pr: r.pr, by: r.by, at: r.at, linked: true, merged: false,
                                      text: r.text === `Addressed in ${r.pr}.` ? '' : r.text});
    }
    for (const s of v.statuses || []) {
      if (!s.pr) continue;
      const p = found.get(s.pr) || {pr: s.pr, by: s.by, at: s.at, linked: false, text: s.text || ''};
      found.set(s.pr, {...p, merged: true, commit: s.commit, mergedBy: s.by, mergedAt: s.at});
    }
    return [...found.values()];
  }
  /* A pull request, in a box of its own: its number, proposed or merged, its title, who linked it and when, and what
     it changes. */
  function pullBox(p, question) {
    const box = el('div', 'pr-box' + (p.merged ? ' merged' : '')), top = el('div', 'pr-top');
    top.append(el('span', 'pr-label', 'Pull request'), prLink(p.pr),
               el('span', 'pill ' + (p.merged ? 'merged' : 'proposed'),
                  p.merged ? 'merged' + (p.commit ? ` at ${p.commit.slice(0, 7)}` : '') : 'proposed, not merged yet'));
    box.append(top);
    const [first, ...rest] = String(p.text || '').split('\n');
    if (first.trim()) box.append(el('p', 'pr-title', first.trim()));
    const by = el('p', 'line');
    by.append(p.merged ? (question ? 'It addresses this suggestion · ' : 'It fixes this · ') : 'Proposed by ', markWho(p.by), ', ' + date(p.at));
    box.append(by);
    const more = rest.join('\n').trim();
    if (more) box.append(md(more, 'pr-what'));
    return box;
  }
  /* The rest of the thread, each in a box of its own, in order: replies, and what was decided on it (fixed, at which
     commit; behaves as intended; not a problem; answered), who said it and when, and why, as written: so anyone can
     see why a no was closed. A reply or a decision that names a pull request is in its box (`pullBox`). */
  function answerBoxes(v, byId) {
    const items = [];
    for (const id of v.replies || []) {
      const r = byId.get(id);
      if (r && !r.pr) items.push({at: r.at, by: r.by, text: r.text, word: 'Reply'});
    }
    for (const s of v.statuses || []) {
      if (!s.pr) items.push({at: s.at, by: s.by, text: s.text, word: STATE_WORDS[s.state] || s.state, commit: s.commit,
                             url: s.url, decision: true});
    }
    items.sort((a, b) => String(a.at || '').localeCompare(String(b.at || '')));
    return items.map(x => {
      const box = el('div', 'answer-box' + (x.decision ? ' decision' : '')), head = el('p', 'answer-head');
      head.append(el('b', null, x.word), x.commit ? ` at ${x.commit.slice(0, 7)}` : '', ' · ', markWho(x.by), ', ' + date(x.at));
      if (x.url) head.append(' · ', ext(x.url, issueText(x.url)));
      box.append(head);
      if (x.text) box.append(md(x.text));
      return box;
    });
  }
  function replies(box, v, byId) {
    for (const id of v.replies || []) {
      const r = byId.get(id);
      if (!r) continue;
      const reply = el('div', 'reply'), head = el('p', 'line');
      if (r.pr) head.append(el('b', null, v.verdict === 'question' ? 'Taken up in ' : 'Fix proposed in '), prLink(r.pr), ' · ');
      head.append(markWho(r.by), ', ' + date(r.at));
      reply.append(head);
      if (!r.pr || r.text !== `Addressed in ${r.pr}.`) reply.append(md(r.text));
      box.append(reply);
    }
  }

  VIEWS.module = async (name, gen) => {
    const [meta, found] = await Promise.all([TauData.meta(), TauData.moduleByName(name)]);
    if (gen !== generation) return;
    if (!found || !found.file) return VIEWS.missing(name, gen, 'No module of that name is in this build.');
    const f = found.file, items = (await TauData.nodes(f.decls.map(x => x.id))).filter(x => !(x.flags & FLAG.AUX));
    if (gen !== generation) return;
    const first = x => (x.flags & FLAG.NAMED ? 0 : 1);
    const of = test => items.filter(test).sort((a, b) => first(a) - first(b));
    const notions = of(x => kindClass(x.kind) === 'concept'), results = of(x => kindClass(x.kind) === 'result');
    const instances = of(x => x.kind === 'instance');
    const leanName = el('div', 'leanname');
    leanName.append(name + ' · ', ext(URLS.source(meta, f.path, null), 'source on GitHub'));
    const two = el('div', 'two');
    two.append(section('Notions', notions.length, itemList(notions, x => nodeItem(x), 200, 'None.')),
               section('Results', results.length, itemList(results, x => nodeItem(x), 200, 'None.')));
    let more = null;
    if (instances.length) {
      more = el('details', 'more section');
      more.append(el('summary', null, plural(instances.length, 'instance')), itemList(instances, x => nodeItem(x), instances.length));
    }
    const area = areaOf(name);
    setNav('browse');
    show(crumbs([[meta.library.name, '#/browse'], [area, '#/area/' + encodeURIComponent(area)]]), el('span', 'kind file', 'File'),
         el('h1', null, f.title || name), leanName, f.doc ? md(f.doc.replace(/^\s*#\s.*$/m, ''), 'prose section') : null, two, more);
  };

  VIEWS.area = async (area, gen) => {
    const [meta, modules, named] = await Promise.all([TauData.meta(), TauData.modules(), TauData.named()]);
    if (gen !== generation) return;
    const mine = modules.slice(0, meta.counts.modules).filter(m => areaOf(m[0]) === area);
    if (!mine.length) return VIEWS.missing(area, gen, 'No area of that name is in this build.');
    const info = meta.areas.find(a => a[0] === area), ns = named.filter(r => r.area === area);
    const fileItem = m => {
      const li = el('li'), a = link('#/m/' + encodeURIComponent(m[0]), null, 'k-file'), body = el('span', 'item-body');
      body.append(el('span', 'item-title', m[2] || m[0].split('.').slice(2).join('.') || m[0]), el('span', 'item-sub', m[0]));
      a.append(body);
      li.append(a);
      return li;
    };
    setNav('browse');
    show(crumbs([[meta.library.name, '#/browse']]), el('span', 'kind area', 'Area'), el('h1', null, area),
         el('p', 'muted', `${plural(info ? info[1] : 0, 'declaration')} · ${ns.length} named · ${plural(mine.length, 'file')}`),
         ns.length ? section('Named here', ns.length, itemList(ns, namedItem, 24)) : null,
         section('Files', mine.length, itemList(mine, fileItem, 400)));
  };

  VIEWS.browse = async (arg, gen) => {
    const meta = await TauData.meta();
    if (gen !== generation) return;
    const lib = meta.library.name, cards = el('div', 'cards');
    meta.areas.forEach(([a, n, k]) => {
      const c = link('#/area/' + encodeURIComponent(a), null, 'card');
      c.append(el('h3', null, a), el('p', 'num', `${plural(n, 'declaration')}${k ? ` · ${k} named` : ''}`));
      cards.append(c);
    });
    setNav('browse');
    show(el('h1', null, `${lib}, area by area`),
         el('p', 'lede', `${plural(meta.counts.declarations, 'declaration')} in ${plural(meta.counts.modules, 'file')}, at commit ` +
           `${meta.library.commit.slice(0, 7)}. Each area is a folder of ${lib}: open one for its named results and its files.`), cards);
  };

  let searchGen = 0;
  VIEWS.search = async (q, gen) => {
    $('q').value = q;
    setNav('');
    const status = el('p', 'muted', 'Searching…'), notions = el('ul', 'list'), results = el('ul', 'list');
    const two = el('div', 'two'), g1 = el('div', 'results-group'), g2 = el('div', 'results-group');
    g1.append(el('h3', null, 'Notions'), notions);
    g2.append(el('h3', null, 'Results'), results);
    two.append(g1, g2);
    const direct = /[._]|^[A-Z]/.test(q.trim()) ? el('p', 'faint') : null;
    if (direct) direct.append('Looking for a Lean name, the library\'s or Mathlib\'s? ', link(URLS.decl(q.trim()), `Open ${q.trim()}`), ' directly.');
    show(el('h1', null, q ? `Search: ${q}` : 'Search'), status, two, direct);
    if (!q.trim()) { status.textContent = 'Type a name, part of one, or words from a docstring.'; two.remove(); return; }
    const mine = ++searchGen;
    const rows = await TauData.search();
    if (gen !== generation || mine !== searchGen) return;
    const ql = q.trim().toLowerCase(), words = ql.split(/\s+/);
    const scoreName = name => {
      const n = name.toLowerCase(), last = n.slice(n.lastIndexOf('.') + 1);
      if (n === ql) return 0;
      if (last === ql) return 1;
      if (last.startsWith(ql)) return 2;
      if (n.includes(ql)) return 3;
      return words.length > 1 && words.every(w => n.includes(w)) ? 4 : 9;
    };
    const hits = [];
    rows.forEach((r, i) => { const s = scoreName(r[0]); if (s < 9) hits.push([s, r[0].length, i]); });
    const none = () => { const li = el('li', 'faint', 'None'); return li; };
    const render = async extra => {
      const all = hits.concat(extra).sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, 200), total = hits.length + extra.length;
      status.textContent = all.length ? `${plural(total, 'match', 'matches')}${total > 200 ? ', the first 200' : ''}` : 'Nothing found yet…';
      const ids = await Promise.all(all.map(h => TauData.idOf(rows[h[2]][0])));
      const ns = (await TauData.nodes(ids.filter(x => x != null))).sort((a, b) => (b.flags & FLAG.NAMED) - (a.flags & FLAG.NAMED));
      if (mine !== searchGen) return;
      const a = ns.filter(x => kindClass(x.kind) === 'concept'), b = ns.filter(x => kindClass(x.kind) !== 'concept');
      notions.replaceChildren(...(a.length ? a.map(x => nodeItem(x)) : [none()]));
      results.replaceChildren(...(b.length ? b.map(x => nodeItem(x)) : [none()]));
    };
    await render([]);
    const titles = await TauData.titles();
    if (gen !== generation || mine !== searchGen) return;
    const extra = [], seen = new Set(hits.map(h => h[2]));
    titles.forEach((t, i) => { if (!seen.has(i) && t && words.every(w => t.toLowerCase().includes(w))) extra.push([5, t.length, i]); });
    await render(extra);
    if (!hits.length && !extra.length) status.textContent = 'Nothing matches.';
  };

  VIEWS.activity = async (arg, gen) => {
    const [meta, act] = await Promise.all([TauData.meta(), TauData.activity()]);
    if (gen !== generation) return;
    const recordList = (vs, empty) => {
      if (!vs.length) return el('p', 'faint', empty);
      const box = el('div', 'records'), byId = new Map(vs.map(v => [v.id, v]));
      vs.forEach(v => { const t = thread(v, byId); t.prepend(link(URLS.decl(v.decl), v.decl, 'decl-link')); box.append(t); });
      return box;
    };
    const weights = new Map(act.queue);
    const queue = (await TauData.nodes(act.queue.map(x => x[0]))).map(x =>
      nodeItem(x, el('span', null, `${plural(weights.get(x.id), 'named result')} ${weights.get(x.id) === 1 ? 'rests' : 'rest'} on it`)));
    const queueList = el('ul', 'list');
    queueList.append(...queue);
    const reviewers = el('div', 'chips');
    act.reviewers.forEach(r => reviewers.append(el('span', 'chip' + (r.kind === 'agent' ? ' agent' : ''), `${r.label} · ${r.n}`)));
    const stats = el('div', 'stats');
    [[act.problems.length, 'no, still open'], [act.questions.length, 'suggestions open'], [act.challenges.length, 'suggested tests open'],
     [act.reviewers.length, 'reviewers']].forEach(([n, t]) => { const s = el('div', 'stat'); s.append(el('b', null, count(n)), el('span', null, t)); stats.append(s); });
    if (gen !== generation) return;
    // #/activity/open, where the home page's count of the noes still open leads: those noes, at the top.
    const open = section('Answered no, still open', act.problems.length, recordList(act.problems, 'None.'));
    open.id = 'open';
    setNav('activity');
    show(el('h1', null, 'Activity'),
      el('p', 'lede', `Everything recorded about ${meta.library.name}, newest first, and what is still open.`), stats,
      open,
      section('Answered no, resolved', (act.answered || []).length,
              hint('Each no closed: fixed, behaving as intended, or not a problem, and why, the latest first.'),
              recordList(act.answered || [], 'None yet.')),
      section('What could be better, still open', act.questions.length, recordList(act.questions, 'No suggestions open.')),
      act.challenges.length ? section('Suggested tests, still open', act.challenges.length, recordList(act.challenges, '')) : null,
      section('What to review next', null, hint(`Unreviewed declarations of ${meta.library.name} that named results rest on, those most of them share first.`),
              queue.length ? queueList : el('p', 'faint', 'Nothing yet.')),
      section('Latest', null, recordList(act.recent, 'Nothing yet.')),
      section('Reviewers', act.reviewers.length, act.reviewers.length ? reviewers : el('p', 'faint', 'Nobody yet.')));
    if (arg === 'open') open.scrollIntoView();
  };

  VIEWS.help = async (arg, gen) => {
    const meta = await TauData.meta();
    if (gen !== generation) return;
    const lib = meta.library.name;
    const p = (...parts) => { const x = el('p'); x.append(...parts); return x; };
    const prose = (...ps) => { const box = el('div', 'prose'); box.append(...ps); return box; };
    const code = t => { const c = el('pre', 'small-code'); c.textContent = t; return c; };
    const outside = meta.review ? meta.review.outside : [];
    const signin = TauSignin.configured(meta);
    const sends = signin ? 'Send takes it to GitHub, filled in, or, signed in, files it from the page' : 'Send takes it to GitHub, filled in';
    setNav('help');
    show(el('h1', null, 'How to review'),
      el('p', 'lede', 'A review answers one question: is this declaration correctly stated? Yes, or no and why.'),
      prose(signin
              ? p('Open a declaration: its review box asks the question. ', el('b', null, 'Yes'), ' opens a short form in the box, a reason ',
                  'optional; ', el('b', null, 'No'), ' opens one that asks why, and will not send without it. ', el('b', null, 'Send'),
                  ' opens it on GitHub, filled in with the declaration, the commit this page shows and what you wrote: submit it there. ',
                  'Reviewing several declarations? Sign in with GitHub once, from any review box, and each answer is filed from the page ',
                  'in one click: Yes at once, with Undo, and Add why to give a reason. Signing in lets the page file issues on ',
                  ext(URLS.issues(meta), meta.store.repo), ' under your account, and nothing else, for eight hours; it is kept in your ',
                  `browser alone. Either way your answer is kept in this site's evidence store under your GitHub account, and shows on `,
                  'the page within minutes. No pull request.')
              : p('Open a declaration: its review box asks the question. ', el('b', null, 'Yes'), ' opens a short form in the box, a reason ',
                  'optional; ', el('b', null, 'No'), ' opens one that asks why, and will not send without it. ', el('b', null, 'Send'),
                  ' opens it on GitHub, filled in with the declaration, the commit this page shows and what you wrote: submit it there. ',
                  `Your answer is kept in this site's evidence store under your GitHub account, and shows on the page within minutes. `,
                  'No pull request.'),
            p('Correctly stated means that it says what it should: it is the intended notion, or states the intended result, as its ',
              'name, its docstring and the literature say. Not that its proof is right: Lean checks that.'),
            p('The ', link('#/reviewed', 'Reviewed'), ' page lists every declaration answered so far, the latest first or those ' +
              'with most answers first, and finds them by answer, by who answered (people, AI agents, or one AI model), and by roadmap.'),
            ...(outside.length ? [p(`${outside.join(' and ')}'s declarations are answered for here too: open one from a declaration of ${lib} `,
              `that uses it, or by its Lean name in Search. Its page links to Mathlib's docs, and its review box asks the same `,
              `question, of the version ${lib} builds on.`)] : [])),
      section('What could be better', null, prose(
        p('Something can be correctly stated and still be done better: stated more generally, with a better name or docstring, more ',
          'cleanly, or with a lemma it should come with. Say so under ', el('b', null, 'What could be better'), ' in the review box: ',
          el('b', null, 'Suggest an improvement'), ` opens a short form in the box, and ${sends}. A suggestion is neither a yes nor a no. `,
          'Replies are comments on its issue, and you or a maintainer close it when it is dealt with.'))),
      section('Tests', null, prose(
        p('Under ', el('b', null, 'Tests'), ' in the review box, ', el('b', null, 'Suggest a test'), ` opens a short form in the box (${sends}): `,
          'a property the declaration should have, such as a value, an edge case or an agreement with another notion, in words and ',
          `if you can in Lean. It stays open until a declaration of ${lib} proves it; the page then lists that declaration as a test, `,
          'and checks at every commit that it still passes.'))),
      section('Versions', null, prose(
        p("An answer is pinned to the declaration as it was: to its meaning hash, which changes when the declaration changes or anything it rests on does. ",
          `A yes about an earlier version stays, greyed: "the declaration has changed since", or "something it rests on has changed since". Nothing is written into ${lib}.`))),
      section('AI agents', null, prose(
        p('The forms are for people. An AI agent reviews from the command line, following ',
          ext(`https://github.com/${meta.store.repo}/blob/main/AI-REVIEWS.md`, 'AI-REVIEWS.md'),
          `: it reads the declaration's Lean in depth and looks for errors first, along the rubric's eight checks and the Checks its roadmap `,
          `gives it (the examples in ${lib} that carry their tags). If it finds one, it answers no. If not, it reads the AI review, `,
          'the one text a declaration\'s page shows (the standard review, in AI-REVIEWS.md), and approves it when it is right and ',
          'complete, edits it when something is missing or unclear, or writes one when there is none. Its approval carries the checks ',
          "it made, which show on hover, and its approvals and edits are marked AI and counted apart from people's. To ask an agent ",
          'for one, give it this:'),
        code(`Review TauCeti.Foo.bar for the Tau Ceti review site, following\nhttps://github.com/${meta.store.repo}/blob/main/AI-REVIEWS.md\n` +
             'Read its Lean in depth and look for errors first; then approve, edit or write its standard review.\n' +
             'Give your exact model, as AI-REVIEWS.md says: GPT-6 Astra, not GPT-6.'),
        p('Each declaration\'s review box has a button, ', el('b', null, 'Copy instructions for your AI'), ', that copies these, filled in ',
          'with the declaration, the version of its AI review and where its text is, and the commit the site shows.'),
        p('Many approvals at once: comment lines like this on ', ext(URLS.bulk(meta), `issue #${meta.store.bulk}`), ', one each, after a ',
          'line naming the agent. The version is the one on the declaration\'s page, and the last field lists the eight checks, ',
          'a check that does not apply marked n/a:'),
        code('<!-- agent: tool=Claude Code; model=claude-opus-5-5 -->\nApprove: TauCeti.Foo.bar — dd83c85a488e22c8 — object, convention, edge-cases, junk, vacuous, choice n/a, generality, naming'),
        p('Writing and editing a standard review are lines of their own, with the text; AI-REVIEWS.md gives the forms.'))),
      section("On an answer's issue", null, prose(
        p('A comment whose first line is a command changes where the answer stands: ', el('code', null, '/withdraw'),
          ' takes it back; on a no, ', el('code', null, '/fixed <commit>'), ', ', el('code', null, '/intended'), ' or ',
          el('code', null, '/invalid'), ' resolves it, and ', el('code', null, '/reopen'), ' opens it again. Other comments are kept as replies.'),
        p('On a no or a suggestion, ', el('code', null, '/addressed TauCetiProject/TauCeti#123'), ' (or the pull request\'s link) names ',
          'the pull request that addresses it. Once it has merged, the no is fixed, the suggestion answered, and the page names the ',
          'pull request; one still open is shown as proposed, and settles it when it merges.'))),
      section('Where this comes from', null, prose(
        p('Built with the ', ext('https://github.com/LeanTrustBuilders', 'LeanTrustBuilders'), ` tools: the dataset of ${lib} at `,
          ext(`https://github.com/${meta.library.repo}/commit/${meta.library.commit}`, meta.library.commit.slice(0, 7)),
          ` (${meta.dataset.producer}), the evidence store `, ext(`https://github.com/${meta.store.repo}`, meta.store.repo),
          meta.imports.length ? ', and the stores it imports: ' : '.', ...meta.imports.flatMap((s, i) => [i ? ', ' : '', ext(`https://github.com/${s.repo}`, s.name)]),
          meta.imports.length ? '.' : ''))));
  };

  VIEWS.missing = async (what, gen, why) => {
    setNav('');
    const parts = [el('h1', null, 'Not here'), el('p', 'lede', why || 'There is no page at this address.')];
    if (what) parts.push(link('#/search/' + encodeURIComponent(String(what).split('.').pop()), 'Search for it'));
    show(...parts);
  };

  /* --- the footer, and a name's card on hover -------------------------------------------------------- */
  async function footer() {
    const meta = await TauData.meta(), lib = meta.library;
    $('foot').replaceChildren(`${lib.name} at `, ext(`https://github.com/${lib.repo}/commit/${lib.commit}`, lib.commit.slice(0, 7), 'mono'),
      lib.date ? ` (${date(lib.date)})` : '', ` · built ${date(meta.built)} by the `, ext('https://github.com/LeanTrustBuilders', 'LeanTrustBuilders'),
      ' tools · reviews kept in ', ext(`https://github.com/${meta.store.repo}`, meta.store.repo), ' · ', link('#/help', 'How to review'));
  }
  /* A name's card on hover: what it is, its signature with its names linked, a definition's value. A name in
     a card opens its own card on top, and so on; a variable's card is its type. Without Lean: the cards show
     what the docs and the source say, not what Lean elaborates. */
  const cards = [];   // the open cards, outermost first
  let closer = null, opening = 0;
  function closeCards(depth) {
    while (cards.length > depth) cards.pop().remove();
    if (!depth) document.querySelectorAll('.var.hit').forEach(x => x.classList.remove('hit'));
  }
  const scheduleClose = () => { clearTimeout(closer); closer = setTimeout(() => closeCards(0), 350); };
  async function nameCard(name) {
    const [meta, d] = await Promise.all([TauData.meta(), TauData.decl(name)]);
    if (!d) return null;
    const n = d.node, e = d.entry || {}, project = !!(n.flags & FLAG.PROJECT);
    const card = el('div', 'tip');
    card.append(el('div', 't-name', `${n.name} · ${KIND_WORD[n.kind] || 'Declaration'}${project ? '' : ' · outside ' + meta.library.name}`));
    if (n.title) { const t = el('div', 't-title'); t.append(mdInline(n.title)); card.append(t); }
    if (e.sig) {
      const lean = el('div', 'lean');
      lean.append(signature(e.kw, e.sig, e.sigRefs || [], d.module.names || []));
      if (e.fields) {
        lean.append(fieldsBlock(e.fields.slice(0, CARD_FIELDS), d.module.names || [], false));
        if (e.fields.length > CARD_FIELDS) lean.append(el('div', 'cut', `and ${plural(e.fields.length - CARD_FIELDS, 'more field')}`));
      } else if (e.rest) lean.append(await valueBlock(e.rest, n));
      card.append(lean);
      const s = el('div'); s.append(stateBadge(stateOf(n), true)); card.append(s);
    } else if (n.brief) card.append(el('div', 't-stmt', n.brief));
    if (!project) {
      const mod = ((await TauData.modules())[n.mod] || [''])[0];
      if (mod.split('.')[0] === 'Mathlib') card.append(ext(URLS.mathlib(name, mod), "Mathlib's docs ↗", 't-link'));
    }
    return card;
  }
  function varCard(span) {
    const pre = span.closest('pre');
    if (!pre || !pre.sig) return null;
    const card = el('div', 'tip'), lean = el('div', 'lean'), type = sigSlice(pre.sig, +span.dataset.a, +span.dataset.b);
    type.prepend(span.dataset.var + ' : ');
    lean.append(type);
    card.append(el('div', 't-name', `${span.dataset.var} · variable`), lean);
    return card;
  }
  async function openCard(anchor) {
    clearTimeout(closer);
    const mine = ++opening, inCard = anchor.closest('.tip'), depth = inCard ? cards.indexOf(inCard) + 1 : 0;
    const card = anchor.matches('.var') ? varCard(anchor) : await nameCard(anchor.dataset.name);
    if (mine !== opening || !card || !anchor.isConnected) return;
    closeCards(depth);
    document.querySelectorAll('.var.hit').forEach(x => x.classList.remove('hit'));
    if (anchor.matches('.var')) anchor.closest('pre').querySelectorAll(`.var[data-var="${CSS.escape(anchor.dataset.var)}"]`).forEach(x => x.classList.add('hit'));
    card.addEventListener('mouseenter', () => clearTimeout(closer));
    card.addEventListener('mouseleave', scheduleClose);
    card.style.zIndex = 50 + depth;
    document.body.append(card);
    const r = anchor.getBoundingClientRect();
    card.style.left = Math.max(8, Math.min(r.left, innerWidth - card.offsetWidth - 8)) + 'px';
    card.style.top = (r.bottom + 8 + card.offsetHeight > innerHeight ? Math.max(8, r.top - card.offsetHeight - 8) : r.bottom + 8) + 'px';
    cards.push(card);
  }
  const HOVER = 'a.ref[data-name], .var';
  document.addEventListener('mouseover', ev => {
    const a = ev.target.closest ? ev.target.closest(HOVER) : null;
    if (a && !(ev.relatedTarget && a.contains(ev.relatedTarget))) openCard(a);
  });
  document.addEventListener('mouseout', ev => {
    const a = ev.target.closest ? ev.target.closest(HOVER + ', .tip') : null;
    if (a && !(ev.relatedTarget && a.contains(ev.relatedTarget))) scheduleClose();
  });
  document.addEventListener('focusin', ev => { if (ev.target.matches && ev.target.matches('a.ref[data-name]')) openCard(ev.target); });
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape') closeCards(0); });
  addEventListener('scroll', () => closeCards(0), {passive: true});

  /* --- wiring --------------------------------------------------------------------------------------- */
  // On a navigation (not the first page, and not a search being typed), the title names the new page and
  // focus moves to its heading, as a page load would put it.
  async function route(ev) {
    const r = parse(location.hash);
    if (location.hash && !location.hash.startsWith('#/') && r[0] !== 'missing') history.replaceState(null, '', address(r));
    current = r.join(':');
    closeCards(0);
    live.length = 0;
    const gen = ++generation;
    ready = false;
    try {
      await VIEWS[r[0]](r[1], gen);
    } catch (e) {
      if (gen === generation) {
        const box = el('pre', 'small-code');
        box.textContent = String(e && e.stack || e);
        show(el('h1', null, 'This page could not be shown'), box);
      }
      console.error(e);
    }
    if (gen === generation) {
      ready = true;
      const h = main.querySelector('h1');
      const name = h && h.textContent.trim();
      document.title = name && name !== 'Tau Ceti Review' ? name + ' — Tau Ceti Review' : 'Tau Ceti Review';
      if (ev && ev.type === 'hashchange' && r[0] !== 'search') {
        if (h) { h.tabIndex = -1; h.focus({preventScroll: true}); } else main.focus({preventScroll: true});
      }
    }
  }
  let typing = null;
  const search = value => {
    const target = '#/search/' + encodeURIComponent(value);
    if (location.hash.startsWith('#/search/')) { history.replaceState(null, '', target); route(); } else location.hash = target;
  };
  $('q').addEventListener('input', e => { clearTimeout(typing); typing = setTimeout(() => search(e.target.value), 250); });
  $('search-form').addEventListener('submit', e => { e.preventDefault(); clearTimeout(typing); search($('q').value); });
  document.addEventListener('keydown', e => {
    if ((e.key === 'k' && (e.metaKey || e.ctrlKey)) || (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))) {
      e.preventDefault(); $('q').focus(); $('q').select();
    }
  });
  $('theme').addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('tauceti:theme', next); } catch (e) { /* not kept */ }  // shared with the Tau Ceti website
  });
  /* The first page; back from signing in with GitHub, the page as it was, then what was to be done there. */
  async function start() {
    let back = null;
    try {
      const meta = await TauData.meta();
      if (TauSignin.configured(meta)) back = await TauSignin.finish(meta);
    } catch (e) {
      console.error(e);
    }
    await route();
    const then = back && back.then, form = then && live.find(f => f.name === then.decl && f.template === then.template);
    if (form) form.resume(then.values, back.error);
  }
  window.addEventListener('hashchange', route);
  footer().catch(e => console.error(e));
  start();

  /* For the browser check (tests/validate_site.py). */
  window.TauReview = Object.freeze({
    get ready() { return ready; },
    route: () => current,
    mapNodes: () => [...document.querySelectorAll('.map .node[data-name]')].map(g => g.dataset.name),
    afterTitle, afterLead,
    fnv: TauData.fnv,
  });
})();
