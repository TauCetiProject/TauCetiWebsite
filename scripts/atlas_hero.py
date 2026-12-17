#!/usr/bin/env python3
"""Make the home page's Atlas picture (static/img/atlas-mathlib.webp) from a built site.

The picture is the Atlas with the Mathlib disk open: the sun at the disk's centre, the roadmaps ringing it, no names,
no controls and no page background, so that it fades into the home page (static/style.css, .hero-atlas). The site's
build (.github/workflows/pages.yml) makes it once a day from the Atlas it has just built and puts it in the deployed
site in place of the committed picture; the repository's copy is only the fallback and is not updated.

The script serves SITE (the built site: index.html at its root, the Atlas at atlas/) on a local port, opens the Atlas in
headless Chromium with reduced motion (the disk then opens at once and the open pull requests' stars stand still),
opens the disk, frames it, hides everything but the map with a stylesheet of its own, waits until two screenshots in a
row are the same, and writes OUT as a WebP with transparency. It reads the page only through what the page offers
(TauExplorer.graph, as the Atlas's browser tests do), and changes nothing in the site. OUT is written only when the
picture passes a few checks (its size, a see-through corner, enough of the map drawn); otherwise the script exits
non-zero and leaves OUT as it was.

Run it locally, after building the site (README.md) with the Atlas in it:

  python3 -m pip install playwright pillow && python3 -m playwright install chromium
  python3 scripts/atlas_hero.py _site static/img/atlas-mathlib.webp

The framing is set by the constants below, in pixels of the picture: CENTRE is where the sun goes, DISK_RADIUS is the
radius of the Mathlib disk's rim. Make them larger or smaller to zoom, move CENTRE to slide the map; WIDTH and HEIGHT
are the picture's size, which src/pages/index.html also states. --png writes the screenshot as well, to look at.
"""
import argparse
import functools
import io
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WIDTH, HEIGHT = 1120, 840
CENTRE = (475, 420)
DISK_RADIUS = 305
# The WebP's quality for the colour and for the transparency: about the committed picture's size (380 KB). The
# transparency's quality of 80 moves no pixel's alpha by more than 2 levels in 255.
QUALITY, ALPHA_QUALITY = 75, 80

# Everything but the map is hidden, and the map has no background of its own: the site's bar, the page's header,
# catalogue, context bar, controls, legend, panel and messages, every name on the map, and the guides drawn over it
# (the lines between the sectors, on the map and on the disk, and the distance rings), which the first, hand-made
# picture did not have either.
STYLE = """
html, body, .app-layout, .main-panel, .graph-shell, #graph, #graph svg { background: transparent !important; }
.site-nav, .app-header, .sidebar, .context-bar, .graph-tools, .graph-hint, .atlas-progress, .graph-footer, #inspector,
#toast, #graph-empty, dialog, .tau-label, .tau-sector-rule, .tau-disk-rule, .tau-distance-ring, .tau-ring-label
{ display: none !important; }
.app-layout, .main-panel, .graph-shell { position: fixed !important; inset: 0 !important; margin: 0 !important;
  padding: 0 !important; border: 0 !important; width: 100vw !important; height: 100vh !important; }
#graph { width: 100vw !important; height: 100vh !important; }
"""

# The disk opened at once, and the camera put where the sun is at CENTRE and the disk's rim DISK_RADIUS from it.
FRAME = """([cx, cy, radius]) => { const g = TauExplorer.graph, u = g.universe;
  if (!u || !u.disk) throw new Error('the map has no Mathlib disk');
  g.setDisk('open', false);
  const k = radius / u.disk.outer;
  g.travel(d3.zoomIdentity.translate(cx - u.core.x * k, cy - u.core.y * k).scale(k), false);
  return { k, diskState: g.diskState }; }"""

# The disk has opened and no animation is running (with reduced motion there should be none).
AT_REST = """() => { const g = TauExplorer.graph;
  return g.diskState === 'open' && !g.diskAnimating && document.getAnimations().every(a => a.playState !== 'running'); }"""


# The page has read its first list of open pull requests (src/live.js), or shows none at all.
LIVE_READ = """() => { const count = document.querySelector('#live-status b');
  return !TauExplorer.data.live || !count || count.textContent !== '\u2026'; }"""
LIVE_COUNT = "() => { const b = document.querySelector('#live-status b'); return b ? b.textContent : 'none'; }"
LIVE_WAIT = 30


def serve(root):
    """A quiet local server for ROOT on a free port, in a thread; returns it (its port in server_address[1])."""
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def check(image):
    """The reasons IMAGE (RGBA, from Pillow) is not a usable picture; empty when it is."""
    problems = []
    if image.size != (WIDTH, HEIGHT):
        problems.append(f'it is {image.size[0]}x{image.size[1]}, not {WIDTH}x{HEIGHT}')
    if image.mode != 'RGBA':
        problems.append(f'it has no transparency (mode {image.mode})')
        return problems
    alpha = image.getchannel('A')
    corners = [alpha.getpixel((x, y)) for x in (0, image.size[0] - 1) for y in (0, image.size[1] - 1)]
    if min(corners) > 32:
        problems.append(f'no corner is see-through (alpha {corners}): the page background was drawn')
    histogram = alpha.histogram()
    solid = sum(histogram[128:]) / (image.size[0] * image.size[1])
    if solid < .005:
        problems.append(f'only {solid:.2%} of it is drawn solidly: the map did not draw')
    return problems


def shoot(site, timeout):
    """The screenshot of the framed map, as PNG bytes."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright
    server = serve(site)
    errors = []
    try:
        with sync_playwright() as p:
            # No GPU, as on GitHub's runners: the same picture wherever it is made.
            browser = p.chromium.launch(args=['--disable-gpu'])
            try:
                context = browser.new_context(viewport={'width': WIDTH, 'height': HEIGHT}, device_scale_factor=1,
                                              reduced_motion='reduce', color_scheme='dark')
                page = context.new_page()
                page.set_default_timeout(timeout * 1000)
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_address[1]}/atlas/#view=all')
                page.wait_for_function('window.TauExplorer && TauExplorer.graph && TauExplorer.graph.universe')
                page.add_style_tag(content=STYLE)
                # The open pull requests' stars, when the page shows them: their first list, or nothing after LIVE_WAIT.
                try:
                    page.wait_for_function(LIVE_READ, timeout=LIVE_WAIT * 1000)
                except PlaywrightTimeout:
                    print(f'note: no list of open pull requests after {LIVE_WAIT} s; the picture has none', file=sys.stderr)
                page.evaluate('document.fonts.ready')
                page.wait_for_timeout(500)
                page.evaluate(FRAME, [*CENTRE, DISK_RADIUS])
                page.wait_for_function(AT_REST)
                # At rest when two screenshots in a row, a second apart, are the same.
                deadline, last, rounds = time.monotonic() + timeout, None, 0
                while True:
                    rounds += 1
                    page.wait_for_timeout(1000)
                    shot = page.screenshot(omit_background=True, animations='disabled')
                    if shot == last:
                        break
                    if time.monotonic() > deadline:
                        raise RuntimeError(f'the map did not come to rest in {timeout} s')
                    last = shot
                if errors:
                    raise RuntimeError('the page reported errors: ' + '; '.join(errors))
                print(f'at rest after {rounds} screenshots; open pull requests drawn: {page.evaluate(LIVE_COUNT)}', file=sys.stderr)
                return shot
            finally:
                browser.close()
    finally:
        server.shutdown()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('site', type=Path, help='the built site, with the Atlas at atlas/')
    ap.add_argument('out', type=Path, help='the WebP to write')
    ap.add_argument('--png', type=Path, help='also write the screenshot here')
    ap.add_argument('--quality', type=int, default=QUALITY, help=f'WebP quality of the colour (default {QUALITY})')
    ap.add_argument('--timeout', type=int, default=90, help='seconds to wait for the page, and for it to come to rest')
    args = ap.parse_args()
    if not (args.site / 'atlas' / 'index.html').is_file():
        sys.exit(f'{args.site}/atlas/index.html not found: give the built site, with the Atlas in it')

    from PIL import Image
    started = time.monotonic()
    shot = shoot(args.site, args.timeout)
    if args.png:
        args.png.write_bytes(shot)
    image = Image.open(io.BytesIO(shot)).convert('RGBA')
    problems = check(image)
    if problems:
        sys.exit('the picture was not written: ' + '; '.join(problems))
    partial = args.out.with_name(args.out.name + '.partial')
    image.save(partial, 'WEBP', quality=args.quality, alpha_quality=ALPHA_QUALITY, method=6)
    os.replace(partial, args.out)
    print(f'{args.out}: {WIDTH}x{HEIGHT}, {args.out.stat().st_size / 1024:.0f} KB, in {time.monotonic() - started:.1f} s')


if __name__ == '__main__':
    main()
