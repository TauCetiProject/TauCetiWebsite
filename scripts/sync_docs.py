#!/usr/bin/env python3
"""Mirror the published facts bundle for reporters using the earlier custom-domain URL.

The HTML API reference stays on TauCeti's Pages site. Derive SOURCE_SHA from this
single bundle download so a concurrent upstream deployment cannot mix identities.
"""
import argparse
import gzip
import io
import json
from pathlib import Path
import re
import urllib.request

DOCS = 'https://taucetiproject.github.io/TauCeti/docs/'
PUBLISHED = 'https://taucetiproject.org/docs/'
FILES = ('facts.json.gz', 'SOURCE_SHA')
COMPRESSED_LIMIT = 256 * 1024 * 1024
EXPANDED_LIMIT = 2 * 1024 * 1024 * 1024


def fetch(base):
    request = urllib.request.Request(base + 'facts.json.gz', headers={'User-Agent': 'TauCetiWebsite/1.0'})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read(COMPRESSED_LIMIT + 1)
    if len(raw) > COMPRESSED_LIMIT:
        raise ValueError('Documentation facts exceed the compressed size limit')
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        expanded = stream.read(EXPANDED_LIMIT + 1)
    if len(expanded) > EXPANDED_LIMIT:
        raise ValueError('Documentation facts exceed the expanded size limit')
    bundle = json.loads(expanded)
    source = bundle.get('source_commit', '')
    if (bundle.get('schema_version') != 1 or not re.fullmatch('[0-9a-f]{40}', source)
            or not isinstance(bundle.get('modules'), dict) or not bundle['modules']):
        raise ValueError('Invalid documentation facts bundle')
    return raw, source


def retained(out):
    return all((out / name).is_file() for name in FILES)


def sync(out):
    try:
        raw, source = fetch(DOCS)
    except Exception as error:
        if retained(out):
            raise
        # The workflows' cache can be evicted, and the next deploy would drop the bundle the site serves now.
        raw, source = fetch(PUBLISHED)
        print(f'::warning::{error}; the bundle the site serves now is used again')
    out.mkdir(parents=True, exist_ok=True)
    for name, data in zip(FILES, (raw, (source + '\n').encode())):
        (out / (name + '.tmp')).write_bytes(data)
    # The marker goes first and comes back last, so an interrupted update does not count as retained.
    (out / 'SOURCE_SHA').unlink(missing_ok=True)
    for name in FILES:
        (out / (name + '.tmp')).replace(out / name)
    print(f'Mirrored documentation facts from {source} ({len(raw)} bytes)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    sync(parser.parse_args().out)
