#!/usr/bin/env python3
"""Browser checks for picking and selection on the map (src/graph.js, src/app.js), each the case a reader met:
a roadmap drawn as a point, a layer's dot and a paper are picked before the links over them and before the open
pull requests' stars; the stars before the links; an opened roadmap's disc only where no link is, so the link that
ends at it is picked inside it. A press on a point focuses its mark, and the shapes that take the pointer for the
marks have no keyboard stop: Tab and Shift+Tab visit the chart's marks in order, never those shapes. While an object
is selected, the mouse over other objects leaves its links drawn; a selected link stays, with its card, until a click
elsewhere or Escape; a first click (tap, Enter) selects where the camera is and a second travels; a click on empty
space, Escape and the panel's close button keep the camera. The older areas layout is kept with it, and a planet of the
campaign's map opens at the first click, so that its address gives the same view. A second click (or Enter) on the
selected link rides to its far end at the same scale, stopped by a key or the wheel, at once with reduced motion; the
mouse on an open pull request's star rings its roadmap.
Runs on the atlas (index.html) unless given another page. Prints each check, and exits 1 if any failed."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
url = next((arg for arg in sys.argv[1:] if not arg.startswith('--')), (REPO / 'index.html').as_uri())
checks, failed, errors = [], [], []


def record(name, ok, detail=None):
    checks.append(name)
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok or detail is None else '  ' + json.dumps(detail)[:600]), flush=True)
    if not ok:
        failed.append(name)


# The page at rest: no frame due, the camera still, no travel, no CSS animation running.
IDLE = """async () => { const frame = () => new Promise(r => requestAnimationFrame(r)), g = TauExplorer.graph;
  const running = () => document.getAnimations().some(a => a.playState === 'running' && a.effect && a.effect.getTiming().iterations !== Infinity);
  let last = null, stable = 0;
  for (let i = 0; i < 900; i++) { await frame();
    const now = JSON.stringify([g.width, g.height, g.transform.x, g.transform.y, g.transform.k, g.diskState, !!g.busy]);
    if (now === last && !g.renderScheduled && !g.busy && !running()) { if (++stable >= 6) return i; } else stable = 0;
    last = now; }
  return -1; }"""
# What a pointer at a client point acts on: a link ('link:' its id), an open pull request's star ('live:' its key), an
# object (its id), a name ('name:' its object), or nothing (null).
PICK = """([x, y]) => { const e = document.elementFromPoint(x, y); if (!e || !document.getElementById('graph').contains(e)) return null;
  if (e.classList.contains('tau-link-hit')) return 'link:' + e.__data__.id;
  const live = e.closest('.tau-live-hit, .tau-live'); if (live) return 'live:' + live.__data__.key;
  const o = e.closest('[data-node-id]'); if (o) return o.getAttribute('data-node-id');
  const l = e.closest('[data-label-for]'); return l ? 'name:' + l.getAttribute('data-label-for') : null; }"""
STATE = """() => { const g = TauExplorer.graph, s = TauExplorer.getState(), t = g.transform, a = document.activeElement;
  return { sel: g.selectedId, selLink: g.selectedLinkId, hov: g.hoveredId, hovLink: g.hoveredLinkId,
    links: Array.from(g.layers.link.node().querySelectorAll('path.tau-link-hit')).map(e => e.__data__.id).sort(),
    card: !!document.querySelector('.tau-link-card'), view: [s.view, s.id || null, s.layer || null], selected: s.selected || null,
    cam: [t.x, t.y, t.k].map(v => +v.toFixed(2)), busy: !!g.busy, riding: g.riding || null, focus: a && a.getAttribute ? a.getAttribute('data-node-id') : null }; }"""
# An object's centre on the page, and whether it is inside the chart by a margin.
AT = """([id, margin]) => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), n = g.universe.byId.get(id), t = g.transform;
  if (!n) return null; const x = n.x * t.k + t.x, y = n.y * t.k + t.y, m = margin || 0;
  return x > m && y > m && x < b.width - m && y < b.height - m ? [b.left + x, b.top + y] : null; }"""
# Points along a drawn link's hit path, at these fractions of its length, on the page.
LINK_POINTS = """([id, fractions]) => { const hit = Array.from(TauExplorer.graph.layers.link.node().querySelectorAll('path.tau-link-hit')).find(e => e.__data__ && e.__data__.id === id);
  if (!hit) return null; const m = hit.getScreenCTM(), L = hit.getTotalLength();
  return fractions.map(f => { const p = hit.getPointAtLength(L * f), q = new DOMPoint(p.x, p.y).matrixTransform(m); return [q.x, q.y]; }); }"""
# Points inside the chart (30 px in) where a drawn link is what the pointer reaches, [x, y, its id], at most `limit`
# (one per link): the link's hit is on top there and 4 px round it, with no other link and no object anywhere under
# it, so that crossing links and dots cannot take the click. LINK_HERE: the first, or null.
LINK_POINTS_CLEAR = """([only, limit]) => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), found = [];
  const clear = (hit, x, y) => { const all = document.elementsFromPoint(x, y); return all[0] === hit
    && !all.some(e => e !== hit && (e.classList.contains('tau-link-hit') || (g.container.contains(e) && e.closest('[data-node-id]')))); };
  for (const hit of g.layers.link.node().querySelectorAll('path.tau-link-hit')) { const d = hit.__data__; if (!d || (only && d.id !== only)) continue;
    const m = hit.getScreenCTM(), L = hit.getTotalLength();
    for (let i = 1; i < 200; i++) { const p = hit.getPointAtLength(L * i / 200), q = new DOMPoint(p.x, p.y).matrixTransform(m);
      if (q.x < b.left + 30 || q.y < b.top + 30 || q.x > b.right - 30 || q.y > b.bottom - 30) continue;
      if ([[0, 0], [4, 0], [-4, 0], [0, 4], [0, -4]].every(([dx, dy]) => clear(hit, q.x + dx, q.y + dy))) { found.push([q.x, q.y, d.id]); break; } }
    if (found.length >= limit) break; }
  return found; }"""
LINK_HERE = """(only) => (""" + LINK_POINTS_CLEAR + """)([only, 1])[0] || null"""
# A point of the chart where nothing takes the pointer (the map's background).
EMPTY = """() => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), svg = g.svg.node();
  for (let y = b.top + 16; y < b.bottom - 16; y += 9) for (let x = b.left + 16; x < b.right - 16; x += 9) { const e = document.elementFromPoint(x, y); if (e === svg) return [x, y]; }
  return null; }"""
# The two roadmaps drawn as points with the most links between roadmaps, well inside the chart.
BUSY = """() => { const g = TauExplorer.graph, u = g.universe, b = g.container.getBoundingClientRect(), t = g.transform, count = new Map();
  (u.constellationEdges || []).forEach(e => [e.source, e.target].forEach(id => count.set(id, (count.get(id) || 0) + 1)));
  const inside = c => { const x = c.x * t.k + t.x, y = c.y * t.k + t.y; return x > 120 && y > 120 && x < b.width - 120 && y < b.height - 120; };
  return (g.visible.constellations || []).filter(c => !c.resolved && !c.unmapped && inside(c)).sort((p, q) => (count.get(q.id) || 0) - (count.get(p.id) || 0))
    .slice(0, 2).map(c => ({ id: c.id, label: c.label, links: count.get(c.id) || 0 })); }"""


def settle(page):
    page.evaluate(IDLE)
    page.wait_for_timeout(120)
    page.evaluate(IDLE)


# The page's own look for open pull requests (src/live.js) is left out: the checks give the map their own stars, and with the
# network refused it would replace them by none after 9.5 seconds and again every 270.
NO_LOOK = "Object.defineProperty(window, 'TauLive', { get: () => undefined, set() {} })"


def open_page(browser, touch=False, reduced=True, route='', script=None):
    options = {'viewport': {'width': 390, 'height': 844}, 'has_touch': True, 'is_mobile': True} if touch else {'viewport': {'width': 1440, 'height': 900}}
    context = browser.new_context(reduced_motion='reduce' if reduced else 'no-preference', **options)
    # Nothing leaves the machine (the live stars' requests among them): the checks give the page their own.
    context.route(lambda u: not u.startswith('file:'), lambda route: route.abort())
    context.add_init_script(NO_LOOK)
    if script:
        context.add_init_script(script)
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url + route, wait_until='load')
    page.wait_for_function('!!window.TauExplorer && !!TauExplorer.graph.universe')
    page.evaluate('() => TauExplorer.lazy.all()')
    settle(page)
    return context, page


def state(page):
    return page.evaluate(STATE)


def click(page, at, touch=False, double=False):
    if touch:
        page.touchscreen.tap(at[0], at[1])
    else:
        page.mouse.move(at[0], at[1], steps=3)
        settle(page)
        page.mouse.click(at[0], at[1])
        if double:
            # A reader's double click: the second press a tenth of a second after the first (a frame or more between).
            page.wait_for_timeout(100)
            page.mouse.down(click_count=2)
            page.mouse.up(click_count=2)
    settle(page)


def select_quietly(page, rid):
    """The roadmap selected, nothing hovered, the mouse off the chart, the camera at the overview."""
    page.mouse.move(2, 2)
    page.evaluate('id => TauExplorer.navigate({ selected: id })', rid)
    settle(page)
    page.evaluate('() => TauExplorer.graph.zoomToView({}, false)')
    settle(page)


# ----- what is drawn as a dot is picked before the links, what is drawn as an area after them -----
# Another roadmap's point under the selected roadmap's links: its centre within 4 px of a drawn link's hit path, not an
# end of that link.
UNDER = """(x) => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), t = g.transform;
  const hits = Array.from(g.layers.link.node().querySelectorAll('path.tau-link-hit')).map(h => { const m = h.getScreenCTM(), L = h.getTotalLength(), d = h.__data__;
    return { d, pts: Array.from({ length: 300 }, (_, i) => { const p = h.getPointAtLength(L * i / 299), q = new DOMPoint(p.x, p.y).matrixTransform(m); return [q.x, q.y]; }) }; });
  for (const c of g.visible.constellations || []) { if (c.id === x || c.resolved) continue;
    const cx = b.left + c.x * t.k + t.x, cy = b.top + c.y * t.k + t.y; if (cx < b.left + 40 || cy < b.top + 40 || cx > b.right - 40 || cy > b.bottom - 40) continue;
    const on = hits.find(h => h.d.source !== c.id && h.d.target !== c.id && h.pts.some(([px, py]) => Math.hypot(px - cx, py - cy) < 4));
    if (on) return { id: c.id, at: [cx, cy], link: on.d.id }; }
  return null; }"""
# X selected, the camera on Y, a roadmap at the other end of one of X's links, opened into its layers: points of that link
# inside Y's disc (a quarter to nine tenths of its radius), each with what the pointer reaches there.
INSIDE = """(x) => { const g = TauExplorer.graph, u = g.universe, b = g.container.getBoundingClientRect();
  const links = Array.from(g.layers.link.node().querySelectorAll('path.tau-link-hit')).map(h => h.__data__);
  for (const l of links) { const y = l.source === x ? l.target : l.source, n = u.byId.get(y); if (!n || !(n.starIds || []).length) continue;
    g.zoomToView({ id: y }, false); g.render();
    if (!n.resolved) continue;
    const t = g.transform, cx = b.left + n.x * t.k + t.x, cy = b.top + n.y * t.k + t.y, R = n.r * t.k;
    const hit = Array.from(g.layers.link.node().querySelectorAll('path.tau-link-hit')).find(h => h.__data__.id === l.id); if (!hit) continue;
    const m = hit.getScreenCTM(), L = hit.getTotalLength(), pts = [];
    // The drawn curve (the hit path may stop short of the disc's centre): the link's own path.
    const line = Array.from(g.layers.link.node().querySelectorAll('path.tau-link')).find(p => p.__data__.id === l.id), lm = line.getScreenCTM(), LL = line.getTotalLength();
    for (let i = 0; i <= 400; i++) { const p = line.getPointAtLength(LL * i / 400), q = new DOMPoint(p.x, p.y).matrixTransform(lm), d = Math.hypot(q.x - cx, q.y - cy);
      if (d > R * .25 && d < R * .9 && q.x > b.left + 10 && q.y > b.top + 10 && q.x < b.right - 10 && q.y < b.bottom - 10) pts.push([q.x, q.y]); }
    if (pts.length < 5) continue;
    return { y, link: l.id, R, points: pts.filter((_, i) => i % 3 === 0) }; }
  return null; }"""
# Open pull requests round a roadmap (as src/live.js gives them), and where they are: [{ key, at }].
LIVE = """async ([rid, n]) => { const g = TauExplorer.graph, frame = () => new Promise(r => requestAnimationFrame(r));
  g.setLive(Array.from({ length: n }, (_, i) => ({ key: (9100 + i) + '@' + rid, roadmapId: rid, number: 9100 + i, title: 'Test pull request ' + i,
    url: 'https://example.invalid/pr/' + (9100 + i), user: 'someone', state: 'open' })));
  for (let i = 0; i < 10; i++) await frame();
  const b = g.container.getBoundingClientRect(), t = g.transform;
  return Array.from(g.layers.live.node().children).map(s => ({ key: s.__data__.key, at: [b.left + s.__data__.x * t.k + t.x, b.top + s.__data__.y * t.k + t.y] })); }"""

# The layers that only take the pointer, and their shapes.
PROXIES = '.tau-layer-roadmap-dot, .tau-layer-star-area, .tau-layer-live-hit, .tau-proxy'
# Each of those shapes, given the focus: how many there are, how many took it (a shape the browser can focus, e.g. one
# with a focus listener in Chromium, is a Tab stop even with no tabindex), and how many have a tabindex at all.
PROXY_FOCUS = """() => { const before = document.activeElement, shapes = Array.from(document.querySelectorAll('.tau-proxy'));
  let focusable = 0; shapes.forEach(e => { e.focus({ preventScroll: true }); if (document.activeElement === e) focusable++; });
  if (before && before.focus) before.focus({ preventScroll: true }); else document.activeElement.blur();
  return { proxies: shapes.length, focusable, tabindex: shapes.filter(e => e.hasAttribute('tabindex')).length }; }"""
# A focused element of the chart, as a name: its tag and class (less the highlight's is-...) and its object or link, or
# null when the focus is outside the chart.
STOP_NAME = """e => { if (!e || !TauExplorer.graph.container.contains(e)) return null;
  const owner = e.closest('[data-node-id]'), d = e.__data__;
  return e.localName + '.' + (e.getAttribute('class') || '').split(' ').filter(c => !c.startsWith('is-')).join(' ') + '[' + (owner ? owner.getAttribute('data-node-id') : d && d.id ? d.id : e.getAttribute('aria-label') || '') + ']'; }"""
# The chart's keyboard stops, in the order Tab visits them: what the page gives a tabindex of 0 or more (or is a control),
# shown, in document order (no positive tabindex is used).
TAB_STOPS = """() => { const name = """ + STOP_NAME + """;
  return Array.from(TauExplorer.graph.container.querySelectorAll('[tabindex], a[href], button, input, select, textarea'))
    .filter(e => !e.disabled && e.tabIndex >= 0 && (!e.checkVisibility || e.checkVisibility({ visibilityProperty: true }))).map(name); }"""
# Where the focus is now: its name, whether it is in a layer that only takes the pointer, and whether the page made it a
# stop (a tabindex of 0 or more, or a control).
FOCUSED = """() => { const a = document.activeElement; return [(""" + STOP_NAME + """)(a), !!(a && a.closest && a.closest('""" + PROXIES + """')),
  !!(a && a.matches && a.matches('[tabindex], a[href], button, input, select, textarea') && a.tabIndex >= 0)]; }"""
LINK = 'path.tau-link-hit['
# The focus put on the page's first stop after the chart (in document order): its tag, or null if there is none.
FOCUS_AFTER_CHART = """() => { const c = TauExplorer.graph.container;
  const next = Array.from(document.querySelectorAll('[tabindex], a[href], button, input, select, textarea')).find(e => !c.contains(e) && !e.disabled
    && e.tabIndex >= 0 && (c.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING) && (!e.checkVisibility || e.checkVisibility({ visibilityProperty: true })));
  if (!next) return null; next.focus({ preventScroll: true }); return document.activeElement === next ? next.outerHTML.slice(0, 60) : null; }"""


def tab_through(page, scope, case):
    """Tab from the chart's first stop until the focus leaves the chart, then Shift+Tab back a few: the focus never
    reaches a shape that only takes the pointer, only what the page made a stop, and the marks in the order the page
    gives them. The links are left out of the order: a focused roadmap is hovered, and draws its own links."""
    expected = page.evaluate(TAB_STOPS)
    if not expected:
        record(scope + case + ': the chart has keyboard stops', False)
        return
    page.evaluate("() => { const all = TauExplorer.graph.container.querySelectorAll('[tabindex], a[href], button, input, select, textarea');"
                  " const first = Array.from(all).find(e => !e.disabled && e.tabIndex >= 0 && (!e.checkVisibility || e.checkVisibility({ visibilityProperty: true })));"
                  " first.focus({ preventScroll: true }); }")
    # On past the chart's last mark until the focus is outside the chart. A link that loses its roadmap's hover as the
    # focus moves on is taken away, and the focus with it (to the body) for that one press; Tab then goes on from there.
    last_mark = next(n for n in reversed(expected) if not n.startswith(LINK))
    seen = [page.evaluate(FOCUSED)]
    for _ in range(len(expected) + 60):
        page.keyboard.press('Tab')
        seen.append(page.evaluate(FOCUSED))
        if seen[-1][0] is None and any(n == last_mark for n, _, _ in seen):
            break
    # Back from beyond the chart. The walk above leaves the chart either by Tab past its last stop or, when the last
    # mark's hover ends while the focus is on one of its links, by the focus dropping to the body with that link; which
    # one depends on whether a frame came between two presses, and so does where Shift+Tab would start. The walk back
    # starts from a fixed place, the first stop after the chart, once the page is at rest; each press is compared with
    # the stop before the focused one among the chart's stops as drawn just before it.
    settle(page)
    after = page.evaluate(FOCUS_AFTER_CHART)
    settle(page)
    back, want_back = [], []
    for _ in range(6 if after else 0):
        stops, here = page.evaluate(TAB_STOPS), page.evaluate(FOCUSED)[0]
        want_back.append(stops[-1] if here is None else stops[stops.index(here) - 1] if here in stops and stops.index(here) > 0 else None)
        page.keyboard.press('Shift+Tab')
        settle(page)
        back.append(page.evaluate(FOCUSED))
    presses = len(seen) - 1 + len(back)
    proxies = [n for n, proxy, _ in seen + back if proxy]
    record(scope + case + f': Tab and Shift+Tab never focus a shape that only takes the pointer ({presses} presses)',
           not proxies, {'proxies': proxies[:5], 'count': len(proxies)})
    unmade = [n for n, _, stop in seen + back if n is not None and not stop]
    record(scope + case + ': each element Tab focuses in the chart is one the page made a stop (a tabindex, or a control)',
           not unmade, {'not stops': unmade[:5], 'count': len(unmade)})
    inside = [n for n, _, _ in seen[:-1] if n is not None]
    marks, want = [n for n in inside if not n.startswith(LINK)], [n for n in expected if not n.startswith(LINK)]
    first_diff = next((i for i, (x, y) in enumerate(zip(marks, want)) if x != y), None if len(marks) == len(want) else min(len(marks), len(want)))
    record(scope + case + f': Tab visits the chart\'s {len(want)} marks, each once and in order ({len(inside)} stops with the links, '
           f'{len(expected)} before), then leaves the chart', seen[-1][0] is None and first_diff is None,
           {'left': seen[-1][0] is None, 'first difference': first_diff, 'got': marks[first_diff:first_diff + 3] if first_diff is not None else None,
            'expected': want[first_diff:first_diff + 3] if first_diff is not None else None})
    got_back = [n for n, _, _ in back]
    record(scope + case + ': Shift+Tab from beyond the chart goes back through its last stops in reverse order', bool(after) and got_back == want_back,
           {'from': after, 'back': got_back, 'expected': want_back})


def check_tab_order(browser):
    """The chart's Tab order, at the overview with a busy roadmap selected (its point's shape over the links) and in a
    roadmap's view (its layers' areas under the links)."""
    scope = 'Desktop: '
    context, page = open_page(browser)
    busy = page.evaluate(BUSY)
    if not busy:
        record(scope + 'a busy roadmap is drawn as a point at the overview', False)
        context.close()
        return
    x = busy[0]['id']
    select_quietly(page, x)
    dots = page.evaluate("() => document.querySelectorAll('.tau-layer-roadmap-dot .tau-proxy').length")
    record(scope + f'the overview has roadmap points\' shapes over the links (the case is met: {dots})', dots > 0)
    tab_through(page, scope, 'the overview')
    page.mouse.move(2, 2)
    rid = page.evaluate("() => { const g = TauExplorer.graph; const c = (g.visible.constellations || []).find(c => (c.starIds || []).length >= 3); return c ? c.id : null; }")
    if rid:
        page.evaluate('id => TauExplorer.navigate({ selected: id })', rid)
        settle(page)
        page.evaluate('id => TauExplorer.graph.zoomToView({ id }, false)', rid)
        settle(page)
    areas = page.evaluate("() => document.querySelectorAll('.tau-layer-star-area .tau-proxy').length")
    record(scope + f'a roadmap\'s view has its layers\' areas under the links (the case is met: {areas})', areas > 0, {'roadmap': rid})
    tab_through(page, scope, "a roadmap's view")
    context.close()


def check_dots(browser):
    for touch in (False, True):
        scope = 'Phone: ' if touch else 'Desktop: '
        context, page = open_page(browser, touch)
        busy = page.evaluate(BUSY)
        if not busy:
            record(scope + 'a busy roadmap is drawn as a point at the overview', False)
            context.close()
            continue
        x = busy[0]['id']
        select_quietly(page, x)
        s = state(page)
        record(scope + f"the busy roadmap's links are drawn when it is selected ({len(s['links'])})", s['sel'] == x and len(s['links']) >= 3, s)
        at = page.evaluate(AT, [x, 20])
        record(scope + "the selected busy roadmap's point takes the pointer", at is not None and page.evaluate(PICK, at) == x, {'pick': at and page.evaluate(PICK, at)})
        z = page.evaluate(UNDER, x)
        if z:
            got = page.evaluate(PICK, z['at'])
            record(scope + "another roadmap's point under the selected roadmap's links takes the pointer", got == z['id'], {'z': z, 'pick': got})
            if touch:
                click(page, z['at'], touch=True)
                s = state(page)
                record(scope + "a tap on that point selects that roadmap, not the link", s['sel'] == z['id'] or s['view'][1] == z['id'], s)
        else:
            record(scope + "a roadmap's point lies under the selected roadmap's links (the case is met)", False)
        if not touch:
            # The link that ends at an opened roadmap is picked inside its disc; the disc only where no link is.
            select_quietly(page, x)
            ins = page.evaluate(INSIDE, x)
            settle(page)
            if not ins:
                record(scope + 'a link of the busy roadmap ends at a roadmap that opens into its layers (the case is met)', False)
            else:
                picks = [page.evaluate(PICK, p) for p in ins['points']]
                # Other links of the busy roadmap may cross the same disc and take some of the points: any link counts
                # there, as long as this one is picked too.
                on_link = sum(1 for p in picks if p == 'link:' + ins['link'])
                on_links = sum(1 for p in picks if p and p.startswith('link:'))
                record(scope + "the link that ends at an opened roadmap is picked inside its disc, and the disc is not picked over it",
                       on_link >= 1 and on_links >= 2 and ins['y'] not in picks, {'y': ins['y'], 'link': ins['link'], 'picks': picks})
                p = next((q for q, got in zip(ins['points'], picks) if got == 'link:' + ins['link']), None)
                if p:
                    page.mouse.move(p[0], p[1])
                    settle(page)
                    page.mouse.move(p[0] + 1, p[1])
                    settle(page)
                    s = state(page)
                    record(scope + 'the mouse on that link inside the disc picks the link out', s['hovLink'] == ins['link'], s)
        # Open pull requests' stars round the busy roadmap, at the overview: its point is picked before them, a star
        # beside it after it.
        context.close()
        context, page = open_page(browser, touch)
        page.mouse.move(2, 2)
        at = page.evaluate(AT, [x, 60])
        stars = page.evaluate(LIVE, [x, 40])
        at = page.evaluate(AT, [x, 60])
        near = [s for s in stars if at and ((s['at'][0] - at[0]) ** 2 + (s['at'][1] - at[1]) ** 2) ** .5 < 12]
        beside = sorted([s for s in stars if at and 12 <= ((s['at'][0] - at[0]) ** 2 + (s['at'][1] - at[1]) ** 2) ** .5 < 40], key=lambda s: ((s['at'][0] - at[0]) ** 2 + (s['at'][1] - at[1]) ** 2))
        record(scope + f'open pull requests lie over the busy roadmap\'s point (the case is met: {len(near)} within 12 px)', bool(near))
        got = at and page.evaluate(PICK, at)
        record(scope + "the roadmap's point takes the pointer before the open pull requests' stars over it", got == x, {'pick': got})
        star = next((s for s in beside if (page.evaluate(PICK, s['at']) or '').startswith('live:')), None)
        record(scope + 'a star beside the point takes the pointer', star is not None, {'beside': len(beside)})
        if star and not touch:
            page.mouse.move(star['at'][0], star['at'][1], steps=3)
            settle(page)
            title = page.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y), g = e && e.closest('g'), t = g && g.querySelector(':scope > title'); return t ? t.textContent : null; }", star['at'])
            record(scope + "the star under the mouse has its tooltip", bool(title) and 'Open pull request' in title, {'title': title})
        popups = []
        context.on('page', lambda p: popups.append(p.url))
        if at:
            click(page, at, touch)
            s = state(page)
            record(scope + "a " + ('tap' if touch else 'click') + " on the point selects the roadmap, and opens no pull request", (s['sel'] == x or s['view'][1] == x) and not popups, {'state': s, 'popups': popups})
            record(scope + "the press on the point focused the roadmap's mark", s['focus'] == x, s)
        stops = page.evaluate(PROXY_FOCUS)
        record(scope + f"the shapes that only take the pointer ({stops['proxies']}) cannot take the focus, and have no tabindex",
               stops['proxies'] > 0 and not stops['focusable'] and not stops['tabindex'], stops)
        context.close()


# ----- a selection keeps its links and the camera; a second click opens -----
# A roadmap well inside the chart with layers and links of its own, and a layer of it: found at the overview.
ROADMAP = """() => { const g = TauExplorer.graph, u = g.universe, count = new Map();
  (u.constellationEdges || []).forEach(e => [e.source, e.target].forEach(id => count.set(id, (count.get(id) || 0) + 1)));
  const c = u.constellations.filter(c => !c.unmapped && (c.starIds || []).length >= 3 && (count.get(c.id) || 0) >= 4).sort((p, q) => (count.get(q.id) || 0) - (count.get(p.id) || 0))[0];
  return c ? { id: c.id, label: c.label, layer: c.starIds[Math.floor(c.starIds.length / 2)] } : null; }"""
# Another roadmap drawn on the chart, not the given one, well inside it, that the pointer reaches at its centre.
OTHER = """(not) => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), t = g.transform;
  for (const c of g.visible.constellations || []) { if (not.includes(c.id)) continue; const x = b.left + c.x * t.k + t.x, y = b.top + c.y * t.k + t.y;
    if (x < b.left + 40 || y < b.top + 40 || x > b.right - 40 || y > b.bottom - 40) continue; const e = document.elementFromPoint(x, y), o = e && e.closest('[data-node-id]');
    if (o && o.getAttribute('data-node-id') === c.id) return { id: c.id, at: [x, y] }; }
  return null; }"""


# The busiest roadmap drawn as a point in the upper part of the chart (above the panel a selection opens on a phone)
# whose point the pointer reaches there.
UPPER = """() => { const g = TauExplorer.graph, u = g.universe, b = g.container.getBoundingClientRect(), t = g.transform, count = new Map();
  (u.constellationEdges || []).forEach(e => [e.source, e.target].forEach(id => count.set(id, (count.get(id) || 0) + 1)));
  const reach = c => { const x = c.x * t.k + t.x, y = c.y * t.k + t.y; if (x < 30 || y < 30 || x > b.width - 30 || y > b.height * .4) return false;
    const e = document.elementFromPoint(b.left + x, b.top + y), o = e && e.closest('[data-node-id]'); return !!o && o.getAttribute('data-node-id') === c.id; };
  return (g.visible.constellations || []).filter(c => !c.resolved && !c.unmapped && reach(c)).sort((p, q) => (count.get(q.id) || 0) - (count.get(p.id) || 0))
    .slice(0, 1).map(c => ({ id: c.id, label: c.label, links: count.get(c.id) || 0 })); }"""


# The same in the lower part, which that panel takes.
LOWER = """() => { const g = TauExplorer.graph, u = g.universe, b = g.container.getBoundingClientRect(), t = g.transform, count = new Map();
  (u.constellationEdges || []).forEach(e => [e.source, e.target].forEach(id => count.set(id, (count.get(id) || 0) + 1)));
  const reach = c => { const x = c.x * t.k + t.x, y = c.y * t.k + t.y; if (x < 30 || y < 30 || x > b.width - 30 || y < b.height * .65) return false;
    const e = document.elementFromPoint(b.left + x, b.top + y), o = e && e.closest('[data-node-id]'); return !!o && o.getAttribute('data-node-id') === c.id; };
  return (g.visible.constellations || []).filter(c => !c.resolved && !c.unmapped && reach(c)).sort((p, q) => (count.get(q.id) || 0) - (count.get(p.id) || 0))
    .slice(0, 1).map(c => ({ id: c.id, label: c.label, links: count.get(c.id) || 0 })); }"""


def search(page, title):
    page.fill('#search', title)
    hit = page.locator('.search-hit', has_text=title).first
    hit.wait_for(timeout=60000)
    hit.click()
    settle(page)


def aim_link(page, back_to=None):
    """The pointer on a drawn link, where it is the link the page hovers (hoveredLinkId) and what the pointer reaches:
    [x, y, its id], or None with what was tried. Points come from LINK_POINTS_CLEAR; each is checked after the move,
    since moving the pointer can change what is drawn. back_to: a point the pointer returns to (and rests on) before
    each try, as a hovered roadmap whose links are being chosen from."""
    tried = []
    for x, y, lid in page.evaluate(LINK_POINTS_CLEAR, [None, 12]):
        if back_to:
            page.mouse.move(back_to[0], back_to[1], steps=3)
            settle(page)
        page.mouse.move(x, y, steps=3)
        settle(page)
        under = page.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y); return [TauExplorer.graph.hoveredLinkId, e && e.classList.contains('tau-link-hit') ? e.__data__.id : null]; }", [x, y])
        tried.append({'link': lid, 'at': [round(x), round(y)], 'hovered': under[0], 'under': under[1]})
        if under == [lid, lid]:
            return [x, y, lid], tried
    return None, tried


def check_selection(browser):
    context, page = open_page(browser)
    r = page.evaluate(ROADMAP)
    if not r:
        record('A roadmap with layers and links is drawn (the case is met)', False)
        context.close()
        return
    # The links stay the selected object's while the mouse passes over others.
    page.mouse.move(2, 2)
    at = page.evaluate(AT, [r['id'], 40])
    before = state(page)
    click(page, at)
    s0 = state(page)
    record('A first click on a roadmap selects it where the camera is', s0['sel'] == r['id'] and s0['links'] and s0['cam'] == before['cam'], s0)
    other = page.evaluate(OTHER, [r['id']])
    record('Another roadmap is drawn in reach of the pointer (the case is met)', other is not None)
    if other:
        page.mouse.move(other['at'][0], other['at'][1], steps=4)
        settle(page)
        s = state(page)
        hovered = page.evaluate("id => !!document.querySelector('.tau-layer-constellation [data-node-id=\"' + CSS.escape(id) + '\"].is-hovered')", other['id'])
        record("The mouse over another roadmap keeps the selected roadmap's links, and the other gets its hover look", s['links'] == s0['links'] and s['hov'] == other['id'] and hovered, s)
    lk, tried = aim_link(page)
    if lk:
        page.mouse.click(lk[0], lk[1])
        settle(page)
        s1 = state(page)
        record(f'A click on a link selects it and shows its card (clicked {lk[2]} at {round(lk[0])},{round(lk[1])})', s1['selLink'] == lk[2] and s1['card'], s1)
        moves = ([other['at']] if other else []) + [page.evaluate(EMPTY)]
        for i, p in enumerate(m for m in moves if m):
            page.mouse.move(p[0], p[1], steps=4)
            settle(page)
            s = state(page)
            record(f'The selected link and its card stay while the mouse moves away ({i + 1})', s['selLink'] == lk[2] and s['card'] and s['links'] == s1['links'], s)
        page.keyboard.press('Escape')
        settle(page)
        s = state(page)
        record('Escape clears the selection and its link', not s['sel'] and not s['selLink'] and not s['card'], s)
    else:
        record("A point of the selected roadmap's links takes the pointer (the case is met)", False, tried)
    # Nothing selected: a link chosen from a hovered roadmap's list keeps that list.
    if other:
        at = page.evaluate(AT, [r['id'], 40])
        page.mouse.move(at[0] + 2, at[1] + 1, steps=3)
        settle(page)
        hov = state(page)
        lk, tried = aim_link(page, (at[0] + 2, at[1] + 1)) if hov['hov'] == r['id'] else (None, [])
        if lk:
            page.mouse.click(lk[0], lk[1])
            settle(page)
            s1 = state(page)
            e = page.evaluate(EMPTY)
            page.mouse.move(e[0], e[1], steps=4)
            settle(page)
            s = state(page)
            record(f"A link chosen from a hovered roadmap's links stays, with that list, when the mouse leaves (clicked {lk[2]})", s1['selLink'] == lk[2] and s['selLink'] == lk[2] and s['card'] and s['links'] == s1['links'] and not s['sel'], {'clicked': s1, 'after': s})
            page.keyboard.press('Escape')
            settle(page)
            s = state(page)
            record('Escape lets that link go', not s['selLink'] and not s['card'], s)
        else:
            record("The hovered roadmap's links take the pointer (the case is met)", False, {'state': hov, 'tried': tried})
    context.close()

    # Two steps, and a still camera on (de)selection, from the roadmap opened by the search.
    context, page = open_page(browser)
    search(page, r['label'])
    s0 = state(page)
    record('The search opens the roadmap (the camera travels)', s0['view'][1] == r['id'], s0)
    steps = []

    def note(label):
        steps.append((label, state(page)))
        return steps[-1][1]

    note('search')
    click(page, page.evaluate(EMPTY))
    s = note('empty')
    record('A click on empty space deselects and keeps the camera', not s['sel'] and s['cam'] == s0['cam'], s)
    layer = page.evaluate(AT, [r['layer'], 20])
    if layer:
        click(page, layer)
        s1 = note('layer 1st')
        record('A first click on a layer selects it where the camera is', s1['sel'] == r['layer'] and s1['cam'] == s0['cam'] and s1['view'][2] is None, s1)
        click(page, page.evaluate(AT, [r['layer'], 0]))
        s2 = note('layer 2nd')
        record('A second click on the selected layer travels to it', s2['view'][2] == r['layer'] and s2['cam'] != s1['cam'], s2)
        empty = page.evaluate(EMPTY)
        if empty:
            click(page, empty)
            s = note('empty 2')
            record('A click on empty space there deselects and keeps the camera', not s['sel'] and s['cam'] == s2['cam'], s)
        else:
            print('(no empty space in the layer\'s view: that click is left out)')
            page.keyboard.press('Escape')
            settle(page)
        click(page, page.evaluate(AT, [r['layer'], 0]))
        s3 = note('layer 1st again')
        page.click('#close-inspector')
        settle(page)
        s = note('close')
        record("The panel's close button deselects and keeps the camera", s3['sel'] == r['layer'] and not s['sel'] and s['cam'] == s3['cam'], s)
        # Enter on the layer's mark: the same two steps.
        focused = page.evaluate("id => { const e = document.querySelector('.tau-layer-star [data-node-id=\"' + CSS.escape(id) + '\"]'); if (!e) return false; e.focus(); return document.activeElement === e; }", r['layer'])
        if focused:
            page.keyboard.press('Escape')
            search(page, r['label'])
            page.evaluate("id => document.querySelector('.tau-layer-star [data-node-id=\"' + CSS.escape(id) + '\"]').focus()", r['layer'])
            settle(page)
            e0 = state(page)
            record("A layer's mark focused from the keyboard shows its own links", e0['links'] and all(l.startswith('star:') for l in e0['links']), e0)
            page.keyboard.press('Enter')
            settle(page)
            e1 = state(page)
            page.keyboard.press('Enter')
            settle(page)
            e2 = state(page)
            record('Enter on a layer selects it where the camera is; Enter again travels to it',
                   e1['sel'] == r['layer'] and e1['cam'] == e0['cam'] and e2['view'][2] == r['layer'] and e2['cam'] != e1['cam'], {'first': e1, 'second': e2})
            page.keyboard.press('Escape')
            settle(page)
            s = state(page)
            record('Escape deselects and keeps the camera', not s['sel'] and s['cam'] == e2['cam'], s)
        else:
            record("The layer's mark takes the keyboard's focus (the case is met)", False)
    else:
        record('The layer is drawn in the roadmap opened by the search (the case is met)', False)
    # A double click on the roadmap travels as the search did: the camera ends where the search's travel ended.
    page.keyboard.press('Escape')
    page.evaluate('() => TauExplorer.graph.zoomToView({}, false)')
    page.mouse.move(2, 2)
    settle(page)
    at = page.evaluate(AT, [r['id'], 20])
    click(page, at, double=True)
    page.wait_for_timeout(1300)
    settle(page)
    s = state(page)
    record('A double click on a roadmap opens it, the camera where the search took it', s['view'][1] == r['id'] and s['cam'] == s0['cam'], {'after': s, 'search': s0})
    context.close()

    # A phone: a tap selects where the camera is, a second tap travels. (The panel then takes the lower part of the
    # screen and the camera stays: a roadmap in the upper third.)
    context, page = open_page(browser, touch=True)
    busy = page.evaluate(UPPER)
    at = busy and page.evaluate(AT, [busy[0]['id'], 20])
    if at:
        s0 = state(page)
        click(page, at, touch=True)
        s1 = state(page)
        at = page.evaluate(AT, [busy[0]['id'], 0])
        click(page, at, touch=True)
        s2 = state(page)
        record('Phone: a tap on a roadmap selects it where the camera is; a second tap travels to it',
               s1['sel'] == busy[0]['id'] and s1['cam'] == s0['cam'] and s2['view'][1] == busy[0]['id'] and s2['cam'] != s1['cam'], {'first': s1, 'second': s2})
    else:
        record('Phone: a busy roadmap is drawn as a point (the case is met)', False)
    context.close()

    # A roadmap in the lower part, which the panel takes: slid back into sight at the same scale, with and without motion.
    for reduced in (True, False):
        how = 'without motion' if reduced else 'with motion'
        context, page = open_page(browser, touch=True, reduced=reduced)
        busy = page.evaluate(LOWER)
        at = busy and page.evaluate(AT, [busy[0]['id'], 20])
        if at:
            before = page.evaluate('() => ({ height: TauExplorer.graph.height, k: TauExplorer.graph.transform.k, x: TauExplorer.graph.transform.x })')
            click(page, at, touch=True)
            page.wait_for_timeout(900)
            after = page.evaluate('''id => { const g = TauExplorer.graph, t = g.transform, n = g.universe.byId.get(id), b = g.container.getBoundingClientRect();
              const e = document.elementFromPoint(b.left + n.x * t.k + t.x, b.top + n.y * t.k + t.y), o = e && e.closest('[data-node-id]');
              return { height: g.height, k: t.k, x: t.x, y: n.y * t.k + t.y, reached: o && o.getAttribute('data-node-id') }; }''', busy[0]['id'])
            s1 = state(page)
            covered = at[1] - page.evaluate('() => TauExplorer.graph.container.getBoundingClientRect().top') > after['height'] - 24
            record(f'Phone, {how}: a roadmap tapped where the panel opens is slid above it, at the same scale',
                   covered and s1['sel'] == busy[0]['id'] and after['k'] == before['k'] and after['x'] == before['x'] and 24 <= after['y'] <= after['height'] - 40 and after['reached'] == busy[0]['id'],
                   {'before': before, 'after': after, 'covered': covered, 'state': s1})
        else:
            record(f'Phone, {how}: a busy roadmap is drawn in the lower part (the case is met)', False)
        context.close()


def check_areas(browser):
    """The older layout (#layout=areas) is laid out for the chart's shape: a selection that opens the panel keeps it."""
    context, page = open_page(browser, touch=True, route='#layout=areas')
    busy = page.evaluate(LOWER)
    at = busy and page.evaluate(AT, [busy[0]['id'], 20])
    if at:
        where = """id => { const g = TauExplorer.graph, t = g.transform, n = g.universe.byId.get(id);
          return { layout: g.universe.layout, node: [n.x, n.y], x: n.x * t.k + t.x, y: n.y * t.k + t.y, k: t.k, width: g.width, height: g.height }; }"""
        before = page.evaluate(where, busy[0]['id'])
        click(page, at, touch=True)
        page.wait_for_timeout(1300)
        settle(page)
        after, s = page.evaluate(where, busy[0]['id']), state(page)
        record('Phone, areas layout: a roadmap tapped where the panel opens stays in the chart, the layout and scale kept',
               before['layout'] == 'areas' and after['height'] < before['y'] and s['sel'] == busy[0]['id'] and after['node'] == before['node'] and after['k'] == before['k']
               and abs(after['x'] - before['x']) < .5 and 24 <= after['y'] <= after['height'] - 24, {'before': before, 'after': after, 'state': s})
    else:
        record('Phone, areas layout: a busy roadmap is drawn in the lower part (the case is met)', False)
    context.close()


SUN = """() => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), t = g.transform; return [b.left + t.x, b.top + t.y]; }"""
# An item of the open disk that the pointer reaches, clear of the sun.
ITEM = """() => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), t = g.transform;
  for (const n of g.universe.byId.values()) { if (n.level !== 'mathlib') continue; const x = n.x * t.k + t.x, y = n.y * t.k + t.y;
    if (x < 20 || y < 20 || x > b.width - 20 || y > b.height * .4 || Math.hypot(n.x, n.y) * t.k < 60) continue;
    const e = document.elementFromPoint(b.left + x, b.top + y), o = e && e.closest('[data-node-id]'); if (o && o.getAttribute('data-node-id') === n.id) return [b.left + x, b.top + y]; }
  return null; }"""


def check_sun(browser):
    """The sun closing the disk right after an item was picked: the overview is fitted to the chart without the panel."""
    for touch in (False, True):
        for before in ('at rest', 'just after a roadmap was picked'):
            context, page = open_page(browser, touch=touch)
            press = (lambda at: page.touchscreen.tap(at[0], at[1])) if touch else (lambda at: page.mouse.click(at[0], at[1]))
            name = f"{'Phone' if touch else 'Desktop'}, {before}: the sun closing the disk soon after an item is picked returns to the overview, x, y and scale"
            full = page.evaluate('() => [TauExplorer.graph.width, TauExplorer.graph.height]')
            if before != 'at rest':
                # Its hold is the page's own (onPick); the disk is then opened within it.
                page.evaluate("() => { const g = TauExplorer.graph; g.choose(g.visible.constellations.find(c => !c.unmapped)); }")
                page.wait_for_timeout(60)
                # (From the keyboard: the roadmap's links may lie over the sun.)
                page.focus('.tau-core-hit')
                page.keyboard.press('Enter')
            else:
                press(page.evaluate(SUN))
            page.wait_for_timeout(200)
            item = page.evaluate(ITEM)
            if not item:
                record(name + ' (the case is met)', False, page.evaluate("() => [TauExplorer.graph.diskState, TauExplorer.graph.selectedId]"))
                context.close()
                continue
            press(item)
            page.wait_for_timeout(200)
            picked = page.evaluate("() => { const g = TauExplorer.graph, n = g.universe.byId.get(g.selectedId); return [n && n.level, g.width, g.height]; }")
            press(page.evaluate(SUN))
            page.wait_for_timeout(1300)
            settle(page)
            end = page.evaluate("""() => { const g = TauExplorer.graph, t = g.transform, o = g.overviewTransform();
              return { disk: g.diskState, selected: g.selectedId, size: [g.width, g.height], camera: [t.x, t.y, t.k], overview: [o.x, o.y, o.k] }; }""")
            record(name, picked[0] == 'mathlib' and picked[1:] != full and end['disk'] == 'closed' and not end['selected'] and end['size'] == full
                   and all(abs(a - b) < .5 for a, b in zip(end['camera'][:2], end['overview'])) and abs(end['camera'][2] / end['overview'][2] - 1) < 1e-6,
                   {'full': full, 'picked': picked, 'end': end})
            context.close()


# The campaign's map, which draws planets, made of the page's own data.
CAMPAIGN = """(() => { const parse = JSON.parse; JSON.parse = function (...a) { const o = parse.apply(this, a); if (o && o.variant && o.roadmaps) o.variant = 'campaign'; return o; }; })()"""
# A planet the pointer reaches: with `layer` null, while no layer is open; otherwise one of another layer than that.
PLANET = """layer => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), t = g.transform;
  if (layer === null && TauExplorer.getState().layer) return null;
  for (const p of g.visible.planets || []) { const x = p.x * t.k + t.x, y = p.y * t.k + t.y; if (p.starId === layer || x < 20 || y < 20 || x > b.width - 20 || y > b.height - 20) continue;
    const e = document.elementFromPoint(b.left + x, b.top + y), o = e && e.closest('[data-node-id]');
    if (o && o.getAttribute('data-node-id') === p.id) return { id: p.id, star: p.starId, at: [b.left + x, b.top + y] }; }
  return null; }"""
# The camera on a layer at so many times the scale that frames its roadmap.
NEAR = """([roadmap, star, times]) => { const g = TauExplorer.graph, n = g.universe.byId.get(star), k = g.transformFor(g.footprint(roadmap)).k * times;
  g.travel(d3.zoomIdentity.translate(g.width / 2 - n.x * k, g.height / 2 - n.y * k).scale(k), false); }"""


def check_planets(browser):
    """A planet's address opens the view the click on it gave, whatever layer was open before."""
    context, page = open_page(browser, script=CAMPAIGN)
    stars = page.evaluate("""() => { const u = TauExplorer.graph.universe, seen = new Set();
      return u.stars.filter(s => s.planetIds.length > 1 && !seen.has(s.constellationId) && seen.add(s.constellationId)).slice(0, 6).map(s => [s.constellationId, s.id]); }""")

    def round_trip(name, planet, press):
        press()
        page.wait_for_timeout(1300)
        settle(page)
        view = "() => { const s = TauExplorer.getState(); return [s.view, s.id, s.layer, s.selected]; }"
        first = page.evaluate(view)
        page.reload(wait_until='load')
        page.wait_for_function('!!window.TauExplorer && !!TauExplorer.graph.universe')
        page.evaluate('() => TauExplorer.lazy.all()')
        settle(page)
        again = page.evaluate(view)
        record(name, first[2:] == [planet['star'], planet['id']] and again == first, {'planet': planet, 'after the click': first, 'reopened': again})

    found = None
    for roadmap, star in stars:
        for times in (1.5, 2, 2.5, 3, 4, 5, 6, 8):
            page.evaluate("id => TauExplorer.navigate({ view: 'roadmap', id, layer: null, selected: null })", roadmap)
            settle(page)
            page.evaluate(NEAR, [roadmap, star, times])
            settle(page)
            found = page.evaluate(PLANET, None)
            if found:
                break
        if found:
            break
    if found:
        round_trip('Campaign: a planet clicked with no layer open: its address opens the same view', found, lambda: click(page, found['at']))
    else:
        record('Campaign: a planet is drawn with no layer open (the case is met)', False, stars)
    # From another layer of the same roadmap (chosen as the map chooses it: the planet may be out of the chart).
    other = page.evaluate("""() => { const u = TauExplorer.graph.universe; for (const s of u.stars) if (s.planetIds.length) { const o = u.stars.find(x => x.constellationId === s.constellationId && x.id !== s.id);
      if (o) return { id: s.planetIds[0], star: s.id, from: o.id, roadmap: s.constellationId }; } return null; }""")
    if other:
        page.evaluate("o => TauExplorer.openItem(o.from)", other)
        settle(page)
        round_trip('Campaign: a planet chosen while another layer is open: its address opens the same view', other,
                   lambda: page.evaluate("id => { const g = TauExplorer.graph; g.choose(g.universe.byId.get(id)); }", other['id']))
    else:
        record('Campaign: a roadmap has two layers, one with planets (the case is met)', False)
    context.close()


# ----- a second click on a selected link rides it; an open pull request's star rings its roadmap -----
RIDE = """() => { const g = TauExplorer.graph, t = g.transform, b = g.container.getBoundingClientRect(), at = id => { const n = g.universe.byId.get(id); return [n.x * t.k + t.x, n.y * t.k + t.y]; };
  const link = (g.linkList || []).find(l => l.id === g.selectedLinkId);
  return { sel: g.selectedId, selLink: g.selectedLinkId, busy: !!g.busy, riding: g.riding || null, k: t.k, cam: [t.x, t.y, t.k],
           centre: [g.width / 2, g.height / 2], ends: link ? [[link.source, at(link.source)], [link.target, at(link.target)]] : [] }; }"""


def check_ride(browser):
    context, page = open_page(browser, reduced=False)
    r = page.evaluate(ROADMAP)
    search(page, r['label'])
    page.mouse.move(2, 2)
    settle(page)
    lk, tried = aim_link(page)
    if not lk:
        record("A point of the roadmap's links takes the pointer (the case is met)", False, tried)
        context.close()
        return
    page.mouse.click(lk[0], lk[1])
    settle(page)
    first = page.evaluate(RIDE)
    record(f'A click on a link of the selected roadmap selects it (clicked {lk[2]})', first['sel'] == r['id'] and first['selLink'] == lk[2], first)
    # Again on the link, where its card (now shown) does not cover it.
    p = page.evaluate(LINK_HERE, lk[2]) or lk
    page.mouse.move(p[0], p[1], steps=2)
    settle(page)
    page.mouse.click(p[0], p[1])
    page.wait_for_timeout(60)
    started = page.evaluate(RIDE)
    to = (started.get('riding') or {}).get('to')
    record('A second click on the selected link starts a ride along it', started['busy'] and to is not None and to != r['id'], started)
    page.wait_for_function('!TauExplorer.graph.busy', timeout=15000)
    settle(page)
    a = page.evaluate(RIDE)
    place = next((p for i, p in a['ends'] if i == to), None)
    record('The ride ends at the far end, selected, at the scale it began with, the link still selected',
           a['sel'] == to and a['selLink'] == lk[2] and abs(a['k'] - first['k']) <= 1e-9 * first['k'] and place is not None
           and abs(place[0] - a['centre'][0]) <= 1 and abs(place[1] - a['centre'][1]) <= 1, {'arrived': a, 'to': to})
    record('The ride zooms out on the way, never in', bool(started.get('riding')) and started['riding']['kMid'] <= first['k'] + 1e-9, started)
    # Back along the same link (in the far end's list too), stopped by a key, then by the wheel.
    for how in ('key', 'wheel'):
        # Where other links and marks leave it no point of its own there, from the keyboard (Enter), the mouse on the chart.
        p = page.evaluate(LINK_HERE, lk[2])
        at = p or page.evaluate(EMPTY)
        page.mouse.move(at[0], at[1], steps=3)
        settle(page)
        before = page.evaluate(RIDE)
        if p:
            page.mouse.click(p[0], p[1])
        else:
            page.evaluate("id => Array.from(TauExplorer.graph.layers.link.node().querySelectorAll('path.tau-link-hit')).find(h => h.__data__.id === id).focus()", lk[2])
            page.keyboard.press('Enter')
        page.wait_for_timeout(250)
        mid = page.evaluate(RIDE)
        if how == 'key':
            page.keyboard.press('Shift')
        else:
            page.mouse.wheel(0, 40)
        page.wait_for_timeout(100)
        i = page.evaluate(RIDE)
        settle(page)
        brief = lambda s: {key: s[key] for key in ('sel', 'selLink', 'busy', 'riding', 'cam')}
        record(f'A {"key" if how == "key" else "wheel"} stops the ride where it is, the selection unchanged', bool(mid['riding']) and not i['busy'] and i['sel'] == before['sel'] and i['cam'] != before['cam'],
               {'before': brief(before), 'mid': brief(mid), 'after': brief(i)})
    # Stopped in the turn it was started, before the camera's first step: the map is not left busy, and nothing was chosen.
    at_once = page.evaluate("""async () => { const g = TauExplorer.graph, camera = g.captureCamera(), kept = g.zoom.interpolate(), sel = g.selectedId, id = g.selectedLinkId || ((g.linkList || [])[0] || {}).id;
      const rode = g.rideLink(id), during = !!g.riding; g.restoreCamera(camera); const after = [g.busy, !!g.riding]; await new Promise(done => setTimeout(done, 700));
      return { rode, during, after, later: [g.busy, !!g.riding], moved: Math.abs(g.transform.x - camera.x) + Math.abs(g.transform.y - camera.y), same: g.selectedId === sel && g.zoom.interpolate() === kept }; }""")
    record('A ride stopped before its first step leaves the map free and the selection unchanged', at_once['rode'] and at_once['during'] and not any(at_once['after'] + at_once['later'])
           and at_once['moved'] < 1e-6 and at_once['same'], at_once)
    # Escape stops a ride and does no more; the next Escape deselects. A universe given during a ride (a filter, a pin)
    # ends it: nothing of the last universe is chosen at its end.
    RIDE_NOW = "() => { const g = TauExplorer.graph; return g.rideLink(g.selectedLinkId || ((g.linkList || [])[0] || {}).id); }"
    before = page.evaluate(RIDE)
    page.evaluate(RIDE_NOW)
    page.wait_for_timeout(200)
    mid = page.evaluate(RIDE)
    page.keyboard.press('Escape')
    after = page.evaluate(RIDE)
    record('Escape stops the ride where it is, the selection unchanged', bool(mid['riding']) and not after['busy'] and after['sel'] == before['sel'] and after['selLink'] == before['selLink'], [before, mid, after])
    # Started by Enter on the focused link, a ride is stopped by Enter, Space or Tab there, and by a press on the chart, the
    # link or another roadmap; none of them starts another, or chooses, or lets the link go. A held Enter's repeats neither stop it nor start one.
    FOCUS = "id => { const e = Array.from(TauExplorer.graph.layers.link.node().querySelectorAll('path.tau-link-hit')).find(h => h.__data__.id === id); if (e) e.focus(); return !!e && document.activeElement === e; }"
    # A press on a roadmap that is not an end of the link, by the events a browser sends for one, in the frame it is found
    # (the camera moves between a look at the page and a press from outside it).
    PRESS_OTHER = """async id => { const g = TauExplorer.graph, link = g.linkList.find(l => l.id === id); if (!g.riding || !link) return null; const b = g.container.getBoundingClientRect(), t = g.transform;
      for (const c of g.visible.constellations || []) { if (c.id === link.source || c.id === link.target) continue; const x = b.left + c.x * t.k + t.x, y = b.top + c.y * t.k + t.y;
        if (x < b.left + 20 || y < b.top + 20 || x > b.right - 20 || y > b.bottom - 20) continue; const e = document.elementFromPoint(x, y); if (!e || !e.closest('.tau-layer-roadmap-dot') || e.__data__.id !== c.id) continue;
        const at = { bubbles: true, cancelable: true, composed: true, view: window, clientX: x, clientY: y, button: 0, detail: 1 };
        e.dispatchEvent(new PointerEvent('pointerdown', { ...at, buttons: 1, pointerType: 'mouse' })); e.dispatchEvent(new MouseEvent('mousedown', { ...at, buttons: 1 }));
        e.dispatchEvent(new PointerEvent('pointerup', { ...at, pointerType: 'mouse' })); e.dispatchEvent(new MouseEvent('mouseup', at)); e.dispatchEvent(new MouseEvent('click', at)); return c.id; }
      await new Promise(r => requestAnimationFrame(r)); return null; }"""
    link_id = page.evaluate("() => TauExplorer.graph.selectedLinkId || (TauExplorer.graph.linkList[0] || {}).id")
    page.evaluate("id => TauExplorer.graph.chooseLink(id)", link_id)
    settle(page)
    page.evaluate("() => { window.__at = TauExplorer.graph.captureCamera(); }")
    for how in ('Enter', 'Space', 'Tab', 'press', 'press on the link', 'press on another roadmap'):
        if how == 'press on another roadmap':  # from the whole map, its roadmaps dots
            page.evaluate("() => { TauExplorer.graph.fitAll(false); window.__at = TauExplorer.graph.captureCamera(); }")
        page.evaluate("() => TauExplorer.graph.restoreCamera(window.__at)")
        settle(page)
        page.mouse.move(2, 2)
        focused = page.evaluate(FOCUS, link_id)
        before = page.evaluate(RIDE)
        page.keyboard.down('Enter')
        page.keyboard.down('Enter')  # the browser marks a second one as a repeat
        page.wait_for_timeout(200)
        mid = page.evaluate(RIDE)
        page.keyboard.up('Enter')
        met = True
        if how == 'press on another roadmap':
            for _ in range(90):  # until the camera brings one clear of the rest; the ride again where it ends first
                met = page.evaluate(PRESS_OTHER, link_id)
                if met:
                    break
                if not page.evaluate("() => !!TauExplorer.graph.riding"):
                    page.evaluate("() => TauExplorer.graph.restoreCamera(window.__at)")
                    page.evaluate("([sel, id]) => { const g = TauExplorer.graph; if (g.selectedId !== sel) g.select(sel); g.selectedLinkId = id; }", [before['sel'], link_id])
                    settle(page)
                    page.evaluate("id => TauExplorer.graph.rideLink(id)", link_id)
        elif how.startswith('press'):
            at = page.evaluate(LINK_HERE, link_id) if how == 'press on the link' else page.evaluate(EMPTY)
            page.mouse.click(*(at or page.evaluate(EMPTY))[:2])
        else:
            page.keyboard.press(how)
        after = page.evaluate(RIDE)
        page.wait_for_timeout(1500)
        later = page.evaluate(RIDE)
        brief = lambda s: {key: s[key] for key in ('sel', 'selLink', 'busy', 'riding', 'cam')}
        record(f'{how[0].upper() + how[1:]} stops a ride started by Enter, and does no more', bool(met) and focused and bool(mid['riding']) and not after['riding'] and not later['riding'] and not later['busy']
               and later['cam'] == after['cam'] and all((s['sel'], s['selLink']) == (before['sel'], before['selLink']) for s in (after, later)), [brief(s) for s in (before, mid, after, later)])
    before = page.evaluate(RIDE)
    page.evaluate(RIDE_NOW)
    page.wait_for_timeout(200)
    mid = page.evaluate(RIDE)
    page.evaluate("() => { const g = TauExplorer.graph; g.setUniverse(g.universe, { selectedId: g.selectedId, keepCamera: true }); }")
    given = page.evaluate(RIDE)
    page.wait_for_timeout(2200)
    after = page.evaluate(RIDE)
    record('A universe given during a ride ends it, the selection unchanged', bool(mid['riding']) and not given['busy'] and not given['riding'] and after['sel'] == before['sel'], [before, mid, given, after])
    page.keyboard.press('Escape')
    settle(page)
    # Reduced motion: at once. Enter on the selected link rides it too.
    page.emulate_media(reduced_motion='reduce')
    page.keyboard.press('Escape')
    search(page, r['label'])
    page.mouse.move(2, 2)
    settle(page)
    lk, tried = aim_link(page)
    if lk:
        page.mouse.click(lk[0], lk[1])
        settle(page)
        before = page.evaluate(RIDE)
        click(page, (page.evaluate(LINK_HERE, lk[2]) or lk)[:2])
        j = page.evaluate(RIDE)
        record('With reduced motion the ride is done at once', not j['busy'] and j['sel'] != before['sel'] and j['selLink'] == lk[2] and abs(j['k'] - before['k']) <= 1e-9 * before['k'], {'before': before, 'after': j})
        ok = page.evaluate("id => { const e = Array.from(TauExplorer.graph.layers.link.node().querySelectorAll('path.tau-link-hit')).find(h => h.__data__.id === id); if (!e) return false; e.focus(); return document.activeElement === e; }", lk[2])
        before = page.evaluate(RIDE)
        if ok:
            page.keyboard.press('Enter')
            settle(page)
        k = page.evaluate(RIDE)
        record('Enter on the selected link rides it', ok and k['sel'] != before['sel'] and k['selLink'] == lk[2], {'before': before, 'after': k})
    context.close()


# A paper of the test's own beside the data's first roadmap with layers, building on a second one.
PAPER = """(() => { const parse = JSON.parse; JSON.parse = function (...a) { const o = parse.apply(this, a); if (o && o.variant && o.roadmaps) { const [x, y] = o.roadmaps.filter(r => (r.stages || []).length);
  o.papers = [...(o.papers || []), { id: 'paper:ride-check', label: 'Ride check', home: x.id, roadmaps: [x.id, y.id], needs: [], pending: [], citation: 'A paper of the checks' }]; } return o; }; })()"""


def check_paper_ride(browser):
    """A paper's link is in the paper's list only: at the roadmap the ride goes to, it stays selected with that list, and a
    second ride goes back."""
    context, page = open_page(browser, script=PAPER)
    out = page.evaluate("""async id => { const g = TauExplorer.graph, frame = () => new Promise(r => requestAnimationFrame(r)), rest = async () => { for (let i = 0; i < 8; i++) await frame(); };
      const paper = g.universe.byId.get(id); if (!paper) return null; g.zoomTo(id, false); await rest(); g.choose(paper); await rest();
      const link = g.linkList.find(l => l.level === 'artefact'); if (!link) return null; g.chooseLink(link.id); await rest();
      const state = () => [g.selectedId, g.selectedLinkId, g.linksFor]; g.rideLink(link.id); await rest(); const there = state(); g.rideLink(link.id); await rest();
      return { link: link.id, ends: [link.source, link.target], there, back: state() }; }""", 'paper:ride-check')
    record("A ride along a paper's link keeps it selected at the roadmap, and rides back", out is not None and out['ends'][1] == 'paper:ride-check'
           and out['there'] == [out['ends'][0], out['link'], out['ends'][1]] and out['back'] == [out['ends'][1], out['link'], out['ends'][1]], out)
    context.close()


def check_live_ring(browser):
    context, page = open_page(browser)
    busy = page.evaluate(BUSY)
    x = busy[0]['id'] if busy else None
    stars = page.evaluate(LIVE, [x, 6]) if x else []
    star = next((s for s in stars if (page.evaluate(PICK, s['at']) or '').startswith('live:')), None)
    if not star:
        record('An open pull request\'s star takes the pointer (the case is met)', False)
        context.close()
        return
    ring = "id => +document.querySelector('.tau-layer-constellation [data-node-id=\"' + CSS.escape(id) + '\"] .tau-select-ring').getAttribute('opacity')"
    before = page.evaluate(ring, x)
    page.mouse.move(star['at'][0], star['at'][1], steps=3)
    settle(page)
    on = page.evaluate(ring, x)
    s = state(page)
    e = page.evaluate(EMPTY)
    page.mouse.move(e[0], e[1], steps=3)
    settle(page)
    off = page.evaluate(ring, x)
    record("The mouse on an open pull request's star rings its roadmap, and only while it is there", before == 0 and on == .9 and off == 0 and s['hov'] is None, {'before': before, 'on': on, 'off': off, 'state': s})
    # The star under the mouse removed (its pull request merged), the one of the roadmap farthest from the mouse left: no ring.
    page.mouse.move(star['at'][0], star['at'][1], steps=3)
    settle(page)
    on = page.evaluate(ring, x)
    left = page.evaluate("""([x, y]) => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect(), t = g.transform, off = d => Math.hypot(b.left + d.x * t.k + t.x - x, b.top + d.y * t.k + t.y - y);
      const far = [...g.layers.live.node().children].map(e => e.__data__).filter(d => d.key !== g.liveRingKey).sort((p, q) => off(q) - off(p))[0]; g.setLive(g.liveItems.filter(i => i.key === far.key)); return off(far); }""", star['at'])
    settle(page)
    off = page.evaluate(ring, x)
    record('A star removed under the mouse leaves no ring, though its roadmap has others', on == .9 and left > 15 and off == 0, {'on': on, 'left': left, 'off': off})
    context.close()


with sync_playwright() as p:
    browser = p.chromium.launch()
    for check in (check_dots, check_tab_order, check_selection, check_areas, check_sun, check_planets, check_ride, check_paper_ride, check_live_ring):
        try:
            check(browser)
        except Exception as error:
            record(f'{check.__name__} ran to its end', False, str(error)[:400])
    browser.close()
record('No errors in the pages', not errors, errors[:3])
print(f'{len(checks) - len(failed)} of {len(checks)} checks pass' + (': ' + '; '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
