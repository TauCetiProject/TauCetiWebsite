/* infra.html: data/infra-prs.json (scripts/pr_tracker.py), filtered and grouped in the page. The
   filters live in the URL's fragment, so a view ("everything waiting on X") can be linked. */
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  var TC = window.TC;
  var FILTERS = ["person", "role", "repo", "show", "group"];
  var data = null;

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
  var live = null;   // what the live check found: {id: "merged" | "closed" | "updated"}, or an error
  function ageBox() {
    var s = state(), old = Date.now() - new Date(data.generated_at).getTime(), due = data.refresh_hours * 3600000;
    var infra = data.repos.filter(function (r) { return data.mixed.indexOf(r) < 0; });
    var scope = s.repo ? [s.repo] : null;
    function link(text, href) { return TC.el("a", { href: href, text: text }); }
    var links = [link("everything changed since this snapshot", search(["updated:>" + data.generated_at], scope || infra)),
      link("all open pull requests", search(["is:open"], scope || infra))];
    if (s.person) {
      links.push(link("open, by " + s.person, search(["is:open", "author:" + s.person], scope)),
        link("open, awaiting " + s.person + "’s review", search(["is:open", "review-requested:" + s.person], scope)),
        link("open, involving " + s.person, search(["is:open", "involves:" + s.person], scope)));
    }
    var kids = [TC.el("b", { text: "Snapshot from " + data.generated_at.replace("T", " ").slice(0, 16) + " UTC, " + duration(old) + " old." }),
      document.createTextNode(" The site reads the repositories again about every " + data.refresh_hours + " hours" +
        (old > 1.5 * due ? "; this one is overdue, so the last rebuild may have failed" : "") + "." +
        (data.failed.length ? " Not read this time: " + data.failed.map(function (r) {
          var at = data.collected && data.collected[r];
          return short(r) + (at ? " (its rows are from " + at.replace("T", " ").slice(0, 16) + " UTC)" : " (no rows)");
        }).join(", ") + "." : ""))];
    if (live && live.error) kids.push(document.createTextNode(" GitHub could not be asked what has changed since (" + live.error + ")."));
    else if (live) {
      var n = Object.keys(live.changed).length;
      kids.push(document.createTextNode(" Since then, in the infrastructure repositories: " + (n ? n + " of these pull requests changed (marked below)" : "none of these pull requests changed") +
        (live.opened.length ? ", and " + live.opened.length + " opened or reopened" : "") + (live.more ? "; GitHub listed only the latest 100 changes" : "") + "."));
      if (live.opened.length) kids.push(TC.el("ul", { class: "opened" }, live.opened.map(function (o) { return TC.el("li", null, [link(o.id, o.url), document.createTextNode(" " + o.title + " (" + o.author + (o.reopened ? ", reopened" : "") + ")")]); })));
    }
    var list = TC.el("p", { class: "small" }, [document.createTextNode("Current on GitHub: ")]);
    links.forEach(function (l, i) { if (i) list.append(document.createTextNode(" · ")); list.append(l); });
    var box = TC.$("#infra-age");
    box.className = "callout" + (old > 1.5 * due ? "" : " teal");
    box.replaceChildren(TC.el("p", null, kids), list);
  }

  // One unauthenticated search: what changed in the infrastructure repositories since the snapshot.
  // TauCeti and TauCetiRoadmap are left out: far more than one page of their pull requests changes.
  function liveCheck() {
    var infra = data.repos.filter(function (r) { return data.mixed.indexOf(r) < 0; });
    var q = ["is:pr", "updated:>" + data.generated_at].concat(infra.map(function (r) { return "repo:" + slug(r); })).join(" ");
    return fetch("https://api.github.com/search/issues?per_page=100&sort=updated&q=" + encodeURIComponent(q), { headers: { Accept: "application/vnd.github+json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status === 403 || r.status === 429 ? "its limit for anonymous questions is used up; try again in a minute" : "HTTP " + r.status); return r.json(); })
      .then(function (res) {
        var known = {}, hidden = {}, out = { changed: {}, opened: [], more: res.total_count > res.items.length };
        data.prs.forEach(function (p) { known[p.id] = p; });
        // A hidden pull request is open and deliberately not shown: an update to it is not news.
        (data.hidden || []).forEach(function (h) { hidden[h.id] = true; });
        res.items.forEach(function (it) {
          var full = it.repository_url.split("/repos/")[1], id = (full.indexOf(data.owner + "/") === 0 ? full.slice(data.owner.length + 1) : full) + "#" + it.number;
          if (hidden[id]) return;
          if (known[id]) out.changed[id] = it.state === "open" ? "updated" : it.pull_request && it.pull_request.merged_at ? "merged" : "closed";
          // Open and not on the page: opened since the snapshot, or reopened (every pull request of
          // these repositories is listed, so there is no other way to be missing).
          else if (it.state === "open") out.opened.push({ id: id, url: it.html_url, title: it.title, author: it.user.login, reopened: it.created_at <= data.generated_at });
        });
        live = out;
      }).catch(function (e) { live = { error: e.message || String(e) }; });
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
    if (s.show === "approved") return t.who === "review" && pr.action.do !== "first_review";
    if (s.show === "ready") return pr.ready;
    if (s.show === "conflict") return pr.conflict;
    if (s.show === "failing") return pr.ci.state === "failing" || pr.ci.state === "incomplete";
    if (s.show === "code_only") return !!t.code_only;
    if (s.show === "nodraft") return !pr.draft;
    return true;
  }

  function waitsOn(pr) {
    var t = pr.turn;
    if (t.who === "review") return { merge: "a merge", wait_for_checks: "its checks", further_review: "a further review",
      maintainer_approval: "a maintainer’s approval" }[pr.action.do] || "a first review";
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
    var now = live && live.changed && live.changed[pr.id];
    if (now) pill(now === "updated" ? "warning" : "critical", now === "updated" ? "changed since" : now + " since", "After this snapshot was taken; the row shows the earlier state");
    return out;
  }

  function row(pr) {
    var t = pr.turn;
    var why = t.event && t.event.url ? TC.el("a", { href: t.event.url, text: t.reason, title: t.event.excerpt }) : document.createTextNode(t.reason);
    var title = [TC.el("a", { href: pr.url, text: short(pr.repo) + "#" + pr.number, class: "pr-id" }), document.createTextNode(" " + pr.title)];
    if (pr.note) title.push(TC.el("div", { class: "muted small", text: pr.note }));
    if (pr.stacked_on.length) title.push(TC.el("div", { class: "muted small", text: "Stacked on " + pr.stacked_on.map(function (d) { return short(d); }).join(", ") }));
    return TC.el("tr", null, [
      TC.el("td", null, title),
      TC.el("td", { class: "who", text: pr.author }),
      TC.el("td", { class: "turn-" + t.who }, [TC.el("b", { text: waitsOn(pr) }), TC.el("div", { class: "muted small" }, [why, document.createTextNode(", " + age(t.since))])]),
      TC.el("td", null, [TC.el("div", { class: "pills" }, pills(pr))]),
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
      add("Waiting for a maintainer’s approval", next("maintainer_approval"), "Nothing is failing; the repository merges a change to a human-owned path only on a maintainer’s approval.");
      add("Approved, more review required", next("further_review"), "Approved by someone; GitHub still requires another approval or a code owner’s.");
      add("Approved, waiting for checks", next("wait_for_checks"), "Approved on the current head; the checks are still running, or there are none.");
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

  var shown = [];
  function render() {
    var s = state();
    var prs = data.prs.filter(function (p) { return matches(p, s); });
    shown = sections(prs, s.group);
    ageBox();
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

  // The current view as a Zulip message: Markdown, each pull request a full link.
  function zulip() {
    var s = state(), lines = [];
    var when = data.generated_at.replace("T", " ").slice(0, 16) + " UTC";
    var scope = s.person ? (s.role === "author" ? " by " + s.person : s.role === "waiting" ? " waiting on " + s.person : " involving " + s.person) : "";
    lines.push("**Open infrastructure PRs" + scope + ", as of " + when + "** ([live page](" + location.href + "))", "");
    if (data.failed.length) lines.push("**Incomplete:** " + data.failed.map(function (r) {
      var at = data.collected && data.collected[r];
      return r + " could not be read" + (at ? "; its entries are from " + at.replace("T", " ").slice(0, 16) + " UTC" : " and has no entries");
    }).join(". ") + ".", "");
    shown.forEach(function (sec) {
      lines.push("**" + sec.title + "**");
      sec.prs.forEach(function (pr) {
        var tags = [];
        if (pr.ready) tags.push("ready");
        if (pr.draft) tags.push("draft");
        if (pr.conflict) tags.push("conflict");
        if (pr.ci.state === "failing") tags.push("failing: " + pr.ci.failing.join(", "));
        if (pr.ci.state === "incomplete") tags.push("cancelled or stale: " + pr.ci.incomplete.join(", "));
        lines.push("- [" + pr.id + "](" + pr.url + ")" + (tags.length ? " [" + tags.join("; ") + "]" : "") + " " + pr.title +
          (pr.note ? ". " + pr.note : "") + " — waits on " + waitsOn(pr) + " (" + pr.turn.reason + ", " + age(pr.turn.since) + ")");
      });
      lines.push("");
    });
    return lines.join("\n").trim() + "\n";
  }

  function resolved() {
    var list = data.resolved;
    var merged = list.filter(function (r) { return r.outcome === "merged"; }), closed = list.filter(function (r) { return r.outcome !== "merged"; });
    function item(r) {
      var kids = [TC.el("a", { href: r.url, text: short(r.repo) + "#" + r.number, class: "pr-id" }), document.createTextNode(" " + r.title + " "),
        TC.el("span", { class: "muted small", text: "(" + r.author + ", " + TC.ago(r.at) + ")" })];
      if (r.last_comment) kids.push(TC.el("div", { class: "muted small" }, [TC.el("a", { href: r.last_comment.url, text: r.last_comment.by }), document.createTextNode(": " + r.last_comment.excerpt)]));
      return TC.el("li", null, kids);
    }
    TC.$("#resolved-days").textContent = "last " + data.resolved_days + " days";
    TC.$("#resolved").replaceChildren(
      TC.el("h3", { text: "Closed without merging (" + closed.length + ")" }), TC.el("ul", { class: "resolved" }, closed.map(item)),
      TC.el("h3", { text: "Merged (" + merged.length + ")" }), TC.el("ul", { class: "resolved" }, merged.map(item)));
  }

  TC.local("infra-prs.json").then(function (d) {
    data = d;
    var prs = d.prs, people = {};
    prs.forEach(function (p) { people[p.author] = 1; p.turn.on.forEach(function (w) { people[w] = 1; }); });
    Object.keys(people).sort(function (a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : 1; }).forEach(function (w) { TC.$("#f-person").append(TC.el("option", { value: w, text: w })); });
    d.repos.forEach(function (r) { TC.$("#f-repo").append(TC.el("option", { value: r, text: short(r) })); });
    function count(f) { return prs.filter(f).length; }
    TC.set("open", TC.fmt(prs.length), count(function (p) { return p.draft; }) + " drafts · " + count(function (p) { return p.conflict; }) + " with conflicts");
    TC.set("ready", TC.fmt(count(function (p) { return p.ready; })), count(function (p) { return p.ready && p.turn.approved_by.length && !p.turn.stale_approval.length; }) + " of them approved");
    TC.set("author", TC.fmt(count(function (p) { return p.turn.who === "author" && !p.draft; })), "not counting drafts");
    TC.set("reviewer", TC.fmt(count(function (p) { return p.turn.who === "reviewer"; })), count(function (p) { return p.turn.code_only; }) + " pushed without a reply");
    TC.set("resolved", TC.fmt(d.resolved.length), "in the last " + d.resolved_days + " days");
    readHash();
    render();
    resolved();
    liveCheck().then(render);
    setInterval(ageBox, 60000);
    FILTERS.forEach(function (k) { TC.$("#f-" + k).addEventListener("change", function () { writeHash(); render(); }); });
    window.addEventListener("hashchange", function () { readHash(); render(); });
    TC.$("#copy-zulip").addEventListener("click", function () {
      var b = this, text = zulip();
      navigator.clipboard.writeText(text).then(function () {
        b.textContent = "Copied (" + TC.fmt(text.length) + " characters" + (text.length > 10000 ? ", over Zulip’s 10,000" : "") + ")";
        setTimeout(function () { b.textContent = "Copy for Zulip"; }, 4000);
      });
    });
    window.TCInfra = { zulip: zulip, live: function () { return live; } };
  }).catch(function (e) { TC.fail("#infra", e); TC.fail("#resolved", e); });
});
