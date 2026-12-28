#!/usr/bin/env python3
"""Browser equivalence check: does a change to the Atlas's code leave the map drawing and behaving exactly as before?

  python3 atlas/tests/validate_equivalence_browser.py --base SITE --head SITE [--quick] [--only NAME,NAME]
                                                      [--report FILE] [--fail-fast] [--past-structure] [--list] [--verbose]

SITE is a built site, the folder served at / that holds atlas/index.html (and static/, the site bar the page links
to): atlas/tests/build_equivalence_site.sh makes one from a checkout. Both sites should be built from the same data,
so that only the code differs.

Each named sequence below drives the same input (Playwright's mouse, keyboard and touchscreen, and element.focus()
where a sequence says so) on the base page and on the head page in lock-step, each page in its own Chromium (a fresh
context for each sequence), with a fixed viewport, device scale 1, and no request leaving the machine. What a
sequence reads from a page to choose its next input (where a roadmap is, which link) must be the same on both. After
every step it records, on both pages:
  - state:  the chart's hovered, selected and linked objects, camera, size, disk state, focused element, app state;
  - debug:  graph.debugState() (what was drawn, which names and headings show, ...);
  - dom:    the chart (#graph: the map's SVG, the stars' canvas element, the names-and-card SVG), each element with
            its attributes sorted by name and its text; the canvas's pixels are not compared;
  - tabs:   the chart's focusable elements in tab order;
  - hits:   what the pointer reaches (document.elementFromPoint) on a 48 px grid over the chart;
  - export: graph.exportSVG(), on the steps marked so.
The head's record must equal the base's at every step. Each page hashes its record (SHA-256) and only the digests
are compared; where they differ, the texts are fetched from both pages and the first difference is printed with the
step, what differs and where. The sequence stops there (what follows would follow from it).

--past-structure is for a change meant to alter how the chart's DOM is built while it draws and behaves the same
(elements that were there unseen no longer made, attributes left stale on what is not shown, a path written
differently): there a sequence would stop at its first step and say nothing of the rest. With it, two more records
are taken at every step:
  - drawn:  the chart as drawn (DRAWN, by DRAWN_OF), read from computed style and geometry rather than attributes:
            every mark that draws inside the chart's box, in paint order, with its object, box on screen, colours,
            opacities, stroke, clip, mask, filter and blend (its own and its ancestors'), for text its text and font;
            the backgrounds of the container and its surfaces (the SVGs' own); HTML elements' text, borders, outlines
            and ::before and ::after; what defs hold (drawing attributes only); the canvas's pixels when it is shown;
            the focused element's outline. Marks that draw nothing (display none, opacity 0, no fill or stroke that
            shows, no geometry) or lie wholly outside the chart are left out;
  - reach:  the pointer hit grid with each point's element replaced by the object it belongs to, where it has one:
            what the pointer reaches, whichever of the object's marks takes it;
  - exportDrawn: on the steps marked so, what the exported file draws (EXPORT_DRAWN): the same record, read from the
            file laid into an isolated, off-screen shadow root, where only its own styles, presentation attributes
            and SVG's defaults apply.
and the records split in two. Structure: dom, the export's text, and the hit grid's elements (hits). Behaviour:
everything else, that is state, debugState(), tab order, reach, drawn, exportDrawn, page errors, and the probes a
sequence reads to choose its next input. A step at which only the structure differs is counted as "structure
differs" and the sequence goes on; the first difference in behaviour is "behaviour differs" and ends the sequence as
without the option. Not seen by drawn and exportDrawn (see DRAWN_OF): a path that takes another course inside the
same box (the pointer hits, at their 48 px grid, see some of it), a change below a tenth of a pixel, the cursor, the
page outside the chart (its panels and site bar), and CSS animations (the steps wait until none runs). Each
sequence's line and its report entry give the steps equal, the steps where only the structure differs (with the first
such difference), and the first difference in behaviour, if any. The texts of a difference are then those the digests
were made from, kept in the page (fetching them again could read a page that has moved on: exportSVG() reads every
element's style).
Exit status: 0 when every step of every sequence run is equal; 1 when any differs (with --past-structure: in
behaviour), or the head's page throws errors the base's does not (or the base's throws errors the head's does not);
5, with --past-structure only, when no behaviour differs but the structure does at some step; 2 on bad arguments (a site folder missing or
without atlas/index.html, an unknown sequence); 3 when the check itself could not run as it should: the base page did
not load or did not settle, a sequence did not find on the base what it needs (a disk item in reach, two layers with
progress records, a roadmap to tap, ...) or took fewer steps than it should, the browser failed, or the base's page
already throws errors (the head's the same ones): the check cannot vouch for a page that fails, though the pull
request did not make it fail. A check that cannot do its work never passes.

--quick runs the short subset marked below (the overview and the three cases a review of the highlight paint asked
to keep covered: coarse-focus-selected, disk-active-items, same-frame). --report FILE writes the
outcome of every sequence, with its first difference, as JSON. --fail-fast stops at the first sequence that differs.

Determinism: the page asks GitHub for open pull requests (the live stars) and loads a web font; every request off the
local server is refused, on both pages alike, so the live stars are off. Pointer moves wait until the page has no
frame pending, so a move never depends on how fast a page draws. Sequences in which a step makes the camera travel
or opens the Mathlib disk run with reduced motion, so that it happens at once instead of over frames that would vary
from run to run (see SEQUENCES).
"""
import argparse
import functools
import http.server
import json
import re
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

DESKTOP, PHONE = (1500, 950), (390, 844)
VERBOSE = False
# The pointer hit grid's spacing, in CSS pixels: about 600 points on the desktop chart. Each point is a hit test over
# thousands of elements; a 24 px grid took 1.5 s a step, 48 px takes a quarter of that.
HIT_GRID = 48
MIN_DOM = 100_000

# ----- in-page probes --------------------------------------------------------------------------------------------

# Wait until no frame is pending (renderScheduled) and two more frames have passed.
SETTLE = """async () => { const frame = () => new Promise(r => requestAnimationFrame(r));
  for (let i = 0; i < 120; i++) { await frame(); const g = TauExplorer.graph; if (!g.renderScheduled) { await frame(); if (!TauExplorer.graph.renderScheduled) return i; } }
  return -1; }"""

# The chart's DOM, one line per element (its attributes sorted by name) or text, indented by depth. Attribute order and
# whitespace-only text between elements change nothing that is drawn, so they are left out; everything else is exact.
DOM = """() => { const out = [];
  const walk = (n, depth) => {
    if (n.nodeType === 3) { if (n.nodeValue.trim()) out.push(' '.repeat(depth) + JSON.stringify(n.nodeValue)); return; }
    if (n.nodeType !== 1) return;
    const attrs = [...n.attributes].map(a => a.name + '=' + JSON.stringify(a.value)).sort();
    out.push(' '.repeat(depth) + '<' + n.localName + (attrs.length ? ' ' + attrs.join(' ') : ''));
    for (const c of n.childNodes) walk(c, depth + 1); };
  walk(TauExplorer.graph.container, 0); return out.join('\\n'); }"""

STATE = """() => { const g = TauExplorer.graph, a = document.activeElement;
  const desc = n => !n || n === document.body ? null : n.tagName.toLowerCase() + '.' + (n.getAttribute('class') || '') + '[' + (n.getAttribute('data-node-id') || n.getAttribute('aria-label') || '') + ']';
  return { hoveredId: g.hoveredId, selectedId: g.selectedId, hoveredLinkId: g.hoveredLinkId, selectedLinkId: g.selectedLinkId,
           transform: [g.transform.x, g.transform.y, g.transform.k], size: [g.width, g.height], disk: g.diskState || null,
           focus: desc(a), app: TauExplorer.getState() }; }"""

# The chart's focusable elements in the order Tab visits them (positive tabindex first, then document order).
TABS = """() => { const all = [...TauExplorer.graph.container.querySelectorAll('[tabindex], a[href], button, input, select, textarea')]
    .filter(e => !e.disabled && e.tabIndex >= 0);
  const order = all.map((e, i) => [e, i]).sort((a, b) => ((a[0].tabIndex || 1e9) - (b[0].tabIndex || 1e9)) || a[1] - b[1]);
  return order.map(([e]) => e.localName + '.' + (e.getAttribute('class') || '') + '[' + (e.getAttribute('data-node-id') || e.getAttribute('aria-label') || '') + '] tabindex=' + e.tabIndex); }"""

# What the pointer reaches on a grid over the chart: [point, the element's tag and class, the object it belongs to or
# null] (FIELDS writes them as the record's text: hits, and with --past-structure reach).
HITS = """(step) => { const box = TauExplorer.graph.container.getBoundingClientRect(), out = [];
  for (let y = box.top + step / 2; y < box.bottom; y += step) for (let x = box.left + step / 2; x < box.right; x += step) {
    const e = document.elementFromPoint(x, y), owner = e && e.closest('[data-node-id]');
    out.push([Math.round(x) + ',' + Math.round(y), e ? e.localName + '.' + (e.getAttribute('class') || '') : '-', owner ? owner.getAttribute('data-node-id') : null]); }
  return out; }"""

# What a drawing shows (--past-structure), read from computed style and geometry, not from attributes, so that it
# stays the same across a change of structure that draws the same, and changes with anything seen: DRAWN_OF(root, box)
# walks root's elements in document order, which is paint order where marks overlap, and keeps:
#   - items: every mark that draws inside box: not display none (itself or an ancestor), computed visibility not
#     hidden (a visible child of a hidden group counts), effective opacity (the product of its own and its ancestors')
#     above 0, and a shape or text with a fill or a stroke that shows (computed: CSS, classes, presentation
#     attributes, inheritance and defaults alike, so SVG's default black fill counts) and a geometry (computed d, r,
#     width and height: a path with no d draws nothing) whose box, widened by 24 px and its stroke width, meets box.
#     For each: its tag, the object it belongs to (data-node-id, data-label-for, else ''), its box on screen relative to
#     box (getBoundingClientRect, which leaves out the stroke; tenths of a pixel), computed fill, fill-opacity, stroke,
#     stroke-opacity, stroke-width, vector-effect and the stroke's width as drawn on screen (the CSS width where the
#     stroke does not scale, else times the element's scale on screen, getScreenCTM), stroke-dasharray, stroke-linecap,
#     stroke-linejoin, the effective opacity, what it
#     and its ancestors are clipped, masked, filtered and blended by (clip-path, mask, filter, mix-blend-mode, markers,
#     when not the default), for text its text, font size, family, weight, style and variant, letter and word spacing,
#     text transform and decoration, paint order, and for an image or a use what it refers to (href);
#   - surfaces: every element of root, root itself, SVG roots and HTML alike, with a background colour or image that
#     shows: its tag, object, box, background colour and image, effective opacity;
#   - html: HTML elements (none in the chart on today's pages) with own text, a border or an outline, and their
#     ::before and ::after content: box, colour, border, outline, font size and weight, text;
#   - defs: what defs, clipPath, mask, marker, pattern, symbol, gradients and filters hold, which draws only through
#     what refers to them: each element's tag, id, its geometry attributes (an allow-list: geometry, offsets, units,
#     transforms, references; inert attributes are left out) and its computed paint (stop colour and opacity, fill,
#     stroke, their opacities, stroke width, opacity, display, visibility, vector-effect, transform), so that a
#     stylesheet's stop colour counts as the attribute's would;
#   - canvases: a canvas's size and the digest of its pixels (toDataURL, which makes no context) when it is shown;
#   - focus: the focused element's outline (style, width, colour, offset) when it is in root and has one.
# Colours are computed values, so currentColor and CSS variables count as what they resolve to; ancestors' transforms
# count through each mark's box and its stroke's scale, ancestors' opacity through the effective opacity.
# An ancestor with an opacity below 1 is also named in its marks' context (its opacity and the first mark it holds):
# a group faded as one is not the same picture as its marks each faded by as much. One at opacity 1 is not named.
# Not covered: a shape's course inside an unchanged box (a path's d), changes below a tenth of a pixel, the cursor,
# the page outside root but for the backgrounds behind it (DRAWN: its panels, the site bar), and CSS animations (the
# steps wait for none to run).
DRAWN_OF = """(root, box) => { const r1 = v => Math.round(v * 10) / 10;
  const none = v => !v || v === 'none' || v === 'transparent' || /rgba\\(.*,\\s*0\\)$/.test(v);
  const shapes = new Set(['path', 'circle', 'ellipse', 'line', 'rect', 'polygon', 'polyline', 'text', 'tspan', 'textPath', 'image', 'use']);
  const indirect = new Set(['defs', 'clipPath', 'mask', 'marker', 'pattern', 'symbol', 'linearGradient', 'radialGradient', 'filter']), inert = new Set(['style', 'title', 'desc', 'metadata', 'script']);
  const drawing = ['x', 'y', 'x1', 'y1', 'x2', 'y2', 'cx', 'cy', 'r', 'rx', 'ry', 'fx', 'fy', 'width', 'height', 'd', 'points', 'transform', 'viewBox', 'preserveAspectRatio', 'offset', 'refX', 'refY', 'markerWidth', 'markerHeight', 'markerUnits', 'orient', 'gradientUnits', 'gradientTransform',
    'patternUnits', 'patternContentUnits', 'patternTransform', 'clipPathUnits', 'maskUnits', 'maskContentUnits', 'spreadMethod', 'href', 'xlink:href', 'in', 'in2', 'result', 'stdDeviation', 'mode', 'values', 'type', 'operator'];
  const items = [], surfaces = [], html = [], defs = [], canvases = [];
  const owner = e => { const o = e.closest('[data-node-id], [data-label-for]'); return o ? o.getAttribute('data-node-id') || o.getAttribute('data-label-for') : ''; };
  const meets = (b, m) => b.right + m >= box.left && b.left - m <= box.right && b.bottom + m >= box.top && b.top - m <= box.bottom;
  const at = b => [r1(b.left - box.left), r1(b.top - box.top), r1(b.width), r1(b.height)];
  // Inside defs: geometry from the attributes that hold it, paint from computed style (a stop's colour set by a
  // stylesheet counts, and one written as an attribute or in CSS alike is the same).
  const keep = e => { if (inert.has(e.localName)) return; const cs = getComputedStyle(e);
    defs.push([e.localName, e.id, ...drawing.filter(a => e.hasAttribute(a)).map(a => a + '=' + e.getAttribute(a)),
      ...['stopColor', 'stopOpacity', 'fill', 'fillOpacity', 'stroke', 'strokeOpacity', 'strokeWidth', 'opacity', 'display', 'visibility', 'vectorEffect', 'transform'].map(k => k + ':' + cs[k])]);
    for (const c of e.children) keep(c); };
  const walk = (e, opacity, context) => {
    if (inert.has(e.localName)) return;
    if (indirect.has(e.localName)) { keep(e); return; }
    const cs = getComputedStyle(e); if (cs.display === 'none') return;
    const o = opacity * +cs.opacity; if (o <= 0) return;
    // An element with children that can draw (not metadata, a title, defs) and an opacity below 1 is composited as a group: its marks are drawn together, then
    // faded, which is not the same picture as each mark faded by that much where they overlap. So the group is part
    // of its marks' context: its opacity, and the count of marks drawn before it, which says which marks share it.
    const group = +cs.opacity !== 1 && [...e.children].some(c => !inert.has(c.localName) && !indirect.has(c.localName) && getComputedStyle(c).display !== 'none') ? 'group opacity ' + cs.opacity + ' from mark ' + (items.length + html.length + surfaces.length + canvases.length) : '';
    const own = [cs.clipPath, cs.mask, cs.filter].filter(v => v && v !== 'none').concat(cs.mixBlendMode !== 'normal' ? [cs.mixBlendMode] : [], group ? [group] : []).join(' ');
    const ctx = own ? (context ? context + ' | ' : '') + own : context;
    if ((!none(cs.backgroundColor) || cs.backgroundImage !== 'none') && cs.visibility !== 'hidden') { const b = e.getBoundingClientRect();
      if (b.width && b.height && meets(b, 0)) surfaces.push([e.localName, owner(e), ...at(b), cs.backgroundColor, cs.backgroundImage, r1(o * 1000) / 1000]); }
    if (e.localName === 'canvas') { if (cs.visibility !== 'hidden') canvases.push([e.width, e.height, r1(o * 1000) / 1000, ctx, e.toDataURL()]); return; }
    if (e.namespaceURI === 'http://www.w3.org/1999/xhtml') {
      const text = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.nodeValue.trim()).join(' '), pseudo = ['::before', '::after'].map(p => getComputedStyle(e, p).content).filter(c => c && c !== 'none' && c !== 'normal');
      if (cs.visibility !== 'hidden' && (text || pseudo.length || parseFloat(cs.borderTopWidth) > 0 || cs.outlineStyle !== 'none')) { const b = e.getBoundingClientRect();
        if (b.width && b.height && meets(b, 0)) html.push([e.localName, owner(e), ...at(b), cs.color, cs.borderTopWidth + ' ' + cs.borderTopStyle + ' ' + cs.borderTopColor, cs.outlineStyle + ' ' + cs.outlineWidth + ' ' + cs.outlineColor,
          cs.fontSize, cs.fontWeight, r1(o * 1000) / 1000, ctx, text, pseudo]); }
    } else if (shapes.has(e.localName) && cs.visibility !== 'hidden') {
      const fill = !none(cs.fill) && +cs.fillOpacity > 0, sw = parseFloat(cs.strokeWidth) || 0, stroke = !none(cs.stroke) && +cs.strokeOpacity > 0 && sw > 0;
      // A shape without geometry (a path with no d, a circle of radius 0, a rect with no width or height) draws nothing.
      const empty = e.localName === 'path' ? !cs.d || cs.d === 'none' : e.localName === 'circle' ? !(parseFloat(cs.r) > 0)
        : e.localName === 'ellipse' ? !(parseFloat(cs.rx) > 0 || parseFloat(cs.ry) > 0) : e.localName === 'rect' ? !(parseFloat(cs.width) > 0 && parseFloat(cs.height) > 0) : false;
      const refers = e.localName === 'image' || e.localName === 'use';
      if (!empty && (fill || stroke || refers)) { const b = e.getBoundingClientRect();
        if (meets(b, 24 + sw)) { const text = ['text', 'tspan', 'textPath'].includes(e.localName);
          const markers = [cs.markerStart, cs.markerMid, cs.markerEnd].filter(v => v && v !== 'none').join(' ');
          // The stroke's width as drawn on screen: the CSS width where it does not scale (vector-effect:
          // non-scaling-stroke), else that width times the element's scale on screen (getScreenCTM).
          let shown = 0; if (stroke) { const m = cs.vectorEffect === 'non-scaling-stroke' ? null : e.getScreenCTM(); shown = Math.round(sw * (m ? Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) : 1) * 100) / 100; }
          items.push([e.localName, owner(e), ...at(b), fill ? cs.fill : 'none', cs.fillOpacity, stroke ? cs.stroke : 'none', cs.strokeOpacity, cs.strokeWidth, cs.vectorEffect, shown, cs.strokeDasharray, cs.strokeLinecap, cs.strokeLinejoin,
            r1(o * 1000) / 1000, [ctx, markers].filter(Boolean).join(' | '),
            text ? [e.localName === 'text' ? e.textContent : [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.nodeValue).join(''), cs.fontSize, cs.fontFamily, cs.fontWeight, cs.fontStyle, cs.fontVariant,
              cs.letterSpacing, cs.wordSpacing, cs.textTransform, cs.textDecorationLine, cs.paintOrder] : refers ? e.getAttribute('href') || e.getAttribute('xlink:href') : null]); } }
    }
    for (const c of e.children) walk(c, o, ctx); };
  walk(root, 1, '');
  const a = document.activeElement, fcs = a && root.contains(a) && a !== root ? getComputedStyle(a) : null;
  const focus = fcs && fcs.outlineStyle !== 'none' && parseFloat(fcs.outlineWidth) > 0 ? [a.localName, owner(a), fcs.outlineStyle, fcs.outlineWidth, fcs.outlineColor, fcs.outlineOffset] : null;
  return { items, surfaces, html, defs, canvases, focus }; }"""

# The chart as drawn (--past-structure): DRAWN_OF over the chart's container (the map's SVG, the stars' canvas, the
# names-and-card SVG), within the container's box; and behind: the background colour and image and the opacity of
# each of the container's ancestors up to the document that paints one or is not opaque (the backdrop the chart lets
# through, .graph-shell's today). Which element it is (its tag, its id) is structure, and is not recorded here.
DRAWN = """() => { const root = TauExplorer.graph.container, out = (""" + DRAWN_OF + """)(root, root.getBoundingClientRect());
  out.behind = []; for (let e = root.parentElement; e; e = e.parentElement) { const cs = getComputedStyle(e);
    const clear = /^(transparent|rgba\\(0, 0, 0, 0\\))$/.test(cs.backgroundColor) && cs.backgroundImage === 'none';
    if (!clear || cs.opacity !== '1') out.behind.push([cs.backgroundColor, cs.backgroundImage, cs.opacity]); }
  return out; }"""

# What the exported file draws (--past-structure): the file is parsed and laid, as it is, into a shadow root off the
# screen (all: initial on its host, so that neither the page's styles nor anything it inherits reach it: it is
# styled by its own inline styles, presentation attributes and SVG's defaults, as a viewer would style it), read with
# DRAWN_OF within the file's own box, and taken out again. So what the file draws is compared (a backdrop's fill
# attribute, the SVG's background), and what it holds that draws nothing (marks that are unseen, inert attributes)
# is left to the export's text, which is structure. It is what the FILE draws: exportSVG() writes a list of computed
# properties into each element's style (not stop-color or stop-opacity) and drops the page's stylesheets, so a
# gradient's stop colour that only a stylesheet gives is not in the file, and not in this record either (the chart's
# record, drawn, has it).
EXPORT_DRAWN = """(svg) => { if (svg == null) return null;
  const doc = new DOMParser().parseFromString(svg, 'image/svg+xml'), host = document.createElement('div');
  host.style.cssText = 'all: initial; position: fixed; left: -40000px; top: 0; display: block; contain: strict; width: 20000px; height: 20000px;';
  const shadow = host.attachShadow({ mode: 'open' }), node = document.importNode(doc.documentElement, true);
  shadow.appendChild(node); document.documentElement.appendChild(host);
  try { return (""" + DRAWN_OF + """)(node, node.getBoundingClientRect()); } finally { host.remove(); } }"""

# Objects of one level drawn now whose own mark takes the pointer, nearest the chart's middle first (with links first
# if asked): [{id, x, y, degree}].
PICK = """([level, n, linked]) => { const g = TauExplorer.graph, u = TauExplorer.getUniverse(), r = g.svg.node().getBoundingClientRect(), t = g.transform;
  const degree = new Map(), add = (edges, both) => (edges || []).forEach(e => { degree.set(e.target, (degree.get(e.target) || 0) + 1); if (both) degree.set(e.source, (degree.get(e.source) || 0) + 1); });
  if (level === 'constellation') add(u.constellationEdges, true);
  if (level === 'star') add(u.starEdges, true);
  if (level === 'artefact') add(u.artefactEdges, false);
  const sel = { constellation: '.tau-layer-constellation g.tau-constellation', star: '.tau-layer-star g.tau-star', planet: '.tau-layer-planet g.tau-planet', artefact: '.tau-layer-artefact g.tau-artefact' }[level];
  const out = [];
  document.querySelectorAll('#graph ' + sel).forEach(el => { const id = el.getAttribute('data-node-id'), n = u.byId.get(id);
    if (!n) return; const x = r.left + n.x * t.k + t.x, y = r.top + n.y * t.k + t.y;
    if (x < r.left + 40 || x > r.right - 40 || y < r.top + 40 || y > r.bottom - 40) return;
    const hit = document.elementFromPoint(x, y), owner = hit && hit.closest('[data-node-id]');
    if (!owner || owner.getAttribute('data-node-id') !== id || owner.classList.contains('tau-label')) return;
    out.push({ id, x, y, degree: degree.get(id) || 0, d: Math.hypot(x - (r.left + r.width / 2), y - (r.top + r.height / 2)) }); });
  out.sort((a, b) => (linked ? (b.degree > 0) - (a.degree > 0) : 0) || a.d - b.d || (a.id < b.id ? -1 : 1));
  return out.slice(0, n); }"""

# Mathlib disk items drawn now whose own star takes the pointer, nearest the chart's middle first: [{id, x, y, tier}].
DISK_PICK = """([n, tier]) => { const g = TauExplorer.graph, r = g.svg.node().getBoundingClientRect(), byId = new Map(((g.universe.disk || {}).items || []).map(d => [d.id, d])), out = [];
  document.querySelectorAll('#graph g.tau-disk-item').forEach(el => { const d = byId.get(el.getAttribute('data-node-id')), hit = el.querySelector('.tau-disk-hit');
    if (!d || !hit || (tier && d.tier !== tier)) return;
    const p = new DOMPoint(d.x, d.y).matrixTransform(hit.getScreenCTM()), x = p.x, y = p.y;
    if (x < r.left + 40 || x > r.right - 40 || y < r.top + 40 || y > r.bottom - 40) return;
    const owner = (document.elementFromPoint(x, y) || document.body).closest('[data-node-id]');
    if (!owner || owner.getAttribute('data-node-id') !== d.id || owner.classList.contains('tau-label')) return;
    out.push({ id: d.id, x, y, tier: d.tier, d: Math.hypot(x - (r.left + r.width / 2), y - (r.top + r.height / 2)) }); });
  out.sort((a, b) => a.d - b.d || (a.id < b.id ? -1 : 1));
  return out.slice(0, n); }"""

# A Mathlib disk item's star on screen, whether the pointer there reaches it or not: [x, y] in hundredths of a pixel
# (both pages must give the same), or null where it is not drawn.
DISK_POINT = """(id) => { const el = document.querySelector('#graph g.tau-disk-item[data-node-id="' + CSS.escape(id) + '"]'), hit = el && el.querySelector('.tau-disk-hit'), d = hit && hit.__data__;
  if (!d) return null; const p = new DOMPoint(d.x, d.y).matrixTransform(hit.getScreenCTM()); return [Math.round(p.x * 100) / 100, Math.round(p.y * 100) / 100]; }"""

# A point of the chart, in the band of its width from fraction f0 to f1, where the pointer reaches no object, name or
# card (the bare map or the disk's ground), top to bottom: [x, y] in hundredths of a pixel, or null. It asks only
# what the pointer reaches (elementFromPoint), which is behaviour: marks that draw nothing and take no pointer (the
# disk's rings, for one) are passed through whether they are there or not.
BARE = """([f0, f1]) => { const r = TauExplorer.graph.svg.node().getBoundingClientRect();
  for (let i = 0; i <= 8; i++) for (let j = 1; j < 16; j++) { const x = r.left + r.width * (f0 + (f1 - f0) * i / 8), y = r.top + r.height * j / 16, e = document.elementFromPoint(x, y);
    if (e && TauExplorer.graph.svg.node().contains(e) && !e.closest('[data-node-id], .tau-label, [tabindex]')) return [Math.round(x * 100) / 100, Math.round(y * 100) / 100]; }
  return null; }"""

# An object's screen point, if the pointer there reaches the object itself.
POINT = """(id) => { const g = TauExplorer.graph, n = TauExplorer.getUniverse().byId.get(id), r = g.svg.node().getBoundingClientRect(), t = g.transform;
  if (!n || !Number.isFinite(n.x)) return null;
  const x = r.left + n.x * t.k + t.x, y = r.top + n.y * t.k + t.y;
  if (x < r.left + 30 || x > r.right - 30 || y < r.top + 30 || y > r.bottom - 30) return null;
  const owner = (document.elementFromPoint(x, y) || document.body).closest('[data-node-id]');
  return owner && owner.getAttribute('data-node-id') === id && !owner.classList.contains('tau-label') ? { id, x, y } : null; }"""

# Names that take the pointer (areas and fields), whose middle reaches the name itself.
NAMES = """(kind) => { const out = [];
  document.querySelectorAll('#graph .tau-label-' + kind).forEach(el => { const rect = el.querySelector('rect.tau-label-hit'); if (!rect) return; const b = rect.getBoundingClientRect();
    if (!b.width) return; const x = b.left + b.width / 2, y = b.top + b.height / 2;
    if (document.elementFromPoint(x, y) === rect) out.push({ id: el.getAttribute('data-label-for'), field: el.classList.contains('is-field'), x, y }); });
  return out; }"""

# Two points along a link from or to `id` (its wide edge that takes the pointer) where the pointer reaches the link.
LINK = """([id, fractions, index]) => { const hits = [...document.querySelectorAll('#graph path.tau-link-hit')].filter(h => !id || h.getAttribute('data-source') === id || h.getAttribute('data-target') === id);
  const at = h => { const m = h.getScreenCTM(), L = h.getTotalLength(); return fractions.map(f => { const p = h.getPointAtLength(L * f), q = new DOMPoint(p.x, p.y).matrixTransform(m); return [q.x, q.y]; })
    .filter(([x, y]) => document.elementFromPoint(x, y) === h); };
  const usable = hits.map(h => [h, at(h)]).filter(([, points]) => points.length).sort((a, b) => (b[1].length > 1) - (a[1].length > 1)), pick = usable[index || 0];
  if (!pick) return null;
  const [h, points] = pick;
  return { source: h.getAttribute('data-source'), target: h.getAttribute('data-target'), count: hits.length, points: [points[0], points[points.length - 1]] }; }"""

# A point of the chart where the pointer reaches the bare map.
EMPTY = """() => { const svg = TauExplorer.graph.svg.node(), r = svg.getBoundingClientRect();
  for (let j = 1; j < 12; j++) for (let i = 1; i < 16; i++) { const x = r.left + r.width * i / 16, y = r.top + r.height * j / 12; if (document.elementFromPoint(x, y) === svg) return [x, y]; }
  return null; }"""

SUN = """() => { const el = document.querySelector('#graph .tau-core-hit'); if (!el) return null; const b = el.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }"""
FOCUS_ID = """(id) => { const el = document.querySelector('#graph [data-node-id="' + CSS.escape(id) + '"][tabindex]'); if (el) el.focus(); return !!el; }"""
BLUR = "() => document.activeElement && document.activeElement.blur()"
# The roadmap with the most links among those with at least four layers (ties by id).
BIG_ROADMAP = """() => { const u = TauExplorer.getUniverse(), deg = new Map(); u.starEdges.forEach(e => deg.set(e.source, (deg.get(e.source) || 0) + 1));
  const c = u.constellations.filter(c => !c.unmapped && c.starIds.length >= 4).map(c => [c, c.starIds.reduce((s, id) => s + (deg.get(id) || 0), 0)]).sort((a, b) => b[1] - a[1] || (a[0].id < b[0].id ? -1 : 1));
  return c.length ? c[0][0].id : null; }"""
# The progress record's id for a map object (the layer a star stands for), or null.
STAGE_OF = """(id) => { const P = TauExplorer.progress, n = TauExplorer.getUniverse().byId.get(id);
  return [id, id.replace(/^[a-z]+:/, ''), n && n.stageId, n && n.stage && n.stage.id, n && n.layerId, n && n.sourceId].filter(Boolean).find(x => P.stages.has(x)) || null; }"""
# The disk open with no motion, the camera on it at `f` times its framing scale, a little off the sun at angle `a`.
INTO_DISK = """([f, a]) => { const g = TauExplorer.graph, d = g.universe.disk; if (!d) return false; if (g.diskState !== 'open') g.setDisk('open', false);
  const k = g.diskTransform().k * f, px = Math.cos(a) * d.outer * .5, py = Math.sin(a) * d.outer * .5;
  g.travel(d3.zoomIdentity.translate(g.width / 2 - px * k, g.height / 2 - py * k).scale(k), false); return true; }"""


def first_line_diff(a, b):
    """The first differing line of two DOM texts: (index, line A, line B, the element's ancestors)."""
    la, lb = a.split('\n'), b.split('\n')
    i = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
    path, depth = [], len(la[i]) - len(la[i].lstrip(' ')) if i < len(la) else 0
    for line in reversed(la[:i]):
        d = len(line) - len(line.lstrip(' '))
        if d < depth and line.lstrip().startswith('<'):
            path.append(short(line)); depth = d
            if d == 0 or len(path) == 4: break
    return i, (la[i] if i < len(la) else '(end)'), (lb[i] if i < len(lb) else '(end)'), ' > '.join(reversed(path))


ATTR = re.compile(r' ([^\s=]+)=("(?:[^"\\]|\\.)*")')


def attrs_of(line):
    """An element line's attributes: {name: value as written (JSON)}."""
    return {k: v for k, v in ATTR.findall(line)}


def short(line):
    """An element line shortened to its tag, first two classes and object id."""
    s = line.strip()
    a = {k: json.loads(v) for k, v in attrs_of(s).items()}
    cls, node = a.get('class', ''), a.get('data-node-id', '')
    return s[1:].split(' ', 1)[0] + ''.join('.' + c for c in cls.split()[:2]) + (f'[{node}]' if node else '')


def attr_diff(x, y):
    """For two lines of the same element, the attributes that differ: {name: [base, head]}; else None."""
    if not (x.strip().startswith('<') and y.strip().startswith('<')) or x.strip().split(' ')[0] != y.strip().split(' ')[0]:
        return None
    a, b = attrs_of(x), attrs_of(y)
    return {k: [a.get(k), b.get(k)] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def json_diff(a, b, path=''):
    """The first path at which two JSON values differ, with both values there."""
    if type(a) is not type(b):
        return path or '.', a, b
    if isinstance(a, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                return f'{path}.{k}', a.get(k, '(missing)'), b.get(k, '(missing)')
            d = json_diff(a[k], b[k], f'{path}.{k}')
            if d: return d
        return None
    if isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            d = json_diff(x, y, f'{path}[{i}]')
            if d: return d
        return (f'{path} (length)', len(a), len(b)) if len(a) != len(b) else None
    return None if a == b else (path or '.', a, b)


def clip(value, n=300):
    s = value if isinstance(value, str) else json.dumps(value)
    return s if len(s) <= n else s[:n] + f'... ({len(s)} chars)'


def both_at(x, y, n=300, around=120):
    """Two differing values, as 'base ... / head ...'. Where either is long text (a DOM line, an exported SVG), the
    character at which they first differ and the text around it on both sides, so that the difference is shown, not an
    identical-looking start."""
    x, y = (v if isinstance(v, str) else json.dumps(v) for v in (x, y))
    if len(x) <= n and len(y) <= n:
        return f'base {x} / head {y}'
    i = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
    return (f'first different at character {i} (lengths {len(x)}/{len(y)}):\n        base: {x[max(0, i - around):i + around]!r}'
            f'\n        head: {y[max(0, i - around):i + around]!r}')


DRAWN_COLUMNS = {
    'items': ['tag', 'object', 'x', 'y', 'width', 'height', 'fill', 'fill-opacity', 'stroke', 'stroke-opacity', 'stroke-width',
              'vector-effect', 'stroke width on screen', 'stroke-dasharray', 'stroke-linecap', 'stroke-linejoin', 'opacity', 'clip, mask, filter, blend, group opacity, markers', 'text and font, or href'],
    'surfaces': ['tag', 'object', 'x', 'y', 'width', 'height', 'background-color', 'background-image', 'opacity'],
    'html': ['tag', 'object', 'x', 'y', 'width', 'height', 'color', 'border', 'outline', 'font-size', 'font-weight', 'opacity', 'clip, mask, filter, blend, group opacity', 'text', '::before and ::after'],
    'canvases': ['width', 'height', 'opacity', 'clip, mask, filter, blend, group opacity', 'pixels'],
    'behind': ['background-color', 'background-image', 'opacity'],
}
DRAWN_PARTS = {'items': 'mark', 'surfaces': 'background', 'html': 'HTML element', 'defs': 'element of defs', 'canvases': 'canvas',
               'behind': 'background behind the chart'}


def drawn_diff(a, b, what='chart as drawn'):
    """Where two records of what a drawing shows (DRAWN_OF) first differ, part by part: the mark (or background, ...),
    which of its values, and both."""
    if not a or not b:
        return [f'{what}: base {clip(a)} / head {clip(b)}']
    out = []
    for part, name in DRAWN_PARTS.items():
        ia, ib = a.get(part) or [], b.get(part) or []
        i = next((i for i, (x, y) in enumerate(zip(ia, ib)) if x != y), None)
        if i is not None:
            x, y = ia[i], ib[i]
            names = DRAWN_COLUMNS.get(part, [])
            cols = [names[j] if j < len(names) else str(j) for j, (p, q) in enumerate(zip(x, y)) if p != q] if len(x) == len(y) else ['the ' + name]
            # The pixels are a long data URL: said, not shown.
            x, y = ([v if not (isinstance(v, str) and v.startswith('data:')) else f'(pixels {hash(v) & 0xffff:04x})' for v in r] for r in (x, y))
            who = f' ({x[0]} of {x[1] or "no object"} / {y[0]} of {y[1] or "no object"})' if part != 'canvases' and part != 'defs' else ''
            out.append(f'{what}, {name} {i + 1} of {len(ia)}/{len(ib)}{who}, {", ".join(cols)} differ: base {clip(x)} / head {clip(y)}')
        elif len(ia) != len(ib):
            k = min(len(ia), len(ib))
            out.append(f'{what}: {len(ia)}/{len(ib)} {name}s; the first beyond the shorter: base {clip(ia[k] if k < len(ia) else "(end)")} / head {clip(ib[k] if k < len(ib) else "(end)")}')
    if a['focus'] != b['focus']:
        out.append(f'{what}, the focused element\'s outline: base {clip(a["focus"])} / head {clip(b["focus"])}')
    return out or [f'{what}: (same values, different text)']


def compare(a, b):
    """What differs between two records of the same step, most telling first: [text]."""
    out = []
    if a['state'] != b['state']:
        p, x, y = json_diff(a['state'], b['state'])
        out.append(f'state{p}: {both_at(x, y)}')
    if a['debug'] != b['debug']:
        p, x, y = json_diff(json.loads(a['debug']), json.loads(b['debug'])) or ('', '(same values, different text)', '')
        out.append(f'debugState(){p}: {both_at(x, y)}')
    if a['dom'] != b['dom']:
        i, x, y, where = first_line_diff(a['dom'], b['dom'])
        attrs = attr_diff(x, y)
        long = attrs and any(len(v or '') > 300 for pair in attrs.values() for v in pair)
        detail = f'attributes {json.dumps(attrs)}' if attrs and not long else ('\n        ' + both_at(x, y, n=0))
        out.append(f'dom line {i + 1} (in {where or "#graph"}, {short(x) if x.strip().startswith("<") else "text"}): {detail}')
    if a['tabs'] != b['tabs']:
        i = next((i for i, (x, y) in enumerate(zip(a['tabs'], b['tabs'])) if x != y), min(len(a['tabs']), len(b['tabs'])))
        out.append(f'tab order at {i + 1} of {len(a["tabs"])}/{len(b["tabs"])}: base {clip(a["tabs"][i] if i < len(a["tabs"]) else "(end)")} / head {clip(b["tabs"][i] if i < len(b["tabs"]) else "(end)")}')
    if a['hits'] != b['hits']:
        diffs = [(x, y) for x, y in zip(a['hits'], b['hits']) if x != y]
        out.append(f'pointer hit grid: {len(diffs) or "length"} points differ; first: base {clip(diffs[0][0]) if diffs else len(a["hits"])} / head {clip(diffs[0][1]) if diffs else len(b["hits"])}')
    if a.get('reach') != b.get('reach'):
        diffs = [(x, y) for x, y in zip(a['reach'], b['reach']) if x != y]
        out.append(f'what the pointer reaches: {len(diffs) or "length"} points differ; first: base {clip(diffs[0][0]) if diffs else len(a["reach"])} / head {clip(diffs[0][1]) if diffs else len(b["reach"])}')
    if a.get('drawn') != b.get('drawn'):
        out += drawn_diff(a['drawn'], b['drawn'])
    if a.get('exportDrawn') != b.get('exportDrawn'):
        out += drawn_diff(a['exportDrawn'], b['exportDrawn'], 'what the export draws')
    if a['export'] != b['export']:
        out.append('exportSVG(), ' + both_at(a['export'] or '', b['export'] or '', n=0))
    return out


# ----- driving the two pages in lock-step -------------------------------------------------------------------------

# With --past-structure, the records that describe how the chart's DOM is built rather than what it draws or does: a
# step at which only these differ does not end the sequence. The exported file's text is one (the marks it holds that
# draw nothing, inert attributes); what it draws (exportDrawn) is behaviour. So is the pointer hit grid's element (which
# of an object's marks takes the pointer, a clear hit path or a halo drawn at stroke-opacity 0); the object it reaches
# (reach: the grid with each point's element replaced by its object, where it has one) is behaviour, with every other
# record.
STRUCTURE = ('dom', 'export', 'hits')


class Differs(Exception):
    """The head differs from the base: the problems, most telling first."""
    def __init__(self, problems):
        super().__init__(problems[0]); self.problems = problems


class Precondition(Exception):
    """A sequence cannot do what it is for: an object it needs is not on the page. Both pages agree up to that point
    (else Differs comes first), so this is an error of the check (exit status 3), never a pass."""


class CheckError(Exception):
    """The check could not do its work: the base page failed, or both did (exit status 3)."""


def need(condition, what):
    if not condition:
        raise Precondition(what)


# In-flight requests (fetch and XMLHttpRequest), counted before the page's own scripts run, for IDLE.
INFLIGHT = """(() => { window.__inflight = 0; const f = window.fetch;
  window.fetch = function () { window.__inflight++; return f.apply(this, arguments).finally(() => window.__inflight--); };
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () { window.__inflight++; this.addEventListener('loadend', () => window.__inflight--, { once: true }); return send.apply(this, arguments); }; })();"""
# Idle under reduced motion: no frame pending, no request in flight, no CSS animation or transition running (endless
# ones aside), the disk not animating, and the chart's size and camera unchanged, for ten frames in a row. This takes
# the place of fixed waits after a click, tap or key that opens a panel or selects: the panel's text is read on demand
# and the chart narrows when it opens.
IDLE = """async () => { const frame = () => new Promise(r => requestAnimationFrame(r)), g = TauExplorer.graph;
  const running = () => document.getAnimations().some(a => a.playState === 'running' && a.effect && a.effect.getTiming().iterations !== Infinity);
  let last = null, stable = 0;
  for (let i = 0; i < 600; i++) { await frame();
    const now = JSON.stringify([g.width, g.height, g.transform.x, g.transform.y, g.transform.k, g.diskState]);
    if (now === last && !g.renderScheduled && !g.diskAnimating && !window.__inflight && !running()) { if (++stable >= 10) return i; } else stable = 0;
    last = now; }
  return -1; }"""
# One record of a step: the state, and a SHA-256 digest of each long field (the texts stay in the page unless the two
# pages' digests differ; FIELDS then fetches them).
#   The export is made last: exportSVG() reads every element's computed style, after which what is read from the page
#   may no longer show what the steps left in it. exportDrawn (--past-structure only) is what that same export draws
#   (EXPORT_DRAWN).
FIELDS = """async ([grid, withExport, only]) => { const g = TauExplorer.graph; let svg, hit;
  const exported = () => svg === undefined ? (svg = withExport ? g.exportSVG() : null) : svg;
  const points = () => hit || (hit = (""" + HITS + """)(grid));
  const all = { state: () => (""" + STATE + """)(), debug: () => JSON.stringify(g.debugState()), dom: () => (""" + DOM + """)(),
    tabs: () => (""" + TABS + """)(), hits: () => points().map(([at, element, owner]) => at + ' ' + element + (owner !== null ? ' ' + owner : '')),
    reach: () => points().map(([at, element, owner]) => at + ' ' + (owner !== null ? owner : element)), drawn: () => (""" + DRAWN + """)(), export: exported,
    exportDrawn: () => (""" + EXPORT_DRAWN + """)(exported()) };
  const out = {}; for (const k of only) out[k] = all[k](); return out; }"""
# With --past-structure (keep), the texts the digests were made from are kept in the page (window.__eqFields), and the
# details of a difference are read from them (KEPT), not made again later.
DIGESTS = """async ([grid, withExport, keep]) => { const keys = ['debug', 'dom', 'tabs', 'hits'].concat(keep ? ['reach', 'drawn'] : [], ['export'], keep ? ['exportDrawn'] : []);
  const fields = await (""" + FIELDS + """)([grid, withExport, ['state'].concat(keys)]);
  const hex = async v => { const t = typeof v === 'string' ? v : JSON.stringify(v); const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t));
    return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, '0')).join(''); };
  const out = { state: fields.state, domLength: fields.dom.length, drawn: fields.dom.includes('tau-graph'), digests: {} };
  for (const k of keys) out.digests[k] = await hex(fields[k]);
  window.__eqFields = keep ? fields : null;
  return out; }"""
KEPT = "(only) => { const out = {}; for (const k of only) out[k] = window.__eqFields[k]; return out; }"
LAUNCH_ARGS = ['--hide-scrollbars', '--disable-dev-shm-usage',
               # Each page runs in its own browser, side by side; neither may be slowed as if in the background.
               '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows']


class Side:
    """One browser (Chromium) in a thread of its own, running what it is given on its page. The base and the head each
    have one, so that every action and probe runs on both pages at the same time."""

    def __init__(self, label):
        self.label, self.jobs, self.errors = label, [], []
        self.browser = self.ctx = self.page = self.failed = None
        self.lock, self.ready = threading.Condition(), threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        self.ready.wait(180)
        if self.failed or not self.browser:
            raise CheckError(f'{label}: the browser did not start: {self.failed}')

    def loop(self):
        try:
            with sync_playwright() as p:
                self.browser = p.chromium.launch(args=LAUNCH_ARGS)
                self.ready.set()
                while True:
                    with self.lock:
                        while not self.jobs: self.lock.wait()
                        fn, box = self.jobs.pop(0)
                    if fn is None: break
                    try: box['value'] = fn(self)
                    except BaseException as e: box['error'] = e
                    box['done'].set()
                self.browser.close()
        except BaseException as e:
            self.failed = e; self.ready.set()

    def submit(self, fn):
        box = {'done': threading.Event()}
        with self.lock:
            self.jobs.append((fn, box)); self.lock.notify()
        return box

    def stop(self):
        self.submit(None); self.thread.join(60)

    # What the thread runs (fn(side)):
    def open(self, origin, path, viewport, coarse, still):
        self.ctx = self.browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]}, device_scale_factor=1, has_touch=coarse,
                                            is_mobile=coarse, reduced_motion='reduce' if still else 'no-preference')
        self.errors = []
        # Only requests off the local server are refused (no live stars from GitHub, no web font); the server's own
        # files are not routed through Python.
        self.ctx.route(re.compile(r'^(?!' + re.escape(origin) + r'/)'), lambda route: route.abort())
        self.ctx.add_init_script(INFLIGHT)
        self.page = self.ctx.new_page()
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.page.goto(origin + path)
        self.page.wait_for_function('window.TauExplorer && TauExplorer.graph && TauExplorer.lazy && (!TauExplorer.lazy.enabled || TauExplorer.lazy.complete())', timeout=180000)
        if self.page.evaluate(IDLE) == -1:
            raise Precondition('the page did not come to rest after loading')

    def close(self):
        if self.ctx: self.ctx.close()
        self.ctx = self.page = None


class Proxy:
    """page.mouse, page.keyboard, page.touchscreen and page itself, for the pair: each call is made on both pages."""

    def __init__(self, run, path=()):
        self.run, self.path = run, path

    def __getattr__(self, name):
        return Proxy(self.run, self.path + (name,))

    def __call__(self, *args, **kwargs):
        def call(side):
            target = side.page
            for name in self.path: target = getattr(target, name)
            return target(*args, **kwargs)
        self.run.both(call)


class Run:
    """A sequence driven on the base and the head page in lock-step. Every action is made on both; every probe a
    sequence reads must give the same answer on both; every step's record must be the same. The first difference
    stops the sequence (Differs)."""

    def __init__(self, base, head, still, past=False):
        self.base, self.head, self.still, self.past = base, head, still, past
        self.page, self.count, self.where = Proxy(self), 0, 'at the start'
        self.notes = []  # parts of a sequence the page did not offer, said in the output (see seq_phone)
        # Steps whose records are all equal, and (--past-structure) those where only the structure differs (STRUCTURE).
        self.equal, self.structure = 0, []

    def both(self, fn, timeout=600):
        boxes = [self.base.submit(fn), self.head.submit(fn)]
        for box in boxes:
            if not box['done'].wait(timeout):
                raise CheckError(f'a browser did not answer within {timeout} s')
        (a, b) = boxes
        if 'error' in a:
            if isinstance(a['error'], (Precondition, CheckError)): raise a['error']
            raise CheckError(f'base page: {type(a["error"]).__name__}: {str(a["error"])[:600]}')
        if 'error' in b:
            if isinstance(b['error'], Precondition):
                raise Differs([f'head page: {b["error"]} (the base page did this)'] + self.details())
            raise Differs([f'head page: {type(b["error"]).__name__}: {str(b["error"])[:600]}'])
        return a.get('value'), b.get('value')

    def ev(self, js, arg=None):
        a, b = self.both(lambda side: side.page.evaluate(js, arg))
        if a != b:
            raise Differs([f'a probe of the page gives different answers: base {clip(a)} / head {clip(b)}'] + self.details())
        return a

    def do(self, js, arg=None):
        """Runs js on both pages for what it does. What it returns is not compared: the map's methods return the map,
        whose private fields a change is free to add to."""
        self.both(lambda side: side.page.evaluate('async ([js, arg]) => { await (0, eval)(js)(arg); }', [js, arg]))

    def settle(self, extra=0):
        def settle(side):
            if extra: side.page.wait_for_timeout(extra)
            if side.page.evaluate(SETTLE) == -1:
                raise Precondition('the page did not settle: a frame was still pending after 120 frames')
        self.both(settle)

    def move(self, x, y):
        self.page.mouse.move(x, y); self.settle()

    def details(self, export=False, records=None, only=None):
        """Where the two pages differ now, field by field, from their digests and then their texts. With
        --past-structure, the texts are those the digests were made from (records: a step's digests, already taken;
        only: the fields to look at)."""
        try:
            a, b = records or self.both(lambda side: side.page.evaluate(DIGESTS, [HIT_GRID, export, self.past]))
            fields = ['state'] if a['state'] != b['state'] else []
            fields += [k for k in a['digests'] if a['digests'][k] != b['digests'][k]]
            fields = [k for k in fields if not only or k in only]
            if not fields: return []
            x, y = self.both(lambda side: side.page.evaluate(KEPT if self.past else FIELDS, fields if self.past else [HIT_GRID, export, fields]))
            empty = {k: None for k in ('state', 'debug', 'dom', 'tabs', 'hits', 'reach', 'drawn', 'exportDrawn', 'export')}
            if not self.past:
                return compare({**empty, **x}, {**empty, **y})
            # The differences in behaviour first, then those in structure, said as such.
            part = lambda v, keep: {**empty, **{k: w for k, w in v.items() if (k in STRUCTURE) == keep}}
            return compare(part(x, False), part(y, False)) + ['(structure) ' + p for p in compare(part(x, True), part(y, True))]
        except (Differs, CheckError, Precondition) as e:
            return [f'(the pages could not be compared further: {e})']

    def snap(self, name, wait=150, export=False):
        # Under reduced motion, wait until both pages are idle (IDLE); with motion, for the time given. Then at least
        # 150 ms more: the chart's focus timer (scheduleFocus, 90 ms after the camera or the pointer settles) sets
        # graph.lastFocus and the app's view. Recorded before it fires, the same build differs from itself between two
        # runs; after it, both pages have reached the same state.
        def rest(side):
            if self.still:
                if side.page.evaluate(IDLE) == -1:
                    raise Precondition('the page did not come to rest within 600 frames')
                side.page.wait_for_timeout(150)
            else:
                side.page.wait_for_timeout(max(wait, 150))
            if side.page.evaluate(SETTLE) == -1:
                raise Precondition('the page did not settle: a frame was still pending after 120 frames')
        self.where = f'at step {self.count + 1}, "{name}"'
        self.both(rest)
        a, b = self.both(lambda side: side.page.evaluate(DIGESTS, [HIT_GRID, export, self.past]))
        self.count += 1
        differs = [k for k in a['digests'] if a['digests'][k] != b['digests'][k]] + (['state'] if a['state'] != b['state'] else [])
        structure = [k for k in differs if k in STRUCTURE] if self.past else []
        if VERBOSE:
            st = a['state']
            print(f'     {self.count:3d} {name}  [hovered {st["hoveredId"]}, selected {st["selectedId"]}, focus {st["focus"]}, dom {a["domLength"]}]'
                  + (f'  differs: {", ".join(differs)}' if differs else ''), flush=True)
        if len(structure) < len(differs):
            raise Differs((self.details(export, (a, b)) if self.past else self.details(export)) or ['the records differ'])
        # The chart holds thousands of elements; a few kilobytes means the page did not draw it.
        need(a['domLength'] > MIN_DOM and a['drawn'], f'the chart is all but empty ({a["domLength"]} characters of DOM)')
        if structure:
            # Only the structure differs: said, and the sequence goes on. The first such step's difference is shown.
            entry = {'step': self.count, 'name': name, 'differs': structure}
            if not self.structure:
                entry['first'] = self.details(export, (a, b), STRUCTURE)
            self.structure.append(entry)
        else:
            self.equal += 1
        self.where = f'after step {self.count}, "{name}"'

    def empty(self):
        return self.ev(EMPTY)

    def off(self, name='pointer off the marks'):
        p = self.empty()
        if p: self.move(*p)
        self.snap(name)

    def hover_objects(self, level, n, tag, linked=False):
        picks = self.ev(PICK, [level, n, linked])
        for o in picks:
            self.move(o['x'], o['y']); self.snap(f'{tag}: hover {level} {o["id"]}')
        return picks

    def onto_link(self, o, tag, click=False):
        """From the hovered object o onto one of its links, along it, then (optionally) click it and click it again."""
        self.move(o['x'], o['y'])
        link = self.ev(LINK, [o['id'], [.3, .5, .4, .2, .6, .12, .7], 0])
        need(link, f'{tag}: {o["id"]} has no link the pointer can reach')
        self.move(*link['points'][0]); self.snap(f'{tag}: onto its link {link["source"]} -> {link["target"]}')
        self.move(*link['points'][1]); self.snap(f'{tag}: along the link')
        if click:
            self.page.mouse.click(*link['points'][1]); self.snap(f'{tag}: click the link (its card)', export=True)
            self.move(o['x'], o['y']); self.snap(f'{tag}: back onto {o["id"]} with the link selected')
            again = self.ev(LINK, [o['id'], [.5, .4, .3, .6, .2, .12, .7], 0])
            if again:
                self.move(*again['points'][0]); self.page.mouse.click(*again['points'][0]); self.snap(f'{tag}: click the link again')
        return link

    def zoom_to(self, id_, tag):
        self.do("id => TauExplorer.graph.zoomTo(id, false)", id_); self.snap(f'{tag}: camera to {id_}', 400)

    def focus(self, id_, name):
        self.do(FOCUS_ID, id_); self.snap(name)

    def key(self, key, name, wait=250):
        self.page.keyboard.press(key); self.snap(name, wait)


# ----- the sequences ---------------------------------------------------------------------------------------------

def seq_overview(r):
    """Roadmaps hovered at the overview, their links hovered and chosen, roadmap to roadmap with no stop between."""
    r.off('loaded, pointer on the bare map')
    picks = r.hover_objects('constellation', 5, 'overview', linked=True)
    r.off()
    need(len(picks) >= 3, 'fewer than three roadmaps whose mark takes the pointer')
    r.onto_link(picks[0], 'overview', click=True)
    r.off('off the link')
    r.move(picks[1]['x'], picks[1]['y']); r.move(picks[2]['x'], picks[2]['y']); r.snap('roadmap to roadmap directly')
    r.move(picks[1]['x'], picks[1]['y']); r.snap('and back')
    # Over many roadmaps with no wait between moves.
    many = r.ev(PICK, ['constellation', 20, True])
    for p in many: r.page.mouse.move(p['x'], p['y'])
    r.snap(f'rapid hover over {len(many)} roadmaps', 500)
    r.off()


def seq_tauceti(r):
    """The Tau Ceti page: roadmaps hovered, a link chosen."""
    r.off('loaded')
    picks = r.hover_objects('constellation', 3, 'tauceti', linked=True)
    need(picks, 'no roadmap whose mark takes the pointer')
    r.onto_link(picks[0], 'tauceti', click=True)
    r.off()


def click_name(r, kind, what, wait):
    """Click the first name of a kind (field, galaxy) that takes the pointer."""
    names = r.ev(NAMES, kind)
    need(names, f'no {kind} name that takes the pointer')
    n = names[0]
    r.move(n['x'], n['y']); r.page.mouse.click(n['x'], n['y']); r.snap(f'click {kind} name {n["id"]} ({what})', wait)


def seq_names(r):
    """Area and field names hovered, at the overview and inside the largest area; a field's name clicked (the camera
    goes to the field) and an area's name clicked (the area is selected)."""
    r.off('loaded')
    for kind in ['galaxy', 'field']:
        names = r.ev(NAMES, kind)
        for n in names[:1]: r.move(n['x'], n['y']); r.snap(f'hover {kind} name {n["id"]}')
        r.off()
    area = r.ev("() => TauExplorer.getUniverse().galaxies.slice().sort((a, b) => b.count - a.count || (a.id < b.id ? -1 : 1))[0].id")
    r.zoom_to(area, 'area')
    for n in r.ev(NAMES, 'galaxy')[:1]: r.move(n['x'], n['y']); r.snap(f'inside the area: hover area name {n["id"]}')
    picks = r.hover_objects('constellation', 3, 'inside the area', linked=True)
    need(picks, 'no roadmap in the area whose mark takes the pointer')
    r.onto_link(picks[0], 'inside the area', click=True)
    r.off()
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('camera back to the overview', 400)
    click_name(r, 'field', 'the camera goes to the field', 600)
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('camera back to the overview', 400)
    click_name(r, 'galaxy', 'the area is selected', 1800)
    r.key('Escape', 'Escape clears the selection', 1500)
    r.off()


def seq_stars(r):
    """Inside a roadmap: its layers hovered and a layer's link chosen. (The published pages draw no planets, so there
    is no layer system to go into.)"""
    rid = r.ev(BIG_ROADMAP)
    r.zoom_to(rid, 'roadmap')
    stars = r.hover_objects('star', 4, 'roadmap', linked=True)
    need(stars, f'no layer of {rid} whose mark takes the pointer')
    r.onto_link(stars[0], 'layer link', click=True)
    r.off()


def seq_focus(r):
    """Keyboard: focus, Tab and Shift+Tab over the roadmaps; a link focused and chosen with Enter."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 2, True])
    need(picks, 'no roadmap whose mark takes the pointer')
    r.focus(picks[0]['id'], f'focus() on roadmap {picks[0]["id"]}')
    for i in range(3): r.key('Tab', f'Tab {i + 1}')
    r.key('Shift+Tab', 'Shift+Tab')
    r.do(BLUR); r.snap('blur')
    r.move(picks[0]['x'], picks[0]['y']); r.snap(f'hover {picks[0]["id"]}')
    r.do("id => { const h = [...document.querySelectorAll('#graph path.tau-link-hit')].find(h => h.getAttribute('data-source') === id || h.getAttribute('data-target') === id); if (h) h.focus(); }", picks[0]['id'])
    r.snap('focus() on its first link')
    r.key('Enter', 'Enter on the link (its card)')
    r.key('Tab', 'Tab from the link')
    # The pointer onto another roadmap while one has the focus.
    if len(picks) > 1: r.move(picks[1]['x'], picks[1]['y']); r.snap(f'pointer onto {picks[1]["id"]} while another has the focus')
    r.do(BLUR); r.snap('blur')
    r.off()


def seq_selected(r):
    """A roadmap clicked (selected, its panel open), others hovered and focused while it stays selected; Escape."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 3, True])
    need(picks, 'no roadmap whose mark takes the pointer')
    o = picks[0]
    r.move(o['x'], o['y']); r.page.mouse.click(o['x'], o['y']); r.snap(f'click roadmap {o["id"]} (selected, panel open)', 1800, export=True)
    r.off('pointer off, the selection stays')
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('camera to the overview, selection kept', 500)
    others = r.ev(PICK, ['constellation', 2, True])
    for p in others: r.move(p['x'], p['y']); r.snap(f'hover {p["id"]} while {o["id"]} is selected')
    r.off()
    me = r.ev(POINT, o['id'])
    if me: r.onto_link(me, 'selected roadmap', click=True)
    r.off()
    need(others, 'no roadmap whose mark takes the pointer at the overview')
    r.focus(others[-1]['id'], 'focus() on another roadmap while selected')
    r.key('Tab', 'Tab while selected')
    r.do(BLUR); r.snap('blur')
    r.key('Escape', 'Escape clears the selection', 1500)
    r.off()


def seq_camera(r):
    """Pan by dragging from a hovered roadmap, wheel zoom over one, a fast sweep with no waits."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 2, True])
    need(picks, 'no roadmap whose mark takes the pointer')
    x, y = picks[0]['x'], picks[0]['y']
    r.move(x, y); r.snap(f'hover {picks[0]["id"]}')
    r.page.mouse.down()
    for i in range(1, 11): r.page.mouse.move(x + 18 * i, y + 9 * i); r.settle()
    r.page.mouse.up(); r.snap('pan by dragging from the hovered roadmap', 400)
    picks = r.hover_objects('constellation', 2, 'after the pan', linked=True)
    need(picks, 'no roadmap whose mark takes the pointer after the pan')
    r.move(picks[0]['x'], picks[0]['y'])
    for _ in range(3): r.page.mouse.wheel(0, -120); r.settle(60)
    r.snap('wheel zoom in over a hovered roadmap', 400)
    r.hover_objects('constellation', 2, 'after the zoom', linked=True)
    box = r.ev("() => { const b = TauExplorer.graph.svg.node().getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }")
    for i in range(80):
        t = i / 79; r.page.mouse.move(box[0] + box[2] * (.1 + .8 * t), box[1] + box[3] * (.3 + .4 * ((i % 10) / 9)))
    r.snap('a fast sweep (no waits between moves)', 500)
    r.off()


def seq_disk(r):
    """The Mathlib disk: the sun hovered (the disk peeks), clicked (it opens), its items hovered and one chosen; the
    keyboard from it to the next item, which Enter chooses."""
    r.off('loaded')
    sun = r.ev(SUN)
    need(sun, 'no Mathlib disk on this page')
    r.move(*sun); r.snap('hover the sun (the disk peeks)', 700)
    for p in r.ev(PICK, ['constellation', 2, True]): r.move(p['x'], p['y']); r.snap(f'from the sun to {p["id"]}', 600)
    r.move(*sun); r.page.mouse.click(*sun); r.snap('click the sun (the disk opens)', 1500)
    for o in r.ev(DISK_PICK, [3, 0]): r.move(o['x'], o['y']); r.snap(f'open disk: hover item {o["id"]}')
    r.off()
    items = r.ev(DISK_PICK, [3, 0])
    need(items, 'no disk item in reach on the open disk')
    o = items[0]; r.move(o['x'], o['y']); r.page.mouse.click(o['x'], o['y']); r.snap(f'click disk item {o["id"]} (selected)', 1500, export=True)
    r.off('pointer off, the disk item selected')
    for p in items[1:]: r.move(p['x'], p['y']); r.snap(f'hover {p["id"]} while a disk item is selected')
    r.off()
    r.focus(o['id'], f'focus() on the selected item {o["id"]}')
    r.key('Tab', 'Tab to the next disk item')
    r.key('Enter', 'Enter on it (selects it)', 1500)
    r.key('Escape', 'Escape', 1500)
    r.off()


def seq_phone(r):
    """A phone: a roadmap tapped (selected; opened where no link is in reach), its link tapped twice, another roadmap tapped. The link taps are required
    (the minimum of 4 steps counts them: without them the sequence takes at most 3). The tap on another roadmap runs
    only where one is left in the finger's reach beside the open panel (on today's pages none is): when it does not
    run, the output says "tap on another roadmap skipped", so that it is seen."""
    r.snap('loaded (phone)')
    picks = r.ev(PICK, ['constellation', 3, True])
    need(picks, 'no roadmap whose mark takes the pointer')
    o = picks[0]
    r.page.touchscreen.tap(o['x'], o['y']); r.snap(f'tap roadmap {o["id"]} (selected)', 1800, export=True)
    link = r.ev(LINK, [o['id'], [.5, .4, .3, .2, .12, .08, .6], 0])
    if not link:  # a first tap selects where the camera is, so its links can be too short to reach: opened with a second tap
        p = r.ev(POINT, o['id'])
        if p: r.page.touchscreen.tap(p['x'], p['y'])
        else: r.do("id => TauExplorer.openItem(id)", o['id'])  # under the panel the first tap opened: as a search result opens it
        r.snap(f'{o["id"]} opened (%s)' % ('a second tap' if p else 'by the page: it lies under the panel'), 1800, export=True)
        link = r.ev(LINK, [o['id'], [.5, .4, .3, .2, .12, .08, .6], 0])
    need(link, f'no link of {o["id"]} in reach after the tap')
    r.page.touchscreen.tap(*link['points'][0]); r.snap(f'tap its link {link["source"]} -> {link["target"]} (card)', 600, export=True)
    r.page.touchscreen.tap(*link['points'][0]); r.snap('tap the link again', 600)
    others = r.ev(PICK, ['constellation', 2, True])[1:]
    for p in others: r.page.touchscreen.tap(p['x'], p['y']); r.snap(f'tap another roadmap {p["id"]}', 1800)
    if not others:
        r.notes.append('tap on another roadmap skipped: none in reach beside the panel')


def seq_coarse_focus_selected(r):
    """A coarse pointer (a phone): keyboard focus moving over roadmaps while one is selected. There the highlight
    follows the selection, not the focus, so the focus changes only which roadmap is marked hovered."""
    r.snap('loaded (phone)')
    picks = r.ev(PICK, ['constellation', 4, True])
    need(picks, 'no roadmap to tap')
    o = picks[0]
    r.page.touchscreen.tap(o['x'], o['y']); r.snap(f'tap roadmap {o["id"]} (selected)', 1800)
    r.focus(o['id'], f'focus() on the selected roadmap {o["id"]}')
    for i in range(3): r.key('Tab', f'Tab {i + 1} while selected')
    r.key('Shift+Tab', 'Shift+Tab while selected')
    r.do(BLUR); r.snap('blur while selected')
    r.focus(o['id'], 'focus() on the selected roadmap again')
    r.key('Tab', 'Tab while selected, again')
    r.key('Enter', 'Enter on the focused roadmap (selects it)', 1800)
    r.key('Tab', 'Tab while the new one is selected')
    r.do(BLUR); r.snap('blur')


def seq_disk_active_items(r):
    """Mathlib disk items that exist only while highlighted: a header item (tier 2), drawn far out only while it is
    the one highlighted, appears and disappears as the pointer and the focus move away and back, the camera still;
    with it selected, the camera panned and zoomed down to the least scale (disk_camera); Tab and Shift+Tab over the
    disk's items. (First, a field's name clicked: the one name click of --quick, here because this sequence runs with reduced motion
    and the click makes the camera travel.)"""
    r.off('loaded')
    click_name(r, 'field', 'the camera goes to the field', 600)
    need(r.ev(INTO_DISK, [2.6, -2.2]), 'no Mathlib disk on this page')
    r.snap('disk open, camera in close (header items drawn)', 600)
    items = r.ev(DISK_PICK, [6, 2])
    need(items, 'no Mathlib header item (tier 2) in reach')
    t = items[0]
    r.move(t['x'], t['y']); r.snap(f'hover header item {t["id"]}')
    r.page.mouse.click(t['x'], t['y']); r.snap(f'click {t["id"]} (selected)', 1500)
    r.off('pointer off')
    framed = "() => { const g = TauExplorer.graph; g.travel(g.diskTransform(), false); }"
    r.do(framed)
    r.snap('camera back out to the framed disk (header items not drawn, but for the selected one)', 600)
    disk_camera(r, t['id'])
    r.do(framed); r.snap('camera back to the framed disk', 600)
    marks = r.ev(DISK_PICK, [3, 1])
    for m in marks[:2]:
        r.move(m['x'], m['y']); r.snap(f'hover landmark {m["id"]} while {t["id"]} is selected')
        r.off(f'pointer off {m["id"]}')
    need(marks, 'no Mathlib landmark in reach on the framed disk')
    r.focus(marks[0]['id'], f'focus() on landmark {marks[0]["id"]}')
    r.key('Tab', 'Tab to the next disk item')
    r.key('Tab', 'Tab to the one after')
    r.key('Shift+Tab', 'Shift+Tab back')
    r.do(BLUR); r.snap('blur')
    sun = r.ev(SUN)
    need(sun, 'no sun')
    r.move(*sun); r.snap('hover the sun'); r.off()
    r.key('Escape', 'Escape clears the selection', 1500)
    r.off()


def disk_camera(r, selected):
    """With a disk item selected, on the framed disk: the camera panned by dragging until the item leaves the view (its
    ring goes with it) and back (it comes back, still selected); wheel zoom in over it (the stars grow) and out below
    the framing scale (they are held at their least size; only the rings follow the scale), then out to the least scale
    the zoom allows, where a landmark the pointer reaches at its centre is hovered."""
    at = r.ev(DISK_POINT, selected)
    need(at, f'the selected item {selected} is not drawn on the framed disk')
    box = r.ev("() => { const b = TauExplorer.graph.svg.node().getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }")
    # Towards the edge the item is nearer, until it is 60 px past it: at most half the chart's width and 60 px. The drag
    # starts in the third of the chart away from that edge, and the drag back in the third on the other side, so both
    # stay in the chart whatever the item's place (on a chart at least 430 px wide).
    right = at[0] > box[0] + box[2] / 2
    dx = round(box[0] + box[2] - at[0] + 60 if right else -(at[0] - box[0] + 60), 2)

    def drag(dx, name):
        start = r.ev(BARE, [.03, .35] if dx > 0 else [.65, .97])
        need(start, 'no bare point to drag the map from')
        x, y = start
        need(box[0] + 2 < x + dx < box[0] + box[2] - 2, f'the drag ({dx:.0f} px from {x:.0f}) leaves the chart')
        r.page.mouse.move(x, y); r.settle(); r.page.mouse.down()
        for i in range(1, 11): r.page.mouse.move(x + dx * i / 10, y); r.settle()
        r.page.mouse.up(); r.snap(name, 400)
    drag(dx, f'pan by dragging until {selected} (selected) leaves the view')
    drag(-dx, f'pan back: {selected} in view again, still selected')
    at = r.ev(DISK_POINT, selected)
    need(at, f'{selected} is not drawn after the pan back')
    r.move(*at)
    for _ in range(3): r.page.mouse.wheel(0, -120); r.settle(60)
    r.snap(f'wheel zoom in over {selected} (the stars grow)', 400)
    for _ in range(6): r.page.mouse.wheel(0, 120); r.settle(60)
    r.snap('wheel zoom out below the framing scale (the stars held)', 400)
    for _ in range(4): r.page.mouse.wheel(0, 600); r.settle(60)
    r.snap('wheel zoom out to the least scale', 400)
    need(r.ev("() => TauExplorer.graph.transform.k === TauExplorer.graph.zoom.scaleExtent()[0]"), 'the wheel did not reach the least scale')
    # Inactive landmarks at their centre: the pointer reaches each (DISK_PICK tests it, both pages must agree).
    marks = [m for m in r.ev(DISK_PICK, [3, 1]) if m['id'] != selected]
    need(marks, 'no Mathlib landmark the pointer reaches at the least scale')
    r.move(marks[0]['x'], marks[0]['y']); r.snap(f'at the least scale: hover landmark {marks[0]["id"]}')
    r.off('pointer off at the least scale')


def seq_same_frame(r):
    """A full render and a highlight paint requested in the same frame: a layer's progress set by hand (which
    recolours the map) and the pointer entering or leaving an area's name, in one task, in either order. The full
    render must win."""
    r.off('loaded')
    stages = r.ev("""(rid) => { const u = TauExplorer.getUniverse(); return u.byId.get(rid).starIds.map(id => (""" + STAGE_OF + """)(id)).filter(Boolean).slice(0, 2); }""", r.ev(BIG_ROADMAP))
    areas = r.ev("() => [...document.querySelectorAll('#graph g.tau-label-galaxy')].map(el => el.getAttribute('data-label-for')).slice(0, 2)")
    picks = r.ev(PICK, ['constellation', 1, True])
    need(len(stages) == 2, 'fewer than two layers with progress records'); need(len(areas) == 2, 'fewer than two area names')
    (sa, sb), (n1, n2) = stages, areas
    need(picks, 'no roadmap whose mark takes the pointer')
    r.move(picks[0]['x'], picks[0]['y']); r.snap(f'hover roadmap {picks[0]["id"]}')
    r.off()
    # A progress change takes every roadmap's element out and asks for a full render; an area's name stays. The
    # pointer entering and leaving it is dispatched from the page's script, since a real pointer move cannot be put in
    # the same frame as a script's call for certain.
    pointer = "(area, type) => document.querySelector('#graph g.tau-label[data-label-for=\"' + CSS.escape(area) + '\"]').dispatchEvent(new MouseEvent(type))"
    r.do("([stage, area]) => { const pointer = " + pointer + "; TauExplorer.progress.setStage(stage, 'complete'); pointer(area, 'mouseenter'); }", [sa, n1])
    r.snap(f'same frame: progress of {sa} set, then the pointer enters the name of {n1}', 700)
    r.do("([stage, a, b]) => { const pointer = " + pointer + "; pointer(a, 'mouseleave'); pointer(b, 'mouseenter'); TauExplorer.progress.setStage(stage, 'in_progress'); }", [sb, n1, n2])
    r.snap(f'same frame: the pointer from the name of {n1} to that of {n2}, then progress of {sb} set', 700)
    r.do("([s1, s2, area]) => { const pointer = " + pointer + "; TauExplorer.progress.resetStage(s1); pointer(area, 'mouseleave'); TauExplorer.progress.resetStage(s2); }", [sa, sb, n2])
    r.snap('same frame: both reset around the pointer leaving the name', 700)
    r.off()


# name, path, viewport, coarse (touch emulation), reduced motion, in --quick, at least this many steps, sequence.
#
# Reduced motion wherever a step makes the camera travel (a click, tap or Enter that selects travels to what it
# selects) or opens the disk: a name first measured mid-travel has a width that depends on the scale then, and differs
# in its last digits between two runs of the same build. The sequences that keep motion move the camera only without
# animation (zoomTo and fitAll with animate false, a drag, wheel notches) and choose links and names, which open a card
# and do not travel; four passes of the same build against itself were equal there.
#
# The minimum step counts are what the sequences take on today's pages; a sequence that takes fewer has skipped part
# of what it is for, and that is an error of the check (exit status 3), not a pass.
SEQUENCES = [
    ('overview', '/atlas/', DESKTOP, False, False, True, 15, seq_overview),
    ('coarse-focus-selected', '/atlas/', PHONE, True, True, True, 13, seq_coarse_focus_selected),
    ('disk-active-items', '/atlas/', DESKTOP, False, True, True, 26, seq_disk_active_items),
    ('same-frame', '/atlas/', DESKTOP, False, False, True, 7, seq_same_frame),
    ('names', '/atlas/', DESKTOP, False, True, False, 18, seq_names),
    ('stars', '/atlas/', DESKTOP, False, False, False, 9, seq_stars),
    ('focus', '/atlas/', DESKTOP, False, False, False, 12, seq_focus),
    ('selected', '/atlas/', DESKTOP, False, True, False, 14, seq_selected),
    ('camera', '/atlas/', DESKTOP, False, False, False, 8, seq_camera),
    ('disk', '/atlas/', DESKTOP, False, True, False, 16, seq_disk),
    ('phone', '/atlas/', PHONE, True, True, False, 4, seq_phone),
    ('tauceti', '/atlas/tauceti/', DESKTOP, False, False, False, 8, seq_tauceti),
]


# ----- serving, running, reporting -------------------------------------------------------------------------------

def serve(site):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f'http://127.0.0.1:{server.server_address[1]}'


def run(sides, origins, path, viewport, coarse, still, fn, past=False):
    """One sequence on both pages, in lock-step. Returns (steps, where, problems, notes, run): problems None when the
    sequence went to its end (every step equal, or with --past-structure some differing in structure only, in
    run.structure), else the first difference; raises CheckError or Precondition when the check cannot do its work."""
    base, head = sides
    r = Run(base, head, still, past)
    try:
        boxes = [side.submit(lambda s, o=origin: s.open(o, path, viewport, coarse, still)) for side, origin in zip(sides, origins)]
        for box in boxes:
            if not box['done'].wait(600):
                raise CheckError('a page did not finish loading within 600 s')
        if 'error' in boxes[0]:
            e = boxes[0]['error']
            raise e if isinstance(e, (Precondition, CheckError)) else CheckError(f'base page did not load: {type(e).__name__}: {str(e)[:600]}')
        if 'error' in boxes[1]:
            return 0, 'at the start', [f'head page did not load: {type(boxes[1]["error"]).__name__}: {str(boxes[1]["error"])[:600]}'], [], r
        fn(r)
        return r.count, None, None, r.notes, r
    except Differs as d:
        return r.count, r.where, d.problems, r.notes, r
    finally:
        for side in sides:
            side.submit(lambda s: s.close())['done'].wait(120)


def main():
    ap = argparse.ArgumentParser(description='Compare the Atlas of two built sites in the browser, step by step. '
                                 'Exit status: 0 every step equal, 1 the pages differ (with --past-structure: in behaviour), 2 bad arguments, '
                                 '3 the check could not run as it should, 5 (--past-structure only) only the structure differs.')
    ap.add_argument('--base', type=Path, help='the reference site (the folder served at /, holding atlas/index.html)')
    ap.add_argument('--head', type=Path, help='the site under test')
    ap.add_argument('--quick', action='store_true', help='only the short subset')
    ap.add_argument('--only', help='comma-separated sequence names')
    ap.add_argument('--report', type=Path, help='write the outcome of every sequence as JSON')
    ap.add_argument('--fail-fast', action='store_true', help='stop at the first sequence that differs')
    ap.add_argument('--past-structure', action='store_true', help='a step whose only difference is in the chart\'s DOM as written (or the export\'s text) '
                    'does not end its sequence; behaviour, with the chart as drawn, is still compared at every step (exit status 5 when only the structure differs)')
    ap.add_argument('--list', action='store_true', help='list the sequences and exit')
    ap.add_argument('--verbose', action='store_true', help='print every step as it is recorded')
    args = ap.parse_args()
    global VERBOSE
    VERBOSE = args.verbose
    if args.list:
        for name, path, vp, coarse, still, quick, least, fn in SEQUENCES:
            print(f'{name:24s} {path:16s} {vp[0]}x{vp[1]}{" touch" if coarse else ""}{" reduced-motion" if still else ""}{" (quick)" if quick else ""}  {fn.__doc__.split(".")[0].strip()}')
        return 0
    if not args.base or not args.head:
        ap.error('--base and --head are required')
    for site in (args.base, args.head):
        if not (site / 'atlas' / 'index.html').is_file():
            ap.error(f'{site}: no atlas/index.html (give the folder served at /)')
    only = set(args.only.split(',')) if args.only else None
    unknown = (only or set()) - {s[0] for s in SEQUENCES}
    if unknown:
        ap.error(f'unknown sequence(s): {", ".join(sorted(unknown))}')
    chosen = [s for s in SEQUENCES if (s[0] in only if only else (s[5] or not args.quick))]

    report, failed, structural, error, t0 = [], 0, 0, None, time.time()
    servers, sides = [serve(args.base), serve(args.head)], []
    try:
        sides = [Side('base'), Side('head')]
        for name, path, viewport, coarse, still, quick, least, fn in chosen:
            t = time.time()
            try:
                steps, where, problems, notes, r = run(sides, [o for _, o in servers], path, viewport, coarse, still, fn, args.past_structure)
                if not problems and steps < least:
                    raise CheckError(f'it took {steps} steps, fewer than the {least} it takes when it does all it is for')
            except (CheckError, Precondition) as e:
                error = f'{name}: {e}'
                report.append({'sequence': name, 'ok': False, 'error': str(e)})
                print(f'ERROR {error}', flush=True)
                break
            errors = {side.label: list(side.errors) for side in sides}
            problems = list(problems or [])
            # An error the head's page throws and the base's does not is a difference even where everything compared
            # agrees; so is one the base throws that the head does not, or throws differently.
            if errors['base'] != errors['head']:
                problems.append(f'page errors: base {errors["base"][:3]} / head {errors["head"][:3]}')
            entry = {'sequence': name, 'steps': steps, 'where': where, 'seconds': round(time.time() - t, 1), 'ok': not problems, 'problems': problems, 'page_errors': errors, 'notes': notes}
            if args.past_structure:
                entry['ok'] = not problems and not r.structure
                entry.update({'outcome': 'behaviour differs' if problems else 'structure differs' if r.structure else 'equal',
                              'steps_equal': r.equal, 'steps_structure_differs': [s['step'] for s in r.structure], 'structure_steps': r.structure,
                              'first_behaviour_difference': {'where': where or f'after its {steps} steps', 'problems': problems} if problems else None})
            report.append(entry)
            # The same errors on both: the base's page already fails, so the check cannot vouch for the head's (exit
            # status 3), though the change did not cause them.
            if errors['base'] and errors['base'] == errors['head']:
                entry['ok'] = False
                error = f'{name}: the base page already throws errors, the head the same ones, so the check cannot vouch for the head: {errors["base"][:3]}'
                for problem in problems: print('      ' + problem, flush=True)
                print(f'ERROR {error}', flush=True)
                break
            # With --past-structure: how many steps were equal and which differed in structure only, before the end or
            # the first difference in behaviour.
            tally = ''
            if args.past_structure:
                tally = f'{r.equal} steps equal, {len(r.structure)} with only the structure differing' + (
                    f' (steps {", ".join(str(s["step"]) for s in r.structure)}: {", ".join(sorted({k for s in r.structure for k in s["differs"]}))})' if r.structure else '')
            if problems:
                failed += 1
                print(f'FAIL {name}: {"behaviour differs " if args.past_structure else ""}{where or f"after its {steps} steps"}:', flush=True)
                for problem in problems: print('      ' + problem, flush=True)
                if tally: print(f'      before it: {tally}', flush=True)
            elif r.structure:
                structural += 1
                first = r.structure[0]
                print(f'STRUCT {name}: structure differs, behaviour equal: {steps} steps, {tally} ({entry["seconds"]} s)' + ''.join(f'; {n}' for n in notes), flush=True)
                print(f'      the first, at step {first["step"]}, "{first["name"]}":', flush=True)
                for problem in first.get('first') or ['(the texts read again are equal)']: print('      ' + problem, flush=True)
            else:
                print(f'ok   {name}: {steps} steps equal ({entry["seconds"]} s)' + ''.join(f'; {n}' for n in notes), flush=True)
            if failed and args.fail_fast: break
    except CheckError as e:
        error = error or str(e)
        print(f'ERROR {error}', flush=True)
    except Exception as e:  # the browser or its driver failed
        error = error or f'{type(e).__name__}: {e}'
        print(f'ERROR {error}', flush=True)
    finally:
        for side in sides: side.stop()
        for server, _ in servers: server.shutdown()
        if args.report:
            args.report.write_text(json.dumps({'status': status(error, failed, structural), 'error': error, 'past_structure': args.past_structure, 'sequences': report}, indent=1))
    said = (f'{failed} where behaviour differs, {structural} where only the structure differs' if args.past_structure else f'{failed} with differences')
    print(f'{len(report)} sequences, {sum(e.get("steps", 0) for e in report)} steps, {said}{", stopped by an error" if error else ""} ({time.time() - t0:.0f} s)')
    return status(error, failed, structural)


def status(error, failed, structural):
    return 3 if error else 1 if failed else 5 if structural else 0


if __name__ == '__main__':
    sys.exit(main())
