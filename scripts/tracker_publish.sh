#!/usr/bin/env bash
# Apply a proposal to the tracker's annotations and publish the result on the branch `tracker-data`.
# The "Tracker annotations" workflow runs this; nothing here is specific to GitHub Actions.
#
#   scripts/tracker_publish.sh PROPOSAL.json DATA.json WHO [WHY]
#
# PROPOSAL is what scripts/tracker_annotate.py apply takes, DATA the tracker's infra-prs.json, WHO
# the account publishing, WHY a line for the commit message. The annotations are annotations.json on
# origin's `tracker-data`; the first run starts that branch from tracker/annotations.json. A refused
# proposal publishes nothing and exits 1. Run from a checkout whose `origin` can be pushed to.
set -euo pipefail

proposal=$(realpath "$1"); data=$(realpath "$2"); who=$3; why=${4:-}
branch=${TRACKER_DATA_BRANCH:-tracker-data}
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'git -C "$root" worktree remove --force "$work/tree" 2>/dev/null || true; rm -rf "$work"' EXIT

if git -C "$root" fetch --quiet origin "$branch" 2>/dev/null; then
  git -C "$root" worktree add --quiet --detach "$work/tree" FETCH_HEAD
else
  echo "no $branch branch yet: starting it from tracker/annotations.json"
  git -C "$root" worktree add --quiet --detach "$work/tree"
  git -C "$work/tree" checkout --quiet --orphan "$branch"
  git -C "$work/tree" rm -rf --quiet . >/dev/null
  cp "$root/tracker/annotations.json" "$work/tree/annotations.json"
  printf '%s\n' "The topic groups of https://taucetiproject.org/infra.html. Written by the \"Tracker annotations\" workflow of the main branch; see src/agent/infra-annotate.md there. Do not edit by hand." > "$work/tree/README.md"
fi

python3 "$root/scripts/tracker_annotate.py" apply "$proposal" --data "$data" --annotations "$work/tree/annotations.json" 2> >(tee "$work/summary" >&2)

git -C "$work/tree" add -A
if git -C "$work/tree" diff --cached --quiet; then
  echo "the proposal changes nothing; nothing published"
  exit 0
fi
{
  printf 'Annotations: %s\n\n' "${why:-a proposal applied}"
  cat "$work/summary"
  printf '\nPublished by %s.\n' "$who"
} > "$work/message"
git -C "$work/tree" -c user.name="${GIT_AUTHOR_NAME:-tracker}" -c user.email="${GIT_AUTHOR_EMAIL:-tracker@users.noreply.github.com}" \
  commit --quiet -F "$work/message"
git -C "$work/tree" push --quiet origin "HEAD:refs/heads/$branch"
echo "published to $branch: $(git -C "$work/tree" rev-parse --short HEAD)"
