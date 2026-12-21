#!/usr/bin/env python3
"""Browser checks for picking and selection on the map (src/graph.js, src/app.js), each the case a reader met:
a roadmap drawn as a point, a layer's dot and a paper are picked before the links over them and before the open
pull requests' stars; the stars before the links; an opened roadmap's disc only where no link is, so the link that
ends at it is picked inside it. A press on a point focuses its mark, and the shapes that take the pointer for the
marks have no keyboard stop: Tab and Shift+Tab visit the chart's marks in order, never those shapes.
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
# A point inside the chart (30 px in) where a drawn link is what the pointer reaches: [x, y, its id], or null.
LINK_HERE = """(only) => { const g = TauExplorer.graph, b = g.container.getBoundingClientRect();
  for (const hit of g.layers.link.node().querySelectorAll('path.tau-link-hit')) { const d = hit.__data__; if (!d || (only && d.id !== only)) continue;
    const m = hit.getScreenCTM(), L = hit.getTotalLength();
    for (let i = 1; i < 200; i++) { const p = hit.getPointAtLength(L * i / 200), q = new DOMPoint(p.x, p.y).matrixTransform(m);
      if (q.x < b.left + 30 || q.y < b.top + 30 || q.x > b.right - 30 || q.y > b.bottom - 30) continue;
      const e = document.elementFromPoint(q.x, q.y); if (e === hit) return [q.x, q.y, d.id]; } }
  return null; }"""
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


def open_page(browser, touch=False, reduced=True):
    options = {'viewport': {'width': 390, 'height': 844}, 'has_touch': True, 'is_mobile': True} if touch else {'viewport': {'width': 1440, 'height': 900}}
    context = browser.new_context(reduced_motion='reduce' if reduced else 'no-preference', **options)
    # Nothing leaves the machine (the live stars' requests among them): the checks give the page their own.
    context.route(lambda u: not u.startswith('file:'), lambda route: route.abort())
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url, wait_until='load')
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


with sync_playwright() as p:
    browser = p.chromium.launch()
    for check in (check_dots, check_tab_order):
        try:
            check(browser)
        except Exception as error:
            record(f'{check.__name__} ran to its end', False, str(error)[:400])
    browser.close()
record('No errors in the pages', not errors, errors[:3])
print(f'{len(checks) - len(failed)} of {len(checks)} checks pass' + (': ' + '; '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
