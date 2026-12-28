#!/usr/bin/env bash
# Generate the data taucetiproject.org has always published under /static/ (progress.json,
# pr-stats.json, pipeline-health.json, roadmap-completion.json, the chart SVGs), with the same
# generators TauCeti's old Pages build ran: TauCetiTools at the ref TauCeti runs, configured by
# TauCeti's own tauceti.toml and scripts/. Workers and other tools poll these paths, so the site
# serves them at /static/ as before.
#
#   scripts/build_static.sh TAUCETI_CLONE ROADMAP_CLONE OUT_DIR [CACHE_DIR]
#
# Both clones need full history. OUT_DIR should hold the previous run's files: a generator that
# fails leaves its last file in place. CACHE_DIR (default OUT_DIR/../cache) carries the
# pull-request snapshot between runs; without it the walk fetches every pull request's timeline,
# about 4,600 GraphQL requests, waiting out the rate limit as it goes. Needs GH_TOKEN or an
# authenticated gh; pipeline health's readiness audit also lists TauCeti's scoreboard signers team,
# with TAUCETI_SIGNERS_TOKEN (organization Members: read) when that token cannot. SKIP_PRS=1 skips the walk and what reads it (pull-request statistics, pipeline
# health, participation), for a local preview. Exits 1 if any generator failed, after running the rest.
#
# STATIC_STAGE=collect runs only the part before the readiness audit (the charts and the pull-request
# walk, which can take hours), and STATIC_STAGE=audit only pipeline health and what follows it, from
# the snapshot the first left in CACHE_DIR. The Pages workflow runs them as two steps so that the
# signers token, which lasts an hour, is made between them. Unset, both run.
set -uo pipefail

tauceti=$(cd "$1" && pwd)
roadmap=$(cd "$2" && pwd)
mkdir -p "$3" && out=$(cd "$3" && pwd)
cache=${4:-$out/../cache}
mkdir -p "$cache" && cache=$(cd "$cache" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=()
case "${STATIC_STAGE:-}" in ""|collect|audit) ;; *) echo "STATIC_STAGE is collect or audit" >&2; exit 2 ;; esac
stage() { [ -z "${STATIC_STAGE:-}" ] || [ "$STATIC_STAGE" = "$1" ]; }
fail() { echo "::warning::$1 failed; keeping its previous files"; failures+=("$1"); }

# The refs TauCeti's own workflows use, so the generators match the policy files in its scripts/.
# Each is a commit or, since TauCeti moved to running both from main (2026-11-18), a branch.
# Commented-out lines are skipped; a ref is a whole YAML scalar, quoted or not.
ref_chars='[^[:space:]"'"'"'#]+'
# TauCetiTools' ref is the one its post-merge ci.yml runs TauCetiTools' workflow at (pages.yml, which
# named it until TauCeti's own site was retired, is still read first while it does).
tools_ref=$(cat "$tauceti/.github/workflows/pages.yml" "$tauceti/.github/workflows/ci.yml" 2>/dev/null \
  | grep -vE '^[[:space:]]*#' \
  | grep -ohE "TauCetiTools/\.github/(actions/setup|workflows/ci\.yml)@$ref_chars" | head -1 | cut -d@ -f2)
review_ref=$(grep -vE '^[[:space:]]*#' "$tauceti/.github/actions/checkout-merge-policy/action.yml" \
  | grep -A3 -E "repository:[[:space:]]*[\"']?TauCetiProject/TauCetiReview[\"']?[[:space:]]*(#.*)?$" \
  | sed -nE "s/^[[:space:]]*ref:[[:space:]]*[\"']?($ref_chars)[\"']?[[:space:]]*(#.*)?\$/\\1/p" | head -1)
[ -n "$tools_ref" ] || { echo "no TauCetiTools ref in TauCeti's pages.yml or ci.yml" >&2; exit 2; }
[ -n "$review_ref" ] || echo "::warning::no TauCetiReview ref in TauCeti's checkout-merge-policy action"

# Every generator runs from this checkout, so failing to make it stops the run rather than letting
# the clone's default branch stand in for the ref.
git clone --quiet --filter=blob:none https://github.com/TauCetiProject/TauCetiTools.git "$work/tools" \
  && git -C "$work/tools" checkout --quiet "$tools_ref" \
  || { echo "could not check out TauCetiTools at $tools_ref" >&2; exit 2; }
export PYTHONPATH="$work/tools${PYTHONPATH:+:$PYTHONPATH}"
# The generators import their shared modules from TauCeti's scripts/, as in TauCeti's own runs; the
# clone is scratch, so materializing into it is safe.
python3 -m tauceti_tools materialize "$work/shared" --conf "$tauceti/tauceti.toml" --policy-dir "$tauceti/scripts" \
  && cp -a "$work/shared/." "$tauceti/scripts/" \
  || { echo "could not materialize TauCetiTools's shared scripts" >&2; exit 2; }
if [ -n "$review_ref" ] && [ ! -d "$tauceti/.tauceti-review" ]; then
  git clone --quiet --filter=blob:none --no-checkout https://github.com/TauCetiProject/TauCetiReview.git "$tauceti/.tauceti-review" \
    && git -C "$tauceti/.tauceti-review" sparse-checkout set runner \
    && git -C "$tauceti/.tauceti-review" checkout --quiet "$review_ref" \
    || rm -rf "$tauceti/.tauceti-review"
fi
cd "$tauceti"

# Participation scans GitHub apart from the pull-request walk, so it runs alongside it. It keeps what it has found
# in the cache: a first scan that runs out of time goes on in the next run, and then only what is new is read.
skip=${SKIP_PRS:-}
participation=
if stage collect && [ -z "$skip" ]; then
  (timeout 20m python3 scripts/participant_graph.py --state "$cache/participation.json" \
    --out "$out/participation.svg" > "$work/participation.log" 2>&1 \
    || touch "$work/participation.failed") &
  participation=$!
fi

stage collect && { python3 scripts/loc_graph.py --repo . --ref HEAD --title "Tau Ceti — lines of Lean" --accent "#ff9d4d" \
  --out "$out/loc-tauceti.svg" --dump-data "$work/library-loc.json" TauCeti TauCeti.lean \
  && python3 scripts/roadmap_completion.py --roadmap-repo "$roadmap" --code-repo . \
       --code-data "$work/library-loc.json" --out-dir "$out" \
  || fail "lines of code and roadmap completion"; }

snapshot="$cache/pr-snapshot.json"
! stage collect || [ -n "$skip" ] || python3 scripts/pr_stats_graphs.py --repo TauCetiProject/TauCeti --roadmap-dir "$roadmap" --out-dir "$out" \
  --since-data "$snapshot" --dump-data "$snapshot" || fail "pull-request statistics"

if stage collect; then
  [ ! -s "$snapshot" ] || python3 scripts/loc_roadmap_graph.py --data "$snapshot" --title "Tau Ceti — lines of Lean per roadmap" \
    --out "$out/loc-per-roadmap.svg" || fail "per-roadmap chart"
  python3 scripts/ci_report_assets.py --out-dir "$out" || fail "CI charts"
fi

# The readiness audit lists the signers team once, at its start, with TAUCETI_SIGNERS_TOKEN: nothing
# slow may come between making that token and this point.
if stage audit; then
  if [ -s "$snapshot" ]; then
    verify=()
    [ -d .tauceti-review ] && verify=(--verify-readiness) || fail "merge readiness policy checkout"
    python3 scripts/pipeline_health.py --data "$snapshot" "${verify[@]}" --out "$out/pipeline-health.json" --json > /dev/null \
      || fail "pipeline health"
    data_arg=(--data "$snapshot")
  else
    [ -n "$skip" ] || fail "pipeline health (no pull-request snapshot)"
    data_arg=()
  fi
  python3 scripts/roadmap_progress.py --roadmap-dir "$roadmap" --repo TauCetiProject/TauCeti "${data_arg[@]}" \
    --out "$out/progress.json" || fail "roadmap progress"
fi

if [ -n "$participation" ]; then
  wait "$participation"
  cat "$work/participation.log"
  [ ! -e "$work/participation.failed" ] || fail "participation"
fi

if stage audit; then
  for asset in $(python3 scripts/generated_assets.py); do
    [ -s "$out/$asset" ] || echo "::warning::static/$asset is absent"
  done
fi
if [ ${#failures[@]} -gt 0 ]; then
  echo "failed: ${failures[*]}"
  exit 1
fi
