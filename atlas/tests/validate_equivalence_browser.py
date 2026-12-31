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

--renderers A,B --site SITE [--scope picking] [--gpu [--chrome PATH]] (A and B each svg or gl) runs the
sequences on one site with #renderer=A as the base and #renderer=B as the head. Neither page's DOM is read for the
record (the SVG page's elementFromPoint gives the cursor at the pointer, the reference); each step records instead,
through the query API both renderers offer (NEUTRAL):
  - state:    as above, the focus as { id, kind } (an object's stop or mark, else { id: null, kind: <tag> });
  - query:    debugState()'s selection, hover, focus, camera, visible counts, disk state, names' and resolved flags
              and labelBoxes (boxes' x and w within 1.1 px, y and h within 0.01 px, as the GL suite's names checks);
  - stops:    tabStops() as (id, kind, label), in order (as a set, noted "join order", where the SVG's DOM order is not
              its own scene order);
  - reach:    pick() on the 48 px grid, (id, tier) per point;
  - pointer:  at the checker's last mouse position, the cursor and tooltipOf(pick().id) (and on `tip` steps the GL
              tooltip element's text after a rest);
  - tooltips: tooltipOf() of every object in reach.
The probes (PICK, POINT, DISC_FREE, NAMES, BARE, EMPTY, SUN) run on the base page only; the head's pick() at every point they
give must equal the base's ("probe disagrees" otherwise). The SVG page's names are brought to fully measured before
each record, and the GL page's keyboard stops to rest (debugState().gl.stops.pending false). --scope picking leaves out
links (the SVG page's edgeIndex emptied), disk items (grid points and stops) and the sequences that need them.
--renderers svg,svg proves the mode itself: the same page on both sides must be equal at every step.

Recorded SVG base (GL mode, base svg: svg_tape.py): --svg-refs auto|record|use|off (default off: live). Each sequence's
conversation with the SVG page (the base) is kept on disk (ATLAS_SVG_REFS, else atlas/tmp/svg-refs, folder
equivalence) under a key of this file and svg_tape.py, the sequence, the scope, the renderers, the SVG page without its GL scripts and the
base's browser and flags, and played back on a later run: the base's browser is then not started, and each step's
base record, probe and answer is the recorded one; the GL page is driven live as before. A call the record does not
hold at that place (the sequence asks the base something else: Run.measured's re-seeded names with other GL widths,
a branch taken differently), a file the SVG page loaded that has changed, or a comparison of the two pages' clocks
(clicksSuppressed read on either side of a deadline: the recorded page's clock is another run's) makes the sequence
run again live and record anew. Sequences that use the base page in ways a record cannot hold (pinch: a CDP
session) are recorded as such and always run live. auto: play back where a record is, else live and record;
record: always live, recording; use: play back, else live without recording; off: always live.
--svg-refs-check N: N of the sequences played back (at random) run again live afterwards; a sequence whose outcome
(ok, steps, problems) differs fails the run. The number audited is printed and in the report: none when nothing was
played back.

Determinism: the page asks GitHub for open pull requests (the live stars) and loads a web font; every request off the
local server is refused, on both pages alike, so the live stars are off. Pointer moves wait until the page has no
frame pending, so a move never depends on how fast a page draws. Sequences in which a step makes the camera travel
or opens the Mathlib disk run with reduced motion, so that it happens at once instead of over frames that would vary
from run to run (see SEQUENCES).
"""
import argparse
import functools
import http.server
import os
import json
import math
import re
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import svg_tape  # noqa: E402
from svg_tape import TapeMiss  # noqa: E402

DESKTOP, PHONE = (1500, 950), (390, 844)
VERBOSE = False
# --renderers A,B (the GL mode): (base, head), else None; --scope (picking, links, disk), else None.
RENDERERS = None
SCOPE = None
# The pointer hit grid's spacing, in CSS pixels: about 600 points on the desktop chart. Each point is a hit test over
# thousands of elements; a 24 px grid took 1.5 s a step, 48 px takes a quarter of that.
HIT_GRID = 48
MIN_DOM = 100_000
CHROME = None  # --chrome: the browser for GL pages with --gpu
TAPE_PLAYING = [None]  # the tape the base page is played back from (neutral_diff: no cross-page clock comparison)
TAPE_RECORDING = [None]  # the tape the base page is recorded on (a sequence that compares the clocks: not replayable)

# ----- in-page probes --------------------------------------------------------------------------------------------

# Wait until no frame is pending (renderScheduled) and two more frames have passed.
SETTLE = """async () => { const frame = () => new Promise(r => requestAnimationFrame(r));
  for (let i = 0; i < 120; i++) { await frame(); const g = TauExplorer.graph; if (!g.renderScheduled) { await frame(); if (!TauExplorer.graph.renderScheduled) return i; } }
  return -1; }"""

# After a map drag the page keeps the wide scene it slid until it has been idle for half a second (graph.js, releasePan), then
# draws the narrow one in the next frame. A record read in that one frame has the wide scene's DOM on one page only, so a
# step waits for the end of it (SETTLE then waits for the frame).
SLID = """async () => { for (let i = 0; i < 240 && TauExplorer.graph.wide && TauExplorer.graph.released; i++) await new Promise(r => requestAnimationFrame(r)); }"""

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

# A roadmap's screen point where the pointer reaches its disc itself: its middle first, then rings at .3, .6 and .9 of its
# radius (links are picked before the disc of an open roadmap, and a selected one's links can cross its middle).
DISC_FREE = """(id) => { const g = TauExplorer.graph, n = TauExplorer.getUniverse().byId.get(id), r = g.svg.node().getBoundingClientRect(), t = g.transform;
  if (!n || !Number.isFinite(n.x)) return null;
  const pts = [[0, 0]]; [.3, .6, .9].forEach(f => { for (let i = 0; i < 16; i++) pts.push([Math.cos(i * Math.PI / 8) * n.r * f, Math.sin(i * Math.PI / 8) * n.r * f]); });
  for (const [dx, dy] of pts) { const x = r.left + (n.x + dx) * t.k + t.x, y = r.top + (n.y + dy) * t.k + t.y;
    if (x < r.left + 30 || x > r.right - 30 || y < r.top + 30 || y > r.bottom - 30) continue;
    const owner = (document.elementFromPoint(x, y) || document.body).closest('[data-node-id]');
    if (owner && owner.getAttribute('data-node-id') === id && !owner.classList.contains('tau-label')) return { id, x, y }; }
  return null; }"""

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
# A point of the sun where the pointer reaches the sun itself (its centre first, then rings at .3 and .6 of its radius):
# a link or name over its centre leaves another point.
SUN_FREE = """() => { const el = document.querySelector('#graph .tau-core-hit'); if (!el) return null; const b = el.getBoundingClientRect(), cx = b.left + b.width / 2, cy = b.top + b.height / 2, r = Math.min(b.width, b.height) / 2;
  const pts = [[cx, cy]]; [.3, .6].forEach(f => { for (let i = 0; i < 8; i++) pts.push([cx + Math.cos(i * Math.PI / 4) * r * f, cy + Math.sin(i * Math.PI / 4) * r * f]); });
  const p = pts.find(([x, y]) => { const e = document.elementFromPoint(x, y); return e && (e === el || e.closest('.tau-core-hit') === el); });
  return p ? [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100] : null; }"""
# The probes that read the page's DOM: in GL mode they run on the base page only (Run.ev).
# The disk's probes read the SVG page's DOM too (its items' groups): the base's only, the head's pick() checked there.
PROBES = {PICK, POINT, DISC_FREE, NAMES, BARE, EMPTY, SUN, SUN_FREE, DISK_PICK, DISK_POINT}
FOCUS_ID = """(id) => { const el = document.querySelector('#graph [data-node-id="' + CSS.escape(id) + '"][tabindex]'); if (el) el.focus(); return !!el; }"""
BLUR = "() => document.activeElement && document.activeElement.blur()"
# The roadmap with the most links among those with at least four layers (ties by id).
BIG_ROADMAP = """() => { const u = TauExplorer.getUniverse(), deg = new Map(); u.starEdges.forEach(e => deg.set(e.source, (deg.get(e.source) || 0) + 1));
  const c = u.constellations.filter(c => !c.unmapped && c.starIds.length >= 4).map(c => [c, c.starIds.reduce((s, id) => s + (deg.get(id) || 0), 0)]).sort((a, b) => b[1] - a[1] || (a[0].id < b[0].id ? -1 : 1));
  return c.length ? c[0][0].id : null; }"""
# The first n such roadmaps, in that order.
BIG_ROADMAPS = """(n) => { const u = TauExplorer.getUniverse(), deg = new Map(); u.starEdges.forEach(e => deg.set(e.source, (deg.get(e.source) || 0) + 1));
  return u.constellations.filter(c => !c.unmapped && c.starIds.length >= 4).map(c => [c, c.starIds.reduce((s, id) => s + (deg.get(id) || 0), 0)]).sort((a, b) => b[1] - a[1] || (a[0].id < b[0].id ? -1 : 1)).slice(0, n).map(x => x[0].id); }"""
# The progress record's id for a map object (the layer a star stands for), or null.
STAGE_OF = """(id) => { const P = TauExplorer.progress, n = TauExplorer.getUniverse().byId.get(id);
  return [id, id.replace(/^[a-z]+:/, ''), n && n.stageId, n && n.stage && n.stage.id, n && n.layerId, n && n.sourceId].filter(Boolean).find(x => P.stages.has(x)) || null; }"""
# The disk open with no motion, the camera on it at `f` times its framing scale, a little off the sun at angle `a`.
INTO_DISK = """([f, a]) => { const g = TauExplorer.graph, d = g.universe.disk; if (!d) return false; if (g.diskState !== 'open') g.setDisk('open', false);
  const k = g.diskTransform().k * f, px = Math.cos(a) * d.outer * .5, py = Math.sin(a) * d.outer * .5;
  g.travel(d3.zoomIdentity.translate(g.width / 2 - px * k, g.height / 2 - py * k).scale(k), false); return true; }"""


# The GL feel options off (graph-gl.js; validate_gl_browser.py, FEEL_OFF): the same switches.
FEEL_OFF = 'window.TauGLEasedWheel = false; window.TauGLTimedTravel = false; window.TauGLQuickFocus = false; window.TauGLSpeckSpread = false; window.TauGLIdleNames = false; window.TauGLDiskNameFade = false; window.TauGLTapReveal = false; window.TauGLDragNoHover = false;'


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
# A GL page's context: SwiftShader in software runs, the machine's GPU with --gpu (validate_gl_browser.py's flags).
GL_SOFTWARE = ['--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--ignore-gpu-blocklist']
GL_GPU = ['--use-gl=angle', '--use-angle=gl-egl', '--ignore-gpu-blocklist', '--enable-gpu']

# ----- the GL mode (--renderers) -----------------------------------------------------------------------------------------

# --scope picking: the SVG page draws no links. Its graph's edge index is emptied at every setUniverse (a wrap of
# TauGraph.prototype.indexEdges installed before the page's scripts run; graph.js is not changed). An init script.
NO_LINKS = """(() => { let kept;
  const empty = () => ({ star: new Map(), constellation: new Map(), related: new Map(), artefact: new Map() });
  Object.defineProperty(window, 'TauGraph', { configurable: true, get: () => kept, set: cls => { kept = cls; if (cls && cls.prototype && cls.prototype.indexEdges) cls.prototype.indexEdges = empty; } }); })();"""
# The GL page the same: its own edge index (gl/links.js, index) emptied, so that it draws, picks and stops at no link
# either and the scope compares the marks, names and their picks with nothing drawn over them on both pages.
NO_LINKS_GL = """(() => { let kept;
  const empty = () => ({ star: new Map(), constellation: new Map(), related: new Map(), artefact: new Map() });
  Object.defineProperty(window, 'TauGLLinks', { configurable: true, get: () => kept, set: links => { kept = links; if (links && links.index) links.index = empty; } }); })();"""
# The SVG page with every shown name measured (placed again until none is due), so that its width
# estimates move no name, hit or hover; the GL page's stops at rest. Then both settle (SETTLE). true when done.
REST = """async (drag) => { const g = TauExplorer.graph, frame = () => new Promise(r => requestAnimationFrame(r));
  if (typeof g.settlePan === 'function') { g.settlePan(true); for (let i = 0; i < 16; i++) { g.settleNames = true; g.render(); if (!g.labelsDue) break; } if (g.labelsDue) return false; }
  else if (!drag) for (let i = 0; i < 120; i++) { const s = g.debugState().gl.stops; if (!s || !s.pending) break; await new Promise(r => setTimeout(r, 50)); if (i === 119) return false; }
  return true; }"""
# One step's record, read through the query API only (no DOM of the chart but the focused element's attributes and,
# for the cursor, the element at the pointer). [grid, mouse [x, y] or null, tip, scope].
NEUTRAL = """async ([grid, mouse, tip, scope]) => { const g = TauExplorer.graph, box = g.chartBox(), a = document.activeElement;
  let focus = { id: null, kind: a ? a.localName : null };
  if (a && a !== g.container && g.container.contains(a)) {
    const hit = typeof g.pickOf === 'function' ? g.pickOf(a) : (a.hasAttribute('data-node-id') ? { id: a.getAttribute('data-node-id'), kind: a.getAttribute('data-kind') } : null);
    focus = hit ? { id: hit.id, kind: hit.kind } : { id: null, kind: a.localName }; }
  const state = { hoveredId: g.hoveredId, selectedId: g.selectedId, hoveredLinkId: g.hoveredLinkId, selectedLinkId: g.selectedLinkId,
    transform: [g.transform.x, g.transform.y, g.transform.k], size: [g.width, g.height], disk: g.diskState || null, focus, app: TauExplorer.getState() };
  const d = g.debugState();
  const query = { selectedId: d.selectedId, hoveredId: d.hoveredId, focus: d.focus, lastFocus: d.lastFocus, busy: d.busy, clicksSuppressed: d.clicksSuppressed, transform: d.transform,
    visible: d.visible, diskState: d.diskState, labelVisible: d.fields.map(f => f.labelVisible), headingVisible: d.galaxies.map(x => x.headingVisible),
    nameVisible: d.constellations.map(c => c.nameVisible), resolved: d.constellations.map(c => c.resolved), labelBoxes: d.labelBoxes };
  const drawn = !!g.universe && (d.gl ? d.gl.frames > 0 : g.container.querySelectorAll('*').length > 500);
  let stops = g.tabStops().map(s => [s.id, s.kind, s.label]);
  // The SVG page's DOM order against its own scene order (graph.visible): equal on a fresh scene.
  let joinOrder = false;
  if (g.visible) { const v = g.visible, kinds = new Set(['core', 'constellation', 'star', 'artefact']);
    const scene = [].concat(g.universe.disk && g.universe.core && g.screenOf(g.universe.core.id) ? [g.universe.core.id] : [], (v.constellations || []).map(n => n.id), (v.stars || []).map(n => n.id), (v.artefacts || []).map(n => n.id));
    const dom = stops.filter(s => kinds.has(s[1])).map(s => s[0]); joinOrder = dom.join('\\n') !== scene.filter(id => dom.includes(id)).join('\\n'); }
  if (scope === 'picking' || scope === 'links') stops = stops.filter(s => s[1] !== 'mathlib');
  const reach = [];
  for (let y = grid / 2; y < box.height; y += grid) for (let x = grid / 2; x < box.width; x += grid) { const p = g.pick(x, y); reach.push([Math.round(box.left + x) + ',' + Math.round(box.top + y), p ? p.id : null, p ? p.tier : null]); }
  let pointer = null;
  if (mouse) { const e = document.elementFromPoint(mouse[0], mouse[1]), p = g.pick(mouse[0] - box.left, mouse[1] - box.top), tipEl = document.querySelector('.tau-gl-tooltip');
    pointer = { coarse: !!g.isCoarse, cursor: e ? getComputedStyle(e).cursor : null, pick: p ? [p.id, p.tier] : null, tooltip: p ? g.tooltipOf(p.id) : null,
      shown: tip && tipEl && tipEl.style.display !== 'none' ? tipEl.textContent : null }; }
  const tooltips = {}; reach.forEach(([, id]) => { if (id !== null && !(id in tooltips)) tooltips[id] = g.tooltipOf(id); });
  const t = g.transform, D = g.universe && g.universe.disk, fit = typeof g.boxFit === 'function' ? g.boxFit() : { fit: 1, x: 0, y: 0 };
  // The disk's disc on screen (box px; it is centred on the map's origin), for the names rule while it is open or peeks.
  const diskDisc = D ? [fit.x + t.x * fit.fit, fit.y + t.y * fit.fit, D.outer * t.k * fit.fit] : null;
  // The links drawn, the card, the open pull requests' stars drawn (null where a page's graph
  // has no such query: an older build).
  const linkCardLive = d.links === undefined ? null : { links: d.links, card: d.card, live: d.live,
    nova: (d.live || []).filter(s => s.state === 'merged' && s.scale > 1).map(s => [box.left + s.x, box.top + s.y, s.r, s.scale]) };
  return { state, query, stops, joinOrder, reach, pointer, tooltips, drawn, linkCardLive, renderer: (TauExplorer.renderer || { drawing: 'svg' }).drawing, rendererNote: (TauExplorer.renderer || {}).note || null, box: [box.left, box.top], fit: fit.fit, diskDisc,
    now: Date.now(), suppress: g.suppressClicksUntil === Infinity ? 'held' : (g.suppressClicksUntil || 0) }; }"""
# Scope picking, at a step that differs: the SVG page's widthCache given the GL page's widths for its frame's name lines
# ([key, width], nameWidths, first in placement order wins as seedWidths has it) and the names placed again; UNSEED puts
# its own widths back and places them again. Run.measured compares the page so placed.
# While seeded and until UNSEED's names have settled (HOLD_OFF), every mouse and pointer event is stopped at the window
# (capture): the names re-placed under a resting mouse make Chrome send boundary events (its hover update), which must
# not reach the page's handlers and leak a hover into later steps. Run.measured also checks hoveredId is unchanged.
HOLD = """() => { if (window.__hold) return; const stop = e => e.stopImmediatePropagation(), types = ['mousemove', 'mouseover', 'mouseout', 'mouseenter', 'mouseleave', 'pointermove', 'pointerover', 'pointerout', 'pointerenter', 'pointerleave'];
  types.forEach(t => window.addEventListener(t, stop, true)); window.__hold = () => types.forEach(t => window.removeEventListener(t, stop, true)); }"""
HOLD_OFF = """async () => { const frame = () => new Promise(r => requestAnimationFrame(r)); await frame(); await frame(); await new Promise(r => setTimeout(r, 120)); await frame();
  if (window.__hold) { window.__hold(); window.__hold = null; } return TauExplorer.graph.hoveredId; }"""
SEED = """(widths) => { const g = TauExplorer.graph; window.__ownWidths = new Map(g.widthCache); const seen = new Set();
  for (const [k, w] of widths) { if (seen.has(k)) continue; seen.add(k); g.widthCache.set(k, w); }
  g.labelsDue = true; g.render(); for (let i = 0; i < 16 && g.labelsDue; i++) g.render(); return seen.size; }"""
UNSEED = """() => { const g = TauExplorer.graph, own = window.__ownWidths; if (!own) return false; g.widthCache.clear(); own.forEach((w, k) => g.widthCache.set(k, w));
  window.__ownWidths = null; g.labelsDue = true; g.render(); for (let i = 0; i < 16 && g.labelsDue; i++) g.render(); return true; }"""
# The seeded widths against the SVG page's own, once its names are placed with them: [[key, the head's width, its own or
# null]]. Its own: the text as drawn now, measured anew (each line shown; the closest where one key is drawn in two styles,
# which the widthCache's key does not tell apart), else the width it had measured before. null: a line it never drew.
OWN_WIDTHS = """(widths) => { const g = TauExplorer.graph, before = window.__ownWidths, seeded = new Map(), drawn = new Map(), out = [];
  for (const [k, w] of widths) if (!seeded.has(k)) seeded.set(k, w);
  g.container.querySelectorAll('g.tau-label').forEach(e => { const d = e.__data__, spans = e.querySelectorAll('tspan'); if (!d || !d.lines) return;
    d.lines.forEach((line, i) => { const k = d.font + (d.kind === 'card' && i === 0 ? 'u' : 'n') + '|' + line; if (!seeded.has(k) || !spans[i]) return;
      const w = spans[i].getComputedTextLength(), known = drawn.get(k); if (known === undefined || Math.abs(w - seeded.get(k)) < Math.abs(known - seeded.get(k))) drawn.set(k, w); }); });
  seeded.forEach((w, k) => out.push([k, w, drawn.has(k) ? drawn.get(k) : before && before.has(k) ? before.get(k) : null])); return out; }"""
# The seeded widths of the lines named taken out again: the SVG page measures them itself when it first draws them.
FORGET = "(keys) => { keys.forEach(k => TauExplorer.graph.widthCache.delete(k)); return keys.length; }"
WIDTH_TOL = 1.1  # px: how far the renderers' measured widths of one line may be apart (as the names' boxes)
# The head's pick() at each point a probe gave on the base: [[id, tier] or null].
PICKS_AT = """(points) => { const g = TauExplorer.graph, b = g.chartBox(); return points.map(([x, y]) => { const p = g.pick(x - b.left, y - b.top); return p ? [p.id, p.tier] : null; }); }"""
# Scope links, GL mode: how far each point (client px) is from the edge of the named links' 7 px bands or cap lines, on
# the GL page's exact cut curves (min over the ids; Infinity for no link): a grid point within .06 px of one is
# knife-edge (Blink's stroke hit test and the hit polyline, sag <= .05 px, are each that close to the exact curve).
KNIFE = """(rows) => { const g = TauExplorer.graph, st = g.linkState, t = g.transform, f = g.boxFit(), L = TauGLLinks, b = g.chartBox();
  return rows.map(([cx, cy, ids]) => { const x = cx - b.left, y = cy - b.top; return Math.min(...ids.map(id => { const i = st ? st.links.findIndex(l => l.id === id) : -1; if (i < 0) return Infinity;
    const l = st.links[i], s = st.cuts[2 * i], e = st.cuts[2 * i + 1], d = u => { const p = L.point(l, u); return Math.hypot(f.x + (p[0] * t.k + t.x) * f.fit - x, f.y + (p[1] * t.k + t.y) * f.fit - y); };
    let j0 = 0; const N = 2000; for (let j = 1; j <= N; j++) if (d(s + (e - s) * j / N) < d(s + (e - s) * j0 / N)) j0 = j;
    let lo = s + (e - s) * Math.max(0, j0 - 1) / N, hi = s + (e - s) * Math.min(N, j0 + 1) / N;
    for (let n = 0; n < 80; n++) { const a = lo + (hi - lo) / 3, c = hi - (hi - lo) / 3; if (d(a) < d(c)) hi = c; else lo = a; }
    const u = (lo + hi) / 2, side = Math.abs(d(u) - 7);
    if (u - s > 1e-6 && e - u > 1e-6) return side;
    const at = u - s <= 1e-6 ? s : e, p = L.point(l, at), q = L.point(l, at + (at === s ? 1e-4 : -1e-4)), tx = p[0] - q[0], ty = p[1] - q[1], tl = Math.hypot(tx, ty) || 1;
    const px = (x - f.x) / f.fit / t.k - t.x / t.k, py = (y - f.y) / f.fit / t.k - t.y / t.k;
    return Math.min(side, Math.abs(((px - p[0]) * tx + (py - p[1]) * ty) / tl * t.k * f.fit)); })); }); }"""


# Scope disk, GL mode: how far each point (client px) is from the 7 px hit circle of the named Mathlib disk items, at the
# GL page's exact places, less what the SVG page's centres may be off: its hit path is written to hundredths of a map
# unit (graph.js, tau-disk-hit: toFixed(2)), up to .005 * sqrt 2 map units, so many px as the camera's scale makes them
# (min over the ids; Infinity for an item not drawn).
DISK_KNIFE = """(rows) => { const g = TauExplorer.graph, b = g.chartBox(), items = (g.debugState({ disk: true }).disk || {}).items || [], at = new Map(items.map(i => [i.id, i])), slack = .005 * Math.SQRT2 * g.transform.k * g.boxFit().fit;
  return rows.map(([cx, cy, ids]) => Math.min(...ids.map(id => { const i = at.get(id); return i ? Math.max(0, Math.abs(Math.hypot(cx - b.left - i.x, cy - b.top - i.y) - 7) - slack) : Infinity; }))); }"""


def points_of(answer):
    """The points [x, y] (client px) a probe's answer gives: an object with x, y (or with points: a link's); a list of them; a point [x, y]."""
    if answer is None: return []
    if isinstance(answer, dict): return [[answer['x'], answer['y']]] if 'x' in answer else [p for p in answer.get('points') or [] if isinstance(p, list) and len(p) == 2]
    if isinstance(answer, list) and len(answer) == 2 and all(isinstance(v, (int, float)) for v in answer): return [answer]
    if isinstance(answer, list): return [p for a in answer for p in points_of(a)]
    return []


def near(a, b, tol):
    return abs(a - b) <= tol


NOVA_SKIPPED = [0]


def link_card_live_diff(a, b):
    """debugState().links (equal), .card (its and its ends' boxes within 1.1 px in x and w, as the names' labelBoxes, .01
    in y and h; caption, prefixes and names exact) and .live (state exact, place .01 px, opacity, scale and group within
    .01) of a step. Left out where neither page has such a query (an older build); on one page only it is a difference."""
    if a is None and b is None:
        return []
    if a is None or b is None:
        return [f'debugState().links, .card and .live: on the {"head" if a is None else "base"} page only']
    out = []
    if a['links'] != b['links']:
        i = next((i for i, (x, y) in enumerate(zip(a['links'], b['links'])) if x != y), min(len(a['links']), len(b['links'])))
        out.append(f'debugState().links at {i} of {len(a["links"])}/{len(b["links"])}: base {clip(a["links"][i] if i < len(a["links"]) else "(end)")} / head {clip(b["links"][i] if i < len(b["links"]) else "(end)")}')
    ca, cb = a['card'], b['card']
    box_ok = lambda x, y: near(x['x'], y['x'], 1.1) and near(x['w'], y['w'], 1.1) and near(x['y'], y['y'], .01) and near(x['h'], y['h'], .01)
    if (ca is None) != (cb is None):
        out.append(f'debugState().card: base {clip(ca)} / head {clip(cb)}')
    elif ca is not None:
        same = ca['linkId'] == cb['linkId'] and ca['caption'] == cb['caption'] and box_ok(ca, cb) and len(ca['ends']) == len(cb['ends']) \
            and all(x['id'] == y['id'] and x['prefix'] == y['prefix'] and x['label'] == y['label'] and box_ok(x['box'], y['box']) for x, y in zip(ca['ends'], cb['ends']))
        if not same:
            out.append(f'debugState().card: base {clip(ca)} / head {clip(cb)}')
    la, lb = a['live'], b['live']
    if len(la) != len(lb) or any(x['key'] != y['key'] or x['state'] != y['state'] or not all(near(x[k], y[k], .01) for k in ('x', 'y', 'r', 'opacity', 'scale', 'group')) for x, y in zip(la, lb)):
        out.append(f'debugState().live: base {clip(la)} / head {clip(lb)}')
    return out


def name_edge(point, side, record):
    """Whether a grid point ['x,y', id, tier] that one page picks as a name lies on the edge strip of that name's box on
    that page: within the boxes' width tolerance (1.1 px) plus the stroke band (½ × fit px) of a side edge, the box
    taken with its band, and inside it vertically. There the two renderers' widths, equal within that tolerance, may put
    it in or out."""
    if point[2] != 'name': return False
    x, y = (int(v) for v in point[0].split(','))
    x, y = x - record['box'][0], y - record['box'][1]
    band = .5 * record.get('fit', 1)
    for l in side:
        if l['nodeId'] == point[1] and l['y'] - band - .1 <= y <= l['y'] + l['h'] + band + .1:
            if abs(x - (l['x'] - band)) <= 1.1 + band or abs(x - (l['x'] + l['w'] + band)) <= 1.1 + band: return True
    return False


# The disk's own names on the SVG page (left out where the scope leaves the disk's names out).
DISK_NAME_KINDS = ('disksector', 'mathlib')


def in_disc(point, record):
    """Whether a grid point ['x,y', ...] lies within the disk's disc on that page's screen (NEUTRAL's diskDisc)."""
    d = record.get('diskDisc')
    if not d: return False
    x, y = (int(v) for v in point[0].split(','))
    return math.hypot(x - record['box'][0] - d[0], y - record['box'][1] - d[1]) <= d[2]


def name_only(a, b, tip=False, focus_head=None, drag=False):
    """Whether two records (GL mode) differ only in what the names decide: their boxes and count, the grid points either
    page picks as a name, the pick, cursor and tooltip at a pointer either page picks as a name. Run.measured re-places
    the SVG page's names only then; everything else is compared as first recorded."""
    x, y = json.loads(json.dumps(a)), json.loads(json.dumps(b))
    for r in (x, y):
        r['query']['labelBoxes'] = []
        r['query']['visible'] = {k: v for k, v in r['query']['visible'].items() if k != 'labels'}
    keep = [i for i in range(min(len(x['reach']), len(y['reach']))) if 'name' not in (x['reach'][i][2], y['reach'][i][2])]
    x['reach'], y['reach'] = [x['reach'][i] for i in keep], [y['reach'][i] for i in keep]
    pa, pb = x.get('pointer'), y.get('pointer')
    if pa and pb and 'name' in ((pa['pick'] or [None, None])[1], (pb['pick'] or [None, None])[1]):
        for k in ('pick', 'cursor', 'tooltip', 'shown'): pb[k] = pa[k]
    return not neutral_diff(x, y, tip, focus_head, [], drag)


# Camera transforms are compared with a relative tolerance of 1e-9 (each number): the GL page on a GPU build came out
# 13 digits equal (camera sequence, step 6, transform.x), float noise in the same arithmetic, not a different camera.
TRANSFORM_RTOL = 1e-9


def transform_noise(x, y):
    """Whether two transforms ([x, y, k] or {x, y, k}) differ by float noise only (TRANSFORM_RTOL), not exactly equal."""
    if isinstance(x, dict) and isinstance(y, dict) and x.keys() == y.keys(): x, y = [x[k] for k in sorted(x)], [y[k] for k in sorted(y)]
    if not (isinstance(x, list) and isinstance(y, list) and len(x) == len(y) and x != y): return False
    return all(isinstance(u, (int, float)) and isinstance(v, (int, float)) and abs(u - v) <= TRANSFORM_RTOL * max(abs(u), abs(v)) for u, v in zip(x, y))


def neutral_diff(a, b, tip=False, focus_head=None, notes=None, drag=False):
    """What differs between two neutral records of the same step (GL mode), most telling first: [text]. focus_head:
    the head's own expected focus at a step where it may differ from the base's. notes: a list
    that gets a line for each difference left out as declared (scopes picking and links: names while the disk is open or peeks, grid
    points on a name's edge strip; for names placed apart by text measurement see Run.measured). drag: a step taken with the button held in a drag,
    where the GL page's stops wait for the drag's end (a drag gives no refresh until it ends), so
    the stops are not compared."""
    out = []
    # The grid is never empty on a drawn chart: an empty one on either page means nothing was compared.
    if not a['reach'] or not b['reach']:
        out.append(f'pick() on the grid: no points on the {"base" if not a["reach"] else "head"} page')
    excused = []
    sa, sb = dict(a['state']), dict(b['state'])
    if focus_head is not None:
        if sb['focus'] != focus_head: out.append(f'state.focus: head {sb["focus"]}, expected {focus_head}')
        sa.pop('focus'); sb.pop('focus')
    if transform_noise(sa.get('transform'), sb.get('transform')): sb['transform'] = sa['transform']
    if sa != sb:
        p, x, y = json_diff(sa, sb)
        out.append(f'state{p}: {both_at(x, y)}')
    qa, qb = dict(a['query']), dict(b['query'])
    if transform_noise(qa.get('transform'), qb.get('transform')): qb['transform'] = qa['transform']
    # GL mode: the clicks' suppression after a pinch (700 ms) is compared by whether a deadline is set, not by the flag
    # at the time each page was read, since the GL page comes to rest later.
    if RENDERERS and 'suppress' in a and 'suppress' in b and qa.get('clicksSuppressed') != qb.get('clicksSuppressed'):
        da, db = a['suppress'], b['suppress']
        # The flags differ: excused only where both deadlines were set by a pinch's end (numbers), within 1.5 s of each
        # other (the pages' pinches end apart by however long the two browsers took to take its touches: 0.6 s seen at
        # load 60, 1.05 s at load 70 with GPU pages), and each page was read within 1.5 s of its own deadline (the
        # window's end fell between the two reads). That the tap in the window did nothing is compared (selectedId); that each deadline is the pinch's
        # end + 700 ms is checked in the pinch sequence (pinch_deadlines).
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
        if TAPE_PLAYING[0] is not None and num(da) and num(db):
            # The two pages' deadlines and clocks are compared: a recorded base's are those of another run.
            raise TAPE_PLAYING[0].miss_now('clicksSuppressed differs and the two pages\' clocks would be compared')
        if TAPE_RECORDING[0] is not None and num(da) and num(db):
            TAPE_RECORDING[0].cannot('clicksSuppressed compared by the two pages\' clocks')  # it would miss every time
        if num(da) and num(db) and abs(da - db) <= 1500 and 'now' in a and 'now' in b and abs(a['now'] - da) <= 1500 and abs(b['now'] - db) <= 1500:
            qa.pop('clicksSuppressed', None); qb.pop('clicksSuppressed', None)
            excused.append(f'clicksSuppressed read on either side of the window\'s end (deadlines {db - da:+d} ms apart)')
    # By id, as the GL suite's names checks compare them (the order collected differs between the renderers: the SVG's DOM order).
    la, lb = sorted(qa.pop('labelBoxes'), key=lambda x: x['id']), sorted(qb.pop('labelBoxes'), key=lambda x: x['id'])
    boxes_a, boxes_b = la, lb
    names_out = None  # scopes picking, links: why the names are not compared at this step, or None
    disk_rule = False  # scopes picking, links, the disk open or peeking: compared without the SVG page's disk names
    room_nodes = set()  # with disk_rule: the nodes of names shown, hidden or moved where the SVG page's disk names lie
    if SCOPE in ('picking', 'links', 'disk'):  # scope disk: the mid-drag rule only (the disk's names are compared)
        disk = {sa.get('disk'), sb.get('disk')} - {None, 'closed'}
        if disk and not drag and SCOPE != 'disk':
            # The disk open or peeking: the SVG page names its items and sectors; in these scopes the GL page's are not compared. Those
            # names are left out of the SVG side (DISK_NAME_KINDS); every other name the GL page shows must be one the
            # SVG page shows, at the same box; a name the SVG page shows and GL does not is one its disk names displaced
            # (counted, said); the grid's name picks are compared outside the disk's disc.
            disk_rule = True
            # The SVG page's disk names, and whether a name's box comes within 2 px of one: there the SVG page's
            # placement had to make room for them (a name moved, hidden, or shown in another's place).
            dn = [x for x in la + lb if x.get('kind') in DISK_NAME_KINDS]
            near_disk = lambda x: any(x['x'] < d['x'] + d['w'] + 2 and d['x'] - 2 < x['x'] + x['w'] and x['y'] < d['y'] + d['h'] + 2 and d['y'] - 2 < x['y'] + x['h'] for d in dn)
            la, lb = [x for x in la if x.get('kind') not in DISK_NAME_KINDS], [x for x in lb if x.get('kind') not in DISK_NAME_KINDS]
            ba, bb = {x['id']: x for x in la}, {x['id']: x for x in lb}
            moved = lambda i: not (near(ba[i]['x'], bb[i]['x'], 1.1) and near(ba[i]['w'], bb[i]['w'], 1.1) and near(ba[i]['y'], bb[i]['y'], .01) and near(ba[i]['h'], bb[i]['h'], .01))
            only = [(i, ba.get(i) or bb[i]) for i in sorted(set(ba) ^ set(bb))] + [(i, ba[i]) for i in sorted(set(ba) & set(bb)) if moved(i)]
            # Open: the SVG page solves its names with the disk's among them, so any name may move (measured: keys step
            # 11 moved four names far from any disk name). Every such name is counted, not compared. Peeking: only those
            # by a disk name (a peek shows none on today's pages).
            room = [i for i, x in only if 'open' in disk or near_disk(x) or (i in ba and i in bb and near_disk(bb[i]))]
            strict = [i for i, x in only if i not in room]
            if strict:
                out.append(f'labelBoxes with the disk {"/".join(sorted(disk))}: names shown, hidden or moved away from its names: {clip(strict)}')
            # A cap, so that the rule cannot excuse every name: at most half of the names in play (either page's,
            # disk names left out) may be so counted (measured: keys step 11 had 9 of 23).
            total = len(set(ba) | set(bb))
            if len(room) * 2 > total:
                out.append(f'labelBoxes with the disk {"/".join(sorted(disk))}: {len(room)} of {total} names shown, hidden or moved where its names lie, over half: {clip(room)}')
            excused.append(f'DISK NAMES RULE, disk {"/".join(sorted(disk))}: {len(dn)} base disk names left out; {len(set(ba) & set(bb)) - len([i for i in room if i in ba and i in bb])} names compared, {len(room)} of {total} shown, hidden or moved where its names lie (cap: half)' + (f': {clip(room)}' if room else ''))
            keep = (set(ba) & set(bb)) - set(room) - set(strict)
            room_nodes = {(ba.get(i) or bb[i])['nodeId'] for i in room}
            la, lb = [x for x in la if x['id'] in keep], [x for x in lb if x['id'] in keep]
            boxes_a, boxes_b = [ba[i] for i in ba], [bb[i] for i in bb]
            for q in (qa, qb): q['visible'] = {k: v for k, v in q['visible'].items() if k != 'labels'}
        elif disk and drag:
            names_out = f'names not compared mid-drag with the disk {"/".join(sorted(disk))} (compared at the release)'
        elif drag:
            # Mid-drag: the checker's rest settles the SVG page's sliding pan and places its names as at a release, while
            # the GL page holds its names through the drag; names are compared at the release's step.
            names_out = 'names not compared mid-drag (compared at the release)'
        if names_out:
            excused.append(names_out)
            la, lb = [], []
            for q in (qa, qb): q['visible'] = {k: v for k, v in q['visible'].items() if k != 'labels'}
    if qa != qb:
        p, x, y = json_diff(qa, qb)
        out.append(f'debugState(){p}: {both_at(x, y)}' + (f' (clicks suppressed until: base {a.get("suppress")} / head {b.get("suppress")})' if 'clicksSuppressed' in p else ''))
    if len(la) != len(lb):
        out.append(f'labelBoxes: {len(la)} names / {len(lb)}: base {clip([x["id"] for x in la])} / head {clip([x["id"] for x in lb])}')
    else:
        for i, (x, y) in enumerate(zip(la, lb)):
            same = {k: x[k] for k in x if k not in 'xywh'} == {k: y[k] for k in y if k not in 'xywh'}
            if not same or not (near(x['x'], y['x'], 1.1) and near(x['w'], y['w'], 1.1) and near(x['y'], y['y'], .01) and near(x['h'], y['h'], .01)):
                out.append(f'labelBoxes[{i}]: base {clip(x)} / head {clip(y)}'); break
    st_a, st_b = a['stops'], b['stops']
    if drag:
        st_a = st_b = []
    if a['joinOrder'] or b['joinOrder']:
        if sorted(map(tuple, st_a)) != sorted(map(tuple, st_b)):
            out.append(f'tab stops (as a set, join order): {len(st_a)}/{len(st_b)}; only base {clip(sorted(set(map(tuple, st_a)) - set(map(tuple, st_b)))[:3])} / only head {clip(sorted(set(map(tuple, st_b)) - set(map(tuple, st_a)))[:3])}')
    elif st_a != st_b:
        i = next((i for i, (x, y) in enumerate(zip(st_a, st_b)) if x != y), min(len(st_a), len(st_b)))
        out.append(f'tab stops at {i + 1} of {len(st_a)}/{len(st_b)}: base {clip(st_a[i] if i < len(st_a) else "(end)")} / head {clip(st_b[i] if i < len(st_b) else "(end)")}')
    ra, rb = a['reach'], b['reach']
    if SCOPE in ('picking', 'links', 'disk'):  # picking, links: disk items left out on both sides (points where either page reaches one); disk compares them
        if SCOPE != 'disk':
            keep = [i for i in range(min(len(ra), len(rb))) if ra[i][2] != 'disk' and rb[i][2] != 'disk']
            ra, rb = [ra[i] for i in keep] + ra[len(rb):], [rb[i] for i in keep] + rb[len(ra):]
        # Points on a name's edge strip, and names at all where they are not compared (above).
        edge = [i for i in range(min(len(ra), len(rb))) if ra[i] != rb[i] and (name_edge(ra[i], boxes_a, a) or name_edge(rb[i], boxes_b, b))]
        if edge: excused.append(f'{len(edge)} grid point(s) on a name\'s edge strip left out, first base {ra[edge[0]]} / head {rb[edge[0]]}')
        loose = [i for i in range(min(len(ra), len(rb))) if names_out and ra[i] != rb[i] and 'name' in (ra[i][2], rb[i][2]) and i not in edge]
        # The disk open or peeking: name picks within its disc (where the SVG page's disk names lie) left out, counted.
        indisc = [i for i in range(min(len(ra), len(rb))) if disk_rule and ra[i] != rb[i] and 'name' in (ra[i][2], rb[i][2]) and i not in edge
                  and (in_disc(ra[i], a) or in_disc(rb[i], b) or ra[i][1] in room_nodes or rb[i][1] in room_nodes)]
        if indisc: excused.append(f'{len(indisc)} grid name pick(s) within the disk\'s disc or on names its names moved left out')
        drop = set(edge) | set(loose) | set(indisc)
        if drop:
            ra, rb = [x for i, x in enumerate(ra) if i not in drop], [x for i, x in enumerate(rb) if i not in drop]
    # Grid points on the link card's edge strip, where one page has the card and the other what lies under it: within
    # the boxes' width tolerance (1.1 px, as the names': text measurement) plus the grid key's rounding (.5 px) of a side
    # edge of the card on the page that picks it, inside it vertically (.6): left out (noted).
    cards = [(a.get('linkCardLive') or {}).get('card'), (b.get('linkCardLive') or {}).get('card')]
    if any(cards):
        def card_edge(i):
            for c, p, rec in ((cards[0], ra[i], a), (cards[1], rb[i], b)):
                if not c or p[2] != 'card': continue
                x, y = (int(v) for v in p[0].split(','))
                x, y = x - rec['box'][0], y - rec['box'][1]
                if c['y'] - .6 <= y <= c['y'] + c['h'] + .6 and (abs(x - c['x']) <= 1.6 or abs(x - (c['x'] + c['w'])) <= 1.6): return True
            return False
        strip = [i for i in range(min(len(ra), len(rb))) if ra[i] != rb[i] and 'card' in (ra[i][2], rb[i][2]) and card_edge(i)]
        if strip:
            excused.append(f'{len(strip)} grid point(s) on the link card\'s edge strip left out, first base {ra[strip[0]]} / head {rb[strip[0]]}')
            ra, rb = [x for i, x in enumerate(ra) if i not in strip], [x for i, x in enumerate(rb) if i not in strip]
    # A merged star's hit grows with its nova's scale on the SVG page only (declared): grid points within
    # the scaled radius and outside the nominal one are left out (counted in NOVA_SKIPPED).
    nova = ((a.get('linkCardLive') or {}).get('nova') or []) + ((b.get('linkCardLive') or {}).get('nova') or [])
    if nova:
        def in_ring(key):
            x, y = map(float, key.split(','))
            return any(r <= math.hypot(x - cx, y - cy) <= r * k + 1 for cx, cy, r, k in nova)
        keep = [i for i in range(min(len(ra), len(rb))) if not in_ring(ra[i][0])]
        NOVA_SKIPPED[0] += min(len(ra), len(rb)) - len(keep)
        ra, rb = [ra[i] for i in keep], [rb[i] for i in keep]
    if ra != rb:
        diffs = [(x, y) for x, y in zip(ra, rb) if x != y]
        out.append(f'pick() on the grid: {len(diffs) or "length"} points differ; first: base {clip(diffs[0][0]) if diffs else len(ra)} / head {clip(diffs[0][1]) if diffs else len(rb)}')
    pa, pb = a['pointer'], b['pointer']
    # A step with a mouse position records the pointer on both pages; one without it on one side is a difference.
    if (pa is None) != (pb is None):
        out.append(f'at the pointer: a record on the {"head" if pa is None else "base"} page only')
    if pa and pb:
        # The cursor is not compared on a coarse (touch) page: there is none to see, and after a tap Chrome sends the
        # page a mouseleave (at 0,0), on which the GL canvas lets its cursor go while an SVG mark's CSS cursor stays.
        for k in ('pick', 'tooltip') if pa.get('coarse') and pb.get('coarse') else ('cursor', 'pick', 'tooltip'):
            if pa[k] != pb[k]: out.append(f'at the pointer, {k}: base {clip(pa[k])} / head {clip(pb[k])}')
        # On a `tip` step each GL page's tooltip element shows the SVG page's tooltipOf (native tooltips are not read).
        if tip and 'svg' in RENDERERS:
            want = (pa if RENDERERS[0] == 'svg' else pb)['tooltip']
            for side, rec, renderer in (('base', pa, RENDERERS[0]), ('head', pb, RENDERERS[1])):
                if renderer == 'gl' and rec['shown'] != want:
                    out.append(f'the {side} page\'s tooltip shows {clip(rec["shown"])}, the SVG page\'s tooltipOf gives {clip(want)}')
    out += link_card_live_diff(a.get('linkCardLive'), b.get('linkCardLive'))
    # Objects in reach on one page only come from grid points the rules above excuse (a name's edge, a knife edge, the
    # disk's items); the objects in reach on both pages are compared, and there must be some when either page has any.
    common = set(a['tooltips']) & set(b['tooltips'])
    ta = {k: v for k, v in a['tooltips'].items() if k in common}
    tb = {k: v for k, v in b['tooltips'].items() if k in common}
    if (a['tooltips'] or b['tooltips']) and not common:
        out.append('tooltipOf: no object in reach on both pages')
    elif ta != tb:
        k = next(k for k in ta if ta[k] != tb.get(k))
        out.append(f'tooltipOf({k}): base {clip(ta[k])} / head {clip(tb[k])}')
    if notes is not None and excused:
        notes.extend(excused)
    return out


# The renderer a page draws with now, and why it is not the one asked for (app.js, TauExplorer.renderer; a build without it is SVG).
DRAWING = "() => { const r = TauExplorer.renderer || { drawing: 'svg' }; return [r.drawing, r.note || null]; }"


def wrong_renderer(asked, drawing, note):
    """What to say when a page asked for one renderer and draws with another (a build without it, a fallback), else None:
    its records would then be compared as if they were the renderer's asked for."""
    return None if not asked or drawing == asked else f'the page draws with {drawing}, not the {asked} asked for' + (f' ({note})' if note else '')


class Side:
    """One browser (Chromium) in a thread of its own, running what it is given on its page. The base and the head each
    have one, so that every action and probe runs on both pages at the same time."""

    def __init__(self, label, args=None, renderer=None):
        self.label, self.jobs, self.errors = label, [], []
        # GL mode: the renderer this side's page asks for (#renderer=), and its browser's flags.
        self.args, self.renderer = list(args or LAUNCH_ARGS), renderer
        self.browser = self.ctx = self.page = self.failed = None
        self.tape = None  # svg_tape.Tape while this side's page is recorded
        self.lock, self.ready = threading.Condition(), threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        self.ready.wait(180)
        if self.failed or not self.browser:
            raise CheckError(f'{label}: the browser did not start: {self.failed}')

    def loop(self):
        try:
            with sync_playwright() as p:
                self.browser = p.chromium.launch(args=self.args, **({'executable_path': CHROME} if CHROME and self.renderer == 'gl' else {}))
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
        self.errors = []
        if self.tape is not None:  # recorded (svg_tape): the page and its answers kept
            self.tape.on_error = self.errors.append
            self.ctx, self.page = self.tape.open(open_signature(path, viewport, coarse, still, self.renderer),
                                                 lambda on_error, on_request: self.open_page(origin, path, viewport, coarse, still, on_error, on_request))
            return
        self.ctx, self.page = self.open_page(origin, path, viewport, coarse, still, self.errors.append, None)

    def open_page(self, origin, path, viewport, coarse, still, on_error, on_request):
        ctx = self.ctx = self.browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]}, device_scale_factor=1, has_touch=coarse,
                                                  is_mobile=coarse, reduced_motion='reduce' if still else 'no-preference')
        # Only requests off the local server are refused (no live stars from GitHub, no web font); the server's own
        # files are not routed through Python.
        ctx.route(re.compile(r'^(?!' + re.escape(origin) + r'/)'), lambda route: route.abort())
        ctx.add_init_script(INFLIGHT)
        # GL mode: GL's live names and feel options off (graph-gl.js, liveNames): GL must follow the SVG renderer's
        # rules here. The SVG page reads nothing of it. Not set without --renderers, which runs as it always has.
        if RENDERERS:
            ctx.add_init_script('window.TauGLLiveNames = false; ' + FEEL_OFF)
        if SCOPE == 'picking':
            ctx.add_init_script(NO_LINKS if self.renderer == 'svg' else NO_LINKS_GL)
        page = ctx.new_page()
        if on_request:
            page.on('request', lambda request: on_request(request.url))
        page.on('pageerror', lambda e: on_error(str(e)))
        page.goto(origin + path + (f'#renderer={self.renderer}' if self.renderer else ''))
        page.wait_for_function('window.TauExplorer && TauExplorer.graph && TauExplorer.lazy && (!TauExplorer.lazy.enabled || TauExplorer.lazy.complete())', timeout=180000)
        if page.evaluate(IDLE) == -1:
            raise Precondition('the page did not come to rest after loading')
        wrong = wrong_renderer(self.renderer, *page.evaluate(DRAWING)) if RENDERERS else None
        if wrong:
            raise CheckError(f'{self.label} page: {wrong}')
        return ctx, page

    def close(self):
        if self.ctx: self.ctx.close()
        self.ctx = self.page = None


def open_signature(path, viewport, coarse, still, renderer):
    return [path, list(viewport), coarse, still, renderer, SCOPE]


class ReplaySide:
    """The base side played back from a record (svg_tape): no browser; what is submitted runs at once, in the caller's
    thread, against the recorded page."""

    def __init__(self, tape, renderer='svg'):
        self.label, self.tape, self.renderer, self.errors = 'base', tape, renderer, []
        self.ctx = self.page = None

    def submit(self, fn):
        box = {'done': threading.Event()}
        try:
            box['value'] = fn(self)
        except BaseException as e:  # noqa: BLE001 (as Side.loop)
            box['error'] = e
        box['done'].set()
        return box

    def open(self, origin, path, viewport, coarse, still):
        self.errors = []
        self.tape.on_error = self.errors.append
        self.ctx, self.page = self.tape.open(open_signature(path, viewport, coarse, still, self.renderer), None)

    def close(self):
        if self.ctx:
            self.ctx.close()
        self.tape.finish()
        self.ctx = self.page = None

    def stop(self):
        pass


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
        # The checker's own last mouse position (GL mode's pointer record): every move, click and tap it makes.
        if self.path in (('mouse', 'move'), ('mouse', 'click'), ('mouse', 'dblclick'), ('touchscreen', 'tap')):
            self.run.mouse = [args[0], args[1]]


class Run:
    """A sequence driven on the base and the head page in lock-step. Every action is made on both; every probe a
    sequence reads must give the same answer on both; every step's record must be the same. The first difference
    stops the sequence (Differs)."""

    def __init__(self, base, head, still, past=False):
        self.base, self.head, self.still, self.past = base, head, still, past
        self.page, self.count, self.where = Proxy(self), 0, 'at the start'
        self.mouse = None  # the last mouse position the sequence gave (GL mode)
        self.notes = []  # parts of a sequence the page did not offer, said in the output (see seq_phone)
        # Steps whose records are all equal, and (--past-structure) those where only the structure differs (STRUCTURE).
        self.equal, self.structure = 0, []
        self.reseeded = 0  # steps passed by Run.measured (names re-placed with the GL page's widths)
        self.seeded = False  # the SVG page holds the GL page's widths (Run.measured passed a step)
        self.on_seeded = 0  # steps compared while it does: those of reseeded and every one after the first
        self.seq = None  # the sequence's name (KNOWN_DIFFERENCES)
        self.known = []  # declared differences met: [step, name, why]

    def both(self, fn, timeout=600):
        boxes = [self.base.submit(fn), self.head.submit(fn)]
        for box in boxes:
            if not box['done'].wait(timeout):
                raise CheckError(f'a browser did not answer within {timeout} s')
        (a, b) = boxes
        if 'error' in a:
            if isinstance(a['error'], (Precondition, CheckError, TapeMiss)): raise a['error']
            raise CheckError(f'base page: {type(a["error"]).__name__}: {str(a["error"])[:600]}')
        if 'error' in b:
            if isinstance(b['error'], Precondition):
                raise Differs([f'head page: {b["error"]} (the base page did this)'] + self.details())
            raise Differs([f'head page: {type(b["error"]).__name__}: {str(b["error"])[:600]}'])
        return a.get('value'), b.get('value')

    def ev(self, js, arg=None):
        if RENDERERS and js in PROBES:
            # GL mode: a probe reads the base page's DOM; the head's pick() must find there what the base's finds.
            a = self.base.submit(lambda side: side.page.evaluate(js, arg))
            if not a['done'].wait(600): raise CheckError('a browser did not answer within 600 s')
            if 'error' in a:
                if isinstance(a['error'], TapeMiss): raise a['error']
                raise CheckError(f'base page: {type(a["error"]).__name__}: {str(a["error"])[:600]}')
            answer, points = a.get('value'), points_of(a.get('value'))
            if points:
                x, y = self.both(lambda side: side.page.evaluate(PICKS_AT, points))
                if x != y:
                    i = next(i for i in range(len(x)) if x[i] != y[i])
                    raise Differs([f'probe disagrees: at {points[i]} the base picks {x[i]}, the head {y[i]}'])
            return answer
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
        only: the fields to look at). GL mode: none (its records are compared whole, snap_neutral)."""
        if RENDERERS:
            return []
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

    def snap(self, name, wait=150, export=False, tip=False, pointer=True, focus_head=None, drag=False):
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
            side.page.evaluate(SLID)
            if side.page.evaluate(SETTLE) == -1:
                raise Precondition('the page did not settle: a frame was still pending after 120 frames')
        self.where = f'at step {self.count + 1}, "{name}"'
        self.both(rest)
        if RENDERERS:
            return self.snap_neutral(name, tip, pointer, focus_head, drag)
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

    def knife(self, a, b, problems, tip, focus_head, drag):
        """Scopes links, disk: grid points where the pages pick apart and a link is either's answer, within .06 px of that
        link's band edge or cap line on the GL page's exact curve (KNIFE), are knife-edge: taken as equal (noted). Scope
        disk, the same for a Mathlib disk item either page answers whose 7 px hit circle (at the GL page's exact place) the
        point lies within .06 px of, plus what the SVG path's centre, written to hundredths of a map unit (graph.js,
        tau-disk-hit), may be off on screen (DISK_KNIFE); validate_gl_browser.py's disk picking skips .5 px there.
        Returns (the problems left, the head's record with the knife-edge points put to the base's answers): the record so
        mended goes on to the next rule (Run.measured), so that a knife-edge point does not keep a step whose names differ
        by text measurement from being re-placed."""
        ra, rb = a['reach'], b['reach']
        # The grid point's exact place (its key is rounded to whole client px): box + grid/2 + n grid.
        bx, by = b['box']
        exact = lambda key: [o + HIT_GRID / 2 + round((int(v) - o - HIT_GRID / 2) / HIT_GRID) * HIT_GRID for v, o in zip(key.split(','), (bx, by))]
        def ask(js, rows):
            box = self.head.submit(lambda side: side.page.evaluate(js, rows))
            if not box['done'].wait(600) or 'error' in box: return None
            return box['value']
        near, kinds = set(), []
        for tier, js in (('link', KNIFE), ('disk', DISK_KNIFE)):
            if tier == 'disk' and SCOPE != 'disk': continue
            pairs = [(x, y) for x, y in zip(ra, rb) if x != y and tier in (x[2], y[2])]
            if not pairs: continue
            got = ask(js, [[*exact(x[0]), [p[1] for p in (x, y) if p[2] == tier]] for x, y in pairs])
            if got is None: continue
            these = {x[0] for (x, _), k in zip(pairs, got) if k < .06}
            what = "a link's band" if tier == 'link' else "a disk item's hit circle"
            if these: near |= these; kinds.append(f'{len(these)} on {what}')
        if not near: return problems, b
        # A cap, so that the rule cannot excuse a moved link or item: at most 5 such points a step (measured: 2 at most).
        if len(near) > 5:
            self.notes.append(f'{len(near)} grid points knife-edge ({", ".join(kinds)}): over the cap of 5, not excused')
            return problems, b
        b2 = json.loads(json.dumps(b))
        b2['reach'] = [x if y[0] in near else y for x, y in zip(ra, rb)] + rb[len(ra):]
        extra = []
        left = neutral_diff(a, b2, tip, focus_head, extra, drag)
        self.notes.extend(extra)
        self.notes.append(f'{len(near)} grid point(s) knife-edge ({", ".join(kinds)}; within .06 px) taken as equal')
        return left, b2

    def measured(self, a, b, problems, tip, pointer, focus_head, drag):
        """Scopes picking, links, disk: whether a step's differences all come from text measurement. The renderers measure names apart
        (SVG getComputedTextLength into a widthCache keyed by font and text only, GL measureText by style: widths within
        the boxes' 1.1 px, more where the SVG key held another style's width: declared), and
        a name at the edge of a free spot goes one way or the other. The SVG page is given the GL page's widths and places
        its names again (SEED); if its record then equals the GL page's, and each of those widths is within WIDTH_TOL of the SVG
        page's own for that line (OWN_WIDTHS), the step passes with a note; if not, its own widths
        are put back (UNSEED); if so, the GL page's are kept for the rest of the sequence (see below). Returns the problems left (the original ones when the seeded record differs too, or a width is wrong)."""
        def one(side, js, arg=None):
            box = side.submit(lambda s_: s_.page.evaluate(js, arg))
            if not box['done'].wait(600): raise CheckError('a browser did not answer within 600 s')
            if 'error' in box:
                if isinstance(box['error'], TapeMiss): raise box['error']
                raise CheckError(f'{side.label} page: {type(box["error"]).__name__}: {str(box["error"])[:600]}')
            return box.get('value')
        # Only where nothing but the names differs (name_only): any other difference stands as first recorded.
        if not name_only(a, b, tip, focus_head, drag):
            return problems
        widths = one(self.head, "() => TauExplorer.graph.nameWidths()")
        hovered = one(self.base, "() => TauExplorer.graph.hoveredId")
        try:
            one(self.base, HOLD)
            one(self.base, SEED, widths)
            one(self.base, SETTLE)
            a2 = one(self.base, NEUTRAL, [HIT_GRID, self.mouse if pointer else None, tip, SCOPE])
        except BaseException as first:
            if isinstance(first, TapeMiss):  # a played-back base asked what it did not record: the sequence runs live
                raise
            # The original error stands: one in putting the page back is only added to it.
            try:
                one(self.base, UNSEED); one(self.base, SETTLE); one(self.base, HOLD_OFF)
            except Exception as e:
                raise CheckError(f'{first} (and putting the SVG page back failed too: {type(e).__name__}: {str(e)[:300]})') from first
            raise
        # Only what the names decide is taken from the page so placed: their boxes and count, the grid's picks, the pick
        # and cursor at the pointer, the tooltips; the rest stays as first recorded (a later read differs in timing).
        seeded, a2 = a2, json.loads(json.dumps(a))
        a2['query']['labelBoxes'] = seeded['query']['labelBoxes']
        a2['query']['visible'] = {**a2['query']['visible'], 'labels': seeded['query']['visible'].get('labels')}
        a2['reach'], a2['tooltips'] = seeded['reach'], seeded['tooltips']
        if a2.get('pointer') and seeded.get('pointer'):
            a2['pointer'] = {**a2['pointer'], 'pick': seeded['pointer']['pick'], 'cursor': seeded['pointer']['cursor'], 'tooltip': seeded['pointer']['tooltip']}
        extra = []
        left = neutral_diff(a2, b, tip, focus_head, extra, drag)
        # Equal with the GL page's widths says nothing about those widths themselves: they are checked against the SVG page's.
        if not left:
            own = one(self.base, OWN_WIDTHS, widths)
            wrong = sorted((w for w in own if w[2] is not None and not near(w[1], w[2], WIDTH_TOL)), key=lambda w: -abs(w[1] - w[2]))
            if wrong:
                left = [f'{len(wrong)} of {len(own)} name lines measured over {WIDTH_TOL} px apart, the most: ' + ', '.join(f'{k.split("|", 1)[1]!r} base {o:.2f} / head {w:.2f} px' for k, w, o in wrong[:3])]
                problems = problems + left
            else:
                unknown = [k for k, _, o in own if o is None]  # names neither page shows: nothing to check, nothing kept
                one(self.base, FORGET, unknown)
                extra.append(f'{len(own) - len(unknown)} of {len(own)} name lines measured within {WIDTH_TOL} px' + (f'; {len(unknown)} the SVG page never drew' if unknown else ''))
        # Passed: the SVG page keeps the GL page's widths for the rest of the sequence, so that what follows (a probe for
        # a name, a hover on it) meets the names placed as the GL page placed them, as this step has just shown they are
        # with equal widths; lines first drawn later are measured by the SVG page itself, as ever. Else its own widths
        # are put back.
        if left:
            one(self.base, UNSEED); one(self.base, SETTLE)
        after = one(self.base, HOLD_OFF)
        if after != hovered:
            raise CheckError(f're-placing the SVG page\'s names changed its hoveredId ({hovered} -> {after}): the hold leaked')
        if left:
            return problems
        self.seeded = True
        self.notes.extend(extra)
        self.reseeded += 1
        self.notes.append(f'names differ by text measurement only (with the GL page\'s widths the SVG page places them as GL does): {clip(problems[0], 240)}')
        return []

    def snap_neutral(self, name, tip, pointer, focus_head, drag=False):
        """GL mode's record of a step (NEUTRAL), after the SVG page's names are measured and the GL page's stops are at
        rest (REST), compared with its tolerances (neutral_diff). pointer False: no pointer record at a step whose events
        were dispatched by script (the checker's mouse is elsewhere). tip: the GL tooltip is read too (after a rest)."""
        def record(side):
            if not side.page.evaluate(REST, drag):
                raise Precondition('the page did not come to rest (names still due, or stops still pending)')
            if side.page.evaluate(SETTLE) == -1:
                raise Precondition('the page did not settle: a frame was still pending after 120 frames')
            return side.page.evaluate(NEUTRAL, [HIT_GRID, self.mouse if pointer else None, tip, SCOPE])
        a, b = self.both(record)
        self.count += 1
        # At every record, not only after loading: a GL page may fall back to SVG at any time.
        wrong = wrong_renderer(self.base.renderer, a['renderer'], a.get('rendererNote'))
        if wrong: raise CheckError(f'base page: {wrong}')
        wrong = wrong_renderer(self.head.renderer, b['renderer'], b.get('rendererNote'))
        if wrong: raise Differs([f'head page: {wrong}'])
        before = len(self.notes)
        problems = neutral_diff(a, b, tip, focus_head, self.notes, drag)
        if problems and SCOPE in ('links', 'disk') and RENDERERS == ('svg', 'gl'):
            problems, b = self.knife(a, b, problems, tip, focus_head, drag)
        if problems and SCOPE in ('picking', 'links', 'disk') and RENDERERS == ('svg', 'gl'):
            problems = self.measured(a, b, problems, tip, pointer, focus_head, drag)
        self.on_seeded += self.seeded
        self.notes[before:] = [f'step {self.count}: {n}' for n in self.notes[before:]]
        if VERBOSE:
            st = a['state']
            print(f'     {self.count:3d} {name}  [hovered {st["hoveredId"]}, selected {st["selectedId"]}, focus {st["focus"]}, stops {len(a["stops"])}]'
                  + (f'  differs: {len(problems)}' if problems else ''), flush=True)
        known = (KNOWN_DIFFERENCES.get((self.seq, name)) or next((v for (q, prefix), v in KNOWN_PREFIXES.items() if q == self.seq and name.startswith(prefix)), None)) if RENDERERS == ('svg', 'gl') else None
        if problems and known:
            # A declared difference (KNOWN_DIFFERENCES): only if its matcher finds it and nothing else differs. Every
            # problem so excused is said, and the sequence goes on (the next step puts the state back).
            why, match = known
            m = match(a, b)
            if m is None:
                raise Differs(['not the declared difference (' + clip(why, 120) + '): its matcher does not find it'] + problems)
            b2, put = m
            rest = neutral_diff(a, b2, tip, focus_head, None, drag)
            if rest:
                raise Differs([f'beyond the declared difference ({clip(why, 120)}): {p}' for p in rest] + ['the step\'s problems: '] + problems)
            self.known.append([self.count, name, why, put])
            self.notes.append(f'step {self.count}: DECLARED DIFFERENCE ({clip(why, 120)}), excused: ' + ' | '.join(put))
            self.where = f'after step {self.count}, "{name}"'
            return
        if problems:
            raise Differs(problems)
        need(a['drawn'] and b['drawn'], 'a page did not draw the chart')
        self.equal += 1
        self.last = (a, b)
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
        """From the hovered object o onto one of its links, along it, then (optionally) click it and click it again.
        Not with --scope picking (no links)."""
        if SCOPE == 'picking':
            return None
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
    # The second click on the link rode it and selected its far end (graph.js, rideLink): let go of it, or the overview's
    # field names do not take the pointer below.
    r.page.keyboard.press('Escape')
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
    if SCOPE != 'picking':  # no links in scope picking
        r.do(FOCUS_LINK_OF if RENDERERS else FOCUS_LINK_SVG, picks[0]['id'])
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


# The chart's box on screen: the query API's (either renderer) in GL mode, the SVG element's without --renderers.
CHART_BOX = "() => { const b = TauExplorer.graph.chartBox(); return [b.left, b.top, b.width, b.height]; }"
SVG_BOX = "() => { const b = TauExplorer.graph.svg.node().getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }"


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
    box = r.ev(CHART_BOX if RENDERERS else SVG_BOX)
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
    # GL mode: off the roadmap first: its links, drawn while it is hovered, may cross the sun (merge data: a link of the
    # second roadmap took the click), and the pointer back on the sun at a point where the sun itself takes it.
    if RENDERERS:
        r.off()
        sun = r.ev(SUN_FREE)
        need(sun, 'no point of the sun takes the pointer')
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
    box = r.ev(CHART_BOX if RENDERERS else SVG_BOX)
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
    render must win. (GL mode: the GL page gets a mousemove on its canvas at the name's middle for an enter and at a
    bare point for a leave; the names are two that take the pointer at their middle.)"""
    r.off('loaded')
    stages = r.ev("""(rid) => { const u = TauExplorer.getUniverse(); return u.byId.get(rid).starIds.map(id => (""" + STAGE_OF + """)(id)).filter(Boolean).slice(0, 2); }""", r.ev(BIG_ROADMAP))
    places = {}
    if RENDERERS:
        names = r.ev(NAMES, 'galaxy')[:2]
        areas = [n['id'] for n in names]
        places = {n['id']: [n['x'], n['y']] for n in names}
        places[''] = r.ev(BARE, [.03, .97])
        need(places[''], 'no bare point')
    else:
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
    pointer = "(area, type) => document.querySelector('#graph g.tau-label[data-label-for=\"' + CSS.escape(area) + '\"]').dispatchEvent(new MouseEvent(type))" if not RENDERERS else \
              ("(area, type) => { const g = TauExplorer.graph, places = window.__eqPlaces || {};"
               " if (g.canvas) { const p = type === 'mouseenter' ? places[area] : places['']; g.canvas.dispatchEvent(new MouseEvent('mousemove', { clientX: p[0], clientY: p[1], bubbles: true, cancelable: true })); return; }"
               " document.querySelector('#graph g.tau-label[data-label-for=\"' + CSS.escape(area) + '\"]').dispatchEvent(new MouseEvent(type)); }")
    if RENDERERS:
        r.do("places => { window.__eqPlaces = places; }", places)
    r.do("([stage, area]) => { const pointer = " + pointer + "; TauExplorer.progress.setStage(stage, 'complete'); pointer(area, 'mouseenter'); }", [sa, n1])
    r.snap(f'same frame: progress of {sa} set, then the pointer enters the name of {n1}', 700, pointer=False)
    r.do("([stage, a, b]) => { const pointer = " + pointer + "; pointer(a, 'mouseleave'); pointer(b, 'mouseenter'); TauExplorer.progress.setStage(stage, 'in_progress'); }", [sb, n1, n2])
    r.snap(f'same frame: the pointer from the name of {n1} to that of {n2}, then progress of {sb} set', 700, pointer=False)
    r.do("([s1, s2, area]) => { const pointer = " + pointer + "; TauExplorer.progress.resetStage(s1); pointer(area, 'mouseleave'); TauExplorer.progress.resetStage(s2); }", [sa, sb, n2])
    r.snap('same frame: both reset around the pointer leaving the name', 700, pointer=False)
    r.off()



# ----- picking, hover, clicks, focus and tooltips sequences ------------------------------------------------------
# Probes for them read only the query API (pick, debugState), so either renderer can answer; in GL mode they run on the
# SVG page (the reference) and the GL page's pick() is checked at their points (Run.ev).
# Across an edge from an object of kind a to one of kind b ('roadmap', 'name', 'bare'): a press point 1.5 px inside a
# and a release point 1.5 px inside b, under 6 px apart (d3-zoom's click distance), or null.
ACROSS = """([a, b]) => { const g = TauExplorer.graph, box = g.chartBox(), d = g.debugState(), t = g.transform;
  const at = (x, y) => { const p = g.pick(x - box.left, y - box.top); return p ? p : null; };
  const kindOf = p => !p ? 'bare' : p.tier === 'name' ? 'name' : p.tier === 'roadmap' ? 'roadmap' : p.tier;
  const starts = a === 'name' ? d.labelBoxes.map(l => [box.left + l.x + l.w / 2, box.top + l.y + l.h / 2])
    : g.universe.constellations.map(c => [box.left + c.x * t.k + t.x, box.top + c.y * t.k + t.y]);
  for (const [x0, y0] of starts) {
    if (x0 < box.left + 30 || y0 < box.top + 30 || x0 > box.right - 30 || y0 > box.bottom - 30) continue;
    const first = at(x0, y0); if (kindOf(first) !== a) continue;
    for (let k = 0; k < 16; k++) { const ux = Math.cos(k * Math.PI / 8 + .05), uy = Math.sin(k * Math.PI / 8 + .05);
      let last = null;
      for (let s = .5; s < 80; s += .5) { const x = x0 + ux * s, y = y0 + uy * s, p = at(x, y);
        if (p && first && p.id === first.id && p.tier === first.tier) { last = s; continue; }
        if (last === null) break;
        const q = at(x0 + ux * (s + 1.5), y0 + uy * (s + 1.5)), inner = at(x0 + ux * (last - 1.5), y0 + uy * (last - 1.5));
        if (kindOf(p) === b && kindOf(q) === b && (!p || !q || (p.id === q.id && p.tier === q.tier)) && inner && inner.id === first.id) return [[x0 + ux * (last - 1.5), y0 + uy * (last - 1.5)], [x0 + ux * (s + 1.5), y0 + uy * (s + 1.5)]];
        break; } } }
  return null; }"""
# The boundary of id's pick along a ray at angle (radians) from its middle (bisection to .05 px): the points .75 px
# inside and outside it, or null.
BOUNDARY = """([id, angle]) => { const g = TauExplorer.graph, box = g.chartBox(), s = g.screenOf(id); if (!s) return null;
  const x0 = box.left + s.x, y0 = box.top + s.y, ux = Math.cos(angle), uy = Math.sin(angle), mine = r => { const p = g.pick(x0 + ux * r - box.left, y0 + uy * r - box.top); return !!p && p.id === id; };
  // From its centre, or (a roadmap whose layers lie over its centre) from the first point along the ray it takes.
  let lo = 0; if (!mine(0)) { lo = -1; for (let r = .5; r < 400; r += .5) if (mine(r)) { lo = r; break; } if (lo < 0) return null; }
  let hi = lo + 1; while (mine(hi) && hi < 400) { lo = hi; hi *= 2; } if (hi >= 400) return null;
  while (hi - lo > .05) { const m = (lo + hi) / 2; if (mine(m)) lo = m; else hi = m; }
  const r = (lo + hi) / 2; return [[x0 + ux * (r - .75), y0 + uy * (r - .75)], [x0 + ux * (r + .75), y0 + uy * (r + .75)]]; }"""
# What the GL page's tooltip shows now ('' for nothing); null on a page without one.
TIP = "() => { const e = document.querySelector('.tau-gl-tooltip'); return e ? (e.style.display !== 'none' ? e.textContent + ' @' + e.style.left + ',' + e.style.top : '') : null; }"
PROBES |= {ACROSS, BOUNDARY}
FOCUS_SUN = """() => { const e = document.querySelector('#graph .tau-core-hit, #graph .tau-gl-stop[data-kind="core"]'); if (e) e.focus(); return !!e; }"""
# The last element before the chart in Tab order, and the first after it, focused (the page's controls, the same on both).
FOCUS_AROUND = """(after) => { const box = TauExplorer.graph.container, all = [...document.querySelectorAll('a[href], button, input, select, textarea, [tabindex]')]
  .filter(e => e.tabIndex >= 0 && !e.disabled && !box.contains(e) && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'
    && (box.compareDocumentPosition(e) & (after ? Node.DOCUMENT_POSITION_FOLLOWING : Node.DOCUMENT_POSITION_PRECEDING)));
  const e = after ? all[0] : all[all.length - 1]; if (e) e.focus(); return e ? e.localName + (e.id ? '#' + e.id : '') : null; }"""
TEST_PAPERS = """() => { const g = TauExplorer.graph, u = TauExplorer.getUniverse();
  const c = u.constellations.filter(c => !c.unmapped && c.starIds.length >= 4).sort((a, b) => (b.starIds.length - a.starIds.length) || (a.id < b.id ? -1 : 1))[0];
  const ring = c.r * 1.16, step = Math.min(Math.PI / 9, Math.PI * .8 / 4);
  if (!u.byId.has('test:paper-0')) { u.artefacts = u.artefacts || [];
    c.artefactIds = [0, 1, 2, 3].map(index => { const angle = Math.PI / 2 + (index - 1.5) * step, a = { id: 'test:paper-' + index, label: 'Test paper ' + index, level: 'artefact', constellationId: c.id, x: c.x + Math.cos(angle) * ring, y: c.y + Math.sin(angle) * ring };
      u.artefacts.push(a); u.byId.set(a.id, a); return a.id; }); }
  g.setUniverse(u, { camera: g.captureCamera() }); return c.id; }"""


def head_gl(r, js, arg=None):
    """The head page's own answer where it is the GL renderer (its tooltip, its stops), else None."""
    if not (RENDERERS and RENDERERS[1] == 'gl'):
        return None
    box = r.head.submit(lambda side: side.page.evaluate(js, arg))
    box['done'].wait(120)
    return box.get('value')


def seq_hover_travel(r):
    """Hover after a travel: a roadmap clicked (reduced motion: the camera travels at once) under the
    resting mouse; 1 and 2 px moves; off and back; a wheel notch under a still mouse; a wheel out over a hovered small
    roadmap until it is dropped; setProgress under the resting mouse."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 3, False])
    need(len(picks) >= 2, 'fewer than two roadmaps whose mark takes the pointer')
    o = picks[0]
    r.move(o['x'], o['y']); r.snap(f'hover {o["id"]}')
    r.page.mouse.click(o['x'], o['y']); r.snap(f'click {o["id"]}: the camera travels under the resting mouse', 1800)
    r.move(o['x'] + 1, o['y']); r.snap('move 1 px (resting)')
    r.move(o['x'] + 2, o['y']); r.snap('move 2 px')
    bare = r.ev(BARE, [.03, .97]); need(bare, 'no bare point')
    r.move(*bare); r.snap('off')
    r.move(o['x'] + 2, o['y']); r.snap('back')
    r.key('Escape', 'Escape', 1500)
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('the overview', 400)
    picks = r.ev(PICK, ['constellation', 3, False])
    need(picks, 'no roadmap at the overview')
    r.move(picks[0]['x'], picks[0]['y']); r.snap(f'hover {picks[0]["id"]}')
    r.page.mouse.wheel(0, -120); r.settle(100); r.snap('a wheel notch in under the still mouse', 400)
    r.page.mouse.wheel(0, -120); r.settle(100); r.snap('another', 400)
    # A small roadmap, hovered closer in, then wheeled out until it is no longer drawn.
    small = r.ev("""() => { const g = TauExplorer.graph, u = TauExplorer.getUniverse(); const c = u.constellations.filter(c => !c.unmapped).sort((a, b) => a.r - b.r || (a.id < b.id ? -1 : 1))[0]; return c.id; }""")
    r.do("id => TauExplorer.graph.zoomTo(id, false)", small); r.snap(f'camera to the small roadmap {small}', 400)
    me = r.ev(POINT, small)
    if me:
        r.move(me['x'], me['y']); r.snap(f'hover {small}')
        for i in range(14):
            r.page.mouse.wheel(0, 240); r.settle(100); r.snap(f'wheel out {i + 1}', 300)
            if r.ev("id => TauExplorer.graph.screenOf(id) === null", small): break
    else:
        r.notes.append('the small roadmap is not under its own middle: wheel-out removal skipped')
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('the overview', 400)
    picks = r.ev(PICK, ['constellation', 1, False])
    r.move(picks[0]['x'], picks[0]['y']); r.move(picks[0]['x'] + 2, picks[0]['y']); r.snap(f'over {picks[0]["id"]}, 2 px moved')
    r.do("""id => { const u = TauExplorer.getUniverse(), c = u.byId.get(id), p = {}; p[c.starIds[0] || id] = 35; TauExplorer.graph.setProgress(p); }""", picks[0]['id'])
    r.snap('setProgress under the resting mouse', 300)
    r.off()


def seq_touch_hits(r):
    """Touch hit sizes (phone, coarse): taps .75 px inside and outside the SVG pick's boundary of a roadmap, a layer and a
    paper, along four rays; the selection and focus after each, the camera put back."""
    rid = r.ev(TEST_PAPERS)
    r.do("id => TauExplorer.graph.zoomTo(id, false)", rid); r.snap(f'camera to {rid} (phone)', 400)
    camera = r.ev("() => TauExplorer.graph.captureCamera()")
    # The app's state here, put back with the camera where a tap changed it (a declared difference, KNOWN_DIFFERENCES,
    # leaves one page with a paper open): every step after it starts from the same state on both pages.
    view = r.ev("() => TauExplorer.getState()")
    layer = r.ev("id => TauExplorer.getUniverse().byId.get(id).starIds[0]", rid)
    for oid in (rid, layer, 'test:paper-1'):
        for k in range(4):
            pts = r.ev(BOUNDARY, [oid, k * math.pi / 2 + .3])
            if not pts:
                r.notes.append(f'{oid}: no boundary along ray {k}'); continue
            for label, pt in (('inside', pts[0]), ('outside', pts[1])):
                r.page.touchscreen.tap(*pt); r.snap(f'tap {oid} ray {k}, {label} its edge', 1200)
                r.do("([c, v]) => { const now = TauExplorer.getState(); if (JSON.stringify(now) !== JSON.stringify(v)) { const change = { ...v }; for (const k in now) if (!(k in v)) change[k] = undefined; TauExplorer.navigate(change); } const g = TauExplorer.graph; g.select(null); g.restoreCamera(c); document.activeElement && document.activeElement.blur(); }", [camera, view]); r.snap('camera put back', 400)


FOCUS_REST = 90  # ms (graph.js and gl/camera.js, scheduleFocus)


def seq_pinch(r):
    """Pinch suppression (phone): a two-finger pinch over a roadmap; a tap on it within 700 ms does nothing, after 800 ms
    selects it; a tap on the bare map within 700 ms of a pinch still clears."""
    r.snap('loaded (phone)')
    picks = r.ev(PICK, ['constellation', 1, False])
    need(picks, 'no roadmap whose mark takes the pointer')
    o = picks[0]

    # The tap within the window is made by each page's own thread right after its pinch, at its own screenOf the
    # roadmap: the pages' pinches end apart by however long the browsers take (over 0.6 s under load), so a tap made
    # for both after both pinches could fall outside one page's 700 ms.
    # Each page's deadline after its pinch, against the time its last touchend reached the window (capture, before the
    # chart's listeners): graph.js and graph-gl.js both set it to that end + 700 ms (pinch_deadlines).
    deadlines = []

    # A page says what is in front of the camera (its lastFocus, and the address) FOCUS_REST after the camera's last move
    # (scheduleFocus, both renderers): the bare tap, which closes the panel and so changes the chart's height, comes after
    # that on each page, not before it on one and after it on the other.
    def pinch(x, y, tap=None, bare=False):
        def go(side):
            side.page.evaluate("() => { if (!window.__touchEnds) { window.__touchEnds = []; window.addEventListener('touchend', e => { if (!e.touches.length) window.__touchEnds.push(Date.now()); }, true); } }")
            cdp = side.page.context.new_cdp_session(side.page)
            touch = lambda kind, d: cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [] if kind == 'touchEnd' else [{'x': x - d, 'y': y, 'id': 1}, {'x': x + d, 'y': y, 'id': 2}]})
            touch('touchStart', 20)
            for d in (24, 28, 32, 36):
                touch('touchMove', d)
                # Each move drawn before the next: an area the pinch pushes out of view keeps the headingVisible of the last
                # frame it was in, so moves merged into one frame (a busy machine) leave another value than moves drawn apart.
                side.page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
            touch('touchEnd', 0)
            cdp.detach()
            deadlines.append([side.label, side.page.evaluate("() => { const g = TauExplorer.graph, t = window.__touchEnds; return [g.suppressClicksUntil, t[t.length - 1]]; }")])
            if bare:
                side.page.evaluate("ms => new Promise(done => setTimeout(done, ms))", FOCUS_REST + 120)
                side.page.touchscreen.tap(x, y)
            if tap:
                pt = side.page.evaluate("id => { const g = TauExplorer.graph, s = g.screenOf(id), b = g.chartBox(); return s ? [b.left + s.x, b.top + s.y] : null; }", tap)
                if pt: side.page.touchscreen.tap(*pt)
                return pt
        return r.both(go)
    at = pinch(o['x'], o['y'], tap=o['id'])
    pinch_deadlines(deadlines)
    need(at[0] and at[1], 'the roadmap is not drawn after the pinch')
    r.mouse = list(at[0])
    r.snap('a tap on the roadmap within 700 ms of the pinch: nothing', 200)
    r.page.wait_for_timeout(800)
    p = r.ev(POINT, o['id']) or o
    r.page.touchscreen.tap(p['x'], p['y']); r.snap('the tap after 800 ms: selected', 1800)
    bare = r.ev(BARE, [.03, .97]); need(bare, 'no bare point')
    deadlines.clear(); pinch(bare[0], bare[1], bare=True); pinch_deadlines(deadlines)
    r.mouse = list(bare)
    r.snap('a tap on the bare map within 700 ms of a pinch: cleared', 400)


def pinch_deadlines(deadlines):
    """Each page's click suppression deadline is its pinch's end + 700 ms (within 50 ms: the window's capture listener
    and the chart's run in the same dispatch)."""
    need(len(deadlines) == 2, f'the pinch deadlines were not read on both pages: {deadlines}')
    for label, (until, end) in deadlines:
        if not (isinstance(until, (int, float)) and end and 700 <= until - end <= 750):
            raise Differs([f'{label} page: after a pinch, suppressClicksUntil is {until}, its last touchend at {end}: not the end + 700 ms'])


def seq_click_across(r):
    """Clicks whose press and release are on different objects, then a held-button drag across objects
    (hover and disk recorded after each move), then a script's click on the bare map."""
    r.off('loaded')
    overview = lambda: r.ev("() => { const t = TauExplorer.graph.transform; return [t.x, t.y, t.k]; }")
    home = overview()
    for a, b, what in (('roadmap', 'roadmap', 'nothing'), ('roadmap', 'bare', 'cleared'), ('name', 'roadmap', 'nothing'), ('bare', 'name', 'cleared')):
        # Back to the overview where a click before moved the camera (the selection travels), so every pair is looked for there.
        if overview() != home:
            r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('the overview again', 400)
        pts = r.ev(ACROSS, [b, a] if a == 'bare' else [a, b])
        if not pts:
            r.notes.append(f'press on a {a}, release on a {b}: no such pair under 6 px'); continue
        p, q = (pts[1], pts[0]) if a == 'bare' else (pts[0], pts[1])
        r.do("() => TauExplorer.graph.select(TauExplorer.getUniverse().constellations[0].id)"); r.snap('a selection to clear', 400)
        r.move(*p); r.page.mouse.down(); r.move(*q); r.page.mouse.up()
        r.snap(f'press on a {a}, release on a {b} ({what})', 600)
    r.do("() => TauExplorer.graph.select(null)"); r.snap('cleared', 300)
    if overview() != home:
        r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('the overview again', 400)
    picks = r.ev(PICK, ['constellation', 2, False]); names = r.ev(NAMES, 'galaxy'); sun = r.ev(SUN); bare = r.ev(BARE, [.03, .97])
    need(len(picks) >= 2 and names and bare, 'not enough objects for the drag')
    route = [bare, [picks[0]['x'], picks[0]['y']], [picks[1]['x'], picks[1]['y']], [names[0]['x'], names[0]['y']]] + ([sun] if sun else []) + [bare]
    r.move(*route[0]); r.page.mouse.down()
    for (x0, y0), (x1, y1) in zip(route, route[1:]):
        for i in (1, 2, 3, 4):
            r.move(x0 + (x1 - x0) * i / 4, y0 + (y1 - y0) * i / 4); r.snap('drag', 100, drag=True)
    r.page.mouse.up(); r.snap('the drag released', 400)
    r.do("() => TauExplorer.graph.select(TauExplorer.getUniverse().constellations[0].id)"); r.snap('a selection to clear', 400)
    bare = r.ev(BARE, [.03, .97])
    r.do("([x, y]) => { const g = TauExplorer.graph, t = g.canvas || g.svg.node(); t.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y })); }", bare)
    r.snap('a script\'s click on the bare map (clears; the drag\'s press is not replayed)', 400, pointer=False)


def seq_focus_press(r):
    """Focus by presses and Tab: a roadmap clicked; Tab; a press on the bare map; Tab into the chart from the
    control before it and Shift+Tab from the one after; Tab out of the last stop; a click on the bare map; Tab."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 2, False])
    need(picks, 'no roadmap whose mark takes the pointer')
    o = picks[0]
    r.move(o['x'], o['y']); r.page.mouse.click(o['x'], o['y']); r.snap(f'click {o["id"]} (focus on it)', 1800)
    r.key('Tab', 'Tab (the next stop)')
    bare = r.ev(BARE, [.03, .97]); need(bare, 'no bare point')
    r.move(*bare); r.page.mouse.down(); r.snap('press on the bare map (focus to the body)', 200); r.page.mouse.up(); r.snap('release', 300)
    r.key('Escape', 'Escape', 1500)
    r.ev(FOCUS_AROUND, False); r.key('Tab', 'Tab into the chart from the control before it (the first stop)')
    r.ev(FOCUS_AROUND, True); r.key('Shift+Tab', 'Shift+Tab from the control after it (the last stop)')
    r.key('Tab', 'Tab out of the last stop')
    r.move(*bare); r.page.mouse.click(*bare); r.snap('click on the bare map', 400)
    r.key('Tab', 'Tab')
    r.do(BLUR); r.snap('blur')


def seq_keys(r):
    """Enter and Space on a roadmap's, a layer's and a paper's stops; Enter on the sun (the disk opens, then closes)."""
    rid = r.ev(TEST_PAPERS)
    r.snap('loaded, test papers in place')
    r.focus(rid, f'focus {rid}'); r.key('Enter', 'Enter on the roadmap', 1800)
    r.focus(rid, f'focus {rid} again'); r.key('Space', 'Space on the roadmap', 1800)
    layer = r.ev("id => TauExplorer.getUniverse().byId.get(id).starIds[0]", rid)
    for oid in (layer, 'test:paper-1'):
        if r.ev(FOCUS_ID, oid):
            r.snap(f'focus {oid}'); r.key('Enter', f'Enter on {oid}', 1800)
        else:
            r.notes.append(f'{oid}: no stop')
    r.key('Escape', 'Escape', 1500)
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('the overview', 400)
    if r.ev(FOCUS_SUN):
        r.snap('focus the sun'); r.key('Enter', 'Enter on the sun (the disk opens)', 1500); r.key('Enter', 'Enter again (it closes)', 1500)
    else:
        r.notes.append('no sun stop (no disk)')
    r.do(BLUR); r.snap('blur')


def seq_tooltips(r):
    """Tooltips (6): rests of 700 ms over a roadmap, a layer, a paper and the sun ('tip' steps: GL's element shows SVG's
    tooltipOf); nothing at 200 ms; a move within the roadmap after it shows (it stays put); another roadmap; a press
    while shown (hidden until a move); leaving the box."""
    rid = r.ev(TEST_PAPERS)
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 2, False])
    need(len(picks) >= 2, 'fewer than two roadmaps whose mark takes the pointer')
    o = picks[0]
    r.move(o['x'], o['y']); r.page.wait_for_timeout(200)
    early = head_gl(r, TIP)
    if early is not None and early != '':
        raise Differs([f'the GL tooltip shows {clip(early)} 200 ms after the move'])
    r.page.wait_for_timeout(500); r.snap(f'rest over {o["id"]}', 0, tip=True)
    where = head_gl(r, TIP)
    r.page.mouse.move(o['x'] + 2, o['y'] + 1); r.page.wait_for_timeout(700)
    if head_gl(r, TIP) != where:
        raise Differs([f'the GL tooltip moved within the roadmap: {clip(where)} then {clip(head_gl(r, TIP))}'])
    r.snap('a move within the roadmap: it stays', 0, tip=True)
    p = picks[1]
    r.move(p['x'], p['y']); r.page.wait_for_timeout(700); r.snap(f'rest over {p["id"]}', 0, tip=True)
    r.page.mouse.down(); r.page.wait_for_timeout(700)
    if head_gl(r, TIP) not in (None, ''):
        raise Differs(['the GL tooltip shows during a press with no move'])
    r.page.mouse.up(); r.snap('pressed and released: hidden', 300)
    r.do("id => TauExplorer.graph.zoomTo(id, false)", rid); r.snap(f'camera to {rid}', 400)
    for oid in (r.ev("id => TauExplorer.getUniverse().byId.get(id).starIds[0]", rid), 'test:paper-1'):
        pt = r.ev(POINT, oid)
        if pt:
            r.move(pt['x'], pt['y']); r.page.wait_for_timeout(700); r.snap(f'rest over {oid}', 0, tip=True)
        else:
            r.notes.append(f'{oid}: not under its own middle')
    r.do("() => TauExplorer.graph.fitAll(false)"); r.snap('the overview', 400)
    sun = r.ev(SUN)
    if sun:
        r.move(*sun); r.page.wait_for_timeout(700); r.snap('rest over the sun', 0, tip=True)
    r.page.mouse.move(2, 2); r.page.wait_for_timeout(100)
    if head_gl(r, TIP) not in (None, ''):
        raise Differs(['the GL tooltip stays after the mouse left the chart'])
    r.snap('the mouse left the box', 200)


def seq_tooltips_phone(r):
    """A phone: a tap on a roadmap and a 700 ms rest: no tooltip."""
    r.snap('loaded (phone)')
    picks = r.ev(PICK, ['constellation', 1, False])
    need(picks, 'no roadmap whose mark takes the pointer')
    r.page.touchscreen.tap(picks[0]['x'], picks[0]['y']); r.page.wait_for_timeout(700)
    if head_gl(r, TIP) not in (None, ''):
        raise Differs(['the GL tooltip shows on a coarse pointer'])
    r.snap('a tap and a 700 ms rest: no tooltip', 300)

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
# ----- references, paper links, the link card, link keys, open pull requests -----------------------------------------
# Focus a link of an object on either renderer: its hit path (SVG) or its stop (GL), the first in drawn order.
# Without --renderers: the SVG page's first link hit path of the object in the DOM's order, as always.
FOCUS_LINK_SVG = "id => { const h = [...document.querySelectorAll('#graph path.tau-link-hit')].find(h => h.getAttribute('data-source') === id || h.getAttribute('data-target') === id); if (h) h.focus(); }"
FOCUS_LINK_OF = """(id) => { const g = TauExplorer.graph, ls = (g.debugState().links || []).filter(l => l.source === id || l.target === id); if (!ls.length) return false;
  const el = g.stops ? g.stops.elements.get(ls[0].id) : [...document.querySelectorAll('#graph path.tau-link-hit')].find(h => h.__data__ && h.__data__.id === ls[0].id); if (el) el.focus(); return !!el; }"""
# A related (reference) link of an object on the base's DOM: points along its hit path the base's pointer reaches.
REF_LINK = """([id, fractions]) => { const hs = [...document.querySelectorAll('#graph path.tau-link-hit')].filter(h => h.__data__ && h.__data__.reference && (h.__data__.source === id || h.__data__.target === id));
  // The first of its related links with points the pointer reaches (the first in the DOM may lie off the chart).
  for (const h of hs) { const m = h.getScreenCTM(), L = h.getTotalLength();
    const points = fractions.map(f => { const p = h.getPointAtLength(L * f), q = new DOMPoint(p.x, p.y).matrixTransform(m); return [q.x, q.y]; }).filter(([x, y]) => document.elementFromPoint(x, y) === h);
    if (points.length) return { id: h.__data__.id, points }; }
  return null; }"""
# The card's parts on the base's DOM (the same DOM on both renderers): an end's centre, the box's corner, a bare point of
# the map beside it.
CARD_AT = """(part) => { const card = document.querySelector('.tau-link-card'); if (!card) return null;
  const at = el => { const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; };
  if (part === 'source' || part === 'target') return at(card.querySelector('[data-end="' + part + '"] rect'));
  if (part.startsWith('node:')) { const e = card.querySelector('[data-node-id="' + CSS.escape(part.slice(5)) + '"] rect'); return e ? at(e) : null; }
  const r = card.querySelector('.tau-link-card-box').getBoundingClientRect(); return part === 'box' ? { x: r.left + 6, y: r.top + 4 } : { x: r.left - 30, y: r.bottom + 30 }; }"""
# The open pull requests' stars of the base, their centres (client px), for the pointer.
STARS_AT = """() => { const g = TauExplorer.graph, b = g.chartBox(); return g.debugState().live.map(s => ({ id: s.key, state: s.state, x: b.left + s.x, y: b.top + s.y })); }"""
PROBES |= {REF_LINK, CARD_AT, STARS_AT, LINK}
# Test papers and paper links on both pages (the published map has none): four papers on the roadmap, links from three
# other roadmaps to the first.
PAPERS_AND_LINKS = """(id) => { const g = TauExplorer.graph, u = TauExplorer.getUniverse(), c = u.byId.get(id), ring = c.r * 1.16, step = Math.min(Math.PI / 9, Math.PI * .8 / 4);
  if (!u.byId.has('test:paper-0')) { u.artefacts = u.artefacts || [];
    c.artefactIds = [0, 1, 2, 3].map(index => { const angle = Math.PI / 2 + (index - 1.5) * step, a = { id: 'test:paper-' + index, label: 'Test paper ' + index, level: 'artefact', constellationId: id, x: c.x + Math.cos(angle) * ring, y: c.y + Math.sin(angle) * ring };
      u.artefacts.push(a); u.byId.set(a.id, a); return a.id; });
    // The three other roadmaps a third of a turn apart round this one (the nearest past three of its radii in each
    // third, from straight up), so that their links reach the paper from three sides: the first three roadmaps of the
    // list lay side by side in one direction (merge data), and their links overlapped near the paper, one unreachable.
    const third = o => Math.floor((((Math.atan2(o.y - c.y, o.x - c.x) + Math.PI / 2) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI)) / (2 * Math.PI / 3));
    const far = u.constellations.filter(o => o.id !== id && !o.unmapped && Number.isFinite(o.x) && Math.hypot(o.x - c.x, o.y - c.y) > 3 * c.r)
      .sort((a, b) => Math.hypot(a.x - c.x, a.y - c.y) - Math.hypot(b.x - c.x, b.y - c.y) || (a.id < b.id ? -1 : 1));
    const others = [0, 1, 2].map(t => far.find(o => third(o) === t)).filter(Boolean);
    u.artefactEdges = (u.artefactEdges || []).concat(others.map((o, i) => ({ source: o.id, target: 'test:paper-0', count: i ? 0 : 2, whole: i === 1 }))); }
  g.setUniverse(u, { camera: g.captureCamera() }); }"""
RELATED_OF = """() => { const u = TauExplorer.getUniverse(), n = new Map(); (u.relatedEdges || []).forEach(e => [e.source, e.target].forEach(id => n.set(id, (n.get(id) || 0) + 1))); return [...n.keys()]; }"""
PROBES.add(RELATED_OF)
# The open pull requests at fixed ages and a frozen clock, on either renderer: testClock, restoreState, and on the
# SVG page each star's CSS animations paused at its age.
LIVE_SETUP = """([id, ages]) => { const g = TauExplorer.graph, item = (n, state, fresh) => ({ key: n + '@' + id, roadmapId: id, number: n, title: 'Check ' + n, url: 'https://example.invalid/' + n, user: 'checker', state, fresh });
  const items = [item(93001, 'open', false), item(93002, 'open', true), item(93003, 'merged', false), item(93004, 'closed', false), item(93005, 'open', false)], stars = {};
  items.forEach((it, i) => { stars[it.key] = { state: it.state === 'merged' ? 'merged' : it.state === 'closed' ? 'closed' : it.fresh ? 'new' : 'open', age: ages[i], born: ages[i] + 700 }; });
  // The page's live feed (live.js) calls setLive with what it fetched (nothing, offline) whenever it looks again: held
  // off from here on, so that the injected stars stay (restoreState's own setLive let through).
  if (!g.__ownSetLive) { g.__ownSetLive = g.setLive; g.setLive = function (list) { return window.__liveHeld ? this : this.__ownSetLive(list); }; }
  // testClock fixed (was performance.now(), different on the two pages): since and born are it less the ages, so the
  // looks are the same; the clock no longer differs between the pages and runs.
  g.testClock = 100000; const st = g.captureState(); st.live = items; st.stars = stars; window.__liveHeld = false; g.restoreState(st); window.__liveHeld = true;
  if (g.layers) for (const s of g.layers.live.node().children) { if (!s.__data__) continue; const age = g.testClock - s.__since; if (s.getAnimations) s.getAnimations({ subtree: true }).forEach(a => { if (a.animationName !== 'tau-live-twinkle') { a.pause(); a.currentTime = Math.max(0, age); } }); }
  if (g.hideFadedHits) g.hideFadedHits(); if (g.paintStars) g.paintStars(); else g.render(); }"""
LIVE_TICK = """(ms) => { const g = TauExplorer.graph; g.testClock += ms;
  if (g.layers) for (const s of g.layers.live.node().children) { if (!s.__data__) continue; if (s.getAnimations) s.getAnimations({ subtree: true }).forEach(a => { if (a.animationName !== 'tau-live-twinkle') a.currentTime = Math.max(0, g.testClock - s.__since); }); }
  // (A paused animation gives no end: what graph.js does at one.)
  if (g.hideFadedHits) g.hideFadedHits(); }"""


def select_link(r, rid, lid=None):
    r.do("([rid, lid]) => { const g = TauExplorer.graph; g.select(rid); if (lid) { g.selectedLinkId = lid; } if (g.scheduleHighlight) g.scheduleHighlight(); else g.scheduleRender(); }", [rid, lid])


def seq_references(r):
    """References: a roadmap selected, the references turned on; onto a related (dashed) link; click it (its card: Related
    plans, a ↔ end); off; the references turned off while it is selected (let go at the next frame)."""
    r.off('loaded')
    related = set(r.ev(RELATED_OF))
    picks = [p for p in r.ev(PICK, ['constellation', 12, True]) if p['id'] in related]
    need(picks, 'no roadmap with related plans whose mark takes the pointer')
    # The first roadmap (in PICK's order) whose related links, once it is selected and the references are on, have a
    # point the pointer reaches (a long one may lie off the chart or under the panel): its steps are recorded.
    link = None
    for n, o in enumerate(picks[:4]):
        if n:
            r.key('Escape', 'Escape clears the selection', 1500); r.do("() => TauExplorer.graph.setReferences(false)"); r.snap('references off')
            p = r.ev(DISC_FREE, o['id'])
            if not p: continue
            o = {**o, 'x': p['x'], 'y': p['y']}
        r.move(o['x'], o['y']); r.page.mouse.click(o['x'], o['y']); r.snap(f'click roadmap {o["id"]} (selected)', 1800)
        r.off()
        r.do("() => TauExplorer.graph.setReferences(true)"); r.snap('references on')
        link = r.ev(REF_LINK, [o['id'], [.5, .4, .6, .3, .7, .2, .8, .1, .9, .05, .95]])
        if link: break
    need(link, 'no roadmap among the first four with a related link the pointer can reach')
    r.move(*link['points'][0]); r.snap('onto a related link (dashed)')
    r.page.mouse.click(*link['points'][0]); r.snap('click it: its card (Related plans)', export=True)
    r.off('off the link, the card stays')
    r.do("() => TauExplorer.graph.setReferences(false)"); r.snap('references off while it is selected')
    r.key('Escape', 'Escape clears the selection', 1500)


def seq_paper_links(r):
    """A paper's links: test papers and paper links put in, the paper selected; each link hovered; one selected (its
    card, with its count or 'the whole roadmap'); wheel in and out with it selected (the end, the cut and the card
    follow); the card's source end clicked (the camera travels, the card goes)."""
    rid = r.ev(BIG_ROADMAP)
    r.do(PAPERS_AND_LINKS, rid); r.snap('test papers and paper links', 400)
    r.zoom_to(rid, 'roadmap')
    p = r.ev(POINT, 'test:paper-0')
    need(p, 'the test paper is not on the chart')
    r.move(p['x'], p['y']); r.page.mouse.click(p['x'], p['y']); r.snap('click the paper (selected)', 1800)
    r.off()
    p = r.ev(POINT, 'test:paper-0')
    need(p, 'the test paper is not on the chart after its travel')
    r.move(p['x'], p['y']); r.snap('hover the paper')
    link = None
    for i in range(3):
        # Paper links come from roadmaps far off at the paper's camera: points near its (target) end too.
        l = r.ev(LINK, ['test:paper-0', [.5, .4, .6, .3, .8, .9, .95, .97], i])
        if not l: break
        link = link or l
        r.move(*l['points'][0]); r.snap(f'onto paper link {i + 1}')
    need(link, 'the paper has no link the pointer can reach')
    r.move(*link['points'][0]); r.page.mouse.click(*link['points'][0]); r.snap('click a paper link (its card)', export=True)
    for d in (-120, -120, 120, 120):
        r.page.mouse.wheel(0, d); r.snap('wheel %s with the link selected' % ('in' if d < 0 else 'out'), 300)
    end = r.ev(CARD_AT, 'source')
    need(end, 'no card after the wheel')
    r.move(end['x'], end['y']); r.snap('onto the card\'s source end')
    r.page.mouse.click(end['x'], end['y']); r.snap('click the source end (travels, the card goes)', 1800)
    r.off()


def seq_link_card(r):
    """The link card and clicks across surfaces: press on the map and release on the card (clears); press on the card and
    release on the map (clears); press on one end and release on the other (nothing); a click on the card's box
    (nothing); a drag starting on the card (pans); from a link onto the card end of the hovered roadmap (the hover
    kept); a script's click() on the box (nothing); a script's click on the bare map (clears; no press replayed)."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 3, True])
    need(picks, 'no roadmap whose mark takes the pointer')
    o = picks[0]
    r.move(o['x'], o['y']); r.page.mouse.click(o['x'], o['y']); r.snap(f'click roadmap {o["id"]} (selected)', 1800)
    me = r.ev(DISC_FREE, o['id'])
    need(me, f'{o["id"]} has no point of its disc the pointer reaches after its travel')
    link = r.ev(LINK, [o['id'], [.5, .4, .6, .3, .7, .2, .8, .1, .9, .05, .95], 0])
    need(link, f'{o["id"]} has no link the pointer can reach')
    lid = r.ev("() => TauExplorer.graph.debugState().links.map(l => l.id)")
    first = next((l for l in lid), None)
    def card(name):
        select_link(r, o['id'], first); r.off(); r.snap(name)
    def press(a, b, name):
        r.move(a['x'], a['y']); r.page.mouse.down(); r.move(b['x'], b['y']); r.page.mouse.up(); r.snap(name)
    card('a link selected: its card')
    press(r.ev(CARD_AT, 'bare'), r.ev(CARD_AT, 'box'), 'press on the map, release on the card (clears)')
    card('the card again')
    press(r.ev(CARD_AT, 'box'), r.ev(CARD_AT, 'bare'), 'press on the card, release on the map (clears)')
    card('the card again')
    press(r.ev(CARD_AT, 'source'), r.ev(CARD_AT, 'target'), 'press on one end, release on the other (nothing)')
    card('the card again')
    b = r.ev(CARD_AT, 'box'); r.move(b['x'], b['y']); r.page.mouse.click(b['x'], b['y']); r.snap('click on the card\'s box (nothing)')
    b = r.ev(CARD_AT, 'box'); r.move(b['x'], b['y']); r.page.mouse.down()
    for i in range(1, 9): r.page.mouse.move(b['x'] + 15 * i, b['y'] + 8 * i); r.settle()
    r.page.mouse.up(); r.snap('a drag starting on the card (pans)', 400)
    card('the card again')
    me = r.ev(DISC_FREE, o['id'])
    if me:
        r.move(me['x'], me['y']); r.snap(f'hover {o["id"]}')
        l = r.ev(LINK, [o['id'], [.5, .4, .6, .3, .7, .2, .8, .1, .9, .05, .95], 0])
        end = r.ev(CARD_AT, 'node:' + o['id'])
        if l and end:
            r.move(*l['points'][0]); r.snap('onto its link')
            r.move(end['x'], end['y']); r.snap('from the link onto the card end of the hovered roadmap (hover kept)')
    r.off()
    # The bare point beside the card, taken while it is shown (the script's click() on the box clears the selection on
    # the SVG page, and the card with it).
    bare = r.ev(CARD_AT, 'bare') or dict(zip('xy', r.ev(EMPTY) or [None, None]))
    r.do("() => TauExplorer.graph.container.click()"); r.snap('a script\'s click() on the box (the SVG page clears the selection)', pointer=False)
    r.do("([x, y]) => { const e = document.elementFromPoint(x, y); e.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y })); }", [bare['x'], bare['y']])
    r.snap('a script\'s click on the bare map (clears; no press replayed)', pointer=False)


def seq_link_keys(r):
    """Keyboard over links: a roadmap selected; focus its first link; Enter (selected, its card); Tab on; Shift+Tab
    back; another roadmap hovered and Tab within 90 ms (its links reached); a link of a hovered, unselected roadmap
    focused (focus falls to the body after the refresh); a link hovered, the active roadmap changed by focusing
    another's stop (its links go with no leave), back: the link drawn hovered on both."""
    r.off('loaded')
    picks = r.ev(PICK, ['constellation', 3, True])
    need(len(picks) >= 2, 'fewer than two roadmaps whose mark takes the pointer')
    o = picks[0]
    r.move(o['x'], o['y']); r.page.mouse.click(o['x'], o['y']); r.snap(f'click roadmap {o["id"]} (selected)', 1800)
    r.off()
    r.do(FOCUS_LINK_OF, o['id']); r.snap('focus its first link')
    r.key('Enter', 'Enter on the link (selected, its card)')
    r.key('Enter', 'Enter again (no toggle)')
    r.key('Tab', 'Tab on')
    r.key('Shift+Tab', 'Shift+Tab back')
    r.do(BLUR); r.snap('blur')
    others = r.ev(PICK, ['constellation', 12, False])
    other = next((p for p in others if p['id'] != o['id']), None)
    if other:  # at the selected roadmap's camera another may not be in reach (then this step is left out)
        r.do(FOCUS_LINK_OF, o['id'])
        r.move(other['x'], other['y']); r.key('Tab', f'hover {other["id"]} and Tab within 90 ms', 0)
    r.do(BLUR); r.key('Escape', 'Escape clears the selection', 1500)
    r.off()
    others = r.ev(PICK, ['constellation', 3, True])
    need(others, 'no roadmap whose mark takes the pointer')
    h = others[0]
    r.move(h['x'], h['y']); r.snap(f'hover {h["id"]} (not selected)')
    r.do(FOCUS_LINK_OF, h['id']); r.snap('focus one of its links (focus falls to the body after the refresh)', 400)
    r.move(h['x'], h['y']); r.snap(f'hover {h["id"]} again')
    l = r.ev(LINK, [h['id'], [.5, .4, .6, .3, .7, .2, .8, .1, .9, .05, .95], 0])
    if l:
        r.move(*l['points'][0]); r.snap('onto its link (hovered)')
        two = next((p for p in others if p['id'] != h['id']), None)
        if two:
            r.focus(two['id'], f'focus {two["id"]}\'s stop (the links go, no leave)')
            r.focus(h['id'], f'focus {h["id"]}\'s stop again (the link drawn hovered)')
    r.do(BLUR); r.snap('blur')
    r.off()


def seq_live(r):
    """Open pull requests at fixed ages and a frozen clock: each star hovered (its tooltip); from a roadmap onto a
    star (the hover cleared); a click (window.open stubbed: the same page asked for on both); a click within 700 ms of a
    pinch (opens); the clock moved to 1 ms after the closed star's fade ends and pick() at its centre on both with no
    frame between."""
    # The stars lie in their roadmap's cloud (graph.js, drawLive: cloudStar), whose size follows the landed counts, so
    # how many of the five are in view at the roadmap's framing changes with the data: the roadmaps richest in links
    # first (BIG_ROADMAPS), the first with three stars on the chart and the closed one among them.
    stars = []
    for rid in r.ev(BIG_ROADMAPS, 8):
        r.zoom_to(rid, 'roadmap')
        r.do(LIVE_SETUP, [rid, [1500, 1500, 500, 2000, 3300]]); r.snap(f'open pull requests at fixed ages on {rid}', 400)
        stars = r.ev(STARS_AT)
        if len(stars) >= 3 and any(s['state'] == 'closed' for s in stars): break
    need(len(stars) >= 3, 'fewer than three stars on the chart (eight roadmaps tried)')
    for s in stars[:4]:
        r.move(s['x'], s['y']); r.snap(f'hover star {s["id"]} ({s["state"]}): its tooltip', 900, tip=True)
    r.off()
    p = r.ev(DISC_FREE, rid)
    if p:
        r.move(p['x'], p['y']); r.snap(f'hover {rid}')
        r.move(stars[0]['x'], stars[0]['y']); r.snap('from the roadmap onto a star (the hover cleared)')
    r.do("() => { window.__opened = []; window.open = (u, t, f) => { window.__opened.push([u, t, f]); return null; }; }")
    r.page.mouse.click(stars[0]['x'], stars[0]['y']); r.snap('click a star')
    r.do("() => { TauExplorer.graph.suppressClicksUntil = Date.now() + 700; }")
    r.page.mouse.click(stars[0]['x'], stars[0]['y']); r.snap('click a star within 700 ms of a pinch (opens)')
    opened = r.ev("() => window.__opened")
    need(len(opened) == 2, f'the stars\' clicks opened {len(opened)} pages, not 2')
    r.off()
    closed = next((s for s in stars if s['state'] == 'closed'), None)
    need(closed, 'no closed star on the chart')
    r.do(LIVE_TICK, 2001)
    r.ev("([x, y]) => { const g = TauExplorer.graph, b = g.chartBox(), h = g.pick(x - b.left, y - b.top); return h ? [h.id, h.tier] : null; }", [closed['x'], closed['y']])
    r.snap('the clock 1 ms after the closed star\'s fade ends', pointer=False)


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
    # Hover, clicks, focus, tooltips.
    ('hover-travel', '/atlas/', DESKTOP, False, True, False, 14, seq_hover_travel),
    ('touch-hits', '/atlas/', PHONE, True, True, False, 30, seq_touch_hits),
    ('pinch', '/atlas/', PHONE, True, True, False, 4, seq_pinch),
    ('click-across', '/atlas/', DESKTOP, False, True, False, 12, seq_click_across),
    ('focus-press', '/atlas/', DESKTOP, False, True, False, 10, seq_focus_press),
    ('keys', '/atlas/', DESKTOP, False, True, False, 10, seq_keys),
    ('tooltips', '/atlas/', DESKTOP, False, True, False, 8, seq_tooltips),
    ('tooltips-phone', '/atlas/', PHONE, True, True, False, 2, seq_tooltips_phone),
    # Links, the link card, open pull requests.
    ('references', '/atlas/', DESKTOP, False, True, False, 7, seq_references),
    ('paper-links', '/atlas/', DESKTOP, False, True, False, 12, seq_paper_links),
    ('link-card', '/atlas/', DESKTOP, False, True, False, 14, seq_link_card),
    ('link-keys', '/atlas/', DESKTOP, False, True, False, 12, seq_link_keys),
    ('live', '/atlas/', DESKTOP, False, False, False, 10, seq_live),
]
# The sequences that came with --renderers: run only in that mode (without it the checker runs the sequences above them,
# as it always has).
RENDERER_ONLY = {'hover-travel', 'touch-hits', 'pinch', 'click-across', 'focus-press', 'keys', 'tooltips', 'tooltips-phone',
                 'references', 'paper-links', 'link-card', 'link-keys', 'live'}


def gl_picks_paper(paper):
    """KNOWN_DIFFERENCES matcher: the SVG page selects nothing at a tap, the GL page selects `paper`. Returns (the head's
    record with what follows from that selection put back to the base's, [the fields put back that differed]), or None
    where the records do not show it (the step then fails as any other). Put back: the selection and hover, the app's
    state (the paper open) and with it the chart's size (the paper's panel takes height), and, only where the cameras
    differ (the SVG tap on the background moved it), what the camera decides: transform, visible counts, the names, tab
    stops, the grid's picks, the pick, cursor and tooltip at the pointer, tooltipOf. The focus only where GL's is on the
    paper and SVG's on no mark (the selection moves it). Compared as ever: other focus, disk, links, busy, clicks'
    suppression."""
    def match(a, b):
        sa, sb = a['state'], b['state']
        put = []  # the fields put back that differed: [text]
        def back(dst, src, k, where):
            if dst.get(k) != src.get(k): put.append(f'{where}.{k}: base {clip(src.get(k), 80)} / head {clip(dst.get(k), 80)}')
            dst[k] = src.get(k)
        if sa['selectedId'] is not None or sb['selectedId'] != paper:
            return None
        b2 = json.loads(json.dumps(b))
        # The paper open on the GL page (app state) opens its panel, which takes height from the chart: the size too.
        if sa['app'] != sb['app']:
            back(b2['state'], sa, 'size', 'state')
        for k in ('hoveredId', 'selectedId', 'app'):
            back(b2['state'], sa, k, 'state')
        for k in ('selectedId', 'hoveredId'):
            back(b2['query'], a['query'], k, 'debugState()')
        # The selection moves the focus to the selected mark: excused only where the GL page's focus is on the paper and
        # the SVG page's on no mark.
        if sb['focus'].get('id') == paper and sa['focus'].get('id') is None:
            back(b2['state'], sa, 'focus', 'state')
            for k in ('focus', 'lastFocus'):
                if paper in json.dumps(b['query'].get(k)): back(b2['query'], a['query'], k, 'debugState()')
        if sa['transform'] != sb['transform'] and not transform_noise(sa['transform'], sb['transform']):
            back(b2['state'], sa, 'transform', 'state')
            for k in ('transform', 'visible', 'labelVisible', 'headingVisible', 'nameVisible', 'resolved', 'labelBoxes'):
                back(b2['query'], a['query'], k, 'debugState()')
            for k in ('stops', 'joinOrder', 'reach', 'tooltips'):
                back(b2, a, k, 'record')
            if a.get('pointer') and b2.get('pointer'):
                for k in ('pick', 'cursor', 'tooltip', 'shown'):
                    if k in a['pointer']: back(b2['pointer'], a['pointer'], k, 'pointer')
        return b2, put
    return match


# Declared differences between the SVG and the GL page (svg,gl only), by (sequence, step name): (why, matcher). The
# matcher (gl_picks_paper) takes the expected difference out of the head's record; the step passes as declared only if
# the records are then equal, and every problem so excused is printed; any other difference still stops the sequence.
FLAGS_BACK_MOST = 8


STALE_FLAGS = {}  # (key, index) excused at a drag's release (flags_back), so excused again later only while still stale


def flags_back(*keys, carried=False):
    """A matcher: the head's name flags (debugState()'s keys given) that differ from the base's put back; None if none differ.
    carried: only those a drag's release excused before (STALE_FLAGS), still with the same values."""
    def match(a, b):
        b2, put = json.loads(json.dumps(b)), []
        for k in keys:
            x, y = a['query'].get(k), b['query'].get(k)
            if x == y:
                continue
            if not (isinstance(x, list) and isinstance(y, list) and len(x) == len(y)):
                return None
            diff = [i for i, (p, q) in enumerate(zip(x, y)) if p != q]
            if len(diff) > FLAGS_BACK_MOST:  # a few objects at the cull's edge, never a wholesale difference
                return None
            if carried and any(STALE_FLAGS.get((k, i)) != (x[i], y[i]) for i in diff):
                return None
            if not carried:
                STALE_FLAGS.update({(k, i): (x[i], y[i]) for i in diff})
            b2['query'][k] = x; put.append(f'debugState().{k} at {diff}' + (' (stale since the drag\'s release)' if carried else ''))
        return (b2, put) if put else None
    return match


# Declared differences met at steps whose names start with a prefix (data-dependent names): (sequence, prefix) -> (why, matcher).
KNOWN_PREFIXES = {
    # The release of a pan drag over the open disk. graph.js's render at a drag's release keeps the
    # released wide scene (cullRect: the sliding pan's overscan), and its collectScene writes an area's headingVisible for
    # every area of that scene within its reach and 40 / k of the view and 15% (close), and a roadmap's resolved flag for
    # every roadmap of that scene; the GL page has no overscan and writes the flags of what its pass culls to the view and
    # 15% (pass.js, names.js). An object between the two keeps its last flag on the GL page. Flags only: what is drawn,
    # picked and named (labelBoxes) is compared as at every step.
    ('disk-active-items', 'pan by dragging until '): (
        'the released drag\'s wide scene (SVG overscan) writes the flags (headingVisible, resolved) of objects just beyond the GL page\'s cull: flags only (sliding pan)',
        flags_back('headingVisible', 'labelVisible', 'resolved', 'nameVisible')),
    # The flags so left stale stay so at the later steps, until either page's cull reaches them again: excused only for
    # the objects excused at the release, with the same values there.
    ('disk-active-items', ''): (
        'flags left stale by the drag\'s release (the same objects, the same values): flags only (sliding pan)',
        flags_back('headingVisible', 'labelVisible', 'resolved', 'nameVisible', carried=True)),
}

KNOWN_DIFFERENCES = {
    ('touch-hits', 'tap test:paper-1 ray 2, outside its edge'): (
        'SVG: the tap selects nothing (Blink\'s touch adjustment scores the roadmap group\'s DOM box, disc and select ring, '
        'over the paper\'s and re-hit-tests at the tap: background, selection cleared, camera moved); GL picks the paper '
        '(its own hit boxes; matching the DOM box made the grid taps worse, 814 vs 836 of 841). A declared difference',
        gl_picks_paper('test:paper-1')),
    # The same paper on its fourth ray (step 48; reached once step 44 no longer stops the sequence): the tap lies inside
    # the roadmap group's DOM box (score 0 against the paper's .54), the same mechanism.
    ('touch-hits', 'tap test:paper-1 ray 3, outside its edge'): (
        'as ray 2: SVG selects nothing (the tap lies inside ModularCurves\' group box, score 0 against the paper\'s .54, and its '
        're-hit-test finds nothing); GL picks the paper. A declared difference',
        gl_picks_paper('test:paper-1')),
}

# --scope picking: the sequences run, with their least step counts once the link steps are left out
# (the counts of an svg,svg run, 2026-12-15).
# Not run: disk and disk-active-items, phone (its link taps are required).
PICKING_LEAST = {'overview': 12, 'names': 17, 'stars': 6, 'focus': 11, 'selected': 13, 'tauceti': 5, 'camera': 10, 'coarse-focus-selected': 13, 'same-frame': 7,
                 'hover-travel': 32, 'touch-hits': 49, 'pinch': 4, 'click-across': 36, 'focus-press': 12, 'keys': 13, 'tooltips': 11, 'tooltips-phone': 2}
# --scope links: links on in both pages, their steps back (the full least counts), phone with its link taps, and the
# links' own sequences. Not run: disk and disk-active-items.
# The counts of an svg,svg --scope links run (2026-12-15).
LINKS_LEAST = {'overview': 17, 'coarse-focus-selected': 13, 'same-frame': 7, 'names': 22, 'stars': 11, 'focus': 14, 'selected': 18, 'camera': 10, 'phone': 4,
               'tauceti': 10, 'hover-travel': 32, 'touch-hits': 49, 'pinch': 4, 'click-across': 36, 'focus-press': 12, 'keys': 13, 'tooltips': 11,
               'tooltips-phone': 2, 'references': 9, 'paper-links': 16, 'link-card': 23, 'link-keys': 17, 'live': 13}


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
    STALE_FLAGS.clear()  # what a drag in an earlier run (another sequence, a record played back) excused is not excused here
    r = Run(base, head, still, past)
    r.seq = getattr(fn, '__name__', '')[4:].replace('_', '-')
    try:
        boxes = [side.submit(lambda s, o=origin: s.open(o, path, viewport, coarse, still)) for side, origin in zip(sides, origins)]
        for box in boxes:
            if not box['done'].wait(600):
                raise CheckError('a page did not finish loading within 600 s')
        if 'error' in boxes[0]:
            e = boxes[0]['error']
            raise e if isinstance(e, (Precondition, CheckError, TapeMiss)) else CheckError(f'base page did not load: {type(e).__name__}: {str(e)[:600]}')
        if 'error' in boxes[1]:
            return 0, 'at the start', [f'head page did not load: {type(boxes[1]["error"]).__name__}: {str(boxes[1]["error"])[:600]}'], [], r
        fn(r)
        if RENDERERS:  # and after the last step
            box = head.submit(lambda s: s.page.evaluate(DRAWING))
            if not box['done'].wait(600) or 'error' in box: raise CheckError(f'the head page did not say what it draws with: {box.get("error")}')
            wrong = wrong_renderer(head.renderer, *box['value'])
            if wrong: raise Differs([f'head page: {wrong}'])
        return r.count, None, None, r.notes, r
    except Differs as d:
        return r.count, r.where, d.problems, r.notes, r
    finally:
        for side in sides:
            side.submit(lambda s: s.close())['done'].wait(120)


def judged(result, used, least):
    """A finished sequence's outcome, the same for an ordinary run and for --svg-refs-check's live one: (its problems, page
    errors that differ among them; the page errors by side; why the check cannot vouch for the head, else None). Raises
    CheckError when it took fewer steps than it takes when it does all it is for."""
    steps, _, problems, _, _ = result
    if not problems and steps < least:
        raise CheckError(f'it took {steps} steps, fewer than the {least} it takes when it does all it is for')
    errors, problems = {side.label: list(side.errors) for side in used}, list(problems or [])
    # An error the head's page throws and the base's does not is a difference even where everything compared
    # agrees; so is one the base throws that the head does not, or throws differently.
    if errors['base'] != errors['head']:
        problems.append(f'page errors: base {errors["base"][:3]} / head {errors["head"][:3]}')
    # The same errors on both: the base's page already fails, so the check cannot vouch for the head's (exit
    # status 3), though the change did not cause them.
    same = errors['base'] and errors['base'] == errors['head']
    return problems, errors, f'the base page already throws errors, the head the same ones, so the check cannot vouch for the head: {errors["base"][:3]}' if same else None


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
    ap.add_argument('--renderers', help='GL mode: BASE,HEAD renderers (svg or gl) on the one --site; the base must be svg')
    ap.add_argument('--site', type=Path, help='GL mode: the site both pages load')
    ap.add_argument('--scope', choices=['picking', 'links'], help='GL mode: what is compared (picking: no links, no disk items; links: no disk items)')
    ap.add_argument('--gpu', action='store_true', help='GL mode (svg,gl): GL pages on the machine\'s GPU (else SwiftShader)')
    ap.add_argument('--chrome', help='GL mode with --gpu: the browser to run GL pages in')
    ap.add_argument('--svg-refs', choices=['auto', 'record', 'use', 'off'], help='GL mode (svg,gl): the SVG base recorded and played back (svg_tape.py), to save time while developing; default off, both pages live')
    ap.add_argument('--svg-refs-check', type=int, default=0, help='N sequences played back run again live; their outcomes must agree')
    args = ap.parse_args()
    global VERBOSE, RENDERERS, SCOPE, CHROME
    VERBOSE = args.verbose
    if args.renderers:
        RENDERERS = tuple(args.renderers.split(','))
        if len(RENDERERS) != 2 or not set(RENDERERS) <= {'svg', 'gl'} or RENDERERS[0] != 'svg':
            ap.error('--renderers takes svg,svg or svg,gl')
        if not args.site or args.base or args.head or args.past_structure:
            ap.error('--renderers takes --site, not --base, --head or --past-structure')
        args.base = args.head = args.site
        SCOPE, CHROME = args.scope, args.chrome
    elif args.scope or args.site or args.gpu or args.chrome or args.svg_refs or args.svg_refs_check:
        ap.error('--scope, --site, --gpu, --chrome, --svg-refs and --svg-refs-check go with --renderers')
    if args.chrome and not args.gpu:
        ap.error('--chrome goes with --gpu')
    if args.gpu and 'gl' not in RENDERERS:
        ap.error('--gpu and --chrome go with --renderers svg,gl: they are for the GL page')
    if args.svg_refs_check < 0:
        ap.error('--svg-refs-check takes 0 or more')
    if args.svg_refs not in (None, 'off') and RENDERERS != ('svg', 'gl'):
        ap.error('--svg-refs auto, record and use go with --renderers svg,gl: the other pairs always run live')
    if args.svg_refs_check and args.svg_refs not in ('auto', 'use'):
        ap.error('--svg-refs-check needs --svg-refs auto or use: nothing is played back otherwise')
    args.svg_refs = args.svg_refs or 'off'  # live unless asked: a record is a convenience for development
    sequences = SEQUENCES if RENDERERS else [s for s in SEQUENCES if s[0] not in RENDERER_ONLY]
    if args.list:
        for name, path, vp, coarse, still, quick, least, fn in sequences:
            print(f'{name:24s} {path:16s} {vp[0]}x{vp[1]}{" touch" if coarse else ""}{" reduced-motion" if still else ""}{" (quick)" if quick else ""}  {fn.__doc__.split(".")[0].strip()}')
        return 0
    if not args.base or not args.head:
        ap.error('--base and --head are required')
    for site in (args.base, args.head):
        if not (site / 'atlas' / 'index.html').is_file():
            ap.error(f'{site}: no atlas/index.html (give the folder served at /)')
    only = set(args.only.split(',')) if args.only else None
    unknown = (only or set()) - {s[0] for s in sequences}
    if unknown:
        ap.error(f'unknown sequence(s): {", ".join(sorted(unknown))}')
    chosen = [s for s in sequences if (s[0] in only if only else (s[5] or not args.quick))]
    if SCOPE == 'picking':
        chosen = [s[:6] + (PICKING_LEAST[s[0]],) + s[7:] for s in chosen if s[0] in PICKING_LEAST]
    elif SCOPE == 'links':
        chosen = [s[:6] + (LINKS_LEAST[s[0]],) + s[7:] for s in chosen if s[0] in LINKS_LEAST]
    outside = (only or set()) - {s[0] for s in chosen}
    if outside:
        ap.error(f'not in --scope {SCOPE}: {", ".join(sorted(outside))}')
    if not chosen:
        ap.error('no sequence to run')

    report, failed, structural, error, t0 = [], 0, 0, None, time.time()
    servers, sides = [serve(args.base), serve(args.head)], []
    origins = [o for _, o in servers]
    # The recorded SVG base (svg_tape.py): GL mode with an SVG base and a GL head (svg,svg proves the mode itself, live).
    taping = RENDERERS == ('svg', 'gl') and args.svg_refs != 'off'
    flags = lambda renderer: LAUNCH_ARGS + ((GL_GPU if args.gpu else GL_SOFTWARE) if renderer == 'gl' else [])
    started = sides = []  # the sides started (the base only once a sequence runs it live), stopped at the end

    def new_side(label, renderer=None):
        s_ = Side(label, flags(renderer) if RENDERERS else None, renderer)
        started.append(s_)
        return s_

    base_side, head_side = [None], [None]

    def real_base():
        if base_side[0] is None:
            base_side[0] = new_side('base', RENDERERS[0] if RENDERERS else None)
        return base_side[0]

    refs = {}
    if taping:
        with sync_playwright() as p_:
            exe = p_.chromium.executable_path
        refs['browser'] = [exe, os.path.getsize(exe) if os.path.exists(exe) else None]
        refs['root'] = svg_tape.default_root(Path(__file__).resolve().parents[1]) / 'equivalence'
        refs['test'] = svg_tape.source_hash(__file__, svg_tape.__file__)

    def relative(url, origin=origins[0], site=args.base):
        if not url.startswith(origin + '/'):
            return None, None
        rel = urllib.parse.unquote(urllib.parse.urlparse(url).path).lstrip('/')
        if not rel or (site / rel).is_dir():
            rel = (rel.rstrip('/') + '/index.html').lstrip('/')
        return rel, site / rel

    def run_seq(name, path, viewport, coarse, still, fn, live=False):
        """One sequence, the base played back where its record answers, else live (and recorded). Returns (run's
        result, the sides used, how the base ran)."""
        go = lambda base: run([base, head_side[0]], origins, path, viewport, coarse, still, fn, args.past_structure)
        if not taping or live:
            return go(real_base()), [real_base(), head_side[0]], 'live' if taping else None
        # The checker's and the tape's own source are in the key: any change to them records anew. (Each call played back must
        # also be the very call recorded, compared by hash: svg_tape.py; but how the page is opened is no such call.)
        key = svg_tape.key_of(['equivalence', refs['test'], name, SCOPE, RENDERERS, svg_tape.file_hash(args.base / path.lstrip('/') / 'index.html'), refs['browser'], flags(RENDERERS[0])])
        where = refs['root'] / ('%s-%s.zip' % (name, key))
        if args.svg_refs in ('auto', 'use'):
            tape, why = svg_tape.Tape.load(where, sleep_waits=False, resolve=lambda rel: args.base / rel)
            if tape is not None:
                rs = ReplaySide(tape, RENDERERS[0])
                TAPE_PLAYING[0], result = tape, None
                try:
                    result = go(rs)
                except (TapeMiss, CheckError, Precondition):
                    if tape.missed is None:
                        raise
                finally:
                    TAPE_PLAYING[0] = None
                    tape.close()
                if tape.missed is None:
                    print(f'     svg-refs {name}: played back ({tape.pos} of {len(tape.entries)} base calls)', flush=True)
                    return result, [rs, head_side[0]], 'played back'
                why = f'the record did not answer ({tape.missed[:300]})'
            print(f'     svg-refs {name}: {why}; running live', flush=True)
        base = real_base()
        if args.svg_refs == 'use':
            return go(base), [base, head_side[0]], 'live'
        base.tape, ok = svg_tape.Tape('record', where, meta={'sequence': name, 'test': refs['test'], 'recorded': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}), False
        TAPE_RECORDING[0] = base.tape
        try:
            result = go(base)
            ok = True
        finally:
            TAPE_RECORDING[0] = None
            tape, base.tape = base.tape, None
            if ok:
                tape.save(relative)
                print(f'     svg-refs {name}: recorded ({len(tape.entries)} base calls)' + (f'; not replayable, live every time: {tape.cannot_why}' if tape.cannot_why else ''), flush=True)
            else:
                tape.discard()
        return result, [base, head_side[0]], 'recorded'

    try:
        if RENDERERS:
            head_side[0] = new_side('head', RENDERERS[1])
            if not taping:
                real_base()
        else:
            base_side[0], head_side[0] = new_side('base'), new_side('head')
        for name, path, viewport, coarse, still, quick, least, fn in chosen:
            t = time.time()
            try:
                result, used, how = run_seq(name, path, viewport, coarse, still, fn)
                steps, where, _, notes, r = result
                problems, errors, unsure = judged(result, used, least)
            except (CheckError, Precondition) as e:
                error = f'{name}: {e}'
                report.append({'sequence': name, 'ok': False, 'error': str(e)})
                print(f'ERROR {error}', flush=True)
                break
            entry = {'sequence': name, 'steps': steps, 'where': where, 'seconds': round(time.time() - t, 1), 'ok': not problems, 'problems': problems, 'page_errors': errors, 'notes': notes,
                     'reseeded': r.reseeded, 'on_seeded': r.on_seeded, 'declared': r.known, **({'svg_refs': how} if how else {})}
            for step, sname, why, put in r.known:
                print(f'     declared difference in {name}, step {step} "{sname}": {why}; excused ({len(put)}):', flush=True)
                for p in put: print(f'       {p}', flush=True)
            if args.past_structure:
                entry['ok'] = not problems and not r.structure
                entry.update({'outcome': 'behaviour differs' if problems else 'structure differs' if r.structure else 'equal',
                              'steps_equal': r.equal, 'steps_structure_differs': [s['step'] for s in r.structure], 'structure_steps': r.structure,
                              'first_behaviour_difference': {'where': where or f'after its {steps} steps', 'problems': problems} if problems else None})
            report.append(entry)
            if unsure:
                entry['ok'] = False
                error = f'{name}: {unsure}'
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
        # --svg-refs-check N: sequences played back run again live; the outcome must be the same.
        played = [e for e in report if e.get('svg_refs') == 'played back']
        if args.svg_refs_check and played and not error:
            import random
            for e in random.sample(played, min(args.svg_refs_check, len(played))):
                spec = next(s_ for s_ in chosen if s_[0] == e['sequence'])
                try:
                    result, used, how = run_seq(spec[0], *spec[1:5], spec[7], live=True)
                    problems, errors, unsure = judged(result, used, spec[6])
                except (CheckError, Precondition) as failure:
                    e['svg_refs_check'] = {'live': {'ok': False, 'error': str(failure)}, 'same': False}
                    raise CheckError(f'svg-refs check {e["sequence"]}: {failure}') from failure
                steps, where = result[:2]
                live_ok = not problems and not unsure
                same = (live_ok, steps, where) == (e['ok'], e['steps'], e['where'])
                e['svg_refs_check'] = {'live': {'ok': live_ok, 'steps': steps, 'where': where, 'problems': problems[:3], 'page_errors': errors}, 'same': same}
                if unsure:
                    raise CheckError(f'svg-refs check {e["sequence"]}: {unsure}')
                if same:
                    print(f'ok   svg-refs check {e["sequence"]}: a live run agrees ({steps} steps, {"ok" if live_ok else "differs at " + str(where)})', flush=True)
                else:
                    failed += 1
                    print(f'FAIL svg-refs check {e["sequence"]}: played back ok={e["ok"]} steps={e["steps"]} where={e["where"]}, live ok={live_ok} steps={steps} where={where}', flush=True)
                    for problem in list(problems or [])[:3]: print('      ' + problem, flush=True)
    except CheckError as e:
        error = error or str(e)
        print(f'ERROR {error}', flush=True)
    except Exception as e:  # the browser or its driver failed
        error = error or f'{type(e).__name__}: {e}'
        print(f'ERROR {error}', flush=True)
    finally:
        for side in sides: side.stop()
        for server, _ in servers: server.shutdown()
        # Run.measured's passes (names re-placed with the GL page's widths): counted; more than a tenth of the steps is a
        # failure of the run (the names' places would then hang on text measurement too often). Every step compared while the
        # SVG page held those widths, the later ones of the sequence too, is counted and said beside it: one early pass makes
        # most of a sequence such steps, so the cap is not on them; each width held was checked (OWN_WIDTHS). Counted before the report is written, so that
        # its status agrees with the exit status.
        steps_all, reseeded, on_seeded = (sum(e.get(k, 0) for e in report) for k in ('steps', 'reseeded', 'on_seeded'))
        if RENDERERS == ('svg', 'gl') and SCOPE in ('picking', 'links', 'disk'):
            disk_steps = [n for e in report for n in e.get('notes', []) if 'DISK NAMES RULE' in n]
            moved = sum(int(m.group(1)) for n in disk_steps for m in [re.search(r'(\d+) of \d+ shown, hidden or moved', n)] if m)
            print(f'names re-placed with the GL page\'s widths (Run.measured): {reseeded} of {steps_all} steps, {on_seeded} compared while it held them; declared differences met: {sum(len(e.get("declared", [])) for e in report)}; '
                  f'disk names rule applied at {len(disk_steps)} steps ({moved} names shown, hidden or moved there, not compared)', flush=True)
            if steps_all and reseeded > .1 * steps_all:
                failed += 1
                print(f'FAIL the run: {reseeded} of {steps_all} steps passed only with re-placed names (over 10%)', flush=True)
        audit = None
        if args.svg_refs_check:  # what was audited, not what was asked for: a sequence run live has nothing to audit
            audit = {'asked': args.svg_refs_check, 'done': sum(1 for e in report if 'svg_refs_check' in e), 'played_back': sum(1 for e in report if e.get('svg_refs') == 'played back')}
            print(f'svg-refs check: {audit["done"]} of {audit["asked"]} asked for audited, {audit["played_back"]} of {len(report)} sequences played back'
                  + ('' if audit['played_back'] else ' (nothing to audit: every sequence ran live)'), flush=True)
        if args.report:
            args.report.write_text(json.dumps({'status': status(error, failed, structural), 'error': error, 'past_structure': args.past_structure, **({'svg_refs_audit': audit} if audit else {}), 'sequences': report}, indent=1))
    said = (f'{failed} where behaviour differs, {structural} where only the structure differs' if args.past_structure else f'{failed} with differences')
    print(f'{len(report)} sequences, {sum(e.get("steps", 0) for e in report)} steps, {said}{", stopped by an error" if error else ""} ({time.time() - t0:.0f} s)')
    if SCOPE in ('links', 'disk') and NOVA_SKIPPED[0]:
        print(f'grid points in a merged star\'s nova ring left out (declared): {NOVA_SKIPPED[0]}')
    return status(error, failed, structural)


def status(error, failed, structural):
    return 3 if error else 1 if failed else 5 if structural else 0


if __name__ == '__main__':
    sys.exit(main())
