#!/usr/bin/env python3
"""Compare real catalogue buttons/counts in two built Atlas pages on identical data, optionally time input events.

python3 atlas/tests/compare_search.py BASE/atlas/index.html HEAD/atlas/index.html [--benchmark]
For an app.js-only change, pass atlas/src/app.js as HEAD to reuse the exact same built snapshot.
Requires a Chromium executable. Both local builds must have their atlas-data/ parts or embed them in the page.
The probe is inserted only in temporary offline copies. See atlas/README.md for the equivalence-site build.
"""
import argparse
import hashlib
import html
import json
import math
import re
import statistics
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent


def prepare(page, target, app=None):
    text = page.read_text(encoding='utf-8')
    if app is not None:
        export = text.index('window.TauExplorer=')
        start, end = text.rindex('<script>', 0, export) + len('<script>'), text.index('</script>', export)
        text = text[:start] + re.sub(r'</script', r'<\\/script', app.read_text(), flags=re.I) + text[end:]
    core = re.search(r'<script id="atlas-data" type="application/json">(.*?)</script>', text, re.S)
    manifest = json.loads(core[1])['lazy']
    digest = hashlib.sha256(core[1].encode())
    # Use the Atlas's inline part format so the test controls exactly when each part arrives.
    tags = []
    embedded = dict(re.findall(r'<script type="application/json" data-atlas-part="([^"]+)">(.*?)</script>',
                               text[:core.start()], re.S))
    for name, (file, size) in sorted(manifest['parts'].items()):
        if name in embedded:
            digest.update(embedded[name].encode())
            continue
        raw = (page.parent / manifest['folder'] / file).read_bytes()
        prefix = f'TauAtlasPart({json.dumps(name)},'
        part = raw.decode().removeprefix(prefix).removesuffix(');\n')
        if len(raw) != size or not raw.startswith(prefix.encode()):
            raise ValueError(f'Invalid lazy part {file}')
        payload = json.loads(part).replace('<', r'\u003c')
        tags.append(f'<script type="application/json" data-atlas-part="{name}">{payload}</script>')
        digest.update(payload.encode())
    text = text[:core.start()] + ''.join(tags) + text[core.start():]
    start = text.index('const lazy=TauLazy.create(DATA);')
    end = text.index('\n})();', text.index('window.TauExplorer=', start))
    probe = (HERE / 'search_probe.js').read_text()
    # A small output document lets --dump-dom exit after the synchronous probe without returning the whole Atlas.
    finish = """
let result;
try { result={value:searchProbe(new URLSearchParams(location.search))}; }
catch(error) { result={error:error.stack}; }
document.documentElement.innerHTML='<body><pre></pre></body>';
document.querySelector('pre').textContent=JSON.stringify(result);
"""
    fixture = "if(new URLSearchParams(location.search).has('ties'))addSearchTieFixture(DATA);\n"
    target.write_text(text[:start] + fixture + text[start:end] + '\n' + probe + finish + text[end:], encoding='utf-8')
    return digest.hexdigest()


def run(browser, page, profile, **options):
    command = [browser, '--headless', '--disable-gpu', '--disable-dev-shm-usage', '--disable-background-networking',
               '--host-resolver-rules=MAP * ~NOTFOUND', '--window-size=1500,950', '--enable-precise-memory-info',
               '--js-flags=--expose-gc', f'--user-data-dir={profile}', '--dump-dom', page.as_uri()+'?'+urlencode(options)]
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(f'{browser} exited with {proc.returncode}: {proc.stderr[-2000:]}')
    return decode(proc.stdout)


def decode(output):
    result = json.loads(html.unescape(re.search(r'<pre>(.*?)</pre>', output, re.S)[1]))
    if 'error' in result:
        raise AssertionError(result['error'])
    return result['value']


def equivalent(base, head):
    if base.keys() != head.keys():
        raise AssertionError('Different search cases')
    for key, expected in base.items():
        if expected != head[key]:
            raise AssertionError(f'{key}\nbase {expected}\nhead {head[key]}')


def stats(samples):
    values = sorted(samples)
    return [round(statistics.median(values), 2), round(values[math.ceil(.95*len(values))-1], 2)]


def summary(warm, cold):
    return {group: {q: [stats(column) for column in zip(*rows)] for q, rows in warm[group].items()}
            for group in ['isolated', 'typing']} | {
        'sequence': stats(warm['sequence']),
        'cold': {q: [stats(column) for column in zip(*(row['cold'] for row in rows))] for q, rows in cold.items()},
        'heapBytes': {q: [stats(column) for column in zip(*(row['heap'] for row in rows))] for q, rows in cold.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('head', type=Path)
    parser.add_argument('--benchmark', action='store_true')
    parser.add_argument('--browser', default='chromium')
    parser.add_argument('--runs', type=int, default=20)
    parser.add_argument('--cold-runs', type=int, default=10)
    args = parser.parse_args()
    if min(args.runs, args.cold_runs) < 1:
        parser.error('run counts must be positive')
    with tempfile.TemporaryDirectory(prefix='atlas-search-') as tmp:
        root = Path(tmp)
        pages = [root / 'base.html', root / 'head.html']
        hashes = [prepare(args.base, pages[0])]
        if args.head.suffix == '.js':
            hashes.append(prepare(args.base, pages[1], args.head))
        else:
            hashes.append(prepare(args.head, pages[1]))
        if hashes[0] != hashes[1]:
            raise ValueError('Builds must contain identical data and lazy parts')
        def measure(page, **options):
            return run(args.browser, page, root / (page.stem+'-profile'), **options)
        print('Data SHA-256', hashes[0], flush=True)
        for mode in ['check', 'ties']:
            base, head = [measure(p, **{mode: 1}) for p in pages]
            equivalent(base, head)
            print(f'{mode}: {len(base)} equal ordered catalogue snapshots', flush=True)
        if args.benchmark:
            warm = [measure(p, runs=args.runs) for p in pages]
            cold = [{}, {}]
            for i in range(args.cold_runs):
                for q in ['t', 'to', 'top', 'topo', 'topology']:
                    for side in [i%2, 1-i%2]:
                        cold[side].setdefault(q, []).append(measure(pages[side], cold=q))
            print('Input, search and DOM/other each give [median, nearest-rank p95] in ms.')
            print(json.dumps({p.stem: summary(w, c) for p, w, c in zip(pages, warm, cold)}, indent=2))
            counters = measure(pages[1], counter=1, runs=args.runs)
            print('Each counter row gives the split and production timings in ms.')
            print(json.dumps({q: [stats(t) for t in row['times']] for q, row in counters.items()}, indent=2))


if __name__ == '__main__':
    main()
