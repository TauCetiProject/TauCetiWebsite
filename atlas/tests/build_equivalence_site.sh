#!/usr/bin/env bash
# Build one checkout's Atlas for the browser equivalence check (validate_equivalence_browser.py), from a data
# checkout shared with the other build, so that the two sites differ only by the code.
#
# Usage: atlas/tests/build_equivalence_site.sh CHECKOUT DATA SNAPSHOTS OUT
#   CHECKOUT  a checkout of this repository (the base or the head of a pull request)
#   DATA      a checkout of the Atlas's data repository, as scripts/build_atlas.sh clones it; it is reset to its
#             commit before the build, so the same DATA serves both builds. Afterwards it is reset again, unless
#             ATLAS_KEEP_BUILD=1: then it is left as scripts/build_atlas.sh leaves its work folder (CHECKOUT's code
#             beside the data and the built pages), where the Atlas's own browser suites run.
#   SNAPSHOTS a folder for the Tau Ceti progress and open-PR snapshots the build reads. When it is empty, they are
#             fetched as scripts/build_atlas.sh fetches them (tauceti_progress.py --fetch, tauceti_prs.py --fetch,
#             with CHECKOUT's scripts; this needs an authenticated gh) and kept there; when it holds them, they are used
#             as they are, except the cache of roadmaps' READMEs (data/tauceti-new-roadmaps.json), which CHECKOUT's
#             scripts fill again from the kept board: which READMEs a build reads is part of its code. Give the same
#             folder to both builds, so that they read the same snapshots.
#   OUT       the site to write: OUT/atlas/ (the pages, as scripts/build_atlas.sh writes them) and OUT/static/ (the
#             site bar the pages link to), to be served at /
# ATLAS_PAGES=atlas builds only the all-roadmaps page, not the Tau Ceti page (build.py --tauceti), for a site whose
# comparison does not open that page (--quick).
#
# This is scripts/build_atlas.sh, except that it does not fetch the data repository's tip and fetches the snapshots
# only once for the two builds, so that both read exactly the same data (each its own READMEs, of the same commit). The build itself writes no date or time into
# the pages; scripts/atlas_nav.py stamps the site bar's links with the time (?v=...), which is set to a fixed value
# here, so that two builds of the same code give the same pages.
set -euo pipefail

USAGE="usage: build_equivalence_site.sh CHECKOUT DATA SNAPSHOTS OUT"
[ $# -eq 4 ] || { echo "$USAGE" >&2; exit 2; }
CHECKOUT=$(cd "$1" && pwd)
DATA=$(cd "$2" && pwd)
mkdir -p "$3" "$4"
SNAPSHOTS=$(cd "$3" && pwd)
OUT=$(cd "$4" && pwd)

reset_data() { git -C "$DATA" reset --quiet --hard && git -C "$DATA" clean --quiet -fdx; }
reset_data
[ "${ATLAS_KEEP_BUILD:-}" = 1 ] || trap reset_data EXIT

for d in src scripts vendor; do
  rm -rf "${DATA:?}/$d"
  cp -R "$CHECKOUT/atlas/$d" "$DATA/$d"
done

(
  cd "$DATA"
  if [ -z "$(ls -A "$SNAPSHOTS")" ]; then
    python3 scripts/tauceti_progress.py --fetch > /dev/null
    python3 scripts/tauceti_prs.py --fetch > /dev/null
    # Every file under data/ the two fetches changed or added, ignored ones included (the READMEs' cache is one).
    git ls-files --modified --others -- data | while IFS= read -r f; do
      mkdir -p "$SNAPSHOTS/$(dirname "$f")"; cp "$f" "$SNAPSHOTS/$f"
    done
    # The three snapshots are kept whether or not the fetch changed them: one that came back as the data
    # repository already has it is not in that list.
    mkdir -p "$SNAPSHOTS/data"
    for f in tauceti-progress.json tauceti-prs.json tauceti-prs-readmes.json; do
      [ -s "data/$f" ] || { echo "the snapshot fetch left no data/$f" >&2; exit 1; }
      cp "data/$f" "$SNAPSHOTS/data/$f"
    done
  else
    cp -R "$SNAPSHOTS/." .
    # The READMEs' cache came from the first build's scripts, which keep the READMEs their own build reads. This
    # checkout's may read others (those of roadmaps rewritten since the snapshot, say): they are read again with
    # its scripts, from the kept copy of the board (--source) and so at the commit of the roadmaps that copy
    # records (roadmap_head). The board and the open-PR snapshots stay the first build's. The same scripts give
    # the same cache again.
    python3 scripts/tauceti_progress.py --fetch --source data/tauceti-progress.json > /dev/null
  fi
  python3 scripts/build.py > /dev/null
  [ "${ATLAS_PAGES:-}" = atlas ] || python3 scripts/build.py --tauceti > /dev/null
)

rm -rf "$OUT/atlas" "$OUT/static"
mkdir -p "$OUT/atlas/tauceti" "$OUT/static/js"
cp "$DATA/index.html" "$DATA/definitions.html" "$OUT/atlas/"
cp -R "$DATA/atlas-data" "$OUT/atlas/atlas-data"
if [ "${ATLAS_PAGES:-}" != atlas ]; then
  cp "$DATA/tauceti/index.html" "$DATA/tauceti/areas.json" "$OUT/atlas/tauceti/"
  cp -R "$DATA/tauceti/atlas-data" "$OUT/atlas/tauceti/atlas-data"
fi
python3 "$CHECKOUT/scripts/atlas_nav.py" "$OUT/atlas"
for page in "$OUT/atlas/index.html" "$OUT/atlas/tauceti/index.html"; do
  [ ! -f "$page" ] || sed -i -E 's/(sitebar\.(css|js)\?v=)[0-9]{14}/\1equivalence/g' "$page"
done
cp "$CHECKOUT/static/sitebar.css" "$OUT/static/"
cp "$CHECKOUT/static/js/sitebar.js" "$OUT/static/js/"
echo "built $(git -C "$CHECKOUT" rev-parse --short HEAD 2>/dev/null || echo "$CHECKOUT") into $OUT"
