/* infra.html: infra-prs.json (scripts/pr_tracker.py), filtered and grouped in the page. The
   filters live in the URL's fragment, so a view ("everything waiting on X") can be linked.

   The snapshot comes from two places. The site's own copy (data/infra-prs.json) is made when the
   site is built, hours apart, and always renders. The copy on the data branch (its address is the
   snapshot's `live`) is rewritten every few minutes without a build, and the page looks for it
   again every five minutes. The two are made by separate runs from separate caches, and a run that
   cannot read a repository carries that repository's rows from its own last read, so a copy is not
   one reading of GitHub but one per repository, each with its own time (`collected`). What a copy
   says has three clocks, and the page takes each part by its own: what GitHub said of a
   repository's pull requests (rows, closed entries, which ones are open), from the copy that read
   that repository last, whichever copy that is and in whatever order the copies come; the
   annotations (hidden, topic group, note, rank), which a run applies whether or not it could read
   the repository, from the newest copy (`generated_at`) that lists the pull request, applied to
   those rows; and the settings (the repositories, which are mixed, how often it is remade, how many
   days of closed ones) and the chores from the newest copy, with nothing shown of a repository it
   no longer lists. What each row shown is stacked on, is behind and has stacked on it is then
   worked out among the rows shown, as a run does, from what the read says before anything was
   hidden (`stacking`). On top of that, the page asks GitHub directly what has changed since, within
   what GitHub allows a browser that is not signed in: one search each time (its own allowance), and
   a few questions about single pull requests out of sixty an hour for the reader's address. When
   that is used up the page says so and shows the snapshot as it is. */
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  var TC = window.TC;
  var FILTERS = ["person", "role", "repo", "show", "group"];
  // What is shown (`data`, made by `compose`): the newest copy's settings (`frame`: repositories,
  // groups, how often it is remade, which copy it is, and its chores), with each repository's rows,
  // closed entries and hidden pull requests from `held`, placed as `placed` says.
  var data = null, frame = null;
  var held = {};   // repository -> {at, received, source, rows: {id: row}, closures: {id: entry}, hidden: {id: entry}, stacking}: its latest read (by `at`, when the run began) among the copies received
  var placed = {}; // id -> {made, hidden, why, group, note, rank, row}: the annotations of the newest copy received (by `made`, its generated_at) that lists the pull request, as a row or hidden
  // The snapshots this page reads (`schema`). 1: a row's stacked_on, behind and dependents name only
  // the rows its copy showed, under that copy's annotations. 2 adds `stacking`: what every open pull
  // request the run read is stacked on and behind, hidden ones too, before anything was left out.
  var SCHEMAS = [1, 2], NONE = { stacked_on: [], behind: [] };
  var stackOf = new WeakMap();   // a row as received -> its `stacking` in its copy (of schema 2)

  function state() {
    var s = {};
    FILTERS.forEach(function (k) { s[k] = TC.$("#f-" + k).value; });
    return s;
  }
  function readHash() {
    new URLSearchParams(location.hash.slice(1)).forEach(function (v, k) {
      var el = TC.$("#f-" + k);
      if (el && Array.prototype.some.call(el.options, function (o) { return o.value === v; })) el.value = v;
    });
  }
  function writeHash() {
    var s = state(), p = new URLSearchParams();
    FILTERS.forEach(function (k) { if (s[k] && TC.$("#f-" + k).options[0].value !== s[k]) p.set(k, s[k]); });
    history.replaceState(null, "", p.toString() ? "#" + p.toString() : location.pathname + location.search);
  }

  function short(repo) { return repo.replace(/^.*\//, "").replace(/^TauCeti(?=.)/, ""); }
  function slug(repo) { return repo.indexOf("/") < 0 ? data.owner + "/" + repo : repo; }

  /* ---------- how old the snapshot is, and where the current state can be read ---------- */
  // GitHub's pull-request search for the repositories on this page, plus `extra` qualifiers.
  function search(extra, repos) {
    var q = ["is:pr"].concat(extra, (repos || data.repos).map(function (r) { return "repo:" + slug(r); })).join(" ");
    return "https://github.com/search?type=pullrequests&s=updated&o=desc&q=" + encodeURIComponent(q);
  }
  function duration(ms) {
    var m = Math.round(ms / 60000);
    return m < 60 ? m + " min" : Math.floor(m / 60) + " h " + (m % 60) + " min";
  }
  // What GitHub has said, kept so that the newest word about each pull request stands whatever
  // happens after it. Every word is an observation of one pull request: its state and GitHub's own
  // update time for it (`updated`). What a copy of the snapshot lists is a word too, read when that
  // copy read its repository (`collectedAt`): a row (open), an entry among the closed ones (that
  // entry's `updated`; an older snapshot's has only the time it closed), and, of one that the read
  // the page holds of its repository does not list, that it was not open then. The words of every
  // copy count, not only of the one whose rows are shown: two runs that overlap cannot tell which of
  // them read a repository last. Of two words the later time wins (`above`). Two changes in one
  // second share a time: then a merge wins, since GitHub never reopens a merged pull request (an
  // "open" at the same second is a copy that lags behind), and otherwise the word read later (`seq`,
  // the page's own order of events): answers in the order their questions were asked, and a copy's
  // word after the questions asked before the page first received that read of its repository if the
  // read began after that second (it then saw the whole second), before every question if not; "not
  // listed" loses to any word from its own second. So a copy that read a repository earlier than the
  // read held, a search that fails, one that leaves a pull request out (it lists the latest 100), an
  // answer that arrives after a later one, or one asked before a newer read came, takes nothing back;
  // and everything the page says of a pull request (its row's mark, the count of changed ones, the
  // opened and reopened ones) is its newest word (`view`).
  var found = {};    // id -> {state: "open" | "merged" | "closed", updated, seq, url, title, author, created}: the newest word of any search
  var details = {};  // id -> {head, state, draft, at, updated, seq, url, title, author, created}: the newest answer about that pull request alone; {error, at, seq} while there is none
  var searched = null;   // the outcome of the latest search about the snapshot shown: {more} or {error}; null before one has finished
  var said = {};     // id -> {state, updated, seq, at, head (a row's), row (that row), url, title, author, created}: the newest word of any copy received
  var reads = {};    // "repository time" -> the number under which the page first received that read of the repository, in whichever copy
  var issued = 0, told = 0;   // questions asked of GitHub and copies with a read new to the page so far (each answer and each read carries its number), and which search `searched` is from
  var rows = {}, closures = {};   // id -> its row; id -> its entry among the closed ones (of the repositories shown, as `held` has them)
  var budget = { remaining: null, reset: 0 };   // GitHub's allowance for this reader's address, as its last answer gave it
  var sourceNote = "";   // why the newest copy is not the data branch's, when it is not: "older" (as last read) or "unread" (the last try failed)
  var DETAILS_EACH = 8, KEEP_BACK = 15;   // single pull requests asked about unprompted each round; questions left for the reader's own clicks

  function clock(ms) { return new Date(ms).toISOString().slice(11, 16) + " UTC"; }
  function when(iso) { return iso.replace("T", " ").slice(0, 16) + " UTC"; }
  // How old the snapshot may get before it is called stale: three refreshes it should have had. Its
  // age is its oldest repository's (one never read has no rows to be stale).
  function due() { return (data.refresh_minutes || data.refresh_hours * 60) * 60000; }
  function tooOld(at) { return Date.now() - new Date(at).getTime() > 3 * due(); }
  function oldest(repos) { return (repos || data.repos).map(readAt).filter(Boolean).reduce(function (a, b) { return a < b ? a : b; }, data.generated_at); }
  function stale() { return tooOld(oldest()); }
  // What GitHub last said of the allowance holds until it starts afresh; after that nothing is known.
  function low(n) { return budget.remaining !== null && Date.now() < budget.reset && budget.remaining <= n; }
  function limited() { return low(0); }

  function ageBox() {
    var s = state(), now = Date.now();
    var infra = data.repos.filter(function (r) { return data.mixed.indexOf(r) < 0; });
    var scope = s.repo ? [s.repo] : null;
    function link(text, href) { return TC.el("a", { href: href, text: text }); }
    var links = [link("everything changed since this snapshot", search(["updated:>" + oldest(scope || infra)], scope || infra)),
      link("all open pull requests", search(["is:open"], scope || infra))];
    if (s.person) {
      links.push(link("open, by " + s.person, search(["is:open", "author:" + s.person], scope)),
        link("open, awaiting " + s.person + "’s review", search(["is:open", "review-requested:" + s.person], scope)),
        link("open, involving " + s.person, search(["is:open", "involves:" + s.person], scope)));
    }
    var every = data.refresh_minutes && data.refresh_minutes < 120 ? data.refresh_minutes + " minutes" : data.refresh_hours + " hours";
    // How old each repository's rows are: one time when they share it; otherwise the range, the older
    // repositories by name (oldest first) and the newest read as "the others".
    var byTime = {};
    data.repos.forEach(function (r) { var at = readAt(r); if (at) (byTime[at] = byTime[at] || []).push(short(r)); });
    var times = Object.keys(byTime).sort();
    function ago(at) { return duration(now - new Date(at).getTime()); }
    var line = times.length < 2 ? "Read from GitHub " + ago(times[0] || data.generated_at) + " ago, at " + when(times[0] || data.generated_at) + "."
      : "Read from GitHub between " + ago(times[0]) + " and " + ago(times[times.length - 1]) + " ago: " + times.map(function (t, i) {
        return (i === times.length - 1 ? "the others" : byTime[t].join(", ")) + " at " + (i && t.slice(0, 10) === times[0].slice(0, 10) ? clock(new Date(t).getTime()) : when(t));
      }).join(", ") + ".";
    // Not read by the newest run: their rows are from an earlier read, this copy's or the other's.
    var behind = data.repos.filter(function (r) { return readAt(r) < data.generated_at; });
    var old = data.repos.filter(function (r) { return readAt(r) && tooOld(readAt(r)); });
    function copy(source) { return source === "live" ? "the frequently refreshed copy" : "the copy made when the site was last built"; }
    var fromLive = data.repos.filter(function (r) { return (holding(r) || {}).source === "live"; }).map(short);
    var note = sourceNote === "unread" ? "the frequently refreshed copy could not be read"
      : sourceNote === "older" ? "the frequently refreshed copy is older" + (fromLive.length ? ", but read " + fromLive.join(", ") + " later" : " still") : "";
    var kids = [TC.el("b", { id: "infra-age-line", text: line }),
      document.createTextNode(" " + (data.source === "live" ? "This is the frequently refreshed copy, rewritten about every " + every
        : "This is the copy made when the site was last built, about every " + every + (note ? " (" + note + ")" : "")) +
        (tooOld(data.generated_at) ? ". It is older than it should be: the refresh has not run, and a row may no longer be true. Check a pull request on GitHub before acting on it"
          : old.length ? ". The rows of " + old.map(short).join(", ") + " are older than they should be: the refresh has not been able to read " + (old.length > 1 ? "them" : "it") +
            ", and a row may no longer be true. Check a pull request on GitHub before acting on it" : "") + "." +
        (behind.length ? " Not read this time: " + behind.map(function (r) {
          var h = holding(r);
          return short(r) + (h ? " (its rows are from " + when(h.at) + (h.source && h.source !== data.source ? ", in " + copy(h.source) : "") + ")" : " (no rows)");
        }).join(", ") + "." : ""))];
    var since = changes(), n = Object.keys(since.changed).length, known = n || since.opened.length;
    if (limited()) kids.push(TC.el("span", { id: "infra-limited", text: " GitHub answers no more questions from your address until " + clock(budget.reset) +
      " (it allows sixty an hour to a browser that is not signed in), so nothing below is checked against it until then." }));
    else if (searched && searched.error) kids.push(document.createTextNode(" GitHub could not be asked what has changed since (" + searched.error + ")" +
      (known ? "; what is marked below is what was known before" : "") + "."));
    if (searched && !searched.error || known) {
      kids.push(document.createTextNode(" Since then, in the infrastructure repositories: " + (n ? n + " of these pull requests changed (marked below)" : "none of these pull requests changed") +
        (since.opened.length ? ", and " + since.opened.length + " opened or reopened" : "") + (searched && searched.more ? "; GitHub listed only the latest 100 changes" : "") + "."));
      if (since.opened.length) kids.push(TC.el("ul", { class: "opened" }, since.opened.map(function (o) { return TC.el("li", null, [link(o.id, o.url), document.createTextNode(" " + o.title + " (" + o.author + (o.reopened ? ", reopened" : "") + ")")]); })));
    }
    var list = TC.el("p", { class: "small" }, [document.createTextNode("Current on GitHub: ")]);
    links.forEach(function (l, i) { if (i) list.append(document.createTextNode(" · ")); list.append(l); });
    var box = TC.$("#infra-age");
    box.className = "callout" + (stale() ? " stale" : " teal");
    box.replaceChildren(TC.el("p", null, kids), list);
    TC.$("#infra").classList.toggle("stale", stale());
  }

  /* ---------- asking GitHub, within its allowance ---------- */
  function github(path) {
    return fetch("https://api.github.com/" + path, { headers: { Accept: "application/vnd.github+json" } }).then(function (r) {
      var left = r.headers.get("x-ratelimit-remaining"), reset = r.headers.get("x-ratelimit-reset");
      // The search has an allowance of its own; only the other questions draw on the sixty an hour.
      if (r.headers.get("x-ratelimit-resource") !== "search" && left !== null && reset) budget = { remaining: Number(left), reset: Number(reset) * 1000 };
      if (r.status === 403 || r.status === 429) {
        if (r.headers.get("x-ratelimit-resource") !== "search") budget = { remaining: 0, reset: reset ? Number(reset) * 1000 : Date.now() + 600000 };
        throw new Error("its limit for anonymous questions is used up; try again " + (reset ? "after " + clock(Number(reset) * 1000) : "in a minute"));
      }
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }
  // GitHub's word on a pull request as it answers a question (a search item, or the pull request itself).
  function word(it, seq) {
    return { state: it.state === "open" ? "open" : (it.pull_request || it).merged_at ? "merged" : "closed", updated: it.updated_at, seq: seq,
      url: it.html_url, title: it.title, author: (it.user || {}).login || "ghost", created: it.created_at };
  }
  // One pull request as it is now: has it new commits, is it still open. One question of the sixty.
  function detail(pr) {
    var seq = ++issued;
    return github("repos/" + slug(pr.repo) + "/pulls/" + pr.number).then(function (now) {
      answered(pr.id, Object.assign(word(now, seq), { head: now.head && now.head.sha, draft: !!now.draft, at: Date.now() }));
    }, function (e) { answered(pr.id, { error: e.message || String(e), at: Date.now(), seq: seq }); });
  }
  // Is word `a` newer than word `b`? The later update time; at the same second a merge, then the
  // one read later; of two copies' words that this does not order, the one whose read began later.
  function above(a, b) {
    if (a.updated !== b.updated) return a.updated > b.updated;
    if ((a.state === "merged") !== (b.state === "merged")) return a.state === "merged";
    return a.seq !== b.seq ? a.seq > b.seq : (a.at || "") > (b.at || "");
  }
  // The snapshots' word on a pull request: the newest of what every copy received said of it (`said`:
  // a row, or an entry among the closed ones), against what the read held of its repository says when
  // that does not list it: that it was not open when read (`state` "absent", as of the read's time,
  // losing to any word from that second; not said of a mixed repository, which lists only some of its
  // pull requests, or of one it hides). Of a repository never read it says nothing.
  function base(id) {
    var repo = repoOf(id), h = holding(repo), w = data.repos.indexOf(repo) >= 0 ? said[id] : null;
    var quiet = h && !h.rows[id] && !h.closures[id] && !h.hidden[id] && data.mixed.indexOf(repo) < 0 ? { state: "absent", updated: h.at, seq: -1 } : null;
    return w && quiet ? (above(quiet, w) ? quiet : w) : w || quiet || null;
  }
  // Keep an answer about one pull request unless something newer is known of it: an earlier answer
  // that arrives after a later one, or one older than the snapshot's word, changes nothing. A question
  // GitHub did not answer leaves the last answer it did give (and is mentioned with it, when it was
  // asked after it), unless a newer read of the repository has outdated that answer.
  function answered(id, d) {
    var had = details[id], b = base(id);
    if (had && !had.error && b && above(b, had)) had = null;
    if (d.error) {
      if (had && !had.error) { if (d.seq > had.seq) had.failed = d; }
      else if (!had || d.seq > had.seq) details[id] = d;
    } else if (!(b && above(b, d)) && !(had && !had.error && above(had, d))) {
      if (had && (had.error || had.failed) && (had.failed || had).seq > d.seq) d.failed = had.failed || had;
      details[id] = d;
    }
  }
  // The newest word on a pull request: the snapshots', the latest answer about it alone, or a search's.
  // A search word that is the same as one that tells the head (an answer, or a copy's row: same time,
  // same state) says less: that one stands.
  function view(id) {
    var best = base(id), d = details[id], f = found[id];
    if (d && !d.error && (!best || above(d, best))) best = d;
    if (f && (!best || above(f, best)) && !(best && best.head && f.updated === best.updated && f.state === best.state)) best = f;
    return best;
  }
  // What a row shows besides itself: the newest word, when that is not the row; and whether it says
  // the pull request changed (closed, new commits, or updated after the row was read).
  function newer(pr) { var v = view(pr.id); return v && v.row !== (pr.asRead || pr) ? v : null; }
  function moved(pr, v) { return !!v && (v.state !== "open" || !!(v.head && pr.head && v.head !== pr.head) || v.updated > (pr.updated || "")); }
  function repoOf(id) { return id.slice(0, id.lastIndexOf("#")); }
  // The read of a repository the page holds, if the repository is shown; and when that read began
  // ("" when no copy has read it).
  function holding(repo) { return data.repos.indexOf(repo) >= 0 && held[repo] || null; }
  function readAt(repo) { var h = holding(repo); return h ? h.at : ""; }
  // When a copy's rows of a repository were read: when its run began, for one it read; for one it
  // could not read, when the run that read the rows it carries began ("" when none has).
  function collectedAt(d, repo) {
    var at = d.collected && d.collected[repo];
    return (d.failed || []).indexOf(repo) < 0 ? at || d.generated_at : at || "";
  }
  // What changed since the snapshot, in the repositories the search covers: {changed: {id: "merged" |
  // "closed" | "updated"}, at: {id: its updated_at}, opened: [...]}. Each from the newest word.
  function changes() {
    var out = { changed: {}, at: {}, opened: [] }, seen = {};
    Object.keys(found).concat(Object.keys(details), Object.keys(said)).forEach(function (id) {
      var repo = repoOf(id);
      // Only the repositories the newest copy lists. A hidden pull request (as the newest annotations
      // of it say, open or not) is deliberately not shown: an update to it is not news.
      if (seen[id] || data.repos.indexOf(repo) < 0 || data.mixed.indexOf(repo) >= 0 || (placed[id] || {}).hidden) return;
      seen[id] = true;
      var v = view(id);
      if (rows[id]) {
        if (moved(rows[id], newer(rows[id]))) { out.changed[id] = v.state === "open" ? "updated" : v.state; out.at[id] = v.updated; }
      }
      // Open, newer than whatever the snapshot says of it (its closed entry, or that it was not open
      // when its repository was read), and not on the page: opened since, or reopened (every pull
      // request of these repositories is listed, open or closed in the last days, so there is no
      // other way to be missing).
      else if (v && v.state === "open")
        out.opened.push({ id: id, url: v.url, title: v.title, author: v.author, reopened: !!closures[id] || v.created < readAt(repoOf(id)), updated: v.updated });
    });
    out.opened.sort(function (a, b) { return a.updated < b.updated ? 1 : a.updated > b.updated ? -1 : 0; });
    return out;
  }
  // Of the pull requests the search says changed, ask about those on screen first, and only a few:
  // the rest keep "changed since", which is true of them.
  function refine() {
    if (!searched || searched.error) return Promise.resolve();
    var s = state(), snap = data;
    var want = data.prs.filter(function (p) { var w = newer(p); return w && w === found[p.id] && w.state === "open" && moved(p, w); })
      .sort(function (a, b) { return matches(b, s) - matches(a, s); }).slice(0, DETAILS_EACH);
    return want.reduce(function (chain, pr) {
      return chain.then(function () { return low(KEEP_BACK) || data !== snap ? null : detail(pr); });
    }, Promise.resolve());
  }

  // One unauthenticated search: what changed in the infrastructure repositories since the oldest read
  // of them the page holds (for one never read, what earlier searches found there is kept instead).
  // TauCeti and TauCetiRoadmap are left out: far more than one page of their pull requests changes.
  function liveCheck() {
    var infra = data.repos.filter(function (r) { return data.mixed.indexOf(r) < 0; }), snap = data, n = ++issued;
    var since = oldest(infra);
    var q = ["is:pr", "updated:>" + since].concat(infra.map(function (r) { return "repo:" + slug(r); })).join(" ");
    // What the page says of the search is the latest one's about the snapshot shown; the words of
    // every search are kept, by the rule above.
    function outcome(o) { if (data === snap && n > told) { told = n; searched = o; } }
    return github("search/issues?per_page=100&sort=updated&q=" + encodeURIComponent(q))
      .then(function (res) {
        res.items.forEach(function (it) {
          var full = it.repository_url.split("/repos/")[1], id = (full.indexOf(data.owner + "/") === 0 ? full.slice(data.owner.length + 1) : full) + "#" + it.number;
          var w = word(it, n);
          if (!found[id] || above(w, found[id])) found[id] = w;
        });
        outcome({ more: res.total_count > res.items.length });
      }, function (e) { outcome({ error: e.message || String(e) }); });
  }
  function days(iso) { return (Date.now() - new Date(iso).getTime()) / 86400000; }
  function age(iso) {
    var d = days(iso);
    return d < 1 ? Math.max(1, Math.round(d * 24)) + " h" : Math.round(d) + " d";
  }

  function matches(pr, s) {
    var t = pr.turn;
    if (s.repo && pr.repo !== s.repo) return false;
    if (s.person) {
      var awaited = t.on.indexOf(s.person) >= 0, wrote = pr.author === s.person;
      if (s.role === "waiting" ? !awaited : s.role === "author" ? !wrote : !(awaited || wrote)) return false;
    }
    if (s.show === "unreviewed") return t.who === "review" && pr.action.do === "first_review";
    if (s.show === "approved") return t.who === "review" && t.approved_by.length > 0;
    if (s.show === "ready") return pr.ready;
    if (s.show === "conflict") return pr.conflict;
    if (s.show === "failing") return pr.ci.state === "failing" || pr.ci.state === "incomplete";
    if (s.show === "threads") return (pr.threads || {}).unanswered > 0;
    if (s.show === "behind") return (pr.behind || []).length > 0;
    if (s.show === "code_only") return !!t.code_only;
    if (s.show === "nodraft") return !pr.draft;
    return true;
  }

  function waitsOn(pr) {
    var t = pr.turn;
    if (t.who === "review") return { merge: "a merge", wait_for_checks: "its checks", further_review: "a further review", approve_run: "a maintainer to let its checks run",
      maintainer_approval: "a maintainer’s approval", approve: "an approval" }[pr.action.do] || "a first review";
    return t.on.join(", ") || "a reviewer";
  }

  function pills(pr) {
    var out = [];
    function pill(cls, text, title) { out.push(TC.el("span", { class: "status-pill " + cls, text: text, title: title || null })); }
    if (pr.ready) pill("good", "ready");
    if (pr.draft) pill("", "draft");
    if (pr.conflict) pill("critical", "conflict");
    if (pr.ci.state === "failing") pill("critical", "checks", "Failing: " + pr.ci.failing.join(", "));
    if (pr.ci.state === "incomplete") pill("warning", "checks incomplete", "Cancelled or stale: " + pr.ci.incomplete.join(", "));
    if (pr.ci.state === "running") pill("", "checks running");
    if (pr.turn.changes_requested_by.length) pill("warning", "changes requested", "By " + pr.turn.changes_requested_by.join(", "));
    if (pr.turn.stale_approval.length) pill("warning", "approval stale", "Approved by " + pr.turn.stale_approval.join(", ") + " before the last push");
    else if (pr.turn.approved_by.length) pill("good", "approved", "By " + pr.turn.approved_by.join(", "));
    if (pr.turn.code_only) pill("warning", "pushed, no reply");
    var clean = pr.turn.no_findings || [];
    if (clean.length) pill("", clean.every(function (c) { return c.ai; }) ? "AI review: no findings" : "reviewed: no findings",
      "Since the last push, by " + clean.map(function (c) { return c.by + (c.ai ? " (AI review from the author’s account)" : ""); }).join(", ") + ". Not an approval.");
    if (pr.ci.state === "awaiting_approval") pill("warning", "checks not run", "From a fork: a maintainer has to let its workflows run (" + (pr.ci.unapproved || []).join(", ") + ")");
    var also = pr.ci.also_failing || {};
    if (Object.keys(also).length) pill("", "also red elsewhere", Object.keys(also).map(function (n) {
      return n + " is failing on " + also[n] + " other open pull request" + (also[n] > 1 ? "s" : "") + " of this repository right now"; }).join("; ") + ". That is seldom each one’s fault; nothing here can tell.");
    var th = pr.threads || {};
    if (th.unanswered) pill("warning", th.unanswered + " thread" + (th.unanswered > 1 ? "s" : "") + " unanswered", "Review threads whose last word is a reviewer’s, on unchanged lines, with no push since." + threadsNote(th));
    else if (th.open) pill("", th.open + " thread" + (th.open > 1 ? "s" : "") + " unresolved", (th.unanswered === 0 ? "None waits for the author." : "") + threadsNote(th));
    if ((pr.behind || []).length) pill("warning", "behind its base", pr.behind.map(short).join(", ") + " has commits this one does not contain: it needs them merged in");
    if (pr.force_pushed && pr.force_pushed.after_review) pill("", "force-pushed", "By " + pr.force_pushed.by + " at " + pr.force_pushed.at.replace("T", " ").slice(0, 16) + " UTC, after a review: the commits that review saw may be gone");
    var v = newer(pr), d = details[pr.id];
    if (v && v === d) {
      var when = "Asked of GitHub at " + clock(d.at) + (d.failed ? " (asked again at " + clock(d.failed.at) + ", it did not answer: " + d.failed.error + ")" : "") + "; the row shows the snapshot’s state";
      if (d.state !== "open") pill("critical", d.state + " since", when);
      else if (d.head && pr.head && d.head !== pr.head) pill("warning", "new commits since", when);
      else if (d.updated > (pr.updated || "")) pill("warning", "changed since", "No new commits: a comment, a review, a label or an edit. " + when);
      else pill("good", "unchanged", when);
    } else if (moved(pr, v)) pill(v.state === "open" ? "warning" : "critical", v.state !== "open" ? v.state + " since" : v.head && pr.head && v.head !== pr.head ? "new commits since" : "changed since",
      "After this snapshot was taken; the row shows the earlier state");
    else if (d && d.error) pill("", "not checked", "GitHub could not be asked (" + d.error + ")");
    return out;
  }

  function threadsNote(th) {
    var parts = [];
    if (th.replied) parts.push(th.replied + " where the author has the last word");
    if (th.pushed_since) parts.push(th.pushed_since + " the author pushed after without replying");
    if (th.outdated) parts.push(th.outdated + " on lines that have changed since");
    return parts.length ? " Unresolved besides: " + parts.join(", ") + "." : "";
  }

  // "Check now": one question to GitHub about this pull request, when the reader wants to be sure.
  function checker(pr) {
    var b = TC.el("button", { type: "button", class: "check-now", text: "check now", title: "Ask GitHub whether this pull request has changed since the snapshot" });
    b.addEventListener("click", function () {
      b.disabled = true; b.textContent = "asking…";
      (limited() ? Promise.resolve(answered(pr.id, { error: "its limit is used up until " + clock(budget.reset), at: Date.now(), seq: ++issued })) : detail(pr)).then(render);
    });
    return b;
  }

  function row(pr) {
    var t = pr.turn;
    var why = t.event && t.event.url ? TC.el("a", { href: t.event.url, text: t.reason, title: t.event.excerpt }) : document.createTextNode(t.reason);
    var title = [TC.el("a", { href: pr.url, text: short(pr.repo) + "#" + pr.number, class: "pr-id" }), document.createTextNode(" " + pr.title)];
    if (pr.note) title.push(TC.el("div", { class: "muted small", text: pr.note }));
    if (pr.stacked_on.length) title.push(TC.el("div", { class: "muted small", text: "Stacked on " + pr.stacked_on.map(function (d) { return short(d); }).join(", ") }));
    if ((pr.dependents || []).length) title.push(TC.el("div", { class: "muted small", text: "Stacked on it: " + pr.dependents.map(function (d) { return short(d); }).join(", ") }));
    return TC.el("tr", { class: moved(pr, newer(pr)) ? "moved" : null }, [
      TC.el("td", null, title),
      TC.el("td", { class: "who", text: pr.author }),
      TC.el("td", { class: "turn-" + t.who }, [TC.el("b", { text: waitsOn(pr) }), TC.el("div", { class: "muted small" }, [why, document.createTextNode(", " + age(t.since))])]),
      TC.el("td", null, [TC.el("div", { class: "pills" }, pills(pr).concat([checker(pr)]))]),
    ]);
  }

  function table(prs) {
    return TC.el("div", { class: "table-wrap" }, [TC.el("table", { class: "data infra" }, [
      TC.el("thead", null, [TC.el("tr", null, ["Pull request", "Author", "Waits on", "State"].map(function (h) { return TC.el("th", { text: h }); }))]),
      TC.el("tbody", null, prs.map(row)),
    ])]);
  }

  // Within a group: the annotated order first, then what its author must act on, oldest wait first.
  var TURN_ORDER = { author: 0, reviewer: 1, review: 2 };
  function order(a, b) {
    var ra = a.rank == null ? 1e9 : a.rank, rb = b.rank == null ? 1e9 : b.rank;
    return ra - rb || (b.ready - a.ready) || TURN_ORDER[a.turn.who] - TURN_ORDER[b.turn.who] || (a.turn.since < b.turn.since ? -1 : 1);
  }

  function sections(prs, by) {
    var out = [];
    function add(title, list, sub) { if (list.length) out.push({ title: title, sub: sub, prs: list.slice().sort(order) }); }
    if (by === "turn") {
      add("Waiting on a reviewer", prs.filter(function (p) { return p.turn.who === "reviewer"; }), "The author pushed or replied after a reviewer asked for something.");
      function next(what) { return prs.filter(function (p) { return p.turn.who === "review" && p.action.do === what; }); }
      add("Approved and ready, waiting for a merge", next("merge"));
      add("Waiting for a first review", next("first_review"));
      add("Reviewed without findings, not approved", next("approve"), "Someone other than the author reviewed the head and found nothing; nobody has approved it.");
      add("Waiting for a maintainer’s approval", next("maintainer_approval"), "Nothing is failing; the repository merges a change to a human-owned path only on a maintainer’s approval.");
      add("Approved, more review required", next("further_review"), "Approved by someone; GitHub still requires another approval or a code owner’s.");
      add("Approved, waiting for checks", next("wait_for_checks"), "Approved on the current head; the checks are still running, or there are none.");
      add("Approved, checks not allowed to run yet", next("approve_run"), "From a fork: its workflows run only once a maintainer lets them.");
      add("Waiting on their author", prs.filter(function (p) { return p.turn.who === "author" && !p.draft; }));
      add("Drafts", prs.filter(function (p) { return p.draft && p.turn.who === "author"; }));
    } else if (by === "repo") {
      data.repos.forEach(function (r) { add(r, prs.filter(function (p) { return p.repo === r; })); });
    } else {
      data.groups.forEach(function (g, i) { add((i + 1) + ". " + g.title, prs.filter(function (p) { return p.group === g.id; }), g.scope); });
      var known = data.groups.map(function (g) { return g.id; });
      add("Not yet placed", prs.filter(function (p) { return known.indexOf(p.group) < 0; }), "No topic has been given to these in tracker/annotations.json.");
    }
    return out;
  }

  function render() {
    var s = state();
    var prs = data.prs.filter(function (p) { return matches(p, s); });
    var shown = sections(prs, s.group);
    ageBox();
    tiles();
    resolved();
    var root = TC.$("#infra");
    if (!prs.length) { root.replaceChildren(TC.el("p", { class: "muted", text: "No open pull request matches." })); return; }
    root.replaceChildren.apply(root, shown.map(function (sec) {
      return TC.el("div", { class: "panel" }, [
        TC.el("h3", { text: sec.title + " (" + sec.prs.length + ")" }),
        sec.sub ? TC.el("p", { class: "sub", text: sec.sub }) : null,
        table(sec.prs),
      ]);
    }));
  }

  /* ---------- chores: what falls due when something lands, and the pins between repositories ---------- */
  function chores() {
    var work = data.chores || {}, declared = work.declared, pinned = work.pins || [], root = TC.$("#chores");
    if (!root) return;
    // A snapshot made before chores were tracked says nothing about them, which is not "nothing is due".
    if (!data.chores) { root.replaceChildren(TC.el("p", { class: "muted", text: "This snapshot was made before chores were tracked: it says nothing about them." })); return; }
    function named(id) { return short(id.split("#")[0]) + "#" + id.split("#")[1]; }
    function prLink(a) { return a.url ? TC.el("a", { href: a.url, text: named(a.id) }) : document.createTextNode(a.id); }
    // A pull request GitHub could not be asked about this time shows what it said when last asked.
    function stateOf(a) { return a.last_read ? a.state + " when last read, " + age(a.last_read) + " ago" : a.state; }
    function chore(c) {
      var kids = [TC.el("span", { class: "status-pill " + ({ due: "warning", check: "critical", blocked: "" }[c.state] || ""), text: c.state === "check" ? "look" : c.state }),
        document.createTextNode(" " + c.text + (c.owner ? " (" + c.owner + ")" : ""))];
      if (c.after.length) {
        var line = TC.el("div", { class: "muted small" }, [document.createTextNode(c.state === "due" ? "After " : "Waits for ")]);
        c.after.forEach(function (a, i) { if (i) line.append(document.createTextNode(", ")); line.append(prLink(a), document.createTextNode(" (" + stateOf(a) + ")")); });
        if (c.since) line.append(document.createTextNode("; due for " + age(c.since)));
        kids.push(line);
      }
      return TC.el("li", null, kids);
    }
    function pin(p) {
      var where = p.places.map(function (x) { return short(x.repo) + "/" + x.path.replace(/^.*\//, "") + (x.values.length ? "" : " (the rule matches nothing)"); });
      var held = {}; p.places.forEach(function (x) { x.values.forEach(function (v) { held[v.slice(0, 10)] = 1; }); });
      // `unread`: the rule needs mending, or (with `last_read` null) GitHub could not be asked and never has been.
      var says = { due: "behind", differs: "places disagree", unread: "last_read" in p ? "could not be read" : "rule needs mending", behind: "behind, not yet due", current: "up to date" }[p.state];
      var detail = p.head ? "Pinned at " + Object.keys(held).join(" and ") + (p.pinned_at ? " (" + TC.day(p.pinned_at) + ")" : "") + "; " + short(p.pinned) + " " + p.branch + " is at " + p.head.slice(0, 10) +
        (p.commits ? ", " + TC.fmt(p.commits) + " commits later" : "") + ". In " + where.filter(function (w, i) { return where.indexOf(w) === i; }).join(", ") + "." : "In " + where.join(", ") + ".";
      return TC.el("li", null, [TC.el("span", { class: "status-pill " + ({ due: "warning", differs: "critical", unread: "critical", current: "good" }[p.state] || ""), text: says }),
        document.createTextNode(" " + p.name), TC.el("div", { class: "muted small", text: (p.last_read ? "GitHub could not be asked on the last read; this is as read " + age(p.last_read) + " ago. " : "") + detail + (p.why ? " " + p.why : "") })]);
    }
    function list(title, items, make, empty) {
      return [TC.el("h3", { text: title + " (" + items.length + ")" }), items.length ? TC.el("ul", { class: "resolved chores" }, items.map(make)) : TC.el("p", { class: "muted small", text: empty })];
    }
    function of(states) { return (declared || []).filter(function (c) { return states.indexOf(c.state) >= 0; }); }
    function pins(states) { return pinned.filter(function (p) { return states.indexOf(p.state) >= 0; }); }
    // What the chores could not read this time: the page says so here, as the files do, and not only at the top.
    // The chores and pins are the newest copy's, worked out from its own reads: of a repository it could
    // not read, from its run's last read of it, which can be older than the read the table above holds.
    var gaps = (data.failed || []).map(function (r) {
      var at = data.collected && data.collected[r];
      return "the pull requests of " + short(r) + (at ? " (rows as read " + age(at) + " ago" + (readAt(r) > at ? "; the table above has a later read" : "") + ")" : " (never read)");
    }).concat((work.unread || []).filter(function (u) { return u.kind !== "chores"; }).map(function (u) {
      var when = u.last_read ? " (as last read, " + age(u.last_read) + " ago)" : " (never read)";
      if (u.kind === "pin") return "the pin " + ((pinned.filter(function (p) { return p.id === u.id; })[0] || {}).name || u.id) + when;
      return u.kind === "owner" ? "how GitHub spells " + u.id + (u.last_read ? when : " (never answered: as declared)") : named(u.id) + when;
    }));
    var kids = [];
    if (gaps.length) kids.push(TC.el("p", { class: "callout stale", id: "chores-incomplete", text: "Incomplete: GitHub could not be asked about " + gaps.join(", ") +
      " this time, and what is shown is what it said when last asked. A chore may have fallen due, or a pin moved, since." }));
    // Chores that could not be worked out are not "nothing declared": no list is shown for them.
    if (declared === null) kids.push(TC.el("p", { class: "callout stale", text: "The declared chores could not be worked out this time." }));
    else kids = kids.concat(list("Due now", of(["due", "check"]), chore, "Nothing declared is due."),
      list("Waiting for a pull request to merge", of(["blocked"]), chore, "Nothing."));
    kids = kids.concat(list("Pins to move", pins(["due", "differs", "unread"]), pin, "No pin is due."),
      list("Other pins", pins(["behind", "current"]), pin, "None."));
    root.replaceChildren.apply(root, kids);
  }

  // The tiles: the open rows the newest word still says are open (one it says merged or closed since
  // stays listed, marked, and is counted apart), and the closed entries as `resolved` heads them.
  function tiles() {
    var prs = data.prs.filter(function (p) { var v = newer(p); return !v || v.state === "open"; }), gone = data.prs.length - prs.length;
    function count(f) { return prs.filter(f).length; }
    TC.set("open", TC.fmt(prs.length), count(function (p) { return p.draft; }) + " drafts · " + count(function (p) { return p.conflict; }) + " with conflicts" +
      (gone ? " · not counting " + gone + " merged or closed since (marked below)" : ""));
    TC.set("ready", TC.fmt(count(function (p) { return p.ready; })), count(function (p) { return p.ready && p.turn.approved_by.length && !p.turn.stale_approval.length; }) + " of them approved");
    TC.set("author", TC.fmt(count(function (p) { return p.turn.who === "author" && !p.draft; })), "not counting drafts");
    TC.set("reviewer", TC.fmt(count(function (p) { return p.turn.who === "reviewer"; })), count(function (p) { return p.turn.code_only; }) + " pushed without a reply");
  }

  // The closed entries of the reads held, each under what the newest word says of it now (`view`):
  // merged, closed, or reopened since. An entry read before a newer word keeps what it says (when it
  // closed, the last thing said) and is marked with the newer state.
  function resolved() {
    var by = { closed: [], merged: [], open: [] };
    function item(r) {
      var v = view(r.id), was = r.outcome === "merged" ? "merged" : "closed", now = v && by[v.state] ? v.state : was;
      var kids = [TC.el("a", { href: r.url, text: short(r.repo) + "#" + r.number, class: "pr-id" }), document.createTextNode(" " + r.title + " "),
        TC.el("span", { class: "muted small", text: "(" + r.author + ", " + (now !== was ? was + " " : "") + TC.ago(r.at) + ")" })];
      if (now !== was) kids.push(document.createTextNode(" "), TC.el("span", { class: "status-pill " + (now === "open" ? "warning" : "critical"),
        text: (now === "open" ? "reopened" : now === "merged" ? "reopened and merged" : now) + " since", title: "GitHub said so of it at " + when(v.updated) + ", after this entry was read" }));
      if (r.last_comment) kids.push(TC.el("div", { class: "muted small" }, [TC.el("a", { href: r.last_comment.url, text: r.last_comment.by }), document.createTextNode(": " + r.last_comment.excerpt)]));
      by[now].push(TC.el("li", null, kids));
    }
    data.resolved.forEach(item);
    TC.$("#resolved-days").textContent = "last " + data.resolved_days + " days";
    TC.set("resolved", TC.fmt(by.closed.length + by.merged.length), "in the last " + data.resolved_days + " days");
    var parts = [TC.el("h3", { text: "Closed without merging (" + by.closed.length + ")" }), TC.el("ul", { class: "resolved" }, by.closed),
      TC.el("h3", { text: "Merged (" + by.merged.length + ")" }), TC.el("ul", { class: "resolved" }, by.merged)];
    if (by.open.length) parts.push(TC.el("h3", { text: "Reopened since (" + by.open.length + ")" }), TC.el("ul", { class: "resolved" }, by.open));
    TC.$("#resolved").replaceChildren.apply(TC.$("#resolved"), parts);
  }

  // Take what a copy has that the page does not: its words on every pull request it lists, by the
  // rule above; a repository's rows, closed entries and hidden pull requests, whole, when the copy
  // read it later than the read held (`collectedAt`; one read as late or earlier changes nothing of
  // it); the annotations it applied to each pull request it lists, when no copy made later lists that
  // one; its settings (and chores) when it was made later than the newest copy so far; and what the
  // pull requests of a read are stacked on (`stacking`), with the read, or for the read held when that
  // came in a copy of schema 1 and this one carries it. A read the page has had before, in this copy or
  // another (a run that could not read a repository carries its last read of it), keeps the number it
  // first came under. Says whether anything changed.
  function take(d) {
    var n = 0, changed = false, fresh = [], replaced = false, restacked = false, stacking = d.schema >= 2 ? d.stacking || {} : null;
    (d.repos || []).forEach(function (r) {
      var at = collectedAt(d, r), k = r + " " + at;
      if (!at) return;
      if (!reads[k]) reads[k] = n = n || ++issued;
      if (!held[r] || at > held[r].at) fresh.push(r);
      // The read held, from a copy of schema 1, carried by one that says what it is stacked on.
      else if (stacking && at === held[r].at && !held[r].stacking) { held[r].stacking = stacking; restacked = true; }
    });
    function offer(x, w) {
      var at = collectedAt(d, x.repo);
      if (!at || (d.repos || []).indexOf(x.repo) < 0) return;
      w.seq = at > w.updated ? reads[x.repo + " " + at] : 0; w.at = at;
      if (!said[x.id] || above(w, said[x.id])) { said[x.id] = w; changed = true; }
    }
    // The annotations of the newest copy that lists a pull request: as a row (shown, with its group,
    // note and rank) or among the hidden. Of two copies made at the same time, the first received.
    function place(x, a) {
      var had = placed[x.id];
      if ((d.repos || []).indexOf(x.repo) < 0 || had && had.made >= d.generated_at) return;
      placed[x.id] = Object.assign({ made: d.generated_at }, a); replaced = true;
    }
    d.prs.forEach(function (p) {
      if (stacking) stackOf.set(p, stacking[p.id] || NONE);
      offer(p, { state: "open", updated: p.updated || "", head: p.head, row: p, url: p.url, title: p.title, author: p.author, created: p.created });
      place(p, { hidden: false, group: p.group, note: p.note, rank: p.rank, row: p });
    });
    (d.resolved || []).forEach(function (c) { offer(c, { state: c.outcome === "merged" ? "merged" : "closed", updated: c.updated || c.at || "", url: c.url, title: c.title, author: c.author }); });
    (d.hidden || []).forEach(function (x) { place(x, { hidden: true, why: x.why }); });
    fresh.forEach(function (r) {
      var at = collectedAt(d, r), h = held[r] = { at: at, received: reads[r + " " + at], source: d.source, rows: {}, closures: {}, hidden: {}, stacking: stacking };
      d.prs.forEach(function (p) { if (p.repo === r) h.rows[p.id] = p; });
      (d.resolved || []).forEach(function (c) { if (c.repo === r) h.closures[c.id] = c; });
      (d.hidden || []).forEach(function (x) { if (x.repo === r) h.hidden[x.id] = x; });
      // A question GitHub did not answer was about the rows before.
      Object.keys(details).forEach(function (id) { if (details[id].error && repoOf(id) === r) delete details[id]; });
    });
    var framed = !frame || d.generated_at > frame.generated_at;
    if (!fresh.length && !framed && !replaced && !restacked) return changed;
    if (framed) frame = d;
    compose();
    // How the last search went was about what was shown before.
    searched = null;
    return true;
  }
  // What is shown, from what the page holds: the newest copy's settings; of each repository it lists,
  // the pull requests the read held has open (rows and hidden ones), each hidden, or shown with its
  // group, note and rank, as `placed` says (a hidden one's row comes from the copies' newest word, or
  // the copy that placed it, since a copy that hides one does not give its row); the read's closed
  // entries of the newest copy's last days; and, as a run does, what each row is stacked on and behind,
  // and what is stacked on it, among the rows shown. Those come from what the read held says before
  // anything was hidden (`stacking`), never from a row's own lists, which name only the rows its copy
  // showed: a pull request that copy hid and the newest annotations show would be missing from them.
  // A read held from a copy of schema 1 has nothing else: its rows' lists (cut to what is shown now)
  // are all it says, and a row from another copy says what that copy says.
  function compose() {
    var prs = [], hidden = [], shut = [], shown = {}, stack = {}, on = {};
    var cutoff = frame.resolved_days ? new Date(Date.parse(frame.generated_at) - frame.resolved_days * 86400000).toISOString().replace(/\.\d+Z$/, "Z") : "";
    frame.repos.forEach(function (r) {
      var h = held[r];
      if (!h) return;
      Object.keys(h.rows).concat(Object.keys(h.hidden)).forEach(function (id) {
        var fact = h.rows[id] || h.hidden[id], a = placed[id] || { hidden: !h.rows[id], why: fact.why, group: fact.group, note: fact.note, rank: fact.rank };
        if (a.hidden) { hidden.push({ id: id, repo: r, number: fact.number, title: fact.title, url: fact.url, author: fact.author, why: a.why }); return; }
        var own = h.rows[id] || (said[id] || {}).row || a.row;
        if (!own) return;
        prs.push(Object.assign({}, own, { group: a.group, note: a.note, rank: a.rank, asRead: own }));
        shown[id] = true;
        stack[id] = h.stacking ? h.stacking[id] || NONE : stackOf.get(own) || { stacked_on: own.stacked_on || [], behind: own.behind || [] };
      });
      Object.keys(h.closures).forEach(function (id) { if (!(h.closures[id].at < cutoff)) shut.push(h.closures[id]); });
    });
    function among(x) { return shown[x]; }
    prs.forEach(function (p) {
      p.stacked_on = stack[p.id].stacked_on.filter(among);
      p.behind = stack[p.id].behind.filter(among);
      p.stacked_on.forEach(function (x) { (on[x] = on[x] || []).push(p.id); });
    });
    prs.forEach(function (p) { p.dependents = (on[p.id] || []).sort(); });
    data = Object.assign({}, frame, {
      prs: prs.sort(function (a, b) { return a.repo < b.repo ? -1 : a.repo > b.repo ? 1 : b.number - a.number; }),
      resolved: shut.sort(function (a, b) { return a.at < b.at ? 1 : a.at > b.at ? -1 : 0; }),
      hidden: hidden.sort(function (a, b) { return a.id < b.id ? -1 : a.id > b.id ? 1 : 0; }),
    });
    rows = {}; closures = {};
    data.prs.forEach(function (p) { rows[p.id] = p; });
    data.resolved.forEach(function (c) { closures[c.id] = c; });
  }

  // Show a copy: the first one, or what a later one has that is newer.
  var wired = false;
  function use(d) { return take(d) && show(); }
  function show() {
    var prs = data.prs, people = {}, chosen = wired ? state() : null;
    prs.forEach(function (p) { people[p.author] = 1; p.turn.on.forEach(function (w) { people[w] = 1; }); });
    function options(sel, first, values, text) {
      sel.replaceChildren.apply(sel, [sel.options[0]].concat(values.map(function (v) { return TC.el("option", { value: v, text: text ? text(v) : v }); })));
    }
    options(TC.$("#f-person"), null, Object.keys(people).sort(function (a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : 1; }));
    options(TC.$("#f-repo"), null, data.repos, short);
    // The same filters as before the newer copy came, where they still exist; then the URL's, which
    // can name a person or a repository that only the newer copy has.
    if (chosen) FILTERS.forEach(function (k) { var el = TC.$("#f-" + k); if (Array.prototype.some.call(el.options, function (o) { return o.value === chosen[k]; })) el.value = chosen[k]; });
    readHash();
    render();
    chores();
    wired = true;
    return true;
  }
  // What has changed since the snapshot shown, as far as GitHub will say.
  function ask() { return limited() ? Promise.resolve(ageBox()) : liveCheck().then(render).then(refine).then(render); }

  // The data branch's copy, if it can be read in a few seconds: what it read later than the page holds.
  function fresher() {
    if (!data.live) return Promise.resolve(false);
    var stop = new AbortController(), timer = setTimeout(function () { stop.abort(); }, 8000);
    return fetch(data.live + "infra-prs.json", { cache: "no-cache", signal: stop.signal })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (d) {
        clearTimeout(timer);
        if (SCHEMAS.indexOf(d.schema) < 0 || !Array.isArray(d.prs) || !d.generated_at) throw new Error("not a snapshot this page can read");
        d.live = d.live || data.live;
        // Whatever it read later than the page holds, repository by repository.
        var took = take(d);
        sourceNote = data.source === "live" ? "" : "older";
        return took && show();
      }).catch(function (e) {
        clearTimeout(timer);
        if (data.source !== "live") sourceNote = "unread";
        ageBox();
        return false;
      });
  }
  var looked = Date.now(), round = null;
  function again() {
    if (round) return round;   // one round at a time: two would ask GitHub the same questions twice
    looked = Date.now();
    round = fresher().then(ask).then(function () { round = null; }, function () { round = null; });
    return round;
  }

  TC.local("infra-prs.json").then(function (d) {
    use(d);
    FILTERS.forEach(function (k) { TC.$("#f-" + k).addEventListener("change", function () { writeHash(); render(); }); });
    window.addEventListener("hashchange", function () { readHash(); render(); });
    window.TCInfra = { live: function () { return searched && Object.assign({}, searched, changes()); }, details: function () { return details; }, data: function () { return data; },
      held: function () { return held; }, view: view,
      budget: function () { return budget; }, again: again };
    setInterval(ageBox, 60000);
    // Every five minutes while the page is looked at, and when it is looked at again after longer.
    setInterval(function () { if (!document.hidden) again(); }, 300000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden && Date.now() - looked > 300000) again(); });
    // The site's copy is on screen; GitHub is asked only about the copy that stays.
    return fresher().then(ask);
  }).catch(function (e) { TC.fail("#infra", e); TC.fail("#resolved", e); });
});
