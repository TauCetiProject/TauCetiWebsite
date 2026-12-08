#!/usr/bin/env bash
# Put the tracker's current annotations in OUT, for the site build.
#
#   scripts/tracker_fetch_annotations.sh OUT
#
# They are annotations.json on origin's branch `tracker-data`. Three cases, kept apart on purpose:
#   the branch is there and readable   OUT is its file.
#   the branch is known not to exist   OUT is the seed, tracker/annotations.json (before the first
#                                      publication only: after it the seed is out of date).
#   anything else (the remote did not answer, the file could not be read or is not JSON)
#                                      OUT is left as it was, the copy of an earlier run, if there is
#                                      one; with none, exit 3 and the caller must not build from the seed.
set -uo pipefail

out=$1
branch=${TRACKER_DATA_BRANCH:-tracker-data}
root=$(git rev-parse --show-toplevel)
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
mkdir -p "$(dirname "$out")"

git -C "$root" ls-remote --exit-code --heads origin "$branch" > /dev/null 2>&1
found=$?
if [ "$found" = 0 ]; then
  if git -C "$root" fetch --quiet --depth=1 origin "$branch" 2>/dev/null \
     && git -C "$root" show FETCH_HEAD:annotations.json > "$tmp" 2>/dev/null \
     && python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); assert isinstance(d.get("prs"), dict) and isinstance(d.get("groups"), list)' "$tmp" 2>/dev/null; then
    cp "$tmp" "$out"
    echo "annotations: read from $branch ($(git -C "$root" rev-parse --short FETCH_HEAD))"
    exit 0
  fi
elif [ "$found" = 2 ]; then   # git's own answer for "the remote has no such branch"
  cp "$root/tracker/annotations.json" "$out"
  echo "annotations: no $branch branch yet; using the seed"
  exit 0
fi
if [ -s "$out" ]; then
  echo "::warning::annotations: $branch could not be read; keeping the copy of an earlier run"
  exit 0
fi
echo "annotations: $branch could not be read and there is no earlier copy" >&2
exit 3
