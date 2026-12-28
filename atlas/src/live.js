/* The live galaxy: Tau Ceti's open pull requests twinkle beside their roadmaps.

   Every 90 seconds the page asks GitHub's search API for the repository's open pull
   requests. The search API has its own allowance, ten requests a minute without a token,
   and one look takes a request per hundred open pull requests, so a look is never asked
   within a minute of the last one, and a refusal waits for GitHub's reset. Nothing is
   asked while the page is hidden.

   A pull request's `roadmap/<Name>` labels say which roadmaps it twinkles beside; one
   without a roadmap (`roadmap/none`) is not shown. A pull request opened while the page
   is open appears with a flash; one that lands flares and fades away, and one closed
   without landing fades quietly.

   Tau Ceti lands pull requests through bors, which pushes the squashed commit to main
   and then closes the pull request instead of merging it, so GitHub never marks it
   merged. A pull request that leaves the open list is therefore looked for among main's
   recent commits, whose first lines end in "(#1234)": one found there has landed.

   The last list seen is kept in the browser's storage, so a page opened while GitHub is
   refusing requests still shows the stars as they were (marked as such in the header)
   until a look succeeds.

   With a snapshot address (options.snapshot: a file of every open pull request that a
   scheduled workflow writes with a token every five minutes, scripts/live_stars.mjs), the
   whole list comes from that file at once, and none is missed. The page then asks search
   once a look for the pull requests updated since the file was written, or since its last
   look, open or closed, and applies the answer, except where search has not yet caught up
   with the file or with an earlier answer. The file may be 5 to 25 minutes old (the
   schedule runs late, and its host caches it for five), so the first look after reading it
   may take a few pages to catch up. When more changed than one answer holds, or the page
   comes back after a long time hidden, it reads the file again and catches up from there
   (what eight pages cannot hold is passed over, for a newer file to fill in, the list being
   limited until then); it also reads it every ten minutes in case search missed something,
   keeping what search has said since the file was written.
   A file that cannot be read, or is older than options.snapshotMaxAge minutes (60), is
   passed over and tried again five minutes later. Meanwhile search goes on saying what
   changes in the list the page has; when the page has no list from a file it pages as it
   does without one, keeping, while search gives less than it holds or says it could not
   finish, what search did not give (a list from a file is never paged over). The status says when the list may be incomplete
   (`limited`). A pull request that went more than fifteen minutes ago (a tab long hidden,
   files long late) leaves quietly instead of fading: it may have landed.
   Without a snapshot address the page behaves exactly as described above. */
(function () {
  'use strict';

  const SEARCH = 'https://api.github.com/search/issues';
  const API = 'https://api.github.com';
  const INTERVAL = 90 * 1000;
  const MIN_GAP = 60 * 1000;         // never two looks within this, however often the tab is shown
  const BUDGET = 10;                 // search requests in any minute: GitHub's allowance without a token
  const OVERLAP = 5 * 60 * 1000;     // a pull request opened this soon before the page counts as new
  const LINGER = 9 * 1000;           // a landed or closed pull request's fade, before it is dropped
  const LANDED = 60 * 60 * 1000;     // bors closes a pull request some minutes after its commit lands
  const CACHE_KEY = 'tauceti-live-v1';
  const CACHE_AGE = 3 * 60 * 60 * 1000;   // a remembered list older than this is not shown
  const SNAPSHOT_REFRESH = 10 * 60 * 1000; // the snapshot is read again this often, in case a change was missed
  const SNAPSHOT_RETRY = 5 * 60 * 1000;    // a snapshot that could not be used is tried again after this
  const LONG_HIDE = 10 * 60 * 1000;        // back after this long hidden, the page reads the snapshot again
  const MARGIN = 2 * 60 * 1000;            // changes are asked for from this long before the last seen, for search's lag
  const CATCH_UP = 8;                      // pages of changes read to catch up from a snapshot (one otherwise): an
                                           // hour at 13 changes a minute, within search's ten requests a minute
  const SNAPSHOT_MAX = 20000;              // a snapshot listing more pull requests than this is not used
  const SNAPSHOT_BYTES = 8 * 1024 * 1024;  // nor one larger than this
  const FUTURE = 5 * 60 * 1000;            // nor one written more than this after the server's "now"
  const RECENT = 15 * 60 * 1000;           // a snapshot's recent list holds the closings this long before it was
                                           // written (scripts/live_stars.mjs)

  // The pull requests of `held` (number -> { created }) that an open list from search shows gone. A whole answer
  // shows gone all it lacks. One cut short at search's thousand (`truncated`; oldest first) shows gone only what was
  // opened before the last pull request it holds: one opened in that second or later, or at no known time, may be
  // open beyond what it gave. One search says it could not finish (`partial`) may lack any, and shows none gone.
  function goneFrom(held, answer) {
    if (answer.partial) return [];
    const given = new Set(answer.map(item => item.number));
    const cut = answer.truncated ? Math.max(0, ...answer.map(item => Date.parse(item.created_at) || 0)) : Infinity;
    return [...held].filter(([number, pr]) => !given.has(number) && (cut === Infinity || pr.created > 0 && pr.created < cut))
      .map(([number]) => number);
  }

  // A roadmap's label key, the part of its `roadmap/` label after the prefix. GitHub allows 50 characters in a
  // label, so a name over 42 becomes its first 33, "-" and 8 hex digits of the 32-bit FNV-1a hash of its UTF-8
  // bytes, as TauCetiTools' tauceti_tools/roadmap_labels.py writes it.
  const SHORTENED = /^.{33}-[0-9a-f]{8}$/u;
  function labelKey(name) {
    const chars = Array.from(name);
    if (chars.length <= 42) return name;
    let hash = 0x811c9dc5;
    for (const byte of new TextEncoder().encode(name)) hash = Math.imul(hash ^ byte, 0x01000193) >>> 0;
    return chars.slice(0, 33).join('') + '-' + hash.toString(16).padStart(8, '0');
  }

  function create(options) {
    const repo = options.repo, labelPrefix = options.labelPrefix || 'roadmap/', idPrefix = options.idPrefix || '';
    const branch = options.branch || 'main';
    const known = options.roadmapIds || new Set(), onChange = options.onChange || (() => {});
    const open = new Map();            // number -> pull request
    const leaving = new Map();         // number -> { pull request, state: 'merged' | 'closed', at }
    let coreWaitUntil = 0;             // the core API's allowance is sixty requests an hour without a token
    let started = Date.now(), lastAttempt = 0, first = true, remembered = false, rememberedNote = '';
    let timer = null, running = false, paused = false;
    let status = { open: 0, shown: 0, roadmaps: 0, updated: null, error: null };
    const snapshotUrl = options.snapshot || '';
    const maxAge = (Number(options.snapshotMaxAge) || 60) * 60 * 1000;
    // With a snapshot address the status also says whether the list may be incomplete (`limited`), and since when it
    // is not known whole (`complete`): no usable snapshot or whole answer from search for longer than maxAge, a
    // catch-up passed over and no newer snapshot since, a list from search that gave less than it holds, or a
    // snapshot that is not believed yet.
    if (snapshotUrl) status = { ...status, limited: false, complete: null };
    let completeAt = 0;                // when the list was last known whole (the browser's clock)
    let hole = 0;                      // changes before this (GitHub's clock) were passed over; a newer snapshot fills them
    let short = false;                 // the list is from search alone, which gave less than it holds
    const pagedOpen = new Map();       // number -> when a look through every open pull request last gave it (snapshot address)
    let skew = 0;                      // the server's clock less the browser's, where the snapshot's Date header says (it is
                                       // 0 without one, as then the snapshot's age is judged by the browser's clock too)
    let applied = 0;                   // the `generated` time of the snapshot last applied
    let whole = false;                 // the list holds all of that snapshot's, and what search has said since
    let appliedHere = false;           // a snapshot was applied on this page, not only recalled with the kept list
    let confirmed = 0;                 // while whole, the time the list holds: the snapshot's, or search's answer since
    let since = 0;                     // changes are asked for from here (GitHub's clock, not the browser's)
    let needSnapshot = true, resync = true, catchUp = false, snapshotDue = 0, snapshotRetry = 0, lastSearch = 0, hiddenAt = 0;
    const asked = [];                  // when each search request of the last minute was sent
    let doubted = 0;                   // the `generated` time of a snapshot that would have taken most stars away
    const closedAt = new Map();        // number -> when search saw it closed, so an older snapshot cannot bring it back
    const seenAt = new Map();          // number -> the update search last saw, which an older snapshot does not undo

    // A roadmap name too long for a GitHub label is labelled by a shortened key (labelKey), so a label whose id
    // is unknown is looked up among the keys of the known roadmaps, recomputed when that set grows.
    let byKey = new Map(), keyed = -1;
    function idOfKey(key) {
      if (keyed !== known.size) {
        byKey = new Map();
        for (const id of known) if (id.startsWith(idPrefix)) byKey.set(labelKey(id.slice(idPrefix.length)), id);
        keyed = known.size;
      }
      return byKey.get(key);
    }

    function roadmapsOf(item) {
      const ids = [];
      for (const label of item.labels || []) {
        const name = typeof label === 'string' ? label : label.name;
        if (!name || !name.startsWith(labelPrefix)) continue;
        const key = name.slice(labelPrefix.length);
        const id = known.has(idPrefix + key) ? idPrefix + key : SHORTENED.test(key) ? idOfKey(key) : undefined;
        if (id && !ids.includes(id)) ids.push(id);
      }
      return ids;
    }

    // Opened since shortly before the page was: a new star flashes. Its time is GitHub's, so the page's start is put
    // on GitHub's clock (skew is 0 without a snapshot address).
    const opened = item => Date.parse(item.created_at) > started + skew - OVERLAP;

    function pull(item, fresh) {
      return { number: item.number, title: item.title || '', url: item.html_url, user: item.user && item.user.login || '',
               created: Date.parse(item.created_at) || 0, roadmaps: roadmapsOf(item), fresh: !!fresh };
    }

    // Oldest first: a pull request opened while the pages are fetched joins the end of the list instead of
    // shifting every page by one, which made the default "best match" order repeat some pull requests and
    // skip others.
    // `truncated`: search held more than it gave (it gives a thousand at most); `partial`: it said it could not finish.
    async function search(query) {
      const items = [];
      let total = 0, partial = false;
      for (let page = 1; page <= 10; page += 1) {
        asked.push(Date.now());
        const response = await fetch(`${SEARCH}?q=${encodeURIComponent(query)}&sort=created&order=asc&per_page=100&page=${page}`,
                                     { headers: { Accept: 'application/vnd.github+json' } });
        if (!response.ok) {
          const reset = Number(response.headers.get('x-ratelimit-reset')) * 1000 || 0;
          throw Object.assign(new Error(`GitHub answered ${response.status}`), { status: response.status, reset });
        }
        const body = await response.json();
        items.push(...(body.items || []));
        total = body.total_count || 0;
        partial = partial || !!body.incomplete_results;
        if ((body.items || []).length < 100 || items.length >= body.total_count) break;
      }
      return Object.assign(items, { truncated: items.length < total, partial });
    }

    // The pull requests whose commits reached main in the last hour: a squashed commit's first line ends in
    // "(#1234)", and a merge commit's starts "Merge pull request #1234". One request to the core API, asked only
    // when a pull request has left the open list; when it fails or the allowance is spent, those pull requests
    // fade as closed.
    async function landedOnMain() {
      const landed = new Set();
      if (Date.now() < coreWaitUntil) return landed;
      const since = new Date(Date.now() + skew - LANDED).toISOString().replace(/\.\d+Z$/, 'Z');   // GitHub's clock
      try {
        const response = await fetch(`${API}/repos/${repo}/commits?sha=${encodeURIComponent(branch)}&since=${since}&per_page=100`,
                                     { headers: { Accept: 'application/vnd.github+json' } });
        if (!response.ok) {
          const reset = Number(response.headers.get('x-ratelimit-reset')) * 1000 - skew || 0;   // on the browser's clock
          coreWaitUntil = reset > Date.now() ? reset : Date.now() + 15 * 60 * 1000;
          return landed;
        }
        for (const commit of await response.json()) {
          const subject = ((commit.commit && commit.commit.message) || '').split('\n')[0];
          const match = /\(#(\d+)\)\s*$/.exec(subject) || /^Merge pull request #(\d+)\b/.exec(subject);
          if (match) landed.add(Number(match[1]));
        }
      } catch (error) {
        coreWaitUntil = Date.now() + INTERVAL;
      }
      return landed;
    }

    // The browser keeps the last list seen, with the time it held (`at`: now, or a snapshot's time when search has
    // not confirmed it since). Storage can be blocked or full; the page works without it.
    // With a snapshot address it also keeps what a reload needs to hold on to it against an older snapshot: the
    // snapshot it is based on (`based`), whether it holds all of that snapshot's (`whole`; not a list from search
    // alone), what search has said since that snapshot (`seen`, `closed`: only the pull requests it changed), and
    // where search was to be asked from next (`since`), before when it passed over changes (`hole`), and the server's
    // clock less the browser's (`skew`): `based`, `seen`, `closed`, `since` and `hole` are on GitHub's clock, `at` on
    // the browser's.
    function remember(at = Date.now()) {
      try {
        const kept = { repo, at, prs: [...open.values()].map(pr => ({ ...pr, fresh: false })) };
        if (snapshotUrl) Object.assign(kept, { based: applied, whole, seen: [...seenAt].filter(([, t]) => t >= applied),
                                               closed: [...closedAt], since, hole, skew });
        localStorage.setItem(CACHE_KEY, JSON.stringify(kept));
      } catch (error) { /* nothing to do */ }
    }

    function recall() {
      try {
        const saved = JSON.parse(localStorage.getItem(CACHE_KEY) || 'null');
        if (!saved || saved.repo !== repo || !Array.isArray(saved.prs) || !(Date.now() - saved.at < CACHE_AGE)) return false;
        const prs = saved.prs.map(pr => ({ ...pr, fresh: false, roadmaps: (pr.roadmaps || []).filter(id => known.has(id)) }));
        prs.forEach(pr => open.set(pr.number, pr));
        // The snapshot a list is based on is held as applied, so an older one is not: a whole list is held as of it,
        // so the same one changes nothing and search catches up from it; one from a fallback look may lack pull
        // requests that are open, so the same or a newer one is applied over it, and an older one leaves the page
        // paging. Either way what search said since stands. A list kept without these (an older page) is held as
        // before, and so is one whose snapshot time is after the time it was kept; an empty one is not whole.
        if (snapshotUrl) {
          const pairs = list => (Array.isArray(list) ? list : []).filter(e => Array.isArray(e) && Number.isSafeInteger(e[0])
                                                                            && Number.isFinite(e[1]));
          pairs(saved.seen).forEach(([number, t]) => seenAt.set(number, t));
          pairs(saved.closed).forEach(([number, t]) => closedAt.set(number, t));
          if (Number.isFinite(saved.skew)) skew = saved.skew;
          const server = t => t + skew;       // a time on the browser's clock, on the server's
          if (Number.isFinite(saved.at) && Number.isFinite(saved.based) && saved.based > 0
              && saved.based <= server(Math.min(saved.at, Date.now())) + FUTURE) {
            applied = saved.based;
            if (saved.whole === true && open.size) {
              whole = true; confirmed = saved.at; completeAt = applied - skew;
              const sane = t => Number.isFinite(t) && t > 0 && t <= server(Date.now()) + FUTURE;
              if (sane(saved.since) && saved.since >= server(Date.now()) - CACHE_AGE) since = saved.since;   // lifted to the snapshot's when used
              if (sane(saved.hole)) hole = Math.max(saved.hole, applied);
            }
          }
        }
        const at = new Date(saved.at);
        rememberedNote = `Showing the pull requests open at ${at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
        status = { ...status, updated: at, error: rememberedNote };
        return open.size > 0;
      } catch (error) {
        return false;
      }
    }

    function items() {
      const out = [];
      const add = (pr, state, at) => pr.roadmaps.forEach(id => out.push({
        key: `${pr.number}@${id}`, roadmapId: id, number: pr.number, title: pr.title, url: pr.url, user: pr.user,
        state, fresh: pr.fresh, at }));
      open.forEach(pr => add(pr, 'open', null));
      leaving.forEach(entry => add(entry.pr, entry.state, entry.at));
      return out;
    }

    function publish() {
      const shown = [...open.values()].filter(pr => pr.roadmaps.length);
      status = { ...status, open: open.size, shown: shown.length, roadmaps: new Set(shown.flatMap(pr => pr.roadmaps)).size };
      if (snapshotUrl) status = { ...status, limited: hole > 0 || short || doubted > 0 || Date.now() - completeAt > maxAge,
                                  complete: completeAt ? new Date(completeAt) : null };
      onChange(paused ? [] : items(), { ...status, paused });
    }

    // How long until `pages` more search requests fit in the minute's allowance, counting every search this page
    // has sent, whichever kind of look sent it.
    function waitFor(pages) {
      const now = Date.now();
      while (asked.length && asked[0] <= now - 60 * 1000) asked.shift();
      const over = asked.length + pages - BUDGET;
      return over > 0 ? asked[over - 1] + 60 * 1000 - now + 1 : 0;
    }

    async function legacyLook() {
      if (running || paused) return;
      if (document.visibilityState === 'hidden') { schedule(INTERVAL); return; }
      if (Date.now() - lastAttempt < MIN_GAP) { schedule(MIN_GAP - (Date.now() - lastAttempt)); return; }
      // With a snapshot address this look is the fallback, and the snapshot's looks may have searched lately.
      if (snapshotUrl && waitFor(10)) { schedule(waitFor(10)); return; }
      running = true;
      lastAttempt = Date.now();
      const now = Date.now();
      try {
        const current = await search(`repo:${repo} is:pr is:open`);
        const openNow = new Map(current.map(item => [item.number, item]));
        // The first look after a remembered list was shown drops what has gone since without a display;
        // after that, a pull request that leaves the open list flares if it landed and fades if it was closed.
        // With a snapshot address, which gives no time for a pull request that left, one not given open by such a look
        // within RECENT minutes (a tab long hidden, or answers that did not reach it) leaves quietly too.
        const quiet = first && remembered;
        const fades = number => !quiet && (!snapshotUrl || now - (pagedOpen.get(number) || 0) <= RECENT);
        // With a snapshot address, an answer cut short or partial shows gone only what goneFrom says.
        const gone = snapshotUrl ? goneFrom(open, current) : [...open.keys()].filter(number => !openNow.has(number));
        const landed = gone.length && !quiet ? await landedOnMain() : new Set();
        gone.forEach(number => {
          const pr = open.get(number);
          open.delete(number);
          if (fades(number)) leaving.set(number, { pr, state: landed.has(number) ? 'merged' : 'closed', at: now });
          pagedOpen.delete(number);
        });
        openNow.forEach((item, number) => {
          if (!open.has(number)) open.set(number, pull(item, !first && opened(item)));
          else open.set(number, { ...pull(item, open.get(number).fresh) });
        });
        first = false;
        if (snapshotUrl) {
          openNow.forEach((item, number) => pagedOpen.set(number, now));
          if (!current.truncated && !current.partial) { completeAt = now; hole = 0; short = false; }
          else if (!whole) short = true;
        }
        status = { ...status, updated: new Date(now), error: null };
        remember();
        schedule(INTERVAL);
      } catch (error) {
        const reset = error.reset ? error.reset - skew : 0;   // GitHub's time, on the browser's clock (skew is 0 without a snapshot)
        const wait = reset > Date.now() ? reset - Date.now() + 5000 : 3 * INTERVAL;
        const why = error.status === 403 || error.status === 429 ? 'GitHub asked us to wait' : 'GitHub could not be reached';
        status = { ...status, error: remembered && first ? `${rememberedNote}; ${why}` : why };
        schedule(Math.max(wait, MIN_GAP));
      } finally {
        running = false;
      }
      publish();
      setTimeout(() => { prune(); publish(); }, LINGER + 500);
    }

    // The snapshot as a pull request from search would be.
    const fromSnapshot = p => ({ number: p.number, title: p.title, html_url: `https://github.com/${repo}/pull/${p.number}`,
                                 user: { login: p.user }, created_at: p.created, labels: p.labels || [] });

    // The snapshot, or null when it cannot be read, is not this repository's, or is too old to trust. The browser
    // asks with the copy it holds, so an unchanged file comes back "not modified". Its age is judged by the server's
    // clock (the Date header, where the host lets the page read it), not the browser's. An entry that is not a pull
    // request (no positive whole number) is dropped, and the fields of the rest are made the types a star expects.
    const text = value => typeof value === 'string' ? value : '';
    async function readSnapshot() {
      try {
        const response = await fetch(snapshotUrl, { cache: 'no-cache' });
        if (!response.ok) return null;
        const raw = await response.text();
        if (raw.length > SNAPSHOT_BYTES) return null;
        const body = JSON.parse(raw);
        const generated = Date.parse(body && body.generated);
        const header = Date.parse(response.headers.get('Date'));
        if (header) skew = header - Date.now();
        const serverNow = header || Date.now();
        if (!body || body.repo !== repo || !Array.isArray(body.prs) || body.prs.length > SNAPSHOT_MAX || !generated
            || serverNow - generated > maxAge || generated - serverNow > FUTURE) return null;
        const counting = n => Number.isSafeInteger(n) && n > 0;
        const prs = body.prs.filter(p => p && typeof p === 'object' && counting(p.number)).map(p => ({
          number: p.number, title: text(p.title), user: text(p.user), created: text(p.created),
          labels: Array.isArray(p.labels) ? p.labels.filter(label => typeof label === 'string') : [] }));
        const recent = (Array.isArray(body.recent) ? body.recent : []).filter(r => r && typeof r === 'object' && counting(r.number))
          .map(r => ({ number: r.number, state: r.state === 'merged' ? 'merged' : 'closed', closed: Date.parse(r.closed) || 0 }));
        return { generated, prs, recent, age: serverNow - generated };
      } catch (error) {
        return null;
      }
    }

    // A newer snapshot replaces the list: what it lacks has gone (landed or closed as its recent list says), what it
    // adds is new. What search has said since the snapshot was written stands: a pull request opened or updated
    // after it is kept as search saw it, and one search has seen closed since is not brought back.
    // One that would take away more than half of a hundred or more stars at once is more likely a bad file than a
    // mass closing: it is not applied ('doubt'), and the next look reads the file again. The drop is believed when
    // a second, newer file agrees (two files, as the same file read again is no second opinion).
    // The snapshot last applied is applied again over a list that is not whole (one kept from search alone).
    // A pull request that has gone fades only when it went within RECENT minutes of now: by the recent list's time for
    // it, or, without one, when the page heard last (the snapshot before, or search) that long ago at most and that
    // snapshot was written no more than RECENT minutes before this one (the recent list's reach). Otherwise (a tab
    // long hidden, or files long missing or late) it leaves quietly: it may have landed long ago.
    function applySnapshot(snapshot, quiet, now) {
      if (snapshot.generated < applied || snapshot.generated === applied && whole) return false;
      const listed = new Map(snapshot.prs.map(p => [p.number, p]));
      const states = new Map(snapshot.recent.map(r => [r.number, r.state]));
      const noted = new Map(snapshot.recent.map(r => [r.number, r.closed || snapshot.generated]));
      const late = snapshot.generated - applied > RECENT || Math.min(now + skew - applied, now - confirmed) > RECENT;
      const shows = number => noted.has(number) ? now + skew - noted.get(number) <= RECENT : !late;
      const newer = number => (seenAt.get(number) || 0) >= snapshot.generated;
      const going = [...open.keys()].filter(number => !listed.has(number) && open.get(number).created < snapshot.generated && !newer(number));
      if (open.size >= 100 && going.length > open.size / 2) {
        if (!doubted || snapshot.generated <= doubted) { doubted = doubted || snapshot.generated; return 'doubt'; }
      }
      doubted = 0;
      [...open.keys()].forEach(number => {
        const pr = open.get(number);
        if (listed.has(number) || pr.created >= snapshot.generated || newer(number)) return;
        open.delete(number);
        if (!quiet && shows(number)) leaving.set(number, { pr, state: states.get(number) === 'merged' ? 'merged' : 'closed', at: now });
      });
      listed.forEach((p, number) => {
        if ((closedAt.get(number) || 0) >= snapshot.generated || (open.has(number) && newer(number))) return;
        const item = fromSnapshot(p);
        leaving.delete(number);           // reopened while it was fading
        if (!open.has(number)) open.set(number, pull(item, !quiet && opened(item)));
        else open.set(number, pull(item, open.get(number).fresh));
      });
      confirmed = whole ? Math.max(confirmed, snapshot.generated - skew) : snapshot.generated - skew;   // the browser's clock
      applied = snapshot.generated;
      short = false;
      whole = appliedHere = true;
      return true;
    }

    function refusal(response) {
      const reset = Number(response.headers.get('x-ratelimit-reset')) * 1000 || 0;
      return Object.assign(new Error(`GitHub answered ${response.status}`), { status: response.status, reset });
    }

    // The pull requests updated since `since`, open or closed, newest first, up to `pages` hundreds.
    async function changes(pages) {
      const from = new Date(since).toISOString().replace(/\.\d+Z$/, 'Z');
      const query = `repo:${repo} is:pr updated:>=${from}`;
      const items = [];
      let total = 0, partial = false;
      for (let page = 1; page <= pages; page += 1) {
        asked.push(Date.now());
        const response = await fetch(`${SEARCH}?q=${encodeURIComponent(query)}&sort=updated&order=desc&per_page=100&page=${page}`,
                                     { headers: { Accept: 'application/vnd.github+json' } });
        if (!response.ok) throw refusal(response);
        const body = await response.json();
        items.push(...(body.items || []));
        total = body.total_count || 0;
        partial = partial || !!body.incomplete_results;
        if ((body.items || []).length < 100 || items.length >= total) break;
      }
      return { items, complete: items.length >= total && !partial };
    }

    // What search says of a pull request is applied only when it is no older than what the page already holds for
    // it: its `updated_at` must be at or after both the applied snapshot's `generated` time and the `updated_at` of
    // the last search answer applied for it. Search lags (hence the overlap of MARGIN in what is asked for), so an
    // answer from before the snapshot is search not yet having caught up with the file, which already shows the pull
    // request as it was at `generated` or later: listed if open then, absent if closed, so one that is not in the
    // list is held by the snapshot's time too. The generator stamps `generated` before it starts reading, so the
    // file holds every update before that time. No margin is allowed for the two clocks (the workflow's runner, and
    // GitHub's for `updated_at`), both kept to network time: one ahead by a few seconds would pass over a change made
    // in those seconds that the file missed, until the next file; one behind would let a stale answer from those
    // seconds through, until search catches up. A passed-over answer still moves `since` on.
    const heldAt = number => Math.max(applied, seenAt.get(number) || 0);

    async function applyChanges(found, quiet, now, advance) {
      const newest = Math.max(0, ...found.map(item => Date.parse(item.updated_at) || 0));
      found = found.filter(item => (Date.parse(item.updated_at) || 0) >= heldAt(item.number));
      const landing = !quiet && found.some(item => item.state !== 'open' && open.has(item.number)
                                                   && !(item.pull_request && item.pull_request.merged_at));
      const landed = landing ? await landedOnMain() : new Set();
      found.forEach(item => {
        const updated = Date.parse(item.updated_at) || 0;
        const number = item.number;
        seenAt.set(number, Math.max(seenAt.get(number) || 0, updated));
        if (item.state === 'open') {
          closedAt.delete(number);
          leaving.delete(number);
          if (!open.has(number)) open.set(number, pull(item, !quiet && opened(item)));
          else open.set(number, pull(item, open.get(number).fresh));
          return;
        }
        closedAt.set(number, Date.parse(item.closed_at) || now + skew);
        const pr = open.get(number);
        if (!pr) return;
        open.delete(number);
        // One that closed more than RECENT minutes ago (a tab long hidden) leaves quietly: it may have landed long ago.
        if (!quiet && now + skew - (Date.parse(item.closed_at) || updated) <= RECENT) {
          leaving.set(number, { pr, state: (item.pull_request && item.pull_request.merged_at) || landed.has(number) ? 'merged' : 'closed', at: now });
        }
      });
      if (newest && advance) since = Math.max(since, newest - MARGIN);
    }

    // One look with a snapshot address; without one, or while the snapshot cannot be used, the look above.
    async function look() {
      if (!snapshotUrl) return legacyLook();
      if (running || paused) return;
      if (document.visibilityState === 'hidden') { schedule(INTERVAL); return; }
      running = true;
      const now = Date.now();
      let fallBack = false, next = null;
      try {
        if (needSnapshot || now >= snapshotDue) {
          let snapshot = now >= snapshotRetry ? await readSnapshot() : null;
          let newer = false;
          try {
            if (snapshot) newer = applySnapshot(snapshot, first, now);
          } catch (error) {
            snapshot = null;              // whatever it held, it could not be used
          }
          // An older snapshot cannot stand for a list that is not whole, which may lack open pull requests: page instead.
          if (snapshot && !newer && !whole) snapshot = null;
          if (newer === 'doubt') {
            needSnapshot = true;          // read it again next look; meanwhile keep the stars, and search as usual
            if (!whole) fallBack = true;  // or, without a whole list, page
            else if (resync) { since = Math.max(since, applied - MARGIN); catchUp = true; resync = false; }
          } else if (snapshot) {
            since = Math.max(since, applied - MARGIN);   // the snapshot holds what came before
            if (resync) catchUp = true;
            needSnapshot = resync = false;
            completeAt = Math.max(completeAt, now - snapshot.age);
            if (snapshot.generated > hole) hole = 0;
            snapshotDue = now + SNAPSHOT_REFRESH;
            status = { ...status, updated: new Date(confirmed), error: null };
            // A newer snapshot is shown and kept at once, before search is asked for what changed since: that answer
            // may be slow, or refused. It is kept as of its own time (or of a later search answer the list already
            // holds), so a reload while search has not confirmed it says how old it is; a search that answers keeps
            // the list again as of then.
            if (newer) {
              remember(Math.min(confirmed, Date.now()));
              publish();
              setTimeout(() => { prune(); publish(); }, LINGER + 500);
            }
          } else {
            if (now >= snapshotRetry) snapshotRetry = now + SNAPSHOT_RETRY;
            needSnapshot = true;
            // With a whole list search goes on saying what changes, however long the snapshot is missing or late (after
            // a long time hidden, or an answer too long to hold, it catches up from where it was asked from last, and
            // what that catch-up cannot hold is passed over, for a newer snapshot to fill in); without one, the look
            // pages instead. A list from a snapshot is never paged over: paging cannot hold to the snapshot's guards.
            if (whole) {
              if (resync) { since = Math.max(since, applied - MARGIN); catchUp = true; resync = false; }
            } else {
              resync = true;
              fallBack = true;
            }
          }
        }
        const pages = catchUp ? CATCH_UP : 1;
        if (!fallBack && waitFor(pages)) next = waitFor(pages);
        else if (!fallBack) {
          if (Date.now() - lastSearch >= MIN_GAP) {
            lastSearch = Date.now();
            const found = await changes(pages);
            lastSearch = Date.now();      // a catch-up's last page, so the next look is a minute after it
            // More changed than the answer holds: `since` stays, and the snapshot is read again to catch up from,
            // rather than paging further. What a catch-up cannot hold is passed over instead, `since` moving on, and the
            // snapshot read again: a newer one fills it in.
            const passOver = !found.complete && catchUp;
            await applyChanges(found.items, first, now, found.complete || passOver);
            // Passed over: `since` moves to the newest change read (not MARGIN before it, which could hold more than an
            // answer again), and only a snapshot written after that, and never one at or before the snapshot applied,
            // fills in what was passed over.
            if (passOver) {
              const newest = Math.max(0, ...found.items.map(item => Date.parse(item.updated_at) || 0));
              since = Math.max(since, newest);
              hole = Math.max(hole, newest || since, applied);
            }
            if (!found.complete) { needSnapshot = true; if (!passOver) resync = true; }
            catchUp = false;
            confirmed = now;
            status = { ...status, updated: new Date(now), error: null };
            next = INTERVAL;
          } else {
            next = MIN_GAP - (Date.now() - lastSearch);
          }
        }
        if (!fallBack) { first = false; remember(); }
      } catch (error) {
        const reset = error.reset ? error.reset - skew : 0;   // GitHub's time, on the browser's clock
        const wait = reset > Date.now() ? reset - Date.now() + 5000 : 3 * INTERVAL;
        const why = error.status === 403 || error.status === 429 ? 'GitHub asked us to wait' : 'GitHub could not be reached';
        // Once a snapshot is shown the stars are its, not the remembered list's.
        status = { ...status, error: remembered && first && !appliedHere ? `${rememberedNote}; ${why}` : why };
        next = Math.max(wait, MIN_GAP);
      } finally {
        running = false;
      }
      if (fallBack) return legacyLook();
      schedule(next);
      publish();
      setTimeout(() => { prune(); publish(); }, LINGER + 500);
    }

    function prune() {
      const cutoff = Date.now() - LINGER;
      leaving.forEach((entry, number) => { if (entry.at < cutoff) leaving.delete(number); });
      open.forEach(pr => { pr.fresh = false; });
      // A closing matters only against a snapshot written before it, and only one newer than the snapshot applied can
      // be applied: one before that is dropped, on GitHub's clock alone. (Without a snapshot nothing is kept here.)
      closedAt.forEach((at, number) => { if (at < applied) closedAt.delete(number); });
      seenAt.forEach((at, number) => { if (at < applied - MARGIN) seenAt.delete(number); });
      while (asked.length && asked[0] <= Date.now() - 60 * 1000) asked.shift();
    }

    function schedule(delay) {
      clearTimeout(timer);
      if (!paused) timer = setTimeout(look, delay);
    }

    function start() {
      paused = false; started = Date.now();
      remembered = recall();
      if (remembered) publish();
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden') { hiddenAt = Date.now(); return; }
        if (snapshotUrl && hiddenAt && Date.now() - hiddenAt > LONG_HIDE) needSnapshot = resync = true;
        if (document.visibilityState === 'visible' && !paused && !running) look();
      });
      look();
      return api;
    }

    function setPaused(value) {
      paused = !!value;
      if (paused) clearTimeout(timer); else look();
      publish();
    }

    const api = { start, setPaused, status: () => ({ ...status, paused }) };
    return api;
  }

  window.TauLive = Object.freeze({ create, goneFrom, labelKey });
}());
