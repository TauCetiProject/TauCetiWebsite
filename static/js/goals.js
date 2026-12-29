/* goals.html and goal.html?id=NAME, from the files scripts/goals.py writes. The states, the counts and
   which sections are ready are that script's; nothing here works one out. */
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  var TC = window.TC, el = TC.el;
  var REPO = "https://github.com/TauCetiProject/TauCetiRoadmap/";
  // A section's group: its label, and the board colour it is drawn in.
  var GROUPS = [["done", "done", "done"], ["progress", "in progress", "partial"], ["held", "held", "held"],
                ["open", "open", "untouched"], ["unrecorded", "not recorded", "unassessed"]];
  var GROUP = {};
  GROUPS.forEach(function (g) { GROUP[g[0]] = { label: g[1], css: g[2] }; });
  var READY_SHOWN = 12, NEEDS_SHOWN = 6, OPEN_AT_MOST = 60;

  function text(s) { return document.createTextNode(s); }
  function plural(n, one, many) { return TC.fmt(n) + " " + (n === 1 ? one : many || one + "s"); }

  // Code spans become <code>; the rest stays text.
  function rich(s) {
    return el("span", null, String(s).split(/(`[^`]+`)/).map(function (part) {
      return /^`[^`]+`$/.test(part) ? el("code", { text: part.slice(1, -1) }) : text(part);
    }));
  }

  // A roadmap's name is one long word; it may break before a capital.
  function broken(id) {
    var out = el("span");
    id.split(/(?=[A-Z][a-z])/).forEach(function (part, i) { if (i) out.append(el("wbr")); out.append(part); });
    return out;
  }
  function roadmapLink(id, path) {
    return path ? el("a", { href: "roadmap.html?id=" + encodeURIComponent(path) }, [broken(id)]) : broken(id);
  }

  function bar(counts) {
    return el("div", { class: "segs goal-segs", "aria-hidden": "true" }, GROUPS.map(function (g) {
      return counts[g[0]] ? el("div", { class: "seg " + g[2], style: "flex-grow:" + counts[g[0]], title: plural(counts[g[0]], "section") + " " + g[1] }) : null;
    }));
  }
  function legend(counts) {
    return el("div", { class: "legend" }, GROUPS.map(function (g) {
      if (g[0] === "unrecorded" && !counts.unrecorded) return null;
      return el("span", null, [el("i", { class: "seg " + g[2] }), text(TC.fmt(counts[g[0]] || 0) + " " + g[1])]);
    }));
  }
  function asOf(index) {
    return [text("From the lists of TauCetiRoadmap at "),
            el("a", { href: REPO + "commit/" + index.commit, text: index.commit.slice(0, 7) }),
            text(", published " + TC.dayYear(index.as_of) + " (" + TC.ago(index.as_of) + ").")];
  }
  function readyText(g) { return g.ready == null ? "—" : TC.fmt(g.ready); }

  /* ---------- goals.html ---------- */
  function renderIndex(index) {
    TC.$("#goals").replaceChildren(
      el("p", { class: "callout teal small", text: index.basis }),
      el("div", { class: "goal-cards" }, index.goals.map(function (g) {
        return el("div", { class: "card" }, [
          el("h3", null, [el("a", { href: "goal.html?id=" + encodeURIComponent(g.name), text: g.name })]),
          el("p", null, [rich(g.description)]),
          el("p", { class: "small muted", text: plural(g.items, "section") + " in " + plural(g.roadmaps, "roadmap") +
            (g.ready == null ? "" : ", " + TC.fmt(g.ready) + " ready to work on") + (g.assignable ? "" : "; published to read, not yet open to workers") }),
          bar(g.counts), legend(g.counts),
        ]);
      })));
    TC.$("#goals-asof").replaceChildren.apply(TC.$("#goals-asof"), asOf(index));
  }

  /* ---------- goal.html ---------- */
  function renderGoal(index, name) {
    var g = index.goals.filter(function (x) { return x.name === name; })[0];
    if (!g) {
      TC.$("#goal-title").textContent = "Goal not found";
      TC.$("#goal-missing").replaceChildren(el("p", null, [text((name ? "There is no goal “" + name + "”. " : "No goal was named. ")),
        el("a", { href: "goals.html", text: "See every goal" }), text(".")]));
      return;
    }
    document.title = g.name + " — Goal — Tau Ceti";
    TC.$("#goal-title").textContent = g.name;
    return TC.local("goals/" + encodeURIComponent(name) + ".json").then(function (data) {
      if (data.commit !== index.commit) throw new Error("the goal’s files are from two different builds; reload the page");
      TC.$("#goal-missing").remove();
      TC.$("#goal-page").hidden = false;
      page(index, g, data);
    });
  }

  function page(index, g, data) {
    var items = [], blob = REPO + "blob/" + index.commit + "/";
    data.roadmaps.forEach(function (r) {
      r.items.forEach(function (it) {
        it.roadmap = r;
        it.search = (r.id + "." + it.id + " " + it.title).toLowerCase();
        items.push(it);
      });
    });
    (data.ready || []).forEach(function (i) { items[i].ready = true; });

    function lineHref(r, line) { return blob + r.path + "/README.md?plain=1#L" + line; }
    function href(it) {
      if (typeof it.at === "number") return lineHref(it.roadmap, it.at);
      return blob + it.roadmap.path + "/README.md" + (it.at ? "#" + encodeURIComponent(it.at) : "");
    }
    // The README's own text for a section, without the "§1.2" that the link shows before it.
    function section(it, withRoadmap) {
      var label = rich(it.title);
      return el("span", { class: "t" }, [withRoadmap ? el("span", { class: "muted" }, [broken(it.roadmap.id), " "]) : null,
        it.roadmap.path ? el("a", { href: href(it) }, [label]) : label]);
    }
    function reason(it) {
      var m = it.held.match(/^(Dependencies )(line (\d+))(.*)$/);
      return el("div", { class: "small muted why" }, m && it.roadmap.path
        ? [text(m[1]), el("a", { href: lineHref(it.roadmap, m[3]), text: m[2] }), text(m[4] + ".")] : [text(it.held.charAt(0).toUpperCase() + it.held.slice(1) + ".")]);
    }
    // `waits` are needs that are not done; `depends`, needs of which the list does not say whether they are.
    function needs(it, relation, all) {
      var on = all.slice(0, NEEDS_SHOWN).map(function (i) {
        var x = items[i];
        return (x.roadmap === it.roadmap ? "" : x.roadmap.id + " ") + x.title.replace(/^(§\S+|Layer [^\s:]+).*$/, "$1");
      });
      var more = all.length - on.length;
      return el("div", { class: "small muted why", text: relation + " " + on.join(", ") + (more ? " and " + more + " more" : "") });
    }
    function row(it, withRoadmap) {
      return el("li", null, [
        el("span", { class: "state " + (it.ready ? "ready" : GROUP[it.state].css), text: it.ready ? "ready" : GROUP[it.state].label }),
        section(it, withRoadmap),
        it.held ? reason(it) : null, it.waits ? needs(it, "Waits for", it.waits) : null, it.depends ? needs(it, "Depends on", it.depends) : null,
        it.partial ? el("div", { class: "small muted why", text: "Landed in part: " + it.partial }) : null,
      ]);
    }

    TC.$("#goal-about").append(
      el("p", null, [rich(g.description)]),
      g.assignable ? el("p", null, [text("Work on it with "), el("code", { text: "tauceti work --goal " + g.name }), text(": see "), el("a", { href: "contribute/worker.html", text: "Run a worker" }), text(".")])
                   : el("p", { class: "muted", text: "Published to read: it says what the goal contains and in what order, and no worker takes work from it yet." }));

    var c = g.counts;
    TC.$("#goal-tiles").append.apply(TC.$("#goal-tiles"), [
      [TC.fmt(g.items), "sections", "in " + plural(g.roadmaps, "roadmap")], [TC.fmt(c.done), "done", g.archived ? (g.archived === c.done ? "all" : TC.fmt(g.archived)) + " in archived roadmaps" : null],
      [TC.fmt(c.progress), "in progress"], [TC.fmt(c.held), "held"],
      c.unrecorded ? [TC.fmt(c.unrecorded), "with no state recorded"] : [TC.fmt(c.open), "open"], [readyText(g), "ready to work on"],
    ].map(function (t) {
      return el("div", { class: "tile" }, [el("div", { class: "v", text: t[0] }), el("div", { class: "k", text: t[1] }), t[2] ? el("div", { class: "d", text: t[2] }) : null]);
    }));
    TC.$("#goal-bar").append(bar(c), legend(c));
    TC.$("#goal-basis").append(el("p", { text: index.basis }), el("p", null, asOf(index)));

    // Roots, with the sections of each where the goal does not take the whole roadmap.
    var partial = g.roots.filter(function (r) { return r.sections; }), whole = g.roots.filter(function (r) { return !r.sections; });
    function separated(nodes) {
      var out = [];
      nodes.forEach(function (n, i) { if (i) out.push(text(" · ")); out.push(n); });
      return out;
    }
    if (whole.length) TC.$("#goal-roots").append(el("p", null, [el("b", { text: plural(whole.length, "whole roadmap") + ": " })].concat(separated(whole.map(function (r) { return roadmapLink(r.roadmap, r.path); })))));
    if (partial.length) TC.$("#goal-roots").append(el("p", null, [el("b", { text: "Part of " + plural(partial.length, "roadmap") + ": " })].concat(separated(partial.map(function (r) {
      return el("span", null, [roadmapLink(r.roadmap, r.path), el("span", { class: "muted", text: " (" + r.sections.length + ")" })]);
    })))), el("details", { class: "small" }, [el("summary", { text: "Which sections" }), el("ul", null, partial.map(function (r) {
      return el("li", null, [el("b", { text: r.roadmap }), text(": " + r.sections.join(", "))]);
    }))]));
    if (g.exclude.length) TC.$("#goal-roots").append(el("details", { class: "small" }, [el("summary", { text: plural(g.exclude.length, "layer") + " left out unless something needs them" }),
      el("ul", null, g.exclude.map(function (e) { return el("li", { text: e.roadmap + ", Layer " + e.layer }); }))]));

    // Ready and held.
    var ready = (data.ready || []).map(function (i) { return items[i]; }), held = items.filter(function (it) { return it.state === "held"; });
    TC.$("#ready-sub").textContent = data.ready == null ? "This list does not give every section a state, so which of them are ready is not known here."
      : ready.length ? "Open, with everything they need done. The roots’ own sections come first." : "No open section has everything it needs done.";
    TC.$("#goal-ready").append.apply(TC.$("#goal-ready"), ready.slice(0, READY_SHOWN).map(function (it) { return row(it, true); }));
    if (ready.length > READY_SHOWN) {
      var all = el("button", { type: "button", class: "goal-more", text: "Show all " + TC.fmt(ready.length) + " by roadmap" });
      all.addEventListener("click", function () {
        show.value = "ready"; q.value = ""; board();
        TC.$("#by-roadmap").scrollIntoView();
        show.focus({ preventScroll: true });
      });
      TC.$("#ready-panel").append(all);
    }
    TC.$("#held-panel").hidden = !held.length;
    TC.$("#goal-held").append.apply(TC.$("#goal-held"), held.map(function (it) { return row(it, true); }));

    // The board. A roadmap's sections are drawn when it is opened, so that thousands cost nothing until then.
    var q = TC.$("#goal-q"), show = TC.$("#goal-show");
    show.append.apply(show, [["all", "all"]].concat(data.ready ? [["ready", "ready"]] : [], GROUPS.filter(function (x) { return c[x[0]]; })).map(function (x) {
      return el("option", { value: x[0], text: x[1] });
    }));
    function board() {
      var words = q.value.toLowerCase().split(/\s+/).filter(Boolean), want = show.value, n = 0;
      var groups = data.roadmaps.map(function (r) {
        var mine = r.items.filter(function (it) {
          return (want === "all" || (want === "ready" ? it.ready : it.state === want)) && words.every(function (w) { return it.search.indexOf(w) >= 0; });
        });
        n += mine.length;
        return { r: r, items: mine };
      }).filter(function (x) { return x.items.length; });
      var filtered = n !== items.length;
      TC.$("#goal-shown").textContent = !n ? "No section matches." : (filtered ? plural(n, "matching section") : plural(n, "section")) + " in " + plural(groups.length, "roadmap") + ".";
      TC.$("#goal-board").replaceChildren.apply(TC.$("#goal-board"), groups.map(function (x) {
        var r = x.r, total = r.items.length;
        var name = el("div", { class: "rm-name" }, [roadmapLink(r.id, r.path), r.root ? el("span", { class: "badge", text: "root" }) : null]);
        var d = el("details", { class: "rm" }, [
          el("summary", null, [name, bar(r.counts), el("div", { class: "rm-meta" }, [
            el("span", { text: filtered ? TC.fmt(x.items.length) + " of " + plural(total, "section") : TC.fmt(r.counts.done || 0) + "/" + TC.fmt(total) + " done" }),
            r.ready && !filtered && data.ready ? el("span", { text: TC.fmt(r.ready) + " ready" }) : null])]),
          el("div", { class: "rm-body" }),
        ]);
        function fill() {
          var body = TC.$(".rm-body", d);
          if (!body.firstChild) body.append(el("ul", { class: "goal-items" }, x.items.map(function (it) { return row(it); })));
        }
        // The click draws before the panel opens; `toggle`, which comes after, covers the browser's own find in page.
        TC.$("summary", d).addEventListener("click", fill);
        d.addEventListener("toggle", function () { if (d.open) fill(); });
        if (filtered && n <= OPEN_AT_MOST) { fill(); d.open = true; }
        return d;
      }));
    }
    q.addEventListener("input", board);
    show.addEventListener("change", board);
    board();
  }

  var goal = TC.$("#goal-page");
  TC.local("goals.json").then(function (index) {
    return goal ? renderGoal(index, new URLSearchParams(location.search).get("id") || "") : renderIndex(index);
  }).catch(function (e) { TC.fail(goal ? "#goal-missing" : "#goals", e); });
});
