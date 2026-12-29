#!/usr/bin/env python3
"""Browser check of the live stars read from a snapshot (src/live.js, scripts/live_stars.mjs): the Tau Ceti build
(tauceti/index.html) is served with its live settings given a snapshot address; the snapshot and GitHub's search are
stand-ins (Playwright routes), and the page's clock is moved on by hand. The stars show within 2 s of the snapshot's
arrival, while the first search is held unanswered, and then there is one search a look, for what changed.

  python3 validate_live_snapshot_browser.py [PATH/TO/tauceti/index.html]"""
import json
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
PAGE = Path(next((arg for arg in sys.argv[1:] if not arg.startswith('--')), REPO / 'tauceti' / 'index.html')).resolve()
SNAPSHOT = 'https://snapshot.invalid/open-prs.json'
checks, errors, timings = [], [], {}


def record(name, ok, detail=None):
    checks.append(name)
    if not ok:
        print(json.dumps({'failedCheck': name, 'detail': detail, 'checks': checks, 'pageErrors': errors}, indent=2))
        raise AssertionError(name)


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


html = PAGE.read_text(encoding='utf-8')
data = json.loads(re.search(r'<script id="atlas-data" type="application/json">(.*?)</script>', html, re.S).group(1))
live = data['live']
labels = [live['labelPrefix'] + r['id'][len(live['idPrefix']):] for r in data['roadmaps'] if r['id'].startswith(live['idPrefix'])]
record('the build has Tau Ceti roadmaps to put stars beside', len(labels) > 5, len(labels))
OPEN = 1500


def snapshot(now):
    return {'generated': (now - timedelta(seconds=40)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'repo': live['repo'], 'count': OPEN,
            'prs': [{'number': 40000 + n, 'title': f'Pull request {n}', 'user': f'user{n % 9}', 'created': '2026-11-01T10:00:00Z',
                     'labels': [labels[n % len(labels)]]} for n in range(OPEN)], 'recent': []}


def patched(mode):
    settings = {**live, 'snapshot': SNAPSHOT}
    text, count = re.subn(r'"live":\{[^{}]*\}', lambda m: '"live":' + json.dumps(settings, separators=(',', ':')), html, count=1)
    record(f'{mode}: the page\'s live settings take a snapshot address', count == 1)
    return text


server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(PAGE.parent)))
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f'http://127.0.0.1:{server.server_address[1]}/{PAGE.name}'

TIMING = """(() => {
  window.__live = {snapshotAt: null, shownAt: null};
  const fetch = window.fetch;
  window.fetch = function (url, init) {
    const answer = fetch.apply(this, arguments);
    if (String(url).startsWith('%s')) answer.then(() => { if (window.__live.snapshotAt === null) window.__live.snapshotAt = performance.now(); });
    return answer;
  };
  new MutationObserver(() => {
    const b = document.querySelector('#live-status b');
    if (window.__live.shownAt === null && b && /\\d/.test(b.textContent) && !document.getElementById('live-status').hidden) window.__live.shownAt = performance.now();
  }).observe(document, {subtree: true, childList: true, characterData: true, attributes: true});
})();""" % SNAPSHOT

# The chart sized to 600 by 90 px (the view is then 600 by 160, fitted into it 131.25 px from either side); the camera
# far in (k=100) on a star, then out (k=1) with that star at (-200, 80) in the view, in its left margin. Returns the
# stars (each its circles and its hit) whose centre is in the box, those of them in the margins, and those whose circle is not at the scale's size.
FIT_ZOOM = """async () => {
  const g = TauExplorer.graph, c = g.container, frame = () => new Promise(r => requestAnimationFrame(r));
  const settle = async () => { for (let i = 0; i < 120; i++) { await frame(); if (!g.renderScheduled) { await frame(); if (!g.renderScheduled) return; } } };
  for (const [name, value] of [['width', '600px'], ['height', '90px'], ['min-height', '0'], ['flex', 'none']]) c.style.setProperty(name, value, 'important');
  await settle();
  const stars = [...g.layers.live.node().children, ...g.layers.liveHit.node().children].filter(s => s.__data__), d0 = stars[0].__data__;
  g.restoreCamera({ k: 100, x: g.width / 2 - d0.x * 100, y: g.height / 2 - d0.y * 100 }); await settle();
  g.restoreCamera({ k: 1, x: -200 - d0.x, y: 80 - d0.y }); await settle(); await settle();
  const box = c.getBoundingClientRect(), t = g.transform, want = g.liveGrow(t.k) / t.k;
  const fit = Math.min(box.width / g.width, box.height / g.height), fitX = (box.width - g.width * fit) / 2;
  let seen = 0, inMargins = 0; const stale = [];
  for (const s of stars) {
    const r = s.firstChild.getBoundingClientRect(), x = r.left + r.width / 2 - box.left, y = r.top + r.height / 2 - box.top;
    if (x < 0 || y < 0 || x > box.width || y > box.height) continue;
    seen++; if (x < fitX || x > box.width - fitX) inMargins++;
    const m = /scale\\(([-\\d.e]+)\\)/.exec(s.getAttribute('transform') || ''), scale = m ? +m[1] : NaN;
    if (!(Math.abs(scale / want - 1) < 1e-9)) stale.push({ x: Math.round(x), y: Math.round(y), scale, want, hitRadiusPx: +(r.width / 2).toFixed(3) });
  }
  return { box: [box.width, box.height], k: t.k, fitX, seen, inMargins, staleCount: stale.length, stale: stale.slice(0, 5) };
}"""

# An animated camera (a travel out to the whole map, then the zoom-out button) from far in on a star, read at every step
# of the transition: after the chart's own zoom handler, before the render it queued. For each, the steps with that
# render still to come, the stars (circles and hits) that came into view on the way, and those in view whose circle was not at the step's scale.
TRAVEL_ZOOM = """async () => {
  const g = TauExplorer.graph, frame = () => new Promise(r => requestAnimationFrame(r)), out = {};
  const settle = async () => { for (let i = 0, still = 0; i < 300 && still < 3; i++) { await frame(); still = g.renderScheduled || g.busy ? 0 : still + 1; } };
  const stars = [...g.layers.live.node().children, ...g.layers.liveHit.node().children].filter(s => s.__data__), d0 = stars[0].__data__;
  const inView = (d, t) => { const x = d.x * t.k + t.x, y = d.y * t.k + t.y; return x >= 0 && y >= 0 && x <= g.width && y <= g.height; };
  for (const [name, from, move] of [['travel', 100, () => g.travel(g.overviewTransform(), true)], ['zoomOut', 5, () => g.zoomOut()]]) {
    g.fitAll(false); await settle();
    g.restoreCamera({ k: from, x: g.width / 2 - d0.x * from, y: g.height / 2 - d0.y * from }); await settle();
    const before = new Set(stars.filter(s => inView(s.__data__, g.transform))), came = new Set(), stale = [];
    let steps = 0, pending = 0, staleCount = 0;
    g.zoom.on('zoom.check', () => {
      const t = g.transform, want = g.liveGrow(t.k) / t.k; steps++; if (g.renderScheduled) pending++;
      for (const s of stars) {
        if (!inView(s.__data__, t)) continue;
        if (!before.has(s)) came.add(s);
        const m = /scale\\(([-\\d.e]+)\\)/.exec(s.getAttribute('transform') || ''), scale = m ? +m[1] : NaN;
        if (!(Math.abs(scale / want - 1) < 1e-9)) { staleCount++; if (stale.length < 5) stale.push({ step: steps, k: t.k, scale, want }); }
      }
    });
    move(); for (let i = 0; i < 40; i++) await frame();
    await settle(); g.zoom.on('zoom.check', null);
    out[name] = { steps, pending, came: came.size, staleCount, stale };
  }
  return out;
}"""

# A drag that slides past the map's edge and is let go, with a star beyond that edge (a roadmap's cloud can reach past it):
# the map's extent is set to end 46 units short of the rightmost star. From a zoom of 100 the camera goes to 5, the edge
# 25 px right of the chart and the star too far out to be written there; the drag then brings it into view. LEAVE sets
# that up; LET_GO, two frames after the release and before the map settles, gives the stars in view (circles and hits)
# whose circle is not at the scale's size, and whether the star lies beyond the cull kept from the drag (the case).
LEAVE = """async () => {
  const g = TauExplorer.graph, frame = () => new Promise(r => requestAnimationFrame(r));
  const settle = async () => { for (let i = 0, still = 0; i < 300 && still < 3; i++) { await frame(); still = g.renderScheduled || g.busy ? 0 : still + 1; } };
  const d = [...g.layers.live.node().children].map(s => s.__data__).sort((a, b) => b.x - a.x)[0], b = g.container.getBoundingClientRect();
  g.extentOf = null; const whole = g.mapExtent(); g.extent = { ...whole, x1: d.x - 46 };
  g.fitAll(false); await settle();
  g.restoreCamera({ k: 100, x: g.width / 2 - d.x * 100, y: g.height / 2 - d.y * 100 }); await settle();
  g.restoreCamera({ k: 5, x: g.width + 25 - (d.x - 46) * 5, y: g.height / 2 - d.y * 5 }); await settle();
  window.__past = d; return [b.left + g.width * .7, b.top + g.height * .3]; }"""
LET_GO = """async () => {
  const g = TauExplorer.graph, frame = () => new Promise(r => requestAnimationFrame(r)); await frame(); await frame();
  const t = g.transform, want = g.liveGrow(t.k) / t.k, d = window.__past, out = { released: g.released, k: t.k, x: d.x * t.k + t.x, width: g.width, beyond: !!g.cover && d.x > g.cover.x + g.cover.w, seen: 0, stale: [] };
  for (const s of [...g.layers.live.node().children, ...g.layers.liveHit.node().children]) {
    const e = s.__data__; if (!e) continue; const x = e.x * t.k + t.x, y = e.y * t.k + t.y; if (x < 0 || y < 0 || x > g.width || y > g.height) continue;
    out.seen++; const m = /scale\\(([-\\d.e]+)\\)/.exec(s.getAttribute('transform') || ''), scale = m ? +m[1] : NaN;
    if (!(Math.abs(scale / want - 1) < 1e-9)) out.stale.push({ key: e.key, x, scale, want }); }
  g.extentOf = null; return out; }"""

with sync_playwright() as p:
    browser = p.chromium.launch()
    try:
        for mode in ('search',):
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.on('pageerror', lambda error: errors.append(str(error)))
            asked = {'snapshot': 0, 'search': [], 'other': []}
            held = []                     # search answers kept back until the stars have shown
            page_text = patched(mode)
            start = datetime.now(timezone.utc).replace(microsecond=0)
            page.clock.install(time=start)
            page.add_init_script(TIMING)
            page.route(url, lambda route: route.fulfill(status=200, content_type='text/html; charset=utf-8', body=page_text))

            def answer_snapshot(route):
                asked['snapshot'] += 1
                route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'},
                              body=json.dumps(snapshot(start)))

            def answer_search(route):
                route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'},
                              body=json.dumps({'total_count': 0, 'incomplete_results': False, 'items': []}))

            def answer_github(route):
                if '/search/issues' in route.request.url:
                    asked['search'].append(route.request.url)
                    if held is not None:
                        held.append(route)
                    else:
                        answer_search(route)
                else:
                    asked['other'].append(route.request.url)
                    route.abort()

            page.route(SNAPSHOT, answer_snapshot)
            page.route('https://api.github.com/**', answer_github)
            page.route(re.compile(r'^https://(?!snapshot\.invalid|api\.github\.com).*'), lambda route: route.abort())
            page.goto(url)
            page.wait_for_function('window.TauExplorer')
            page.wait_for_function('window.__live.shownAt !== null', timeout=15000)
            timing = page.evaluate('window.__live')
            shown = page.evaluate("document.querySelector('#live-status b').textContent")
            timings[mode] = {'snapshotArrivedMs': round(timing['snapshotAt']), 'starsShownMs': round(timing['shownAt'])}
            record(f'{mode}: the stars show at once from the snapshot (within 2 s of its arrival)',
                   timing['snapshotAt'] is not None and timing['shownAt'] - timing['snapshotAt'] < 2000, timing)
            record(f'{mode}: every pull request in the snapshot is a star', shown.replace(',', '') == str(OPEN), shown)
            record(f'{mode}: the stars are drawn', page.evaluate("""() => { const c = document.querySelector('canvas.tau-live-canvas');
              if (!c || !c.width) return false; const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
              for (let i = 3; i < d.length; i += 4) if (d[i]) return true; return false; }"""))
            record(f'{mode}: the stars show while the first search is still unanswered', len(held) == 1 and len(asked['search']) == 1,
                   asked['search'])
            for route in held:
                answer_search(route)
            held = None
            page.wait_for_timeout(300)
            searches_at_start = len(asked['search'])
            for _ in range(4):
                page.clock.fast_forward(91000)
                page.wait_for_timeout(300)
            record('search: one search at the start, after the snapshot', searches_at_start == 1, asked['search'])
            record('search: then exactly one search a look, each for what changed since',
                   len(asked['search']) == 5 and all('updated%3A%3E%3D' in u and 'is%3Aopen' not in u for u in asked['search']),
                   asked['search'])
            timings[mode].update(snapshotReads=asked['snapshot'], searches=len(asked['search']))
            # An animated camera moves the view in one frame and renders in the next: the circles are at each step's scale.
            for name, seen in page.evaluate(TRAVEL_ZOOM).items():
                record(f'{mode}: {name}: the camera steps before its render, and stars come into view',
                       seen['pending'] > 0 and seen['came'] > 0, seen)
                record(f'{mode}: {name}: at every step, every star in view has its circle at that scale', not seen['stale'], seen)
            start_at = page.evaluate(LEAVE)
            page.mouse.move(*start_at)
            page.mouse.down()
            for left in (8, 308):
                page.mouse.move(start_at[0] - left, start_at[1])
                page.wait_for_timeout(60)
            page.mouse.up()
            let_go = page.evaluate(LET_GO)
            record(f'{mode}: a drag past the map\'s edge brings in a star beyond the cull kept from it', let_go['released'] and let_go['beyond'] and 0 < let_go['x'] < let_go['width'], let_go)
            record(f'{mode}: at the release, every star in view has its circle at the scale', let_go['seen'] > 0 and not let_go['stale'], let_go)
            # A chart box under 160 px one way shows the map fitted into it, centred, with margins beyond the view: a zoom
            # from far in to far out writes the circle (the pointer's target) of every star seen there at the new scale,
            # as an unculled write would, also beyond the view's cull (15% of it).
            fitted = page.evaluate(FIT_ZOOM)
            record(f'{mode}: a box under 160 px one way fits the view with margins, and stars show in them',
                   fitted['box'][1] < 160 and fitted['fitX'] > 50 and fitted['inMargins'] > 0, fitted)
            record(f'{mode}: after a zoom out, every star seen in the fitted box has its circle at the new scale',
                   fitted['seen'] > 0 and not fitted['stale'], fitted)
            record(f'{mode}: no page errors', not errors, errors)
            page.close()
    finally:
        browser.close()
        server.shutdown()
print(json.dumps({'passed': len(checks), 'checks': checks, 'timings': timings}, indent=2))
