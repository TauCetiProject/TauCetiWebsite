#!/usr/bin/env bash
# Build the news section (blog/, written in Verso) into OUT, for scripts/build_site.py --blog OUT.
#
#   scripts/build_blog.sh [OUT]      # default _blog
#
# Needs elan; the first build compiles Verso (a few minutes), later ones reuse blog/.lake.
set -euo pipefail
cd "$(dirname "$0")/.."
out="$(realpath -m "${1:-_blog}")"
shell="$(mktemp --suffix=.html)"
trap 'rm -f "$shell"' EXIT
python3 scripts/build_site.py --blog-shell "$shell"
rm -rf "$out"
(cd blog && lake build && lake exe generate-blog --shell "$shell" --output "$out")
