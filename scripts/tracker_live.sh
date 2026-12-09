#!/usr/bin/env bash
# Read the infrastructure pull requests again and publish the result as the only commit of the
# branch `tracker-live`, where infra.html and agents read it without waiting for a site build:
#
#   https://raw.githubusercontent.com/TauCetiProject/TauCetiWebsite/tracker-live/infra-prs.json
#   https://raw.githubusercontent.com/TauCetiProject/TauCetiWebsite/tracker-live/infra/LOGIN.md
#
# The "Tracker live data" workflow runs this; nothing here is specific to GitHub Actions, so a cron
# job on any machine with a checkout, `gh` and push access can be the clock instead.
#
#   scripts/tracker_live.sh [--dry-run]
#
# The branch also carries the run's cache (cache/), so the next run, wherever it happens, is
# incremental: it lists the pull requests and reads again only those that changed
# (scripts/pr_tracker.py --incremental). Each run replaces the branch's one commit; nothing is
# stacked on it and its history is not kept. A run that could read no repository at all publishes
# nothing and exits 1, and one that finds the branch moved while it worked (another run published)
# pushes nothing and exits 0. Exit 3: published, but some repository could not be read and shows the
# rows of an earlier run (the files say which).
# --dry-run does everything but the push and leaves the files in $TRACKER_LIVE_OUT (default: a
# temporary directory, removed).
#
# Environment: TRACKER_LIVE_BRANCH (default tracker-live), TRACKER_LIVE_REMOTE (default origin),
# GH_TOKEN or an authenticated gh for the reads.
set -euo pipefail

dry=no
[ "${1:-}" = "--dry-run" ] && dry=yes
branch=${TRACKER_LIVE_BRANCH:-tracker-live}
remote=${TRACKER_LIVE_REMOTE:-origin}
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
data=${TRACKER_LIVE_OUT:-$work/data}
mkdir -p "$data"

# The last run's files, for its cache. No branch yet (git's exit 2) is the first run; a remote that
# does not answer stops here, since a full run in its place would be published over a newer one.
before=""
status=0
listed=$(git -C "$root" ls-remote --exit-code --heads "$remote" "$branch") || status=$?
if [ "$status" = 0 ]; then
  before=${listed%%[[:space:]]*}
  git -C "$root" fetch --quiet --depth=1 "$remote" "$branch"
  git -C "$root" archive FETCH_HEAD | tar -x -C "$data"
elif [ "$status" != 2 ]; then
  echo "tracker-live: $remote did not answer; nothing read, nothing published" >&2
  exit 1
fi

# The topic groups, from the branch tracker-data; a failed read keeps the copy of the last run.
"$root/scripts/tracker_fetch_annotations.sh" "$data/cache/annotations.json" || {
  echo "tracker-live: the annotations could not be read and there is no earlier copy; nothing published" >&2
  exit 1
}

status=0
python3 "$root/scripts/pr_tracker.py" --incremental --live --out "$data" --cache "$data/cache" \
  --annotations "$data/cache/annotations.json" || status=$?
# 3: some repository could not be read, and its earlier rows are in the files. Anything else that is
# not 0 (2: no repository could be read; 1: the tracker crashed) publishes nothing.
if [ "$status" != 0 ] && [ "$status" != 3 ]; then
  echo "tracker-live: the tracker exited $status; the published snapshot stays" >&2
  exit 1
fi
python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); assert d["generated_at"] and isinstance(d["prs"], list)' "$data/infra-prs.json"

cat > "$data/README.md" <<'EOF'
The open infrastructure pull requests of Tau Ceti and whose turn each is, for
https://taucetiproject.org/infra.html and for agents (https://taucetiproject.org/infra.md).
Written by scripts/tracker_live.sh of the main branch. Every run replaces this branch's one commit:
do not edit it, and do not base anything on it.
EOF

if [ "$dry" = yes ]; then
  echo "tracker-live: dry run; not published"
  exit 0
fi

mkdir "$work/publish"
git -C "$work/publish" init --quiet -b "$branch"
cp -R "$data/." "$work/publish/"
git -C "$work/publish" add -A
git -C "$work/publish" -c user.name="${GIT_AUTHOR_NAME:-github-actions[bot]}" \
  -c user.email="${GIT_AUTHOR_EMAIL:-41898282+github-actions[bot]@users.noreply.github.com}" \
  commit --quiet -m "Infrastructure pull requests, $(date -u +%Y-%m-%dT%H:%MZ)"
# Replace the commit this run started from, and only that one.
url=$(git -C "$root" remote get-url "$remote" 2>/dev/null || printf '%s' "$remote")   # a remote's name, or an address
if ! git -C "$work/publish" push --quiet --force-with-lease="refs/heads/$branch:$before" "$url" "HEAD:refs/heads/$branch"; then
  now=$(git -C "$root" ls-remote --heads "$remote" "$branch") || exit 1
  if [ "${now%%[[:space:]]*}" != "$before" ]; then
    echo "tracker-live: $branch moved while this run worked (another run published); nothing pushed"
    exit 0
  fi
  echo "tracker-live: the push to $branch was refused" >&2
  exit 1
fi
echo "tracker-live: published to $branch"
# 3: published, and incomplete: some repository could not be read and shows its earlier rows.
[ "$status" = 0 ] || exit 3
