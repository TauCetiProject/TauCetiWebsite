#!/usr/bin/env python3
"""Browser checks for the map's query and state API: pick, screenOf, chartBox, tabStops,
tooltipOf, captureState/restoreState and debugState().labelBoxes agree with what the DOM of the SVG renderer does, at
several cameras: the overview, a sector, a roadmap selected with its links, a layer hovered, the open disk, a phone held
sideways with a roadmap open, and a touch screen. Runs on the atlas (index.html) unless given another page.
It needs a built site (the page's path or URL as its argument, else the built atlas/index.html beside these tests)
and chooses its roadmap from the data it finds there."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
url = next((arg for arg in sys.argv[1:] if not arg.startswith('--')), (REPO / 'index.html').as_uri())
checks, errors, counts = [], [], {}


def record(name, ok, detail=None):
    checks.append(name)
    if not ok:
        print(json.dumps({'failedCheck': name, 'detail': detail, 'checks': checks, 'pageErrors': errors}, indent=2, default=str))
        raise AssertionError(name)


def settle(page, ms=500):
    page.wait_for_timeout(ms)
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")


# The object an element of the chart stands for, read from the attributes its mark carries (data-node-id, data-level,
# data-label-for), as the click handlers act on it: null for the background, {id: '?'} for an element nothing maps.
READ = """const LEVEL = { constellation: 'roadmap', star: 'star', planet: 'planet', artefact: 'artefact', mathlib: 'disk' };
  const read = e => { let n; const host = TauExplorer.graph.container;
    if (e === host || e.matches('svg.tau-graph')) return null;
    if ((n = e.closest('g.tau-label'))) return { id: n.getAttribute('data-label-for'), kind: [...n.classList].find(c => c.startsWith('tau-label-')).slice(10), tier: 'name' };
    if ((n = e.closest('.tau-link-card [data-end]'))) return { id: n.getAttribute('data-node-id'), kind: 'card', tier: 'card' };
    if (e.closest('.tau-link-card')) return { id: null, kind: 'card', tier: 'card' };
    if ((n = e.closest('.tau-live-hit, .tau-live'))) return { id: n.__data__.key, kind: 'live', tier: 'live' };
    if (e.matches('.tau-link-hit')) return { id: e.__data__.id, kind: 'link', tier: 'link' };
    if (e.matches('.tau-core-hit')) return { id: e.closest('[data-node-id]').getAttribute('data-node-id'), kind: 'core', tier: 'core' };
    if ((n = e.closest('.tau-node, .tau-proxy'))) return { id: n.getAttribute('data-node-id'), kind: n.getAttribute('data-level'), tier: LEVEL[n.getAttribute('data-level')] };
    return { id: '?', kind: '?', tier: e.localName + '.' + e.getAttribute('class') }; };
  const inert = e => e.matches('.tau-distance-ring, .tau-sector-rule, .tau-system-link');"""

# pick on a grid of points against the topmost element there (under the 1-pixel guides, which act on
# nothing, the element below them). A point under the page's own controls over the map acts on nothing in the chart: null.
GRID = """step => { """ + READ + """
  const g = TauExplorer.graph, box = g.chartBox(), host = g.container, out = { points: 0, covered: 0, inert: 0, background: 0, tiers: {}, mismatches: 0, disagree: [] };
  for (let y = step / 2; y < box.height; y += step) for (let x = step / 2; x < box.width; x += step) {
    const top = document.elementFromPoint(box.left + x, box.top + y);
    if (!top || !host.contains(top)) { out.covered++; const got = g.pick(x, y); if (got !== null) { out.mismatches++; out.disagree.push({ x, y, expected: null, got, top: top && top.localName + '.' + top.getAttribute('class') }); } continue; }
    let expected;
    if (inert(top)) { out.inert++; const under = document.elementsFromPoint(box.left + x, box.top + y).find(e => host.contains(e) && !inert(e)); expected = under ? read(under) : null; }
    else expected = read(top);
    const got = g.pick(x, y);
    out.points++;
    if (!expected) out.background++; else out.tiers[expected.tier] = (out.tiers[expected.tier] || 0) + 1;
    const same = expected === null ? got === null : !!got && got.id === expected.id && got.kind === expected.kind && got.tier === expected.tier;
    if (!same) { out.mismatches++; if (out.disagree.length < 8) out.disagree.push({ x, y, expected, got, top: top.localName + '.' + top.getAttribute('class') }); }
  }
  return out; }"""

# screenOf against the centre of the mark's rect (and, where the mark has a disc of that radius, against its half-width),
# for a sample of each kind drawn; and null for a roadmap that is not drawn.
SCREEN = """n => { const g = TauExplorer.graph, box = g.chartBox(), v = g.visible, map = g.svg.node(), out = { checked: {}, bad: [] };
  const sample = list => (list || []).filter((_, i) => i % Math.max(1, Math.floor((list || []).length / n)) === 0).slice(0, n);
  // How wide the browser draws a dot of the disk's kind (a stroke of no length, round, non-scaling) in an SVG that fits
  // the map's view into the chart's box, per pixel of its stroke-width: found by pointing across a 40 px one laid over the page.
  const strokeFit = (() => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    svg.setAttribute('viewBox', `0 0 ${g.width} ${g.height}`);
    svg.style.cssText = `position:fixed;left:0;top:0;width:${box.width}px;height:${box.height}px;z-index:2147483647`;
    for (const [name, value] of [['d', `M${g.width / 2},${g.height / 2}h0`], ['stroke', '#fff'], ['stroke-width', 40], ['stroke-linecap', 'round'], ['vector-effect', 'non-scaling-stroke'], ['pointer-events', 'stroke']]) path.setAttribute(name, value);
    svg.appendChild(path); document.body.appendChild(svg);
    let hits = 0; for (let x = 0; x < box.width; x += .25) if (document.elementFromPoint(x, box.height / 2) === path) hits++;
    svg.remove(); return hits * .25 / 40; })();
  out.strokeFit = strokeFit;
  const mark = (layer, id) => map.querySelector('.tau-layer-' + layer + ' [data-node-id="' + CSS.escape(id) + '"]');
  // A star that shows, by the DOM alone: its centre in the box, its opacities above 0.
  const shows = e => { const b = e.querySelector('.tau-live-core').getBoundingClientRect(), x = b.left + b.width / 2 - box.left, y = b.top + b.height / 2 - box.top;
    return x >= 0 && y >= 0 && x <= box.width && y <= box.height && +getComputedStyle(e).opacity > 0 && +getComputedStyle(e.querySelector('.tau-live-halo')).opacity > 0; };
  const groups = [
    ['roadmap', sample(v.constellations).map(d => { const m = mark('constellation', d.id); return [d.id, m, m && m.querySelector(d.resolved ? '.tau-constellation-disc' : '.tau-beacon')]; })],
    ['star', sample(v.stars).map(d => { const m = mark('star', d.id); return [d.id, m, m && m.querySelector('.tau-star-core')]; })],
    ['planet', sample(v.planets).map(d => { const m = mark('planet', d.id); return [d.id, m, m && m.querySelector('.tau-planet-body')]; })],
    // A paper: half its body diamond's height (6 px to its points). A disk item: half its core dot's stroke width (a dot of
    // that diameter), times what the browser makes of such a stroke in this box (strokeFit). An open pull request: its halo circle's half-width (not while flaring: CSS scales it).
    ['artefact', sample(v.artefacts).map(d => { const m = mark('artefact', d.id); return [d.id, m, m && (e => e.getBoundingClientRect().height / 2)(m.querySelector('.tau-artefact-body'))]; })],
    ['disk', sample(v.disk).map(d => { const m = mark('disk', d.id); return [d.id, m && m.querySelector('.tau-disk-hit'), m && parseFloat(m.querySelector('.tau-disk-core').getAttribute('stroke-width')) / 2 * strokeFit]; })],
    // The sun counts as drawn while its corona (2.1 times its disc) meets the view and 15% of it each side (the cull).
    ['core', g.universe.core && (b => { const r = b.width / 2 * 2.1, x = b.left + b.width / 2 - box.left, y = b.top + b.height / 2 - box.top;
      if (x + r > -.15 * box.width && x - r < 1.15 * box.width && y + r > -.15 * box.height && y - r < 1.15 * box.height) return true;
      out.checked.coreNotDrawn = 1; if (g.screenOf(g.universe.core.id) !== null) out.bad.push({ kind: 'core not drawn', s: g.screenOf(g.universe.core.id) }); return false; })(map.querySelector('.tau-core-disc').getBoundingClientRect())
      ? [[g.universe.core.id, map.querySelector('.tau-core-disc'), map.querySelector('.tau-core-disc')]] : []],
    ['live', sample([...g.layers.live.node().children].filter(shows)).map(e => [e.__data__.key, e.querySelector('.tau-live-core'), e.__state === 'merged' ? null : e.querySelector('.tau-live-halo')])]];
  for (const [kind, rows] of groups) for (const [id, element, disc] of rows) {
    const s = g.screenOf(id), b = element && element.getBoundingClientRect(), x = b && b.left + b.width / 2 - box.left, y = b && b.top + b.height / 2 - box.top;
    out.checked[kind] = (out.checked[kind] || 0) + 1;
    const r = disc == null ? null : typeof disc === 'number' ? disc : disc.getBoundingClientRect().width / 2;
    if (!b || !s || Math.abs(s.x - x) > 1 || Math.abs(s.y - y) > 1 || !(s.r > 0) || (r !== null && Math.abs(s.r - r) > (kind === 'disk' ? .1 : 1))) out.bad.push({ kind, id, s, dom: b && [x, y, r] });
  }
  // A star faded to nothing, or beyond the box by the canvas's reach (its halo at a flare's 2.3 times and 2 px), is not drawn.
  for (const e of g.layers.live.node().children) {
    const halo = e.querySelector('.tau-live-halo'), b = e.querySelector('.tau-live-core').getBoundingClientRect(), cx = b.left + b.width / 2 - box.left, cy = b.top + b.height / 2 - box.top;
    const reach = (e.__state === 'merged' ? +halo.getAttribute('r') * +/scale\\(([-\\d.e]+)\\)/.exec(e.getAttribute('transform'))[1] * g.transform.k * g.boxFit().fit : halo.getBoundingClientRect().width / 2) * 2.3 + 2;
    const gone = +getComputedStyle(e).opacity <= 0 || +getComputedStyle(halo).opacity <= 0 || cx + reach < 0 || cy + reach < 0 || cx - reach > box.width || cy - reach > box.height;
    if (gone) { out.checked.liveNotDrawn = (out.checked.liveNotDrawn || 0) + 1; if (g.screenOf(e.__data__.key) !== null) out.bad.push({ kind: 'live not drawn', id: e.__data__.key, s: g.screenOf(e.__data__.key) }); }
  }
  const far = g.universe.constellations.find(c => !v.constellations.includes(c));
  if (far) { out.checked.undrawn = 1; if (g.screenOf(far.id) !== null) out.bad.push({ kind: 'undrawn', id: far.id, s: g.screenOf(far.id) }); }
  return out; }"""

# Open pull requests' stars faded to nothing (computed opacity 0): pick at their centre reports what lies under them, never
# the star, and tooltipOf gives null.
FADED = """() => { const g = TauExplorer.graph, box = g.chartBox(), out = { checked: 0, bad: [] };
  for (const e of g.layers.live.node().children) {
    if (!(+getComputedStyle(e).opacity <= 0 || +getComputedStyle(e.querySelector('.tau-live-halo')).opacity <= 0)) continue;
    const b = e.querySelector('.tau-live-core').getBoundingClientRect(), x = b.left + b.width / 2 - box.left, y = b.top + b.height / 2 - box.top, key = e.__data__.key;
    if (x < 1 || y < 1 || x > box.width - 1 || y > box.height - 1) continue;
    const hit = g.pick(x, y), tip = g.tooltipOf(key);
    // Nor does the page: no hit of its own is under its centre.
    const reached = document.elementsFromPoint(box.left + x, box.top + y).some(n => { const h = n.closest('.tau-live-hit, .tau-live'); return !!h && h.__data__.key === key; });
    out.checked++;
    if ((hit && hit.id === key) || tip !== null || reached) out.bad.push({ key, hit, tip, reached });
  }
  return out; }"""

# debugState().labelBoxes against each name's hit rectangle (its box as placed), and the names drawn.
LABELS = """() => { const g = TauExplorer.graph, box = g.chartBox(), boxes = g.debugState().labelBoxes, out = { checked: 0, bad: [], missing: [] };
  const rects = new Map([...g.container.querySelectorAll('.tau-layer-label g.tau-label')].map(e => [e.__data__.id, e.querySelector('rect.tau-label-hit')]));
  for (const l of boxes) {
    const rect = rects.get(l.id);
    if (!rect) { out.missing.push(l.id); continue; }
    const b = rect.getBoundingClientRect(), dom = [b.left - box.left, b.top - box.top, b.width, b.height];
    out.checked++;
    if ([l.x, l.y, l.w, l.h].some((value, i) => Math.abs(value - dom[i]) > 1)) out.bad.push({ id: l.id, box: [l.x, l.y, l.w, l.h], dom });
  }
  out.extra = rects.size - boxes.length + out.missing.length;
  return out; }"""

# tooltipOf against the <title> child of the element that takes the pointer for the object; null for a disk item (no
# title) and for a roadmap not drawn.
TIPS = """n => { const g = TauExplorer.graph, v = g.visible, host = g.container, out = { checked: 0, bad: [] };
  const sample = list => (list || []).filter((_, i) => i % Math.max(1, Math.floor((list || []).length / n)) === 0).slice(0, n);
  const ids = [...sample(v.constellations), ...sample(v.stars), ...sample(v.planets), ...sample(v.artefacts)].map(d => d.id);
  if (g.universe.core) ids.push(g.universe.core.id);
  [...g.layers.live.node().children].slice(0, n).forEach(e => ids.push(e.__data__.key));
  for (const id of ids) {
    const element = g.universe.core && id === g.universe.core.id ? host.querySelector('.tau-core-hit')
      : [...host.querySelectorAll('.tau-layer-constellation > g, .tau-layer-star > g, .tau-layer-planet > g, .tau-layer-artefact > g')].find(e => e.getAttribute('data-node-id') === id)
        || [...g.layers.live.node().children].find(e => e.__data__.key === id);
    // A star faded to nothing shows nothing to point at: no tooltip.
    const faded = !!element && element.matches('g.tau-live') && (+getComputedStyle(element).opacity <= 0 || +getComputedStyle(element.querySelector('.tau-live-halo')).opacity <= 0);
    const title = element && !faded && element.querySelector(':scope > title'), dom = title ? title.textContent : null, got = g.tooltipOf(id);
    out.checked++;
    if (dom !== got) out.bad.push({ id, dom, got });
  }
  const none = [...(v.disk || []).slice(0, 3).map(d => d.id)], far = g.universe.constellations.find(c => !v.constellations.includes(c));
  if (far) none.push(far.id);
  none.forEach(id => { out.checked++; if (g.tooltipOf(id) !== null) out.bad.push({ id, dom: null, got: g.tooltipOf(id) }); });
  return out; }"""

# Records each element that receives focus, as an object of the chart (id and aria-label) or null outside it.
TAB_SETUP = """() => { const host = TauExplorer.graph.container;
  window.__tabRead = e => { if (!e || !host.contains(e)) return null; let n;
    if (e.matches('.tau-link-hit')) return { id: e.__data__.id, kind: 'link', label: e.getAttribute('aria-label') };
    if (e.matches('.tau-core-hit')) return { id: e.closest('[data-node-id]').getAttribute('data-node-id'), kind: 'core', label: e.getAttribute('aria-label') };
    if ((n = e.closest('.tau-node'))) return { id: n.getAttribute('data-node-id'), kind: n.getAttribute('data-level'), label: n.getAttribute('aria-label') };
    return { id: '?', kind: '?', label: e.getAttribute('aria-label') }; };
  if (!window.__tabLog) { window.__tabLog = []; document.addEventListener('focusin', event => window.__tabLog.push(window.__tabRead(event.target)), true); }
  window.__tabLog.length = 0; }"""


def tab_walk(page, cap=40):
    """Presses Tab through the chart, from the element before it: before each press, tabStops() says where it goes (the
    stop after the one focused, or out of the chart after the last), and the element that then receives focus is compared
    with it. Focus moving sets the hover, which can bring a node's links (stops) or take them away, so the answer is taken
    afresh before each press."""
    page.evaluate(TAB_SETUP)
    first = page.evaluate("""() => { const e = [...TauExplorer.graph.container.querySelectorAll('[tabindex]')].find(e => e.tabIndex >= 0 && e.checkVisibility({ visibilityProperty: true }));
      if (!e) return false; e.focus(); return true; }""")
    out = {'presses': 0, 'agree': 0, 'bad': [], 'ended': None}
    if not first:
        out['ended'] = 'no stops'
        return out
    settle(page, 150)
    page.keyboard.press('Shift+Tab')
    settle(page, 150)
    if page.evaluate("() => TauExplorer.graph.container.contains(document.activeElement) || document.activeElement === document.body"):
        out['ended'] = 'no element before the chart'
        return out
    current = None
    for _ in range(cap):
        stops = page.evaluate("() => TauExplorer.graph.tabStops()")
        ids = [s['id'] for s in stops]
        index = -1 if current is None else (ids.index(current) if current in ids else None)
        if index is None:
            out['bad'].append({'press': out['presses'], 'focused': current, 'problem': 'focused element not among tabStops()'})
            break
        expected = stops[index + 1] if index + 1 < len(stops) else None
        page.evaluate("() => { window.__tabLog.length = 0; }")
        page.keyboard.press('Tab')
        out['presses'] += 1
        got = page.evaluate("() => window.__tabLog.length ? window.__tabLog[window.__tabLog.length - 1] : '-'")
        same = (expected is None and got is None) or (expected is not None and isinstance(got, dict) and got['id'] == expected['id'] and got['kind'] == expected['kind'] and got['label'] == expected['label'])
        if same:
            out['agree'] += 1
        else:
            out['bad'].append({'press': out['presses'], 'expected': expected, 'got': got})
        if expected is None or not same:
            out['ended'] = 'left the chart' if expected is None else 'disagreement'
            break
        current = got['id']
        settle(page, 120)
        if not page.evaluate("() => TauExplorer.graph.container.contains(document.activeElement)"):
            # Today's behaviour: a focused link is removed when the hover it was drawn for ends.
            out['ended'] = 'focused mark removed by the next frame'
            break
    else:
        out['ended'] = 'cap'
    page.evaluate("() => document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    return out


# A few open pull requests' stars of every state, beside the roadmaps given: the page's own look at GitHub is offline.
LIVE = """ids => { const states = [['open', false], ['open', true], ['merged', false], ['closed', false]];
  const items = ids.map((id, i) => ({ key: (90000 + i) + '@' + id, roadmapId: id, number: 90000 + i, title: 'Query check ' + i, url: 'https://example.invalid/' + i, user: 'checker',
    state: states[i % 4][0], fresh: states[i % 4][1] }));
  TauExplorer.graph.setLive(items); return items.length; }"""


def stars_beside(page, extra=()):
    ids = page.evaluate("() => TauExplorer.graph.visible.constellations.filter(c => !c.unmapped).map(c => c.id)")
    chosen = list(dict.fromkeys(list(extra) + ids[::max(1, len(ids) // 10)][:10]))
    page.evaluate(LIVE, chosen)
    settle(page, 200)


def tally(kind, n):
    counts[kind] = counts.get(kind, 0) + n


def check_camera(page, scope, need=(), sample=12):
    """The query API against the DOM at the camera the page is at; need: the kinds of mark screenOf must have checked
    here (those the data and the stars put beside the roadmaps always draw at this camera)."""
    settle(page, 300)
    grid = page.evaluate(GRID, 24)
    print(scope, 'pick', json.dumps({k: v for k, v in grid.items() if k != 'disagree'}), flush=True)
    tally('pick points', grid['points']); tally('pick points under page controls', grid['covered'])
    record(scope + ': pick agrees with the topmost element at every grid point', grid['mismatches'] == 0 and grid['points'] > 0, grid)
    screen = page.evaluate(SCREEN, sample)
    print(scope, 'screenOf', json.dumps(screen['checked']), flush=True)
    tally('screenOf marks', sum(screen['checked'].values()))
    record(scope + ': screenOf is the centre (and radius) of each mark within 1 px', not screen['bad'], screen)
    record(scope + ': screenOf checked every kind drawn here (' + ', '.join(need) + ')', all(screen['checked'].get(kind, 0) > 0 for kind in need), screen['checked'])
    faded = page.evaluate(FADED)
    tally('faded stars', faded['checked'])
    record(scope + ': a faded star is not picked and has no tooltip', not faded['bad'], faded)
    labels = page.evaluate(LABELS)
    print(scope, 'labelBoxes', labels['checked'], flush=True)
    tally('label boxes', labels['checked'])
    record(scope + ': debugState().labelBoxes are the names\' boxes within 1 px', not labels['bad'] and not labels['missing'] and labels['extra'] == 0, labels)
    tips = page.evaluate(TIPS, 6)
    tally('tooltips', tips['checked'])
    record(scope + ': tooltipOf is the <title> shown', not tips['bad'] and tips['checked'] > 0, tips)
    walk = tab_walk(page)
    print(scope, 'tab', json.dumps({k: v for k, v in walk.items() if k != 'bad'}), flush=True)
    tally('Tab presses', walk['presses'])
    record(scope + ': tabStops() says where each Tab goes', not walk['bad'] and walk['presses'] > 0, walk)
    settle(page, 200)


# Objects of a tier drawn where pick finds them at their centre (screenOf), inside the chart: candidates to point at.
CANDIDATES = """([tier, n]) => { const g = TauExplorer.graph, v = g.visible, box = g.chartBox();
  const list = tier === 'roadmap' ? v.constellations : tier === 'star' ? v.stars : v.disk || [];
  const out = [];
  for (const d of list) { const s = g.screenOf(d.id); if (!s || s.x < 8 || s.y < 8 || s.x > box.width - 8 || s.y > box.height - 8) continue;
    const top = document.elementFromPoint(box.left + s.x, box.top + s.y), hit = g.pick(s.x, s.y);
    if (top && g.container.contains(top) && hit && hit.id === d.id) out.push({ id: d.id, x: box.left + s.x, y: box.top + s.y });
    if (out.length >= n) break; }
  return out; }"""


def point_at(page, scope, tier, touch=False, hover=True):
    """A real pointer at screenOf(id): hovering sets hoveredId (fine pointers), and a click (or a tap) selects it."""
    found = page.evaluate(CANDIDATES, [tier, 2])
    record(scope + ': a ' + tier + ' to point at is drawn where pick finds it', len(found) >= 1, found)
    if hover and not touch:
        target = found[-1]
        page.mouse.move(target['x'] - 30, target['y'] - 30)
        page.mouse.move(target['x'], target['y'], steps=4)
        settle(page, 200)
        hovered = page.evaluate("() => TauExplorer.graph.hoveredId")
        record(scope + ': the pointer at screenOf(' + tier + ') hovers it', hovered == target['id'], {'target': target, 'hovered': hovered})
    target = found[0]
    if touch:
        page.touchscreen.tap(target['x'], target['y'])
    else:
        page.mouse.click(target['x'], target['y'])
    settle(page, 900)
    selected = page.evaluate("() => TauExplorer.graph.selectedId")
    record(scope + ': a ' + ('tap' if touch else 'click') + ' at screenOf(' + tier + ') selects it', selected == target['id'], {'target': target, 'selected': selected})
    tally('pointer checks', 2 if hover and not touch else 1)


# A mark's centre (screenOf) in the box and what pick finds there, for the marks drawn in the chart: candidates for a
# click whose outcome pick foretells, whatever lies on top there (a mark, or a link drawn over it).
PICKED_AT = """(n) => { const g = TauExplorer.graph, v = g.visible, box = g.chartBox(), out = [];
  for (const d of [...v.stars, ...v.constellations]) { const s = g.screenOf(d.id); if (!s || s.x < 8 || s.y < 8 || s.x > box.width - 8 || s.y > box.height - 8) continue;
    const hit = g.pick(s.x, s.y); if (hit && hit.id != null && ['star', 'roadmap', 'link'].includes(hit.tier)) out.push({ hit, x: box.left + s.x, y: box.top + s.y });
    if (out.length >= n) break; }
  return out; }"""


def phone_click(page, scope):
    """Under 160 px the map is scaled into the box (boxFit), and a click at a mark's screenOf must act where pick says.
    A star (else a roadmap) whose centre picks as itself is clicked and must be selected (point_at). Where none does
    (the selected roadmap's links can cover every star of so small a chart: then the grid check has already proved
    that pick agrees with the topmost element), a click at a mark's centre must do what pick foretold there: select
    the star or roadmap, or select the link."""
    for tier in ('star', 'roadmap'):
        if page.evaluate(CANDIDATES, [tier, 1]):
            point_at(page, scope, tier, hover=False)
            return
    found = page.evaluate(PICKED_AT, 1)
    record(scope + ': no star or roadmap centre picks as itself; a mark\'s centre to click is in the chart', len(found) >= 1, found)
    target = found[0]
    page.mouse.click(target['x'], target['y'])
    settle(page, 900)
    got = page.evaluate("() => { const g = TauExplorer.graph; return { selected: g.selectedId, link: g.selectedLinkId }; }")
    hit = target['hit']
    ok = got['link'] == hit['id'] if hit['tier'] == 'link' else got['selected'] == hit['id']
    record(scope + ': a click at a mark\'s screenOf does what pick foretold there (' + hit['tier'] + ')', ok, {'target': target, 'got': got})
    tally('pointer checks', 1)


# captureState as JSON; the camera moved, the selection and the disk changed, the references toggled, the open pull
# requests and the landed counts emptied; then restoreState: the picture's debugState (for the objects drawn) and the
# marks are the captured ones, and captureState again is the first but for the stars' clocks. A new star's appearance,
# a merged one's flare and a closed one's fade (CSS) go on from their ages. Then the same state handed to a fresh
# TauGraph in a second box of the same size beside the chart, over the same universe (the path of the export and of a
# renderer switch): its debugState and captureState are the source's.
ROUND_TRIP = """async () => { const g = TauExplorer.graph, wait = ms => new Promise(done => setTimeout(done, ms));
  const marks = graph => ({ landed: graph.container.querySelectorAll('.tau-landed').length, live: graph.layers.live.node().children.length });
  const json = JSON.stringify(g.captureState()), before = g.debugState(), drawn = { constellations: g.visible.constellations.map(c => c.id), galaxies: g.visible.galaxies.map(c => c.id) }, marked = marks(g);
  g.fitAll(false); g.select(null); if (g.universe.disk) g.setDisk(g.diskState === 'open' ? 'closed' : 'open', false); g.setReferences(!g.showReferences); g.setLive([]); g.setLanded({});
  await wait(400);
  const moved = JSON.stringify(g.debugState()) !== JSON.stringify(before), emptied = marks(g);
  const state = JSON.parse(json);
  g.restoreState(state);
  const clocks = [...g.layers.live.node().children].filter(e => e.__state !== 'open' && state.stars[e.__data__.key]).map(e => {
    const a = e.getAnimations({ subtree: true }).find(a => a.animationName !== 'tau-live-twinkle');
    return { key: e.__data__.key, state: e.__state, age: state.stars[e.__data__.key].age, at: a ? a.currentTime : null, end: a ? a.effect.getComputedTiming().endTime : null }; });
  await wait(700);
  const after = g.debugState(), again = g.captureState(), remarked = marks(g);
  const host = g.container, box = document.createElement('div'), rect = host.getBoundingClientRect();
  box.style.cssText = 'position:absolute;left:0;top:0;visibility:hidden;width:' + rect.width + 'px;height:' + rect.height + 'px';
  host.parentNode.appendChild(box);
  const at = box.getBoundingClientRect(); box.style.left = (rect.left - at.left) + 'px'; box.style.top = (rect.top - at.top) + 'px';
  const placed = box.getBoundingClientRect(), samePlace = Math.abs(placed.left - rect.left) < .5 && Math.abs(placed.top - rect.top) < .5;
  // The fresh graph starts from the source's measured widths: they are keyed by font size and text only,
  // so a line the source first measured in another style differs by a fraction of a pixel from a fresh measurement, and
  // a name at the edge of its room can then be placed or not. The state is what is tested here, not the measuring.
  const g2 = new TauGraph(box, {}); g2.widthCache = new Map(g.widthCache);
  g2.setUniverse(g.universe, { camera: state.camera }); g2.restoreState(JSON.parse(json));
  await wait(800);
  const copy = { debug: g2.debugState(), state: g2.captureState(), marks: marks(g2), source: g.debugState(), sourceState: g.captureState(), sourceMarks: marks(g), samePlace };
  g2.destroy(); box.remove();
  return { first: JSON.parse(json), again, before, after, moved, emptied, marked, remarked, clocks, drawn, copy }; }"""


def drawn_only(debug, drawn):
    # debugState lists every roadmap and area with the flags the scene last wrote onto it (resolved, nameVisible,
    # headingVisible); those of an object the scene does not reach now are left from whatever camera reached it last.
    for key, ids in drawn.items():
        debug[key] = [entry for entry in debug[key] if entry['id'] in ids]
    return debug


def same_but_clocks(first, again):
    first, again = dict(first), dict(again)
    a, b = first.pop('stars'), again.pop('stars')
    return first == again and a.keys() == b.keys() and all(a[k]['state'] == b[k]['state'] for k in a)


def round_trip(page, scope):
    result = page.evaluate(ROUND_TRIP)
    before, after, first, again = drawn_only(result['before'], result['drawn']), drawn_only(result['after'], result['drawn']), result['first'], result['again']
    # debugState().live holds the stars' looks at the time read, which run on between the two reads (700 ms): the
    # stars drawn are compared by key, state and place; a closed or merged one can fade out between the reads, and is
    # checked by its state and its clock below.
    for d in (before, after):
        d['live'] = [[s['key'], s['state'], round(s['x'], 3), round(s['y'], 3)] for s in d.get('live') or [] if s['state'] not in ('closed', 'merged')]
    differs = sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))
    record(scope + ': restoreState after a move gives back the captured picture (debugState)', result['moved'] and not differs,
           {'moved': result['moved'], 'differs': differs, 'before': {k: before.get(k) for k in differs}, 'after': {k: after.get(k) for k in differs}})
    record(scope + ': the open pull requests and landed clouds emptied before are drawn again', result['emptied'] == {'landed': 0, 'live': 0} and result['remarked'] == result['marked'] and result['marked']['live'] > 0,
           [result['marked'], result['emptied'], result['remarked']])
    a, b = first['stars'], again['stars']
    clocks_ran = all(b[k]['age'] >= a[k]['age'] and abs((b[k]['age'] - a[k]['age']) - (b[k]['born'] - a[k]['born'])) < 50 for k in a if k in b)
    record(scope + ': captureState again is the first, the stars\' clocks having run on', same_but_clocks(first, again) and clocks_ran, {'first': first, 'again': again})
    clocks = result['clocks']
    # Within a few frames of its age; one past its end stands at its end.
    on = lambda c: c['at'] is not None and (abs(c['at'] - c['age']) < 50 if c['age'] < c['end'] else c['at'] >= c['end'] - 50)
    young = {c['state'] for c in clocks if c['age'] < c['end']}
    record(scope + ': a new, a merged and a closed star go on from their ages', all(on(c) for c in clocks) and young >= {'new', 'merged', 'closed'}, clocks)
    copy = result['copy']
    copied, source = drawn_only(copy['debug'], result['drawn']), drawn_only(copy['source'], result['drawn'])
    for d in (copied, source):  # the stars' looks run on between the two reads: by key, state and place
        d['live'] = [[s['key'], s['state'], round(s['x'], 3), round(s['y'], 3)] for s in d.get('live') or [] if s['state'] not in ('closed', 'merged')]
    differs = sorted(key for key in set(copied) | set(source) if copied.get(key) != source.get(key))
    record(scope + ': a fresh TauGraph given the state draws the same (debugState, marks) and holds the same state', copy['samePlace'] and not differs
           and copy['marks'] == copy['sourceMarks'] and same_but_clocks(copy['state'], copy['sourceState']),
           {'samePlace': copy['samePlace'], 'differs': differs, 'copy': {k: copied.get(k) for k in differs}, 'source': {k: source.get(k) for k in differs},
            'marks': [copy['marks'], copy['sourceMarks']], 'state': [copy['state'], copy['sourceState']]})
    tally('state round trips', 2)


# Restoring over what happened since the capture: (landed) a state with no landed counts, restored after counts came in,
# puts the open pull requests' stars back where they were, though the counts had moved their clouds; (disk) a closed disk
# restored while it was opening stays closed, its sector rules too, after that animation's time.
RESTORE_OVER = """async (roadmap) => { const g = TauExplorer.graph, wait = ms => new Promise(done => setTimeout(done, ms)), out = {};
  const original = g.captureState(), places = () => [...g.layers.live.node().children].filter(e => e.__data__ && e.__data__.roadmapId === roadmap).map(e => e.getAttribute('transform')).sort();
  g.setLanded({}); g.setLive(original.live);
  const empty = JSON.parse(JSON.stringify(g.captureState())), before = places();
  g.setLanded({ [roadmap]: 1000 }); g.setLive(original.live);
  const between = places(), clouds = g.container.querySelectorAll('.tau-landed').length;
  g.restoreState(empty);
  out.landed = { stars: before.length, clouds, moved: JSON.stringify(between) !== JSON.stringify(before), back: JSON.stringify(places()) === JSON.stringify(before), left: g.container.querySelectorAll('.tau-landed').length };
  g.restoreState(JSON.parse(JSON.stringify(original)));
  const disk = () => ({ group: ['transform', 'display', 'opacity'].map(name => g.diskGroup.attr(name)), rules: g.layers.field.selectAll('line.tau-sector-rule').nodes().map(e => [e.getAttribute('x1'), e.getAttribute('y1')]) });
  g.setDisk('closed', false); await wait(100);
  const closed = JSON.parse(JSON.stringify(g.captureState())), at = disk();
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  g.setDisk('open', true);
  let opening = at; for (let i = 0; i < 300 && (same(opening.rules, at.rules) || same(opening.group, at.group)); i++) { await new Promise(requestAnimationFrame); opening = disk(); }  // under way
  g.restoreState(closed);
  const now = disk(); await wait(1500);
  const later = disk();
  out.disk = { rules: at.rules.length, moved: !same(opening.rules, at.rules), now: same(now, at), later: same(later, at), state: g.diskState };
  g.restoreState(JSON.parse(JSON.stringify(original)));
  return out; }"""


def restore_over(page, roadmap):
    stars_beside(page, [roadmap])  # the page's own updates may have replaced those put there before
    out = page.evaluate(RESTORE_OVER, roadmap)
    landed, disk = out['landed'], out['disk']
    record('Restore: with no landed counts, after counts came in, the stars are where they were', landed['stars'] > 0 and landed['clouds'] > 0 and landed['moved'] and landed['back'] and landed['left'] == 0, landed)
    record('Restore: a closed disk restored while it opens stays closed, its sector rules too', disk['rules'] > 0 and disk['moved'] and disk['now'] and disk['later'] and disk['state'] == 'closed', disk)


def hovered_link(page, link):
    """The pointer over a link of the selected roadmap: captured, restored after the pointer has left it, it is drawn hovered."""
    page.mouse.move(link['x'] - 3, link['y'] - 3)
    page.mouse.move(link['x'], link['y'], steps=3)
    settle(page, 300)
    held = page.evaluate("() => { const g = TauExplorer.graph; window.__held = JSON.stringify(g.captureState()); return { hovered: g.hoveredLinkId, links: g.debugState().links }; }")
    page.mouse.move(2, 2)
    settle(page, 300)
    left = page.evaluate("() => TauExplorer.graph.debugState().links")
    page.evaluate("() => TauExplorer.graph.restoreState(JSON.parse(window.__held))")
    settle(page, 300)
    back = page.evaluate("() => { const g = TauExplorer.graph; return { hovered: g.hoveredLinkId, links: g.debugState().links }; }")
    record('Restore: a hovered link is hovered and drawn as it was', held['hovered'] is not None and any(l['hovered'] for l in held['links']) and left != held['links'] and back == held,
           {'held': held['hovered'], 'back': back['hovered'], 'differs': [[a, b] for a, b in zip(held['links'], back['links']) if a != b][:4]})
    page.evaluate("() => { const g = TauExplorer.graph; g.hoveredId = g.hoveredLinkId = null; g.scheduleRender(); }")
    settle(page, 200)


def young_stars(page, roadmap, number):
    """A new, a closed and a merged star beside the roadmap, a second into their appearance, fade and flare."""
    page.evaluate("""([id, number]) => { const g = TauExplorer.graph, item = (n, state, fresh) => ({ key: n + '@' + id, roadmapId: id, number: n, title: 'Query check ' + n,
      url: 'https://example.invalid/' + n, user: 'checker', state, fresh });
      g.setLive(g.liveItems.concat([item(number, 'open', true), item(number + 1, 'closed', false), item(number + 2, 'merged', false)])); }""", [roadmap, number])
    settle(page, 1000)


# The selected link's card: pick on an end gives the end's object, on the card's box nothing to act on, both tier card.
LINK_POINT = """() => { const g = TauExplorer.graph, box = g.chartBox();
  for (let y = 12; y < box.height; y += 8) for (let x = 12; x < box.width; x += 8) { const hit = g.pick(x, y); if (hit && hit.tier === 'link') return { id: hit.id, x: box.left + x, y: box.top + y }; }
  return null; }"""
CARD = """() => { const g = TauExplorer.graph, box = g.chartBox(), card = document.querySelector('.tau-link-card');
  if (!card) return null;
  const end = card.querySelector('[data-end="target"]'), r = end.querySelector('rect').getBoundingClientRect(), c = card.querySelector('.tau-link-card-box').getBoundingClientRect();
  return { selected: g.selectedLinkId, end: { node: end.getAttribute('data-node-id'), hit: g.pick(r.left + r.width / 2 - box.left, r.top + r.height / 2 - box.top) },
           body: g.pick(c.left + 5 - box.left, c.top + 5 - box.top), top: document.elementFromPoint(c.left + 5, c.top + 5).getAttribute('class') }; }"""
# A point of the chart under one of the page's controls over it: pick there is null (nothing in the chart is reached).
COVERED = """() => { const g = TauExplorer.graph, box = g.chartBox();
  for (const control of document.querySelectorAll('.graph-tools, .atlas-progress')) {
    const r = control.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (!r.width || x < box.left || y < box.top || x > box.left + box.width || y > box.top + box.height || y > innerHeight || x > innerWidth) continue;
    const top = document.elementFromPoint(x, y);
    if (top && !g.container.contains(top) && control.contains(top)) return { control: control.className, hit: g.pick(x - box.left, y - box.top) };
  }
  return null; }"""


# The link, card and live-star queries against the DOM they read: debugState().links against the link paths, linkPoints
# against the hit paths' own points, debugState().card against the card's rects, debugState().live against the stars'
# groups (and the canvas drawn).
LINK_CARD_LIVE_QUERIES = """() => { const g = TauExplorer.graph, d = g.debugState(), box = g.chartBox(), out = { bad: [] };
  const paths = [...document.querySelectorAll('#graph path.tau-link')], hits = [...document.querySelectorAll('#graph path.tau-link-hit')];
  out.links = d.links.length; if (d.links.length !== paths.length) out.bad.push(['links count', d.links.length, paths.length]);
  d.links.forEach((l, i) => { const p = paths[i], h = hits[i];
    if (!p || p.__data__.id !== l.id) out.bad.push(['link order', i, l.id]);
    if (h && (h.getAttribute('data-source') !== l.source || h.getAttribute('data-target') !== l.target)) out.bad.push(['link ends', l.id]);
    if (p && (+p.getAttribute('stroke-width') !== l.width || p.classList.contains('is-selected') !== l.selected)) out.bad.push(['link look', l.id, l.width, l.selected]);
    if (h) { const m = h.getScreenCTM(), L = h.getTotalLength(), mine = g.linkPoints(l.id, [0, .5, 1]);
      [0, .5, 1].forEach((f, j) => { const q = new DOMPoint(h.getPointAtLength(L * f).x, h.getPointAtLength(L * f).y).matrixTransform(m);
        if (Math.hypot(q.x - box.left - mine[j][0], q.y - box.top - mine[j][1]) > .01) out.bad.push(['linkPoints', l.id, f]); }); } });
  const card = document.querySelector('.tau-link-card');
  if (!!card !== !!d.card) out.bad.push(['card presence', !!card, !!d.card]);
  if (card && d.card) { const r = card.querySelector('.tau-link-card-box').getBoundingClientRect();
    if (Math.abs(r.left - box.left - d.card.x) > 1.2 || Math.abs(r.top - box.top - d.card.y) > 1.2 || Math.abs(r.width - d.card.w) > 1.2 || Math.abs(r.height - d.card.h) > 1.2) out.bad.push(['card box', [r.left - box.left, r.top - box.top, r.width, r.height], d.card]);
    d.card.ends.forEach(e => { const el = card.querySelector('[data-end][data-node-id="' + CSS.escape(e.id) + '"] rect'), b = el && el.getBoundingClientRect();
      if (!b || Math.abs(b.left - box.left - e.box.x) > .6 || Math.abs(b.top - box.top - e.box.y) > .6) out.bad.push(['card end', e.id]); });
    out.card = { caption: d.card.caption, prefixes: d.card.ends.map(e => e.prefix) }; }
  out.live = d.live.length;
  // For a failure's report: the stars placed (box px), the box, whether plain stars (forced colours, print) are on.
  { const t = g.transform, f = g.boxFit ? g.boxFit() : { fit: 1, x: 0, y: 0 }; out.placed = [...g.layers.live.node().children].filter(s => s.__data__).map(s => [s.__data__.key, s.__state, Math.round(f.x + (s.__data__.x * t.k + t.x) * f.fit), Math.round(f.y + (s.__data__.y * t.k + t.y) * f.fit)]);
    out.box = g.box; out.plain = !!(g.plainStars && g.plainStars.matches); out.items = g.liveItems.length; }
  d.live.forEach(s => { const sc = g.screenOf(s.key); if (!sc || Math.abs(sc.x - s.x) > .01 || Math.abs(sc.y - s.y) > .01) out.bad.push(['live place', s.key]); });
  const canvas = document.querySelector('canvas.tau-live-canvas'); if (d.live.length && (!canvas || canvas.style.display === 'none')) out.bad.push(['live canvas hidden']);
  return out; }"""
# testClock: with it set, the stars' looks do not move with real time, and a camera travel
# started meanwhile reaches its end (the camera keeps the real clock).
# A state restored in the same turn as a travel was started, before the travel's first step: the camera is the captured
# one, and the map is not left busy (which would refuse every gesture). And one travel replaced by another at once.
RESTORE_QUEUED = """async () => { const g = TauExplorer.graph, wait = ms => new Promise(done => setTimeout(done, ms)), out = {};
  const saved = g.captureState(), at = () => [g.transform.x, g.transform.y, g.transform.k], before = at();
  g.travel(d3.zoomIdentity.translate(before[0] - 200, before[1] - 90).scale(before[2] * 1.5), true); out.started = g.busy;
  g.restoreState(saved); out.busy = g.busy; await wait(500);
  out.busyLater = g.busy; out.off = Math.max(...at().map((v, i) => Math.abs(v - before[i])));
  g.travel(d3.zoomIdentity.translate(before[0] - 200, before[1]).scale(before[2]), true); g.travel(d3.zoomIdentity.translate(before[0] - 40, before[1]).scale(before[2]), true); out.replaced = g.busy;
  await wait(500); out.replacedLater = g.busy; out.landed = Math.abs(at()[0] - before[0] + 40);
  g.restoreState(saved); await wait(100); out.k = g.transform.k;
  return out; }"""


def restore_queued(page):
    out = page.evaluate(RESTORE_QUEUED)
    record('restoreState over a travel not yet begun: the captured camera, and the map is not left busy',
           out['started'] and not out['busy'] and not out['busyLater'] and out['off'] < 1e-6 and out['replaced'] and not out['replacedLater'] and out['landed'] < 1e-6, out)
    # The map still takes a gesture.
    middle = page.evaluate("() => { const b = TauExplorer.graph.chartBox(); return [b.left + b.width / 2, b.top + b.height / 2]; }")
    page.mouse.move(*middle)
    page.mouse.wheel(0, -240)
    settle(page, 400)
    k = page.evaluate("() => TauExplorer.graph.transform.k")
    record('After it the wheel zooms', k > out['k'] * 1.05, [out['k'], k])
    page.mouse.move(2, 2)


# A star at the chart's centre (its number's), where its hit is what the pointer reaches: the point on the page.
STAR_AT = """number => { const g = TauExplorer.graph, box = g.chartBox(), star = [...g.layers.live.node().children].find(e => e.__data__.number === number); if (!star) return null;
  const s = g.transform, d = star.__data__, x = box.left + d.x * s.k + s.x, y = box.top + d.y * s.k + s.y, e = document.elementFromPoint(x, y), h = e && e.closest('.tau-live-hit');
  return { x, y, reached: !!h && h.__data__.number === number, faded: +getComputedStyle(star).opacity <= 0 || +getComputedStyle(star.querySelector('.tau-live-halo')).opacity <= 0, tip: g.tooltipOf(d.key) !== null }; }"""


def faded_click(page, roadmap):
    """A click on an open pull request's star opens it; on a closed or merged one after its fade, while its marks are still
    there (src/live.js removes them after 9 s), it does not."""
    page.evaluate("() => { window.__opened = []; window.open = address => { window.__opened.push(address); return null; }; }")
    give = """([id, state]) => TauExplorer.graph.setLive([{ key: '99700@' + id, roadmapId: id, number: 99700, title: 'Fade check', url: 'https://example.invalid/fade', user: 'checker', state, fresh: false }])"""
    for state, wait in (('closed', 4600), ('merged', 8600)):
        page.evaluate(give, [roadmap, 'open'])
        page.evaluate("""() => { const g = TauExplorer.graph, d = g.layers.live.node().children[0].__data__, k = 60; g.restoreCamera({ x: g.width / 2 - d.x * k, y: g.height / 2 - d.y * k, k }); }""")
        settle(page, 700)
        first = page.evaluate(STAR_AT, 99700)
        page.mouse.click(first['x'], first['y'])
        opened = page.evaluate("() => window.__opened.splice(0)")
        page.evaluate(give, [roadmap, state])
        settle(page, wait)
        then = page.evaluate(STAR_AT, 99700)
        page.mouse.click(then['x'], then['y'])
        after = page.evaluate("() => window.__opened.splice(0)")
        tally('faded stars', int(then['faded']))
        record(f'A star is opened by a click while it shows, and not once {state} and faded out', first['reached'] and first['tip'] and opened == ['https://example.invalid/fade']
               and then['faded'] and not then['reached'] and not then['tip'] and after == [], {'open': [first, opened], state: [then, after]})
        # Reduced motion switched on now: the star shows again, still, and so takes the pointer; switched off, neither.
        page.emulate_media(reduced_motion='reduce')
        settle(page, 300)
        shown = page.evaluate(STAR_AT, 99700)
        page.mouse.click(shown['x'], shown['y'])
        still = page.evaluate("() => window.__opened.splice(0)")
        page.emulate_media(reduced_motion='no-preference')
        settle(page, wait)
        gone = page.evaluate(STAR_AT, 99700)
        record(f'A {state} star that reduced motion shows again takes a click, and not after', shown['reached'] and shown['tip'] and still == ['https://example.invalid/fade'] and not gone['reached'] and not gone['tip'],
               [shown, still, gone])
        settle(page, 300)
    page.evaluate("() => TauExplorer.graph.setLive([])")


# Whose links are drawn, captured and restored: a link chosen from the list of a roadmap only hovered, that roadmap left
# (nothing selected); and a roadmap selected with another's mark focused. Restored on the same graph after everything was
# let go, and on a fresh one: the links, the chosen one and the card are the captured ones.
LINK_OWNER = """async ([a, how]) => { const g = TauExplorer.graph, u = g.universe, wait = ms => new Promise(done => setTimeout(done, ms)), out = { how };
  const seen = q => { const d = q.debugState(); return JSON.stringify({ owner: q.linkOwnerId(), link: q.selectedLinkId, links: d.links, card: d.card, paths: [...q.container.querySelectorAll('path.tau-link')].map(e => [e.__data__.id, e.classList.contains('is-selected')]), hits: q.container.querySelectorAll('path.tau-link-hit').length, cards: q.container.querySelectorAll('.tau-link-card').length }); };
  g.select(null); g.zoomTo(a, false); await wait(300);
  if (how === 'pinned') { g.hoveredId = a; g.scheduleHighlight(); await wait(200); const link = g.debugState().links[0]; if (!link) return out; g.chooseLink(link.id); g.hoveredId = null; g.scheduleHighlight(); }
  else { const linked = new Set(u.constellationEdges.flatMap(e => [e.source, e.target])); g.select(a); await wait(200);
    const mark = [...g.layers.constellation.node().querySelectorAll('g.tau-node[tabindex="0"]')].find(e => e.__data__.id !== a && linked.has(e.__data__.id)); if (!mark) return out; mark.focus({ preventScroll: true }); out.focused = document.activeElement === mark; }
  await wait(300);
  const json = JSON.stringify(g.captureState()), first = seen(g); out.first = JSON.parse(first); out.selected = g.selectedId;
  if (document.activeElement) document.activeElement.blur(); g.select(null); g.hoveredId = null; g.focusHover = false; g.scheduleRender(); await wait(300); out.gone = seen(g) !== first;
  g.restoreState(JSON.parse(json)); await wait(300); out.back = seen(g) === first; if (!out.back) out.again = JSON.parse(seen(g));
  const rect = g.container.getBoundingClientRect(), box = document.createElement('div'); box.style.cssText = 'position:absolute;left:0;top:0;visibility:hidden;width:' + rect.width + 'px;height:' + rect.height + 'px'; g.container.parentNode.appendChild(box);
  const at = box.getBoundingClientRect(); box.style.left = (rect.left - at.left) + 'px'; box.style.top = (rect.top - at.top) + 'px';
  const g2 = new TauGraph(box, {}); g2.widthCache = new Map(g.widthCache); g2.setUniverse(u, { camera: g.captureCamera() }); g2.restoreState(JSON.parse(json)); await wait(300);
  out.fresh = seen(g2) === first; if (!out.fresh) out.copy = JSON.parse(seen(g2)); g2.destroy(); box.remove();
  g.select(null); g.hoveredId = null; g.focusHover = false; g.scheduleRender(); return out; }"""


# The ring of the roadmap whose open pull request's star is under the mouse, captured, let go and restored.
STAR_RING = """async id => { const g = TauExplorer.graph, wait = ms => new Promise(done => setTimeout(done, ms)), ring = () => +g.container.querySelector('.tau-layer-constellation [data-node-id="' + CSS.escape(id) + '"] .tau-select-ring').getAttribute('opacity');
  const json = JSON.stringify(g.captureState()), on = ring(); g.liveRingId = g.liveRingKey = null; g.scheduleHighlight(); await wait(200); const off = ring();
  g.restoreState(JSON.parse(json)); await wait(200); const back = ring(), key = JSON.parse(json).liveRingKey, state = JSON.parse(json); state.liveRingKey = 'none'; g.restoreState(state); await wait(200); return { key, on, off, back, unknown: ring() }; }"""


def star_ring(page, roadmap):
    page.evaluate("""id => { const g = TauExplorer.graph; g.setLive([{ key: '99600@' + id, roadmapId: id, number: 99600, title: 'Ring check', url: 'https://example.invalid/ring', user: 'checker', state: 'open', fresh: false }]);
      const d = g.layers.live.node().children[0].__data__, c = g.universe.byId.get(id), k = 250 / Math.hypot(d.x - c.x, d.y - c.y);
      g.restoreCamera({ x: g.width / 2 - d.x * k, y: g.height / 2 - d.y * k, k }); }""", roadmap)
    settle(page, 700)
    at = page.evaluate(STAR_AT, 99600)
    page.mouse.move(at['x'] - 40, at['y'] - 40)
    page.mouse.move(at['x'], at['y'], steps=4)
    settle(page, 300)
    r = page.evaluate(STAR_RING, roadmap)
    record("Restore: the roadmap ringed by the star under the mouse is ringed again, a star not there rings none", r['key'] == '99600@' + roadmap and [r['on'], r['off'], r['back'], r['unknown']] == [.9, 0, .9, 0], r)
    page.mouse.move(2, 2)
    settle(page, 200)
    page.evaluate("() => TauExplorer.graph.setLive([])")


def link_owner(page, roadmap):
    page.mouse.move(2, 2)
    o = page.evaluate(LINK_OWNER, [roadmap, 'pinned'])
    first = o.get('first') or {}
    record("Restore: a link chosen from a hovered roadmap's list, nothing selected, keeps its list, line and card", o.get('selected') is None and first.get('owner') == roadmap and first.get('link') is not None
           and first.get('cards') == 1 and o['gone'] and o['back'] and o['fresh'], o)
    o = page.evaluate(LINK_OWNER, [roadmap, 'focused'])
    first = o.get('first') or {}
    record("Restore: a focused roadmap's links stay drawn while another is selected", o.get('focused') and o.get('selected') == roadmap and first.get('owner') not in (None, roadmap)
           and first.get('hits', 0) > 0 and o['gone'] and o['back'] and o['fresh'], o)


# The open disk's item whose written place (two decimals) is farthest from its own, at the chart's centre at the
# closest zoom.
DEEP_ITEM = """() => { const g = TauExplorer.graph, off = d => Math.hypot(d.x - +d.x.toFixed(2), d.y - +d.y.toFixed(2)), d = [...g.universe.disk.items].sort((a, b) => off(b) - off(a))[0], k = 900;
  g.restoreCamera({ x: g.width / 2 - d.x * k, y: g.height / 2 - d.y * k, k }); return { id: d.id, off: off(d) * k }; }"""

TEST_CLOCK = """async () => { const g = TauExplorer.graph, wait = ms => new Promise(done => setTimeout(done, ms));
  // The CSS animations (nova, appear, fade) run on the document's timeline, which testClock does not move: paused.
  const anims = g.layers.live.node().getAnimations({ subtree: true }); anims.forEach(x => x.pause());
  // A pause takes hold at the animation's next ready (a frame later): until then its time still runs.
  await Promise.all(anims.map(x => x.ready));
  g.testClock = performance.now(); const a = JSON.stringify(g.debugState().live); await wait(500); const b = JSON.stringify(g.debugState().live); anims.forEach(x => x.play());
  const target = g.universe.constellations.find(c => !c.unmapped), before = g.captureCamera(); g.zoomTo(target.id, true); await wait(1600);
  const after = g.captureCamera(), busy = g.busy; g.testClock = null; return { still: a === b, stars: JSON.parse(a).length, ...(a === b ? {} : { a: JSON.parse(a), b: JSON.parse(b) }), moved: JSON.stringify(before) !== JSON.stringify(after), busy }; }"""


ROADMAP = """() => { const u = TauExplorer.getUniverse(), g = TauExplorer.graph, links = new Map();
  (u.constellationEdges || []).forEach(e => [e.source, e.target].forEach(id => links.set(id, (links.get(id) || 0) + 1)));
  return u.constellations.filter(c => !c.unmapped && c.starIds.length >= 5 && links.get(c.id)).sort((a, b) => links.get(b.id) - links.get(a.id) || (a.id < b.id ? -1 : 1))[0].id; }"""


# The page's own look for open pull requests (src/live.js) is left out: the checks give the map their own stars, and with the
# network refused it would replace them by none after 9.5 seconds and again every 270.
NO_LOOK = "Object.defineProperty(window, 'TauLive', { get: () => undefined, set() {} })"


def open_page(browser, **context):
    ctx = browser.new_context(**context)
    ctx.add_init_script(NO_LOOK)
    page = ctx.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    if url.startswith('file:'):
        page.route('http://**/*', lambda route: route.abort())
        page.route('https://**/*', lambda route: route.abort())
    page.goto(url, wait_until='load')
    page.wait_for_function('!!window.TauExplorer', timeout=15000)
    page.evaluate('() => TauExplorer.lazy.all()')
    settle(page, 800)
    return ctx, page


def home(page):
    page.evaluate("TauExplorer.navigate({view:'all',id:null,layer:null,selected:null})")
    settle(page, 500)
    page.evaluate("() => TauExplorer.graph.fitAll(false)")
    settle(page, 500)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    ctx, page = open_page(browser, viewport={'width': 1440, 'height': 900})
    roadmap = page.evaluate(ROADMAP)
    print('roadmap', roadmap, flush=True)
    box = page.evaluate("() => { const g = TauExplorer.graph, b = g.chartBox(), s = g.svg.node().getBoundingClientRect(); return [b.left, b.top, b.width, b.height, s.left, s.top, s.width, s.height]; }")
    record('chartBox is the map\'s rect at rest', all(abs(box[i] - box[i + 4]) < .5 for i in range(4)), box)
    page.mouse.move(2, 2)
    home(page)
    stars_beside(page, [roadmap])
    check_camera(page, 'Overview', ('roadmap', 'core', 'live'))
    covered = page.evaluate(COVERED)
    record('Overview: pick under a page control over the map is null', covered is not None and covered['hit'] is None, covered)
    point_at(page, 'Overview', 'roadmap')
    home(page)
    restore_over(page, roadmap)
    home(page)
    restore_queued(page)
    link_owner(page, roadmap)
    home(page)
    star_ring(page, roadmap)
    home(page)
    faded_click(page, roadmap)
    home(page)
    stars_beside(page, [roadmap])
    page.evaluate("id => { const g = TauExplorer.graph; g.zoomTo(g.universe.byId.get(id).galaxyId, false); }", roadmap)
    page.mouse.move(2, 2)
    check_camera(page, 'Sector', ('roadmap',))
    point_at(page, 'Sector', 'roadmap')
    page.evaluate("id => TauExplorer.openItem(id)", roadmap)
    page.mouse.move(2, 2)
    settle(page, 1200)
    record('Roadmap: it is selected with its links shown', page.evaluate("id => TauExplorer.graph.selectedId === id && !!document.querySelector('.tau-link-hit')", roadmap))
    check_camera(page, 'Roadmap selected, links shown', ('roadmap', 'star'))
    q = page.evaluate(LINK_CARD_LIVE_QUERIES)
    record('Queries: debugState().links, linkPoints agree with the link paths', not q['bad'] and q['links'] > 0, q)
    link = page.evaluate(LINK_POINT)
    record('Roadmap: a link is picked somewhere', link is not None, link)
    hovered_link(page, link)
    page.mouse.click(link['x'], link['y'])
    page.mouse.move(2, 2)
    settle(page, 400)
    card = page.evaluate(CARD)
    q = page.evaluate(LINK_CARD_LIVE_QUERIES)
    record('Queries: debugState().card agrees with the card\'s rects', not q['bad'] and q.get('card') is not None, q)
    record('Link card: pick on an end gives its object and on the card nothing to act on, both tier card', card is not None and card['selected'] == link['id']
           and card['end']['hit'] == {'id': card['end']['node'], 'kind': 'card', 'tier': 'card'} and card['body'] == {'id': None, 'kind': 'card', 'tier': 'card'}, card)
    grid = page.evaluate(GRID, 24)
    record('Link card: pick agrees with the DOM on the grid', grid['mismatches'] == 0, grid)
    tally('pick points', grid['points'])
    found = page.evaluate(CANDIDATES, ['star', 1])
    record('Layer: one is drawn where pick finds it', len(found) == 1, found)
    page.mouse.move(found[0]['x'] - 20, found[0]['y'] - 20)
    page.mouse.move(found[0]['x'], found[0]['y'], steps=4)
    settle(page, 400)
    record('Layer: the pointer at its screenOf hovers it', page.evaluate("() => TauExplorer.graph.hoveredId") == found[0]['id'])
    check_camera(page, 'Layer hovered', ('roadmap', 'star'))
    page.mouse.move(found[0]['x'] - 20, found[0]['y'] - 20)
    page.mouse.move(found[0]['x'], found[0]['y'], steps=4)
    young_stars(page, roadmap, 99900)
    # At this zoom the roadmap's cloud is wider than the chart and its new stars may all lie off it: the camera is moved
    # (same scale) to put the first of them at the chart's centre.
    page.evaluate("""() => { const g = TauExplorer.graph, s = [...g.layers.live.node().children].find(e => e.__data__ && e.__data__.number === 99900);
      if (!s) return; const t = g.transform; g.restoreCamera({ x: g.width / 2 - s.__data__.x * t.k, y: g.height / 2 - s.__data__.y * t.k, k: t.k }); }""")
    settle(page, 600)
    q = page.evaluate(LINK_CARD_LIVE_QUERIES)
    record('Queries: debugState().live agrees with screenOf, the canvas drawn', not q['bad'] and q['live'] > 0, q)
    clock = page.evaluate(TEST_CLOCK)
    record('testClock: the stars\' looks stand still, a travel started meanwhile completes', clock['still'] and clock['stars'] > 0 and clock['moved'] and not clock['busy'], clock)
    # The query checks above took over 2 s: young stars again, so that the round trip finds a new, a closed and a merged
    # star within their animations (as before those checks).
    young_stars(page, roadmap, 99910)
    round_trip(page, 'Layer hovered')
    point_at(page, 'Layer', 'star', hover=False)
    home(page)
    page.evaluate("() => TauExplorer.graph.toggleDisk()")
    page.mouse.move(2, 2)
    settle(page, 1200)
    record('Disk: open', page.evaluate("() => TauExplorer.graph.debugState().diskState") == 'open')
    check_camera(page, 'Disk open', ('disk', 'core'))
    point_at(page, 'Disk open', 'disk')
    page.mouse.move(2, 2)
    deep = page.evaluate(DEEP_ITEM)
    settle(page, 600)
    seen = page.evaluate(SCREEN, 24)
    record('Disk, at the closest zoom: screenOf is the centre of the dot drawn', deep['off'] > 2 and seen['checked'].get('disk', 0) > 0 and not seen['bad'], [deep, seen])
    page.evaluate("() => TauExplorer.graph.zoomToDisk(false)")
    settle(page, 400)
    page.mouse.move(2, 2)
    young_stars(page, roadmap, 99950)
    round_trip(page, 'Disk open, item selected')
    ctx.close()

    # A phone held sideways, a roadmap open beside the chart.
    ctx, page = open_page(browser, viewport={'width': 568, 'height': 320})
    page.evaluate("id => TauExplorer.openItem(id)", roadmap)
    settle(page, 1200)
    size = page.evaluate("() => { const g = TauExplorer.graph; return { box: g.box, width: g.width, height: g.height, chart: g.chartBox() }; }")
    print('phone landscape chart', json.dumps(size), flush=True)
    fit = page.evaluate("() => TauExplorer.graph.boxFit()")
    record('Phone landscape: the chart is under 160 px and the map is scaled into it (boxFit().fit < 1)', fit['fit'] < 1, [fit, size])
    stars_beside(page, [roadmap])
    check_camera(page, 'Phone landscape, roadmap open', ('roadmap',))
    phone_click(page, 'Phone landscape')
    page.evaluate("() => { const g = TauExplorer.graph; g.setDisk('open', false); g.zoomToDisk(false); }")
    settle(page, 800)
    disk = page.evaluate(SCREEN, 24)
    record('Phone landscape, disk open: screenOf gives each item\'s dot, its radius not scaled down with the map', page.evaluate("() => TauExplorer.graph.boxFit().fit") < 1
           and disk['checked'].get('disk', 0) > 0 and not disk['bad'], disk)
    ctx.close()

    # A touch screen: coarse pointer, no hover, the selection highlighted.
    ctx, page = open_page(browser, viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    record('Touch: the map takes the pointer as coarse', page.evaluate("() => TauExplorer.graph.isCoarse"))
    home(page)
    stars_beside(page, [roadmap])
    check_camera(page, 'Touch overview', ('roadmap', 'core', 'live'))
    point_at(page, 'Touch overview', 'roadmap', touch=True)
    settle(page, 600)
    # A first tap selects where the camera is; the selected roadmap opens, and its layers are drawn.
    page.evaluate("() => TauExplorer.openItem(TauExplorer.graph.selectedId)")
    settle(page, 900)
    check_camera(page, 'Touch, roadmap selected', ('roadmap', 'star'))
    ctx.close()
    browser.close()
record('Every kind of check ran', all(counts.get(kind, 0) > 0 for kind in ('pick points', 'screenOf marks', 'label boxes', 'tooltips', 'Tab presses', 'pointer checks', 'state round trips', 'faded stars', 'pick points under page controls')), counts)
record('No page errors', not errors, errors)
print(json.dumps({'checks': len(checks), 'counts': counts, 'passed': True}, indent=2))
