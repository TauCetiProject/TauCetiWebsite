#!/usr/bin/env python3
"""Build the site in _site/: the front end (web/) and the data its pages read (scripts/site_data.py).

  python3 scripts/build_site.py --dataset DIR --source CHECKOUT [--store evidence] [--imports DIR]
                                [--out _site] [--budget-mb 800]

`--imports` is where `evidence-store fetch-imports` fetched the stores this one imports. The build
fails when the site is larger than its budget: GitHub Pages serves at most 1 GB.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_settings  # noqa: E402

# The store and the settings are the review data repository's: TAU_REVIEW_DATA, else a checkout beside
# the website's. So are the scripts the build shares with its intake (standard.py, the format of a
# standard review), after this directory's own.
DATA_REPO = Path(os.environ.get("TAU_REVIEW_DATA") or ROOT.parents[1] / "tauceti-review-data")
sys.path.append(str(DATA_REPO / "scripts"))
import site_data  # noqa: E402


class SiteTooLarge(RuntimeError):
    pass


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


#: The files the review data repository's build gzips (its scripts/build_site.py, PACKED), as paths under data/ (a
#: directory ends with `/`): meta.json lists them (`packed`), and web/data.js asks for each at `<path>.gz`.
PACKED = ("m/", "u/", "nodes/", "names/", "search.json", "titles.json")


def write_packed(path: Path, data) -> Path:
    """A file gzipped at `<path>.gz` (web/data.js unpacks it), as the review data repository's build writes it:
    GitHub Pages serves at most 1 GB. With the library's module files (data/m/) as plain JSON its site was 1145 MB
    (2026-11-24), and gzipped 622 MB; on 2026-12-07 it was over 950 MB again, and the node and name shards and
    search.json and titles.json are packed too (`PACKED`). This app reads that repository's published data/, so it
    asks for `<path>.gz` (and for `<path>` when that is not there), and this build writes the fixture the same way.
    Every other file stays plain JSON. The gzip carries no time, so the same data gives the same file."""
    path = path.with_name(path.name + ".gz")
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    return path


def build(dataset: Path, store: Path, out: Path, settings: dict, source: Path | None = None,
          imports: Path | None = None, web: Path = ROOT / "web", budget_mb: int = 800,
          cap: int = site_data.CAP) -> dict:
    started = time.time()
    site = site_data.Site(site_data.load(dataset, store, imports, source, settings), cap=cap)
    if out.exists():
        shutil.rmtree(out)
    if web.exists():
        shutil.copytree(web, out)
    data = out / "data"
    for k, rows in site.node_shards():
        write_packed(data / "nodes" / f"{k}.json", rows)
    for k, rows in site.name_shards().items():
        write_packed(data / "names" / f"{k}.json", rows)
    for k, reviews in site.standard_shards().items():
        write(data / "standard" / f"{k}.json", reviews)
    for mi in range(site.project_modules):
        write_packed(data / "m" / f"{mi}.json", site.module_file(mi))
    for mi in range(site.project_modules, len(site.modules)):
        write_packed(data / "u" / f"{mi}.json", site.outside_module_file(mi))
    write(data / "modules.json", site.modules)
    names, titles = site.search()
    write_packed(data / "search.json", names)
    write_packed(data / "titles.json", titles)
    write(data / "named.json", site.named_rows())
    write(data / "upstream.json", site.upstream())
    write(data / "activity.json", site.activity())
    write(data / "reviewed.json", site.reviewed_rows())
    counts = site.counts()
    write(data / "meta.json", {**site.meta(counts), "packed": list(PACKED)})
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    if size > budget_mb * 2 ** 20:
        raise SiteTooLarge(f"the site is {size / 2 ** 20:.0f} MB, over its budget of {budget_mb} MB")
    return {**counts, "megabytes": round(size / 2 ** 20, 1), "seconds": round(time.time() - started)}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="build_site.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset", required=True, type=Path)
    p.add_argument("--source", type=Path)
    p.add_argument("--store", type=Path, default=DATA_REPO / "evidence")
    p.add_argument("--settings", type=Path, default=DATA_REPO / "data" / "settings.json")
    p.add_argument("--imports", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "_site")
    p.add_argument("--budget-mb", type=int, default=800)
    a = p.parse_args(argv)
    try:
        result = build(a.dataset, a.store, a.out, load_settings(a.settings), a.source, a.imports, budget_mb=a.budget_mb)
    except SiteTooLarge as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
