#!/usr/bin/env python3
"""Browser checks for the GL renderer, chosen with #renderer=gl:

- the canvas on whole device pixels at pixel ratios 1, 1.25, 1.5, 1.75 and 2 and after a resize to an odd size: its box
  in device pixels is whole and its drawing buffer's size, and a pattern of one-device-pixel lines drawn into the
  buffer comes out of the browser's screenshot unblurred (control: the alignment switched off blurs it at 1.25, 1.5
  and 1.75);
- a camera travel stopped before its first step leaves no input held off.

Usage: validate_gl_browser.py [PAGE_URL] [--shots DIR] [--only PART] [--no-stop] [--gpu [--chrome PATH]]   (default
page: index.html beside atlas/, as the other suites). --shots DIR keeps each camera's svg, gl and diff images there (PNG).
--only runs one part: pixels. --no-stop reports every failed check and goes on (for measuring).
--fixed-settle: every settle a fixed wait, as before the quiet settles (for comparing).
--gpu draws both pages
on the machine's GPU (ANGLE over its GL driver) instead of SwiftShader, in the Chrome at --chrome PATH (or $GL_CHROME;
else Playwright's own); the thresholds are those measured in software, so this is for looking, not for passing.
Needs a WebGL2 context: headless Chromium gives one through SwiftShader (--enable-unsafe-swiftshader)."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from io import BytesIO
from playwright.sync_api import sync_playwright, Page

# ----- timing (always on, cheap) -----------------------------------------------------------------------------------------
# Where the suite's time goes, per part and per check: page loads (open_page whole: the context, goto, the app and
# its lazy data, the first settle), waits (fixed timeouts,
# settle), screenshots, evaluate (page scripts, frames waited for in them), comparison (numpy) and the rest. Each moment
# counts once, for the innermost of these it is in. Printed at the end ("timing") and kept in numbers['timing'].
import time as _time
# The parts of links, the link card and open pull requests' stars (run_gl_parts.py PARTS_LINKS): their GL pages keep
# the links.
LINK_PARTS = ('linkmeasure', 'links', 'picking-links', 'card', 'stops-links', 'liveclock', 'fboidentity', 'live', 'livetiming', 'picking-live')
PROFILE = {'stack': [], 'part': 'start', 'parts': {}, 'checks': [], 'since': {}, 'last': None}


def _charge(kind, seconds):
    for bucket in (PROFILE['parts'].setdefault(PROFILE['part'], {}), PROFILE['since']):
        bucket[kind] = bucket.get(kind, 0.) + seconds


def timed(kind):
    def wrap(fn):
        def inner(*a, **k):
            now = _time.perf_counter(); stack = PROFILE['stack']
            if any(entry[0] == 'load' for entry in stack):  # a page load takes everything inside it
                return fn(*a, **k)
            if stack:
                _charge(stack[-1][0], now - stack[-1][1])
            stack.append([kind, now])
            try:
                return fn(*a, **k)
            finally:
                end = _time.perf_counter(); _charge(kind, end - stack.pop()[1])
                if end - now > 2 and kind in ('evaluate', 'wait'):  # the slow calls, with what they ran and where
                    where = a[0].url.split('#')[-1][:40] if a and hasattr(a[0], 'url') else ''
                    PROFILE.setdefault('slow calls', []).append({'part': PROFILE['part'], 'kind': kind, 's': round(end - now, 2), 'page': where,
                                                                 'what': str(a[1] if len(a) > 1 else '')[:100]})
                if stack:
                    stack[-1][1] = end
        return inner
    return wrap


for _name, _kind in (('goto', 'load'), ('wait_for_function', 'load'), ('wait_for_timeout', 'wait'), ('screenshot', 'shot'), ('evaluate', 'evaluate')):
    setattr(Page, _name, timed(_kind)(getattr(Page, _name)))


def profile_mark(part=None):
    """Closes the time since the last mark (a check or a part's start), charging what no kind took to 'other'."""
    now = _time.perf_counter()
    if PROFILE['last'] is not None:
        spent = now - PROFILE['last']
        rest = spent - sum(PROFILE['since'].values())
        if rest > 0:
            _charge('other', rest)
        PROFILE['done'] = spent
    PROFILE['last'] = now
    if part:
        PROFILE['part'] = part; PROFILE['since'] = {}


def profile_summary():
    parts = {name: {**{k: round(v, 1) for k, v in kinds.items()}, 'wall': round(sum(kinds.values()), 1)} for name, kinds in PROFILE['parts'].items()}
    slow = sorted(PROFILE['checks'], key=lambda c: -c['s'])[:25]
    calls = sorted(PROFILE.get('slow calls', []), key=lambda c: -c['s'])
    return {'parts': parts, 'slowest checks': slow, 'checks timed': len(PROFILE['checks']), 'slow calls (over 2 s)': len(calls),
            'slow calls, seconds': round(sum(c['s'] for c in calls), 1), 'slowest calls': calls[:40]}

REPO = Path(__file__).resolve().parents[1]
args = sys.argv[1:]
shots = Path(args[args.index('--shots') + 1]) if '--shots' in args else None
only = args[args.index('--only') + 1] if '--only' in args else None
no_stop = '--no-stop' in args
FIXED_SETTLE = '--fixed-settle' in args  # every settle a fixed wait, as before the quiet settles (for comparing)
positional = [a for i, a in enumerate(args) if not a.startswith('--') and (i == 0 or args[i - 1] not in ('--shots', '--only', '--chrome', '--svg-refs', '--svg-refs-check'))]




gpu = '--gpu' in args
chrome = args[args.index('--chrome') + 1] if '--chrome' in args else __import__('os').environ.get('GL_CHROME')
url = (positional[0] if positional else (REPO / 'index.html').as_uri()).split('#')[0]
checks, errors, numbers, failed = [], [], {}, []
outcomes = []  # (check, passed) in order: the stale check of the recorded SVG references compares them
LAUNCH = ['--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--ignore-gpu-blocklist']
if gpu:
    LAUNCH = ['--use-gl=angle', '--use-angle=gl-egl', '--ignore-gpu-blocklist', '--enable-gpu']


HIDE_CONTROLS = """.graph-tools, .graph-hint, .atlas-progress, #graph-empty { display: none !important; }"""


def record(name, ok, detail=None):
    checks.append(name)
    outcomes.append((name, bool(ok)))
    profile_mark()
    PROFILE['checks'].append({'part': PROFILE['part'], 'check': name[:90], 's': round(PROFILE.get('done', 0.), 2), **{k: round(v, 2) for k, v in PROFILE['since'].items() if v >= .01}})
    PROFILE['since'] = {}
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok or detail is None else ': ' + json.dumps(detail, default=str)[:2000]), flush=True)
    if not ok and no_stop:
        failed.append(name)
    elif not ok:
        print(json.dumps({'failedCheck': name, 'detail': detail, 'checks': checks, 'pageErrors': errors}, indent=2, default=str))
        raise AssertionError(name)


# A settle that ends when the page is at rest rather than after a fixed time: no
# frame asked for, no labels or release due, no idle, focus, stops or disk timer, the camera not travelling, the fonts
# loaded, for two frames in a row (those are the two frames the fixed settle ended with). At most ms, then two
# frames (as the fixed wait). Used where the step before is synchronous (a camera set, a style tag, a test switch,
# a render): the pictures are those of the same state as after the fixed wait.
SETTLE_QUIET = """ms => new Promise(done => { const t0 = performance.now(); let calm = 0; const check = () => {
  const p = window.TauExplorer && TauExplorer.graph, gs = p ? [p, p.printTwin && p.printTwin.graph].filter(Boolean) : [];
  const quiet = document.fonts.status === 'loaded' && gs.every(g => !g.labelsDue && !g.renderScheduled && !g.idleTimer && !g.releaseDue && !g.busy && !g.diskAnimating && !g.focusTimer && !g.stopsTimer);
  calm = quiet ? calm + 1 : 0;
  if (calm >= 2) return done(true);  // two calm frames already passed
  if (performance.now() - t0 > ms) return requestAnimationFrame(() => requestAnimationFrame(() => done(false)));
  requestAnimationFrame(check); }; requestAnimationFrame(check); })"""


def settle(page, ms=400, quiet=False):
    """ms of waiting, then two frames; quiet: until the page is at rest (SETTLE_QUIET), at most ms, then two frames."""
    if quiet and not FIXED_SETTLE:
        page.evaluate(SETTLE_QUIET, ms)
        return
    page.wait_for_timeout(ms)
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")


# The page's GL graph made with live names and the feel options off (graph-gl.js reads window.TauGLLiveNames and
# FEEL_OFF's switches in its constructor): GL follows the SVG renderer's rules.
FEEL_OFF = 'window.TauGLEasedWheel = false; window.TauGLTimedTravel = false; window.TauGLQuickFocus = false; window.TauGLSpeckSpread = false; window.TauGLIdleNames = false; window.TauGLDiskNameFade = false; window.TauGLTapReveal = false; window.TauGLDragNoHover = false;'
OPTIONS_OFF = 'window.TauGLLiveNames = false; ' + FEEL_OFF


@timed('load')
def open_page(browser, renderer, record_errors=True, init=None, **context):
    return _open_page(browser, renderer, record_errors, init, errors.append, None, **context)


def _open_page(browser, renderer, record_errors, init, on_error, on_request, **context):
    ctx = browser.new_context(**context)
    # GL as the SVG renderer: its own options off. Not part of a tape's key (svg_tape.py): an SVG page reads nothing of them.
    ctx.add_init_script(OPTIONS_OFF)
    if init:
        ctx.add_init_script(init)
    page = ctx.new_page()
    if on_request:
        page.on('request', lambda request: on_request(request.url))
    if record_errors:
        page.on('pageerror', lambda error: on_error('pageerror: ' + str(error)))
        # Resource loads the offline page cannot make (the site bar's files, the network) fail on either renderer.
        page.on('console', lambda m: on_error('console: ' + m.text) if m.type == 'error' and 'Failed to load resource' not in m.text else None)
    if url.startswith('file:'):
        page.route('http://**/*', lambda route: route.abort())
        page.route('https://**/*', lambda route: route.abort())
    # Under load (8 browsers starting together) a load took over 30 s (parts were rerun for a goto timeout).
    page.goto(url + ('#renderer=' + renderer if renderer else ''), wait_until='load', timeout=120000)
    page.wait_for_function('!!window.TauExplorer', timeout=60000)
    page.evaluate('() => TauExplorer.lazy.all()')
    # The parts that compare other layers than the names run with the SVG's names hidden (HIDE_SVG):
    # there GL draws none either (graph-gl.js, testNames). The names' own parts set it as they need.
    if renderer == 'gl' and PROFILE['part'] not in ('names', 'names-place', 'names-more', 'names-atlas', 'namestiming', 'namepix', 'picking', 'picking-links', 'disk-pointer'):
        page.evaluate("() => { const g = TauExplorer.graph; if (g && g.render) { g.testNames = false; g.scheduleRender(); } }")
    # The parts other than the links' compare GL with SVG pages that draw no links (NO_LINKS, or the link layer hidden):
    # GL draws and picks none there either (testLinks.none). The links' own parts (PARTS_LINKS) have them.
    if renderer == 'gl' and PROFILE['part'] not in LINK_PARTS:
        page.evaluate("() => { const g = TauExplorer.graph; if (g && g.render) { g.testLinks = { none: true }; g.scheduleRender(); } }")
    settle(page, 800, quiet=True)
    return ctx, page


def drawing(page):
    return page.evaluate("() => TauExplorer.renderer.drawing")


# ----- the canvas on whole device pixels ------------------------------------------------------------------------------------
# The canvas's box on the page and its drawing buffer: device pixels of its edges, of the box's, and the browser's count.
PLACEMENT = """() => { const g = TauExplorer.graph, r = devicePixelRatio, c = g.canvas.getBoundingClientRect(), b = g.container.getBoundingClientRect();
  return { ratio: r, canvas: [c.left * r, c.top * r, c.width * r, c.height * r], box: [b.left * r, b.top * r, b.width * r, b.height * r],
    buffer: [g.canvas.width, g.canvas.height], counted: g.counted ? g.counted.size : null, aligned: g.alignCanvas }; }"""
# One-device-pixel white lines two apart drawn into the buffer over the map's background, after every frame: rows at
# buffer rows 100-139 (columns 100-179), columns at buffer columns 220-259 (rows 100-179).
PATTERN = """() => { const g = TauExplorer.graph; if (!g.__pattern) { g.__pattern = true; const render = g.render;
  g.render = function () { render.call(this); const gl = this.gl, H = gl.drawingBufferHeight; if (!(H > 200)) return;
    gl.clearColor(11 / 255, 16 / 255, 22 / 255, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.SCISSOR_TEST); gl.clearColor(1, 1, 1, 1);
    for (let i = 0; i < 40; i += 2) { gl.scissor(100, H - (100 + i) - 1, 80, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.scissor(220 + i, H - 180, 1, 80); gl.clear(gl.COLOR_BUFFER_BIT); }
    gl.disable(gl.SCISSOR_TEST); }; }
  g.render(); }"""


def whole(values):
    return all(abs(v - round(v)) <= .01 for v in values)


def pattern_contrast(page):
    """The pattern as the browser shows it: the mean grey of its white and its dark rows, and of its columns, read from a
    screenshot in device pixels where the canvas's box puts the buffer's pixels."""
    page.evaluate(PATTERN); settle(page, 300)
    at = page.evaluate(PLACEMENT)
    image = np.asarray(Image.open(BytesIO(page.screenshot())).convert('RGB')).astype(float).mean(axis=2)
    x0, y0 = int(round(at['canvas'][0])), int(round(at['canvas'][1]))
    rows = image[y0 + 102:y0 + 138, x0 + 110:x0 + 170].mean(axis=1)
    cols = image[y0 + 110:y0 + 170, x0 + 222:x0 + 258].mean(axis=0)
    split = lambda a: [round(float(a[0::2].mean()), 1), round(float(a[1::2].mean()), 1)]
    return {'rows': split(rows), 'columns': split(cols), 'placement': at}


def sharp(result):
    return all(white >= 240 and dark <= 30 for white, dark in (result['rows'], result['columns']))


def step(ratio):
    """The step between device pixels that are 64ths of a CSS pixel (graph-gl.js, sizeCanvas)."""
    return next((n for n in range(1, 17) if abs(n / ratio * 64 - round(n / ratio * 64)) <= 1e-6), 1)


def placed(at):
    """The canvas's box on whole device pixels, its size the buffer's, covering the chart's box and past it by less than
    a step on each side."""
    c, b, s = at['canvas'], at['box'], step(at['ratio'])
    over = (b[0] - c[0], b[1] - c[1], c[0] + c[2] - b[0] - b[2], c[1] + c[3] - b[1] - b[3])
    return whole(c) and abs(c[2] - at['buffer'][0]) <= .01 and abs(c[3] - at['buffer'][1]) <= .01 and all(-.01 <= d < s for d in over)



# The published page's site bar (49 px) above the chart: its box then starts at 137 CSS px, a fraction of a device pixel
# at 1.25, 1.5 and 1.75.
SITE_BAR = 'body { padding-top: 49px !important; box-sizing: border-box; }'


# A travel stopped in the turn it was started in, before its first step (by a restored state; by another travel; by the
# zoom button), at the fixed time and at the timed one (timedTravel): the camera asked for last, and no input held off.
# (The button zooms from where the travel's first step left the camera, whose path dips a little in scale.)
TRAVEL_STOPPED = """async timed => { const g = TauExplorer.graph, wait = ms => new Promise(done => setTimeout(done, ms)), out = {}, was = g.timedTravel;
  const { x, y, k } = g.transform, saved = g.captureState(), to = (dx, dy, s) => d3.zoomIdentity.translate(x + dx, y + dy).scale(k * s), off = t => Math.max(Math.abs(g.transform.x - t.x), Math.abs(g.transform.y - t.y), Math.abs(g.transform.k / t.k - 1));
  g.timedTravel = timed;
  try {
    g.travel(to(-200, -90, 1.5), true); out.started = g.busy; g.restoreState(saved); out.restored = [g.busy, off({ x, y, k })];
    await wait(1200); out.restoredLater = [g.busy, off({ x, y, k })];
    g.travel(to(-200, 0, 1), true); g.travel(to(-40, 0, 1), true); out.replaced = g.busy;
    await wait(1200); out.replacedLater = [g.busy, off(to(-40, 0, 1))];
    g.restoreState(saved); g.travel(to(-200, 0, 1), true); g.zoomIn();
    await wait(1200); out.zoomed = [g.busy, g.transform.k / k];
  } finally { g.timedTravel = was; g.restoreState(saved); }
  return out; }"""


def travel_stopped(page):
    for timed_travel in (False, True):
        out = page.evaluate(TRAVEL_STOPPED, timed_travel)
        record('A %s travel stopped before its first step: the camera asked for last, and the map takes input again' % ('timed' if timed_travel else '240 ms'),
               out['started'] and all(not out[at][0] and out[at][1] < 1e-6 for at in ('restored', 'restoredLater', 'replacedLater')) and out['replaced']
               and not out['zoomed'][0] and abs(out['zoomed'][1] - 2.4) < .01, out)


# A closed and a merged pull request's stars, faded out on the GL page's clock, handed to the SVG renderer: its hidden twin
# (export, print) and the one that takes over when the context is lost. Both must show them faded, as they were, their hits
# out of the pointer's way, and the open one as it was. The page's own look for pull requests (live.js) is left out: it
# would replace these.
NO_LOOK = "Object.defineProperty(window, 'TauLive', { get: () => undefined, set() {} })"
LIVE_GIVE = """states => { const g = TauExplorer.graph, id = g.universe.constellations.find(c => c.starIds.length).id;
  g.setLive(states.map((state, i) => ({ key: (9900 + i) + '@' + id, roadmapId: id, number: 9900 + i, title: 'Handed over ' + i, url: 'https://example.invalid/', user: 'checker', state, fresh: false }))); }"""
LIVE_SEEN = """g => [...g.layers.live.node().children].map(star => { const d = star.__data__, hit = [...g.layers.liveHit.node().children].find(h => h.__data__.key === d.key);
  return { number: d.number, state: star.__state, faded: g.liveFaded(star), hit: !!hit && getComputedStyle(hit).display !== 'none', age: g.now() - star.__since }; })"""


def live_handed_over(browser):
    ctx, page = open_page(browser, 'gl', init=NO_LOOK, viewport={'width': 1440, 'height': 900})
    page.evaluate(LIVE_GIVE, ['open', 'open', 'open']); settle(page, 300)
    page.evaluate(LIVE_GIVE, ['closed', 'merged', 'open'])
    settle(page, 8600)  # a closed star's fade ends after 4 s, a merged one's after 8
    good = lambda seen: [[s['number'], s['faded'], s['hit']] for s in seen] == [[9900, True, False], [9901, True, False], [9902, False, True]] and all(s['age'] >= 8000 for s in seen)
    twin = page.evaluate("() => { const twin = TauExplorer.graph.svgTwin(); try { return (" + LIVE_SEEN + ")(twin.graph); } finally { twin.destroy(); } }")
    record('Export and print: stars faded out on the GL page stay faded on the SVG twin, their hits hidden', good(twin), twin)
    page.evaluate("() => TauExplorer.graph.gl.getExtension('WEBGL_lose_context').loseContext()")
    page.wait_for_function("() => TauExplorer.renderer.drawing === 'svg'", timeout=30000)
    settle(page, 300)
    after = page.evaluate("() => (" + LIVE_SEEN + ")(TauExplorer.graph)")
    record('The SVG renderer taking over: the same', good(after), after)
    ctx.close()


def pixels(browser):
    for ratio, viewport in ((1, {'width': 1440, 'height': 900}), (1.25, {'width': 1440, 'height': 900}), (1.5, {'width': 1440, 'height': 900}),
                            (1.75, {'width': 1301, 'height': 847}), (2, {'width': 1440, 'height': 900})):
        ctx, page = open_page(browser, 'gl', viewport=viewport, device_scale_factor=ratio)
        page.add_style_tag(content=HIDE_CONTROLS + SITE_BAR); settle(page, 300)
        result = pattern_contrast(page)
        name = 'pixel ratio %g, %dx%d' % (ratio, viewport['width'], viewport['height'])
        numbers['pattern ' + name] = result
        print('pattern', name, json.dumps(result), flush=True)
        record('Canvas at %s: its box is on whole device pixels, the buffer\'s size, covering the chart\'s' % name, placed(result['placement']), result['placement'])
        record('Canvas at %s: one-device-pixel lines come out unblurred (white >= 240, dark <= 30)' % name, sharp(result), result)
        # The canvas filling the box as before (alignment off): resampled where the box is off whole device pixels. At
        # 1.25 this is the control, which must blur.
        page.evaluate("() => { const g = TauExplorer.graph; g.alignCanvas = false; g.resize(); }"); settle(page, 300)
        off = pattern_contrast(page)
        numbers['pattern ' + name + ', alignment off'] = off
        print('pattern', name, 'alignment off', json.dumps(off), flush=True)
        page.evaluate("() => { const g = TauExplorer.graph; g.alignCanvas = true; g.resize(); }"); settle(page, 300)
        if ratio in (1.25, 1.5, 1.75):
            record('Control: at pixel ratio %g with the alignment off the lines blur' % ratio, not sharp(off), off)
        if ratio == 1.25:
            # After a resize to an odd size, and back.
            for size in ({'width': 1367, 'height': 771}, viewport):
                page.set_viewport_size(size); settle(page, 600)
                again = pattern_contrast(page)
                label = 'pixel ratio 1.25 resized to %dx%d' % (size['width'], size['height'])
                numbers['pattern ' + label] = again
                print('pattern', label, json.dumps(again), flush=True)
                record('Canvas at %s: on whole device pixels and unblurred' % label, placed(again['placement']) and sharp(again), again)
        if ratio == 1: travel_stopped(page)
        ctx.close()


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=LAUNCH, **({'executable_path': chrome} if gpu and chrome else {}))
    probe = browser.new_page()
    info = probe.evaluate("() => { const gl = document.createElement('canvas').getContext('webgl2'); const d = gl && gl.getExtension('WEBGL_debug_renderer_info'); return gl ? (d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)) : null; }")
    probe.close()
    numbers['context'] = info
    record('A WebGL2 context is available', bool(info), info)
    PARTS_RUN = (('pixels', pixels), ('livehandover', live_handed_over))
    if only is not None and only not in dict(PARTS_RUN):
        sys.exit('validate_gl_browser.py: --only %s: no such part (parts: %s)' % (only, ', '.join(dict(PARTS_RUN))))
    for part, run in PARTS_RUN:
        if only == part or only is None:
            profile_mark(part)
            run(browser)
    profile_mark('end')
    browser.close()
record('No page errors', not errors, errors)
numbers['timing'] = profile_summary()
print('timing', json.dumps(numbers['timing']), flush=True)
print(json.dumps({'checks': len(checks), 'numbers': numbers, 'failed': failed, 'passed': not failed}, indent=2, default=str))
sys.exit(1 if failed else 0)
