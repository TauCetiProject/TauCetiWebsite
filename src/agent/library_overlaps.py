#!/usr/bin/env python3
"""Find declarations of a Lean library that may already exist in the libraries under it.

usage: library_overlaps.py LIBRARY UPSTREAM [UPSTREAM ...] --out candidates.md
                           [--cache vectors.sqlite] [--module PREFIX] [--threshold 0.85] [--limit N]

Each UPSTREAM is a downloaded data/<corpus>/<version> directory of the Hugging Face dataset
TauCetiProject/embeddings. LIBRARY is another one, or the .jsonl that scripts/extract_source.py of
https://github.com/TauCetiProject/embeddings writes, with the --cache that scripts/embed.py filled
for it. Needs numpy and pyarrow, and no API key.

The output lists candidates, not findings: a high cosine can be a different statement.
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import sqlite3
import sys

import numpy as np
import pyarrow.parquet as pq

DIMS = 1024
MODEL, TEMPLATE = "qwen/qwen3-embedding-8b", "src-v1"
COLUMNS = ["name", "kind", "module", "file", "start", "statement", "embedding"]


def embedded_text(d):
    """What scripts/embed.py embeds for a declaration (template src-v1)."""
    s = d["module"] + "\n"
    if d.get("doc"):
        s += d["doc"].strip() + "\n"
    if d.get("variables"):
        s += "variables " + d["variables"] + "\n"
    return (s + d["statement"])[:4000]


def shards(directory):
    """(rows, vectors) of each parquet file, without the per-module rows."""
    files = sorted(glob.glob(os.path.join(directory, "part-*.parquet")))
    if not files:
        sys.exit(f"{directory} has no part-*.parquet; download it first")
    for f in files:
        for batch in pq.ParquetFile(f).iter_batches(batch_size=65536, columns=COLUMNS):
            keep = np.array([k != "module" for k in batch.column("kind").to_pylist()])
            vectors = np.asarray(batch.column("embedding").flatten()).reshape(-1, DIMS)[keep].astype(np.float32)
            rows = batch.select(COLUMNS[:-1]).to_pylist()
            yield [r for r, k in zip(rows, keep) if k], vectors


def library(path, cache):
    """The library's declarations and their vectors, from a dataset directory or from .jsonl and cache."""
    if os.path.isdir(path):
        for rows, vectors in shards(path):
            yield from ((r, v) for r, v in zip(rows, vectors))
        return
    if not cache:
        sys.exit("a .jsonl library needs --cache, the SQLite file scripts/embed.py filled for it")
    db, missing = sqlite3.connect(cache), 0
    for line in open(path):
        d = json.loads(line)
        if d["kind"] == "module":
            continue
        h = hashlib.sha256(f"{MODEL}|{DIMS}|{TEMPLATE}|{embedded_text(d)}".encode()).digest()
        found = db.execute("SELECT v FROM vec WHERE h = ?", (h,)).fetchone()
        if found:
            yield d, np.frombuffer(found[0], np.float16).astype(np.float32)
        else:
            missing += 1
    if missing:
        print(f"{missing} declarations have no vector and were skipped", file=sys.stderr)


def short(statement):
    return " ".join((statement or "").split())[:300]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("library")
    ap.add_argument("upstream", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache")
    ap.add_argument("--module", default="", help="only the library's modules with this prefix")
    ap.add_argument("--threshold", type=float, default=0.85, help="lowest cosine listed (default 0.85)")
    ap.add_argument("--limit", type=int, help="list only the closest N candidates (default: all of them)")
    args = ap.parse_args()

    pairs = [(r, v) for r, v in library(args.library, args.cache) if r["module"].startswith(args.module)]
    if not pairs:
        sys.exit("no declarations to compare")
    rows = [r for r, _ in pairs]
    ours = np.stack([v for _, v in pairs])
    best, match = np.full(len(rows), -1, np.float32), [None] * len(rows)
    searched = collections.Counter()
    for directory in args.upstream:
        corpus = "/".join(directory.rstrip("/").split("/")[-2:])
        for theirs, vectors in shards(directory):
            searched[corpus] += len(theirs)
            if not theirs:
                continue
            for i in range(0, len(ours), 4096):
                sims = ours[i:i + 4096] @ vectors.T
                top = sims.argmax(axis=1)
                score = sims[np.arange(len(top)), top]
                for j in np.nonzero(score > best[i:i + 4096])[0]:
                    best[i + j], match[i + j] = score[j], (corpus, theirs[top[j]])
    order = [i for i in np.argsort(-best) if best[i] >= args.threshold]

    with open(args.out, "w") as f:
        f.write(f"# Overlap candidates: {args.library}\n\n{len(rows)} declarations compared with "
                + ", ".join(f"{n} of {c}" for c, n in searched.items())
                + f". {len(order)} have a nearest upstream declaration at cosine {args.threshold} or more"
                + (f"; the closest {args.limit} are listed" if args.limit is not None and len(order) > args.limit else "")
                + ".\n\nThese are candidates, not findings. Read both statements, with their variables, before reporting one.\n")
        by_module = collections.defaultdict(list)
        for i in order[:args.limit]:
            by_module[rows[i]["module"]].append(i)
        for module, found in sorted(by_module.items(), key=lambda kv: -len(kv[1])):
            f.write(f"\n## {module}\n\n")
            for i in found:
                r, (corpus, u) = rows[i], match[i]
                f.write(f"- {best[i]:.3f} `{r['name']}` ({r['file']}:{r['start']}) → {corpus} `{u['name']}` ({u['file']}:{u['start']})\n"
                        f"  - `{short(r['statement'])}`\n  - `{short(u['statement'])}`\n")
    print(f"{len(order)} candidates; wrote {args.out}")


if __name__ == "__main__":
    main()
