#!/usr/bin/env bash
# Build one checkout's Atlas for the browser equivalence check (validate_equivalence_browser.py), from a data
# checkout shared with the other build, so that the two sites differ only by the code.
#
# Usage: atlas/tests/build_equivalence_site.sh CHECKOUT DATA SNAPSHOTS OUT
#   CHECKOUT  a checkout of this repository (the base or the head of a pull request)
#   DATA      a checkout of the Atlas's data repository, as scripts/build_atlas.sh clones it; it is reset to its
#             commit before the build and again after it, so the same DATA serves both builds
#   SNAPSHOTS a folder for the Tau Ceti progress and open-PR snapshots the build reads. When it is empty, they are
#             fetched as scripts/build_atlas.sh fetches them (tauceti_progress.py --fetch, tauceti_prs.py --fetch,
#             with CHECKOUT's scripts; this needs an authenticated gh) and kept there; when it holds them, they are used
#             as they are. Give the same folder to both builds, so that they read the same snapshots.
#   OUT       the site to write: OUT/atlas/ (the pages, as scripts/build_atlas.sh writes them) and OUT/static/ (the
#             site bar the pages link to), to be served at /
#
# This is scripts/build_atlas.sh, except that it does not fetch the data repository's tip and fetches the snapshots
# only once for the two builds, so that both read exactly the same data.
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
trap reset_data EXIT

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
  else
    cp -R "$SNAPSHOTS/." .
  fi
  python3 scripts/build.py > /dev/null
  python3 scripts/build.py --tauceti > /dev/null
)

rm -rf "$OUT/atlas" "$OUT/static"
mkdir -p "$OUT/atlas/tauceti" "$OUT/static/js"
cp "$DATA/index.html" "$DATA/definitions.html" "$OUT/atlas/"
cp "$DATA/tauceti/index.html" "$DATA/tauceti/areas.json" "$OUT/atlas/tauceti/"
cp -R "$DATA/atlas-data" "$OUT/atlas/atlas-data"
cp -R "$DATA/tauceti/atlas-data" "$OUT/atlas/tauceti/atlas-data"
python3 "$CHECKOUT/scripts/atlas_nav.py" "$OUT/atlas"
cp "$CHECKOUT/static/sitebar.css" "$OUT/static/"
cp "$CHECKOUT/static/js/sitebar.js" "$OUT/static/js/"
echo "built $(git -C "$CHECKOUT" rev-parse --short HEAD 2>/dev/null || echo "$CHECKOUT") into $OUT"
