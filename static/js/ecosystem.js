// ecosystem.html: draws data/ecosystem.json (scripts/ecosystem.py) as a map of libraries, each a
// button whose card says what the library needs, with the prompt for it.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  var TC = window.TC, NS = "http://www.w3.org/2000/svg";
  var KIND = { outdated: "out of date", adopt: "not on Tau Ceti", unreported: "no recent overlap report", reported: "overlap report to act on" };
  var host = TC.$("#ecosystem"), svg, card, data, view, open = null, pinned = false, timer = null;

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

  // One library at box [x, y, w, h]. size: "" for a placed box, "cell" in a panel, "cell tiny" in a dense one.
  function draw(lib, box, size, quiet) {
    var x = box[0], y = box[1], w = box[2], h = box[3], tiny = /tiny|node/.test(size), r = tiny ? 3 : size ? 6 : 10;
    var g = s("g", { "class": "lib " + size + " " + (lib.style || "") + (has(lib, "adopt") ? " wild" : ""), tabindex: 0, role: "button", "aria-haspopup": "dialog", "data-id": lib.id,
      "aria-label": [lib.name, lib.area, lib.toolchain].concat(lib.needs.map(function (n) { return KIND[n.kind]; })).filter(Boolean).join(", ") });
    g.append(s("rect", { "class": "box", x: x, y: y, width: w, height: h, rx: r }));
    var inset = 0;
    if (has(lib, "outdated") && !quiet) {
      inset = tiny ? 2.5 : size ? 3.5 : 5;
      g.append(s("rect", { "class": "edge outdated", x: x + inset / 2, y: y + inset / 2, width: w - inset, height: h - inset, rx: Math.max(1, r - inset / 2) }));
    }
    var mid = x + w / 2, pad = 2 * inset + (tiny ? 4 : 12), base = lib.role ? (h > 100 && w > 500 ? 34 : 26) : size ? 13 : 18;
    if (tiny) base = 11;
    else if (size && (has(lib, "unreported") || has(lib, "reported"))) pad += 16; // room for the mark
    var fs = fit(lib.name, base, w - pad, 600), sub = lib.area && !tiny && h >= 50;
    if (/node/.test(size)) {
      var parts = wrap(lib.name, base, w - 6);
      if (parts.length > 2) parts = [parts[0], parts.slice(1).join(" ")];
      parts.forEach(function (t, i) {
        g.append(s("text", { "class": "name", x: mid, y: y + h / 2 + 3.8 + (i - (parts.length - 1) / 2) * 12, "text-anchor": "middle", "font-size": fit(t, base, w - 6, 600), text: t }));
      });
    } else {
      var small = lib.role ? 14 : size ? 10.5 : 12.5, lines = sub ? wrap(lib.area, small, w - 2 * inset - 10) : [];
      if (size && lines.length > 2) lines = [lines[0], lines.slice(1).join(" ")];
      var up = size && lines.length > 1 ? 6 : 0; // two lines in a short cell
      // A box wider than a view is labelled in the middle of each.
      (w > data.view_width ? data.views.map(function (v) { return v.x + data.view_width / 2; }) : [mid]).forEach(function (cx) {
        g.append(s("text", { "class": "name", x: cx, y: y + h / 2 - up + (sub ? -2 : fs * 0.35), "text-anchor": "middle", "font-size": fs, text: lib.name }));
        lines.forEach(function (line, i) {
          g.append(s("text", { "class": "area", x: cx, y: y + h / 2 - up + small * (1.25 + 1.2 * i), "text-anchor": "middle", "font-size": fit(line, small, w - 2 * inset - 8, 400), text: line }));
        });
      });
    }
    var mark = has(lib, "unreported") ? "unreported" : has(lib, "reported") ? "reported" : null;
    if (mark && !tiny) g.append(s("circle", { "class": "mark " + mark, cx: x + w - inset - (size ? 7 : 11), cy: y + inset + (size ? 7 : 11), r: size ? 3 : 4.5 }));
    // Off Tau Ceti nothing quite lines up: each box leans its own way, the same way at each visit.
    if (has(lib, "adopt") && !/node/.test(size) && w < 400) {
      for (var hash = 7, i = 0; i < lib.id.length; i++) hash = (hash * 31 + lib.id.charCodeAt(i)) % 1009;
      g.setAttribute("transform", "rotate(" + ((hash % 2 ? 1 : -1) * (0.7 + (hash % 9) / 7) * (w > 160 ? 0.7 : 1)).toFixed(2) + " " + mid + " " + (y + h / 2) + ")");
    }
    listen(g, lib);
    svg.append(g);
  }
  function wrap(text, size, width) {
    var lines = [""];
    pen.font = "400 " + size + 'px "Chakra Petch", system-ui, sans-serif';
    text.split(" ").forEach(function (word) {
      var next = (lines[lines.length - 1] + " " + word).trim();
      if (pen.measureText(next).width <= width || !lines[lines.length - 1]) lines[lines.length - 1] = next; else lines.push(word);
    });
    return lines;
  }

  function panel(p) {
    var x = p.box[0], y = p.box[1], w = p.box[2], h = p.box[3], gap = 6, head = w < 120 ? 20 : 30, side = 8, n = p.libraries.length;
    if (p.org) return graph(p);
    svg.append(s("rect", { "class": "frame", x: x, y: y, width: w, height: h, rx: 10 }));
    svg.append(s("text", { "class": "frame-title", x: x + 14, y: y + head * 0.68, "font-size": 12.5, text: p.title }));
    var rows = Math.ceil(n / p.columns), cw = (w - 2 * side - gap * (p.columns - 1)) / p.columns, ch = Math.min(96, (h - side - head - gap * (rows - 1)) / rows);
    p.libraries.forEach(function (lib, i) {
      draw(lib, [x + side + (i % p.columns) * (cw + gap), y + head + Math.floor(i / p.columns) * (ch + gap), cw, ch], "cell");
    });
  }

  // An organization's libraries as their dependency graph, laid out by scripts/ecosystem_graph.py. The
  // panel is itself a button, with prompts for all of them; when every library is out of date, only it is outlined.
  function graph(p) {
    var x = p.box[0], y = p.box[1], n = p.libraries.length;
    draw({ id: p.id, name: "", needs: p.needs, org: p.org, title: p.title, count: n }, p.box, "");
    svg.lastChild.setAttribute("aria-label", p.title + ", " + n + " libraries" + p.needs.map(function (k) { return ", " + KIND[k.kind]; }).join(""));
    svg.append(s("text", { "class": "name", x: x + 18, y: y + 31, "font-size": 18, text: p.title }));
    svg.append(s("text", { "class": "area", x: x + 154, y: y + 31, "font-size": 12.5, text: n + " libraries, each above what it requires" }));
    p.edges.forEach(function (e) {
      var q = e.points, path = "M" + q[0].join(" ");
      for (var i = 1; i < q.length; i++) {
        var a = q[i - 1], b = q[i], m = (a[1] + b[1]) / 2;
        path += "C" + [a[0], m, b[0], m, b[0], b[1]].join(" ");
      }
      svg.append(s("path", { "class": "link", d: path }));
    });
    var quiet = p.libraries.every(function (l) { return has(l, "outdated"); });
    p.libraries.forEach(function (l) { draw(l, l.at, "cell node", quiet); });
  }

  // The per-period paper repositories, newest at the top: recent years, then decades, then older periods.
  function years(ys) {
    var groups = [[], [], [], [], []];
    ys.libraries.forEach(function (l) {
      var year = +l.name.match(/\d{4}/)[0];
      groups[year >= 2020 ? 0 : year >= 2010 ? 1 : year >= 2000 ? 2 : year >= 1920 ? 3 : 4].push(l);
    });
    groups = groups.filter(function (g) { return g.length; });
    var gap = 4, x = ys.box[0], y = ys.box[1], w = ys.box[2], first = 78, rest = (ys.box[3] - first - gap * groups.length) / (groups.length - 1);
    groups.forEach(function (g, i) {
      var h = i ? rest : first, cw = (w - gap * (g.length - 1)) / g.length;
      g.forEach(function (l, k) { draw(l, [x + k * (cw + gap), y, cw, h], "cell tiny"); });
      y += h + gap;
    });
  }

  // Where Tau Ceti ends: a duller sky and bare, cracked ground.
  function frontier(d) {
    var x = d.frontier_x, w = d.size[0] - x, ground = d.libraries.filter(function (l) { return l.id === "mathlib"; })[0];
    svg.append(s("rect", { "class": "wasteland", x: x, y: 0, width: w, height: d.size[1] }));
    svg.append(s("rect", { "class": "weeds", x: x, y: 0, width: w, height: d.size[1] }));
    if (!ground) return;
    return function () { // over the ground, so drawn after it
      var top = ground.box[1], path = "";
      for (var i = 0; i * 74 + x + 30 < d.size[0]; i++) {
        var cx = x + 30 + i * 74 + (i * 37) % 23;
        if (d.views.some(function (v) { return Math.abs(v.x + d.view_width / 2 - cx) < 90; })) continue; // not through the name
        path += "M" + cx + " " + top + "l" + (i % 2 ? 6 : -5) + " 9l" + (i % 3 ? -9 : 8) + " 8l5 " + (6 + (i * 5) % 11);
      }
      svg.append(s("path", { "class": "cracks", d: path }));
    };
  }

  // A signpost where the two views meet. The buttons above the map do the same, so it is not announced.
  function signpost(d) {
    var x = d.views[1].x + 122, y = 40;
    var g = s("g", { "class": "signpost", "aria-hidden": "true" }, [s("rect", { "class": "post", x: x - 4, y: y - 16, width: 8, height: 202 })]);
    [["on", "Tau Ceti", "Come on over!", -1, 0, -2], ["off", "Not there yet", "Straight on Mathlib", 1, 74, 3]].forEach(function (b) {
      var top = y + b[4], dir = b[3], far = x + dir * 104, near = x - dir * 72, mid = x + dir * 8;
      var board = s("g", { "class": "board " + b[0], transform: "rotate(" + b[5] + " " + x + " " + (top + 28) + ")" }, [
        s("path", { d: "M" + near + " " + top + "H" + (far - dir * 24) + "L" + far + " " + (top + 28) + "L" + (far - dir * 24) + " " + (top + 56) + "H" + near + "Z" }),
        s("text", { "class": "name", x: mid, y: top + 26, "text-anchor": "middle", "font-size": 18, text: b[1] }),
        s("text", { "class": "area", x: mid, y: top + 43, "text-anchor": "middle", "font-size": 12, text: b[2] })]);
      board.addEventListener("click", function () { hide(); look(b[0]); });
      g.append(board);
    });
    svg.append(g);
  }

  /* ---- the two views ---- */
  function look(id) {
    view = data.views.filter(function (v) { return v.id === id; })[0] || data.views[0];
    svg.style.transform = "translateX(" + -100 * view.x / data.size[0] + "%)";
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
    var facts = [lib.toolchain && (lib.period ? "oldest paper on " : "Lean ") + lib.toolchain, lib.papers && TC.fmt(lib.papers) + (lib.papers === 1 ? " paper" : " papers"),
      lib.count && lib.count + " libraries", lib.stars && TC.fmt(lib.stars) + " stars", lib.pushed && "last push " + TC.dayYear(lib.pushed)];
    card.replaceChildren(
      TC.el("h3", { text: lib.period ? "formal-papers " + lib.name : lib.name || lib.title }),
      TC.el("p", { class: "small" }, [TC.el("a", { href: TC.GH + repo, text: repo })]),
      lib.area ? TC.el("p", { text: lib.area }) : "",
      TC.el("p", { class: "small muted", text: facts.filter(Boolean).join(" · ") }));
    if (lib.missing) card.append(TC.el("p", { text: "This repository could not be read." }));
    else if (!lib.needs.length) card.append(TC.el("p", { text: "Nothing to do here." }));
    lib.needs.forEach(function (n) {
      card.append(TC.el("div", { class: "need " + n.kind }, [
        TC.el("p", { text: n.text }),
        n.kind === "reported" ? TC.el("ul", null, lib.reports.slice(0, 5).map(function (r) {
          return TC.el("li", null, [TC.el("a", { href: r.url, rel: "noopener nofollow ugc", text: TC.dayYear(r.date) + (r.by ? ", by " + r.by : "") })]);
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
      fill(lib);
    }
    card.hidden = false;
    card.setAttribute("aria-label", lib.name || lib.title);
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
    open = null; pinned = false; card.hidden = true;
  }
  function later() { clearTimeout(timer); if (!pinned) timer = setTimeout(hide, 300); }
  function listen(g, lib) {
    g.addEventListener("focus", function () { svg.parentNode.scrollLeft = 0; reveal(g); });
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
    var rank = { outdated: 0, adopt: 1, reported: 2, unreported: 3 };
    var rows = all.filter(function (l) { return l.needs.length; }).sort(function (a, b) {
      return rank[a.needs[0].kind] - rank[b.needs[0].kind] || (b.stars || 0) - (a.stars || 0);
    });
    TC.$("#eco-list").replaceChildren(TC.el("div", { class: "table-wrap" }, [TC.el("table", { class: "data" }, [
      TC.el("thead", null, [TC.el("tr", null, ["Library", "Lean", "What it needs"].map(function (h) { return TC.el("th", { text: h }); }))]),
      TC.el("tbody", null, rows.map(function (l) {
        var b = TC.el("button", { type: "button", text: l.repo || l.title + " (" + l.count + " libraries)" });
        b.addEventListener("click", function () { go(l.id); });
        return TC.el("tr", null, [TC.el("td", null, [b]), TC.el("td", { style: "white-space:nowrap", text: l.toolchain || "" }),
          TC.el("td", null, l.needs.map(function (n) { return TC.el("span", { class: "tag " + n.kind, text: KIND[n.kind] }); }))]);
      }))])]));
  }
  function go(id) {
    var g = TC.$$(".lib", svg).filter(function (e) { return e.dataset.id === id; })[0];
    if (!g) return;
    svg.classList.add("still"); // the card is placed beside the library, so move there at once
    reveal(g);
    host.scrollIntoView({ block: "center", behavior: "instant" });
    var scroller = host.parentNode, b = g.getBoundingClientRect(), r = scroller.getBoundingClientRect();
    scroller.scrollLeft += b.left + b.width / 2 - r.left - r.width / 2;
    g.dispatchEvent(new MouseEvent("click"));
    if (pinned) card.focus({ preventScroll: true });
    requestAnimationFrame(function () { svg.classList.remove("still"); });
  }

  Promise.all([TC.local("ecosystem.json"), document.fonts ? document.fonts.load('600 18px "Chakra Petch"').catch(function () {}) : null]).then(function (got) {
    var d = data = got[0];
    svg = s("svg", { viewBox: "0 0 " + d.size.join(" "), role: "group", "aria-label": "Libraries, each above what it depends on" },
      [s("defs", null, [gradient("gold"), gradient("green"), gradient("blue"),
        s("pattern", { id: "eco-weeds", width: 13, height: 13, patternUnits: "userSpaceOnUse", patternTransform: "rotate(38)" }, [s("path", { d: "M0 4H7M9 10H13", "class": "weed" })]),
        s("filter", { id: "eco-rough", x: "-3%", y: "-6%", width: "106%", height: "112%" }, [
          s("feTurbulence", { type: "fractalNoise", baseFrequency: 0.045, numOctaves: 2, seed: 4, result: "n" }),
          s("feDisplacementMap", { "in": "SourceGraphic", in2: "n", scale: 6 })])])]);
    var crack = frontier(d);
    d.libraries.forEach(function (l) { draw(l, l.box, ""); });
    if (crack) crack();
    d.panels.forEach(panel);
    years(d.years);
    if (d.views.length > 1) signpost(d);
    card = TC.el("div", { class: "eco-card", role: "dialog", tabindex: "-1", hidden: "" });
    card.addEventListener("pointerenter", function () { clearTimeout(timer); });
    card.addEventListener("pointerleave", later);
    svg.style.width = 100 * d.size[0] / d.view_width + "%";
    host.style.setProperty("--eco-ratio", d.view_width / d.size[1]);
    host.replaceChildren(TC.el("div", { class: "eco-window" }, [svg]), card);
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
    // An organization's panel stands for its libraries in the list.
    var all = d.libraries.concat(d.years.libraries);
    d.panels.forEach(function (p) { all = all.concat(p.org ? [{ id: p.id, title: p.title, count: p.libraries.length, needs: p.needs }] : p.libraries); });
    list(all);
    if (location.hash) go(decodeURIComponent(location.hash.slice(1)));
  }).catch(function (e) { TC.fail("#ecosystem", e); TC.fail("#eco-list", e); });
});
