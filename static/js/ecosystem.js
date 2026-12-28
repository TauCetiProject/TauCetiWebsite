// ecosystem.html: draws data/ecosystem.json (scripts/ecosystem.py) as a map of libraries, each a
// button whose card says what the library needs, with the prompt for it. Where a box goes, its size and its
// state are in the data; how each size and state looks is the table SIZE below and static/ecosystem.css.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  var TC = window.TC, NS = "http://www.w3.org/2000/svg";
  // name, area, papers: text sizes; round: corners; edge: width of an outline; mark: radius of the overlap report mark.
  var SIZE = {
    base: { name: 26, area: 14, round: 10, edge: 5, mark: 4.5 },
    large: { name: 18, area: 12.5, round: 10, edge: 5, mark: 4.5 },
    cell: { name: 13, area: 10.5, round: 6, edge: 3.5, mark: 3 },
    tiny: { name: 12, area: 9.5, round: 3, edge: 2.5 },
    node: { name: 11, round: 3, edge: 2.5 },
    org: { name: 18, round: 10, edge: 5 }
  };
  // The outlines, outermost first: a need, and the colour in the style sheet of that name.
  var OUTLINES = ["outdated", "moving"];
  var KIND = { outdated: "out of date", moving: "pull request open to move to Tau Ceti", adopt: "not on Tau Ceti", unreported: "no recent overlap report", reported: "overlap report to act on" };
  var host = TC.$("#ecosystem"), svg, slide, card, data, view, open = null, pinned = false, timer = null;

  function s(tag, attrs, children) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs || {}) if (k === "text") e.textContent = attrs[k]; else if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    (children || []).forEach(function (c) { if (c) e.append(c); });
    return e;
  }
  var pen = document.createElement("canvas").getContext("2d");
  // The largest size, up to `size`, at which the text fits in `width`.
  function fit(text, size, width, weight) {
    pen.font = weight + " " + size + 'px "Chakra Petch", system-ui, sans-serif';
    return Math.min(size, size * width / pen.measureText(text).width);
  }
  function has(lib, kind) { return lib.needs.some(function (n) { return n.kind === kind; }); }
  function gradient(id) {
    return s("linearGradient", { id: "eco-" + id, x1: 0, y1: 0, x2: 0, y2: 1 }, [
      s("stop", { offset: 0, "stop-color": "var(--eco-" + id + "-1)" }), s("stop", { offset: 1, "stop-color": "var(--eco-" + id + "-2)" })]);
  }

  // One library, in its box [x, y, width, height].
  function draw(lib) {
    var x = lib.box[0], y = lib.box[1], w = lib.box[2], h = lib.box[3], mid = x + w / 2, look = SIZE[lib.size];
    var g = s("g", { "class": ["lib", lib.size, lib.state, lib.id].join(" "), tabindex: 0, role: "button", "aria-haspopup": "dialog", "data-id": lib.id,
      "aria-label": [lib.name, lib.area, lib.count && lib.count + " libraries", lib.papers && count(lib), lib.toolchain, lib.feet && "on " + lib.feet.map(function (f) { return named(f[0]); }).join(" and ")].concat(lib.outdated && !has(lib, "outdated") && KIND.outdated, lib.needs.map(function (n) { return KIND[n.kind]; })).filter(Boolean).join(", ") });
    g.append(s("rect", { "class": "box", x: x, y: y, width: w, height: h, rx: look.round }));
    var inset = 0, org = lib.group && data.orgs.filter(function (o) { return o.id === lib.group; })[0];
    OUTLINES.forEach(function (kind) {
      if (!(kind === "outdated" ? lib.outdated : has(lib, kind)) || (kind === "outdated" && org && org.all_outdated)) return;
      g.append(s("rect", { "class": "edge " + kind, x: x + inset + look.edge / 2, y: y + inset + look.edge / 2, width: w - 2 * inset - look.edge, height: h - 2 * inset - look.edge, rx: Math.max(1, look.round - inset - look.edge / 2), "stroke-width": look.edge }));
      inset += look.edge;
    });
    if (lib.feet) { // the foundations it stands on, when there is more than one
      var from = x + inset, wide = w - 2 * inset, tall = lib.size === "large" ? 10 : 7;
      lib.feet.forEach(function (f) {
        g.append(s("rect", { "class": "foot on-" + f[0], x: from, y: y + h - inset - tall, width: wide * f[1], height: tall }));
        from += wide * f[1];
      });
    }
    var room = w - 2 * inset - 6;
    var put = function (cls, text, size, cx, cy, width) {
      g.append(s("text", { "class": cls, x: cx, y: cy, "text-anchor": "middle", "font-size": fit(text, size, width, cls === "name" ? 600 : 400), text: text }));
    };
    var two = function (text, size) { // at most two lines
      var parts = wrap(text, size, room);
      return parts.length > 2 ? [parts[0], parts.slice(1).join(" ")] : parts;
    };
    if (lib.size === "org") {
      g.append(s("text", { "class": "name", x: x + 18, y: y + 31, "font-size": look.name, text: lib.name }));
    } else if (lib.size === "node") {
      two(lib.name, look.name).forEach(function (t, i, all) { put("name", t, look.name, mid, y + h / 2 + 3.8 + (i - (all.length - 1) / 2) * 12, room); });
    } else {
      var mark = look.mark && (has(lib, "unreported") ? "unreported" : has(lib, "reported") ? "reported" : null);
      var base = lib.id === "tauceti" ? 34 : look.name, nameRoom = room - 4 - (mark && lib.size === "cell" ? 12 : 0);
      var under = lib.papers ? [count(lib)] : lib.area && h >= 44 ? (lib.size === "large" ? wrap(lib.area, look.area, room - 8) : two(lib.area, look.area)) : [];
      var uses = 0; // how many of the last lines say so
      if (lib.builds_on) {
        if (lib.size === "cell" && h < 62) under = under.slice(0, 1);
        two("uses " + lib.builds_on.map(named).join(", "), look.area).forEach(function (t) { under.push(t); uses += 1; });
      }
      var fs = fit(lib.name, base, nameRoom, 600), all = fs + under.length * look.area * 1.2, top = y + h / 2 - all / 2;
      // A box wider than a view is labelled in the middle of each.
      (w > data.view_width ? data.views.map(function (v) { return v.x + data.view_width / 2; }) : [mid]).forEach(function (cx) {
        put("name", lib.name, fs, cx, top + fs * 0.82, nameRoom);
        under.forEach(function (line, i) { put(i >= under.length - uses ? "area uses" : "area", line, look.area, cx, top + fs + 2 + look.area * (0.9 + 1.2 * i), room); });
      });
      if (mark) g.append(s("circle", { "class": "mark " + mark, cx: x + w - inset - look.mark - 4, cy: y + inset + look.mark + 4, r: look.mark }));
    }
    // Off Tau Ceti nothing quite lines up: each box leans its own way, the same way at each visit.
    if (lib.state === "away" && (lib.size === "cell" || lib.size === "large")) {
      for (var hash = 7, i = 0; i < lib.id.length; i++) hash = (hash * 31 + lib.id.charCodeAt(i)) % 1009;
      g.setAttribute("transform", "rotate(" + ((hash % 2 ? 1 : -1) * (0.7 + (hash % 9) / 7) * (w > 160 ? 0.7 : 1)).toFixed(2) + " " + mid + " " + (y + h / 2) + ")");
    }
    listen(g, lib);
    svg.append(g);
  }
  function named(id) { return (data.libraries.filter(function (l) { return l.id === id; })[0] || { name: id }).name; }
  function users(lib) { return data.libraries.filter(function (l) { return (l.builds_on || []).indexOf(lib.id) >= 0; }).map(function (l) { return l.id; }); }
  // While a library's card is open, what it stands on is lit, and so are the libraries it uses and those that use it.
  function light(lib) {
    var on = !lib ? [] : (lib.size === "base" ? [] : lib.uses || []).concat(lib.builds_on || [], users(lib));
    TC.$$(".lib", svg).forEach(function (b) { b.classList.toggle("lit", on.indexOf(b.dataset.id) >= 0); });
  }
  // "Uses A, B.", each taking you there.
  function related(word, ids) {
    var p = TC.el("p", { class: "related", text: word + " " });
    ids.forEach(function (id, i) {
      var b = TC.el("button", { type: "button", text: named(id) });
      b.addEventListener("click", function (e) { e.stopPropagation(); go(id); });
      p.append(i ? ", " : "", b);
    });
    return ids.length ? p : "";
  }
  function count(lib) { return TC.fmt(lib.papers) + (lib.papers === 1 ? " paper" : " papers"); }
  // 412LOC, 575kLOC, 1.7MLOC
  function loc(n) { return n < 1000 ? n + "LOC" : n < 999500 ? Math.round(n / 1000) + "kLOC" : (n < 9.95e6 ? (n / 1e6).toFixed(1) : Math.round(n / 1e6)) + "MLOC"; }
  function wrap(text, size, width) {
    var lines = [""];
    pen.font = "400 " + size + 'px "Chakra Petch", system-ui, sans-serif';
    text.split(" ").forEach(function (word) {
      var next = (lines[lines.length - 1] + " " + word).trim();
      if (pen.measureText(next).width <= width || !lines[lines.length - 1]) lines[lines.length - 1] = next; else lines.push(word);
    });
    return lines;
  }

  // What requires what in an organization's graph, laid out by scripts/ecosystem_graph.py.
  function links(org) {
    org.edges.forEach(function (e) {
      var q = e.points, path = "M" + q[0].join(" ");
      for (var i = 1; i < q.length; i++) {
        var a = q[i - 1], b = q[i], m = (a[1] + b[1]) / 2;
        path += "C" + [a[0], m, b[0], m, b[0], b[1]].join(" ");
      }
      svg.append(s("path", { "class": "link", d: path }));
    });
  }

  // Where Tau Ceti ends, a duller sky.
  function frontier(d) {
    var place = { x: d.frontier_x, y: 0, width: d.size[0] - d.frontier_x, height: d.size[1] };
    svg.append(s("rect", Object.assign({ "class": "wasteland" }, place)), s("rect", Object.assign({ "class": "weeds" }, place)));
  }

  // A signpost where the two views meet, clear of the libraries under it. The buttons above the map do the
  // same, so it is not announced.
  function signpost(d) {
    var x = d.signpost[0], y = d.signpost[1];
    var g = s("g", { "class": "signpost", "aria-hidden": "true" }, [s("rect", { "class": "post", x: x - 4, y: y - 14, width: 8, height: 160 }),
      s("path", { "class": "post", d: "M" + (x - 34) + " " + (y + 148) + "Q" + x + " " + (y + 130) + " " + (x + 34) + " " + (y + 148) + "Z" })]);
    d.views.forEach(function (v, i) {
      var top = y + 58 * i, dir = i ? 1 : -1, far = x + dir * 98, near = x - dir * 72;
      var board = s("g", { "class": "board " + v.id, transform: "rotate(" + (i ? 3 : -2) + " " + x + " " + (top + 21) + ")" }, [
        s("path", { d: "M" + near + " " + top + "H" + (far - dir * 20) + "L" + far + " " + (top + 21) + "L" + (far - dir * 20) + " " + (top + 42) + "H" + near + "Z" }),
        s("text", { "class": "name", x: x + dir * 6, y: top + 27, "text-anchor": "middle", "font-size": 18, text: v.label })]);
      board.addEventListener("click", function () { hide(); look(v.id); });
      g.append(board);
    });
    svg.append(g);
  }

  /* ---- the two views ---- */
  function look(id) {
    view = data.views.filter(function (v) { return v.id === id; })[0] || data.views[0];
    slide.style.transform = "translateX(" + -100 * view.x / data.size[0] + "%)";
    TC.$$(".eco-switch button").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.view === view.id ? "true" : "false"); });
  }
  function reveal(g) {
    var b = g.querySelector(".box"), x = +b.getAttribute("x"), w = +b.getAttribute("width");
    var fits = function (v) { return x >= v.x - 1 && x + w <= v.x + data.view_width + 1; };
    if (!fits(view)) { var other = data.views.filter(fits)[0]; if (other) { hide(); look(other.id); } }
  }

  /* ---- the card ---- */
  function fill(lib) {
    var repo = lib.repo || lib.org;
    var facts = [lib.toolchain && (lib.period ? "oldest paper on " : "Lean ") + lib.toolchain, lib.lines && loc(lib.lines), lib.papers && count(lib),
      lib.count && lib.count + " libraries", lib.stars && TC.fmt(lib.stars) + (lib.stars === 1 ? " star" : " stars"), lib.pushed && "last push " + TC.dayYear(lib.pushed)];
    card.replaceChildren(
      TC.el("h3", { text: lib.period ? "formal-papers " + lib.name : lib.name }),
      TC.el("p", { class: "small" }, [TC.el("a", { href: TC.GH + repo, text: repo })]),
      lib.area ? TC.el("p", { text: lib.area }) : "",
      TC.el("p", { class: "small muted", text: facts.filter(Boolean).join(" · ") }),
      related("Uses", lib.builds_on || []), related("Used by", users(lib)));
    if (lib.missing) card.append(TC.el("p", { text: "This repository could not be read." }));
    else if (lib.note) card.append(TC.el("p", { text: lib.note }));
    else if (!lib.needs.length) card.append(TC.el("p", { text: "Nothing to do here." }));
    lib.needs.forEach(function (n) {
      card.append(TC.el("div", { class: "need " + n.kind }, [
        TC.el("p", { text: n.text }),
        n.kind === "reported" ? TC.el("ul", null, lib.reports.slice(0, 5).map(function (r) {
          return TC.el("li", null, [TC.el("a", { href: r.url, rel: "noopener nofollow ugc", text: TC.dayYear(r.date) + (r.by ? ", by " + r.by : "") })]);
        })) : n.pulls ? TC.el("ul", null, n.pulls.map(function (p) {
          var state = [p.draft && "draft", p.conflicts && "has conflicts", "updated " + TC.dayYear(p.updated)].filter(Boolean).join(", ");
          return TC.el("li", null, [TC.el("a", { href: p.url, rel: "noopener nofollow ugc", text: p.title }), " (" + state + ")"]);
        })) : null,
        TC.copyable(TC.el("pre", null, [TC.el("code", { text: n.prompt })])),
      ]));
    });
  }
  function show(lib, g, pin) {
    clearTimeout(timer);
    pinned = pin;
    if (open !== g) {
      if (open) open.classList.remove("open");
      open = g;
      g.classList.add("open");
      light(lib);
      fill(lib);
    }
    card.hidden = false;
    card.setAttribute("aria-label", lib.name);
    // Beside the library where it fits, inside the window and the map.
    var b = g.querySelector(".box").getBoundingClientRect(), m = host.getBoundingClientRect(), cw = card.offsetWidth, ch = card.offsetHeight;
    var frame = host.parentNode.getBoundingClientRect(), left = b.right + 8 + cw < window.innerWidth ? b.right + 8 : b.left - 8 - cw > 0 ? b.left - 8 - cw : Math.max(8, Math.min(window.innerWidth - cw - 12, b.left + b.width / 2 - cw / 2));
    var wide = b.width > window.innerWidth / 3, top = wide ? b.top - ch - 8 : b.top;
    top = Math.max(60, Math.min(top, window.innerHeight - ch - 12));
    left = Math.max(frame.left, Math.min(left, frame.right - cw));
    card.style.left = left - m.left + "px";
    // Never below the map's own end, which scrolls and would hide it.
    card.style.top = Math.max(0, Math.min(top - m.top, m.height - ch)) + "px";
  }
  function hide() {
    clearTimeout(timer);
    if (open) open.classList.remove("open");
    light(null);
    open = null; pinned = false; card.hidden = true;
  }
  function later() { clearTimeout(timer); if (!pinned) timer = setTimeout(hide, 300); }
  function listen(g, lib) {
    g.addEventListener("focus", function () { slide.parentNode.scrollLeft = 0; reveal(g); });
    g.addEventListener("pointerenter", function (e) {
      if (e.pointerType === "touch" || pinned) return;
      clearTimeout(timer);
      timer = setTimeout(function () { show(lib, g, false); }, open ? 150 : 60);
    });
    g.addEventListener("pointerleave", later);
    g.addEventListener("click", function () { if (pinned && open === g) hide(); else show(lib, g, true); });
    g.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" && e.key !== " ") return;
      e.preventDefault();
      show(lib, g, true);
      card.focus();
    });
  }

  function list(all) {
    var rank = { outdated: 0, moving: 1, adopt: 2, reported: 3, unreported: 4 };
    var rows = all.filter(function (l) { return l.needs.length; }).sort(function (a, b) {
      return rank[a.needs[0].kind] - rank[b.needs[0].kind] || (b.stars || 0) - (a.stars || 0);
    });
    TC.$("#eco-list").replaceChildren(TC.el("div", { class: "table-wrap" }, [TC.el("table", { class: "data" }, [
      TC.el("thead", null, [TC.el("tr", null, ["Library", "Lean", "What it needs"].map(function (h) { return TC.el("th", { text: h }); }))]),
      TC.el("tbody", null, rows.map(function (l) {
        var b = TC.el("button", { type: "button", text: l.repo || l.name + " (" + l.count + " libraries)" });
        b.addEventListener("click", function () { go(l.id); });
        return TC.el("tr", null, [TC.el("td", null, [b]), TC.el("td", { style: "white-space:nowrap", text: l.toolchain || "" }),
          TC.el("td", null, l.needs.map(function (n) { return TC.el("span", { class: "tag " + n.kind, text: KIND[n.kind] }); }))]);
      }))])]));
  }
  function go(id) {
    var g = TC.$$(".lib", svg).filter(function (e) { return e.dataset.id === id; })[0];
    if (!g) return;
    slide.classList.add("still"); // the card is placed beside the library, so move there at once
    reveal(g);
    host.scrollIntoView({ block: "center", behavior: "instant" });
    var scroller = host.parentNode, b = g.getBoundingClientRect(), r = scroller.getBoundingClientRect();
    scroller.scrollLeft += b.left + b.width / 2 - r.left - r.width / 2;
    g.dispatchEvent(new MouseEvent("click"));
    if (pinned) card.focus({ preventScroll: true });
    requestAnimationFrame(function () { slide.classList.remove("still"); });
  }

  Promise.all([TC.local("ecosystem.json"), document.fonts ? document.fonts.load('600 18px "Chakra Petch"').catch(function () {}) : null]).then(function (got) {
    var d = data = got[0];
    svg = s("svg", { viewBox: "0 0 " + d.size.join(" "), role: "group", "aria-label": "Libraries, each above what it depends on" },
      [s("defs", null, [gradient("gold"), gradient("green"), gradient("blue"), gradient("plum"),
        s("pattern", { id: "eco-weeds", width: 13, height: 13, patternUnits: "userSpaceOnUse", patternTransform: "rotate(38)" }, [s("path", { d: "M0 4H7M9 10H13", "class": "weed" })])])]);
    slide = TC.el("div", { class: "eco-slide" }, [svg]);
    frontier(d);
    d.orgs.forEach(function (o) { draw(Object.assign(o, { size: "org" })); links(o); });
    d.libraries.forEach(draw);
    if (d.views.length > 1) signpost(d);
    card = TC.el("div", { class: "eco-card", role: "dialog", tabindex: "-1", hidden: "" });
    card.addEventListener("pointerenter", function () { clearTimeout(timer); });
    card.addEventListener("pointerleave", later);
    slide.style.width = 100 * d.size[0] / d.view_width + "%";
    host.replaceChildren(TC.el("div", { class: "eco-window" }, [slide]), card);
    var bar = TC.$(".eco-switch");
    d.views.forEach(function (v) {
      var b = TC.el("button", { type: "button", "data-view": v.id, text: v.label });
      b.addEventListener("click", function () { hide(); look(v.id); });
      bar.append(b);
    });
    look(d.views[0].id);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && open) { var g = open; hide(); g.focus({ preventScroll: true }); } });
    document.addEventListener("click", function (e) { if (pinned && !card.contains(e.target) && !e.target.closest(".lib, #eco-list button, .eco-switch")) hide(); });
    TC.$("#eco-asof").textContent = "Read from GitHub " + TC.ago(d.generated_at) + ". The latest stable Lean is " + d.lean.latest + "; anything older than " + d.lean.oldest_supported + " is out of date.";
    // An organization stands for its libraries in the list.
    list(d.orgs.concat(d.libraries.filter(function (l) { return !l.group; })));
    if (location.hash) go(decodeURIComponent(location.hash.slice(1)));
  }).catch(function (e) { TC.fail("#ecosystem", e); TC.fail("#eco-list", e); });
});
