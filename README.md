# Tau Ceti website

A static site for the [Tau Ceti](https://github.com/TauCetiProject/TauCeti) project, served on
GitHub Pages at [taucetiproject.org](https://taucetiproject.org/). Pages include home (what Tau Ceti is, how to use it from Lean), what's inside,
contribute, growth, roadmaps (structure and progress), people, acknowledgments, and internal health.
Two apps are served beside them:

- `atlas/` is the Tau Ceti Atlas, imported with its history from
  [cbirkbeck/tauceti-explorer](https://github.com/cbirkbeck/tauceti-explorer). Only its code is
  here. Its research data (`data/`, `research/`) stays in that repository, and
  `scripts/build_atlas.sh` checks out the part the build reads (about 530 MB) at deploy time. Its
  own workflows sit inert under `atlas/.github/`.
- `review/` is Tau Ceti Review's app (`web/`, its build, the sign-in worker and the browser check),
  imported with its history from cbirkbeck/tauceti-reviewed-by-test, since moved to
  [TauCetiProject/TauCetiReviewSite](https://github.com/TauCetiProject/TauCetiReviewSite). Its data
  and pipeline (the evidence store, the issue forms and intake, following Tau Ceti, Voyager, the
  datasets, the answerer, the fixer) stay in that repository (`REVIEW_DATA_REPO`), because they grow
  with Tau Ceti, and so does `AI-REVIEWS.md`, the agents' instructions for that intake, which the app
  links to there. It publishes the `data/` the app here reads on its own Pages (`REVIEW_DATA_URL`, by
  default that site's), and builds that site with its own copy of the app, so changes made to the app there are brought here by hand: each such commit names
  its original in an `Imported-from:` line. The review's build and tests find the data repository through
  `TAU_REVIEW_DATA`, or a checkout `tauceti-review-data` beside this one.

`.github/workflows/pages.yml` deploys all three together, at `/`, `/atlas/` and `/review/`, once
the review app's tests pass against the data repository (`REVIEW_DATA_REPO`).

## How it works

- `src/layout.html` is the shared shell (nav, footer); `src/pages/*.html` are the page bodies.
  `scripts/build_site.py` puts them together into `_site/`.
- `scripts/build_static.sh` generates the data taucetiproject.org has always served under `/static/`
  (`progress.json`, `pr-stats.json`, `roadmap-completion.json`, `pipeline-health.json` and the chart
  SVGs) into `data/static/`, which the build copies to `static/`. Workers and other tools poll these
  paths. It runs the generators TauCeti's own Pages build ran: TauCetiTools at the ref TauCeti's
  workflows use (a commit or a branch), configured by TauCeti's `tauceti.toml` and `scripts/`. The pull-request snapshot it
  keeps in `data/cache/` makes a warm run a handful of requests; a cold one walks every pull request,
  about 4,600 GraphQL requests.
- `scripts/pr_tracker.py` generates `data/infra-prs.json` for `infra.html`: the open infrastructure
  pull requests of the repositories `tracker/config.json` lists (all of the worker's, the tools' and so
  on; in TauCeti and TauCetiRoadmap, those that change a file outside the library, the roadmaps or the goals),
  each with who it waits on, and what was merged or closed in the last days. The annotations give a
  pull request its topic group, a note and its place in the group; a pull request they do not name is
  listed under "Not yet placed". They are data, not reviewed source: `annotations.json` on the branch
  `tracker-data`, which the build reads (`tracker/annotations.json` on main is only what that branch
  starts from).
  `scripts/tracker_annotate.py` is how they get placed: `prepare` prints the pull requests not yet in
  a group, with their descriptions and links; an agent following `src/agent/infra-annotate.md` (served at
  `/infra-annotate.md`) writes a proposal; the "Tracker annotations" workflow, run by anyone with write
  access (`gh workflow run tracker-annotate.yml -f proposal=…`), checks it with `apply` and commits the
  result to `tracker-data`. There is no pull request and no review: the checks, the one-line limits and
  the branch's history are what guard it.
  For agents it also writes `data/infra/LOGIN.json` and `.md` (what waits on each person, with the next
  action and a link to what changed since their last review) and `data/infra/unreviewed.*`;
  `src/agent/infra.md`, served at `/infra.md`, is their guide.
  The snapshot also carries `chores`, work that is nobody's pull request: the follow-ups the
  annotations declare (`chores`: a line of text, the pull requests it comes `after`, an owner), each
  blocked until those merge and due after, and the places `tracker/config.json` lists (`pins`) where
  one repository holds another's commit, each current, behind or due by that pin's own allowance.
  The site's build makes these every few hours, and a deploy can wait hours more, so the page and
  agents read a fresher copy first: `scripts/tracker_live.sh` runs the generator incrementally
  (`--incremental`: it lists the pull requests and reads again only those whose listing changed, in
  about half a minute where a full read takes one and a half to four) and force-pushes the files, with
  the cache the next run needs, as the only commit of the branch `tracker-live`. The "Tracker live
  data" workflow runs it on a ten-minute schedule that GitHub does not keep in this organization;
  `gh workflow run tracker-live.yml`, or the script itself from a cron job on any machine with push
  access, is a clock that does. The page falls back to the build's copy and says how old its data is.
- `scripts/build_data.py` generates the rest, into `data/`:
  - `library-loc.json`: lines under `TauCeti/` by day, from TauCeti's git history.
  - `mathlib-baseline.json`: source line count at TauCeti's exact Mathlib pin, used as a fixed
    comparison in the growth chart's date, daily-change and trailing-seven-day tooltips.
  - `loc-by-topic.json`: net lines per roadmap and per arXiv category, from merged pull requests
    and their `roadmap/<Area>` labels (bors merges included).
  - `examples.json`: the showcase theorems from TauCeti's `web/examples/Examples.lean`.
  - `ci-current.json`: running and queued CI jobs, and the CI service's current chart URLs. The CI
    manifest's CORS policy admits only taucetiproject.org, so it is copied at build time.
- `scripts/goals.py` generates `data/goals.json` and `data/goals/NAME.json` for `goals.html` and `goal.html?id=NAME`,
  from one commit of the branch `lists` of TauCetiRoadmap: each goal's items file (list formats v1 and v2), its
  `goals/NAME.toml`, and the READMEs, to link each section to its heading. Each section's state is as its list
  publishes it. That is one function, `published_states`; the project's rule, `tauceti_tools.section_state.effective`,
  goes in its place once the build can read the records it needs, and neither page works out a state itself.
- `scripts/ecosystem.py` generates `data/ecosystem.json` for `ecosystem.html`, the map of libraries built on
  Mathlib and Tau Ceti. `ecosystem/libraries.json` names the libraries; adding one is a line, and nothing there says
  where it goes or how it looks. Everything else is read from GitHub at each build:
  - its place, from what it depends on (`scripts/ecosystem_layout.py`): over Tau Ceti, CSLib or PhysLib, with
    a strip in the colours of each when it is more than one, or straight on Mathlib in the second view. In a
    stack, larger libraries are lower, except that a library is above those it builds on. An entry under `orgs` is drawn as that GitHub organization's
    dependency graph (`scripts/ecosystem_graph.py`); its `note`, if any, takes the place of what its libraries need;
  - its look, from its `size` (`large` in its entry, for a larger box) and its state. `static/ecosystem.css` styles these
    and never a library by itself:

    | State | When | Look |
    | --- | --- | --- |
    | `foundation` | Mathlib, CSLib, Tau Ceti, PhysLib | a colour of its own |
    | `home` | depends on Tau Ceti | plain box |
    | `moving` | does not yet; an open pull request without conflicts, updated in the last `move_max_age_days`, adds it | plain box, green outline |
    | `away` | neither | drab and tilted |

    An outdated toolchain adds a red outline to any of them, and overlap reports a mark;
  - its lines of code: the bytes of Lean GitHub reports, over the bytes per line of a sample of its files, taken again
    each month and kept in `data/cache`; and for each yearly formal-papers repository, its number of papers.

  Private repositories are left out whatever the token can read.
  A library should have been on `min_toolchains` Lean releases or candidates before it is added; the script warns of one that has
  not, unless it is marked `young`. Overlap reports are open issues of this repository with the label `overlap-report` (there is a form), by members of
  the project or labelled `accepted`, and lines `Overlap report for org/repo, YYYY-MM-DD: https://…` in the Zulip topic
  that file names (`zulip`), in messages by the users in `accepted_by` or marked :check: by one of them. A channel that is not web-public
  needs the secrets `ZULIP_EMAIL` and `ZULIP_API_KEY` of a bot subscribed to it; `src/agent/library-overlaps.md`, served at `/library-overlaps.md`, tells agents how to make
  one.
- The API documentation stays with TauCeti, whose `api-docs.yml` builds it alongside the library; the
  site links to it at `taucetiproject.github.io/TauCeti/docs/`. Each publication mirrors its
  `facts.json.gz` and matching `SOURCE_SHA` under `/docs/` for existing progress reporters.
  `/docs/`, `/Statistics/` and `/statistics/` have real entry pages, preserving browser query
  strings and fragments. `404.html` sends the earlier site's
  addresses there (`/docs/…`) or to their pages here (`/about/`, `/team/`, `/statistics/`,
  `/progress/`). `/ci/` serves the live queue and runner dashboard, preserving its tab and PR links.
  It reads prepared public CI snapshots every five seconds while visible and retains the last
  successful observations when a source fails; historical chart publication and complete queue
  snapshot ages are reported separately. The migrated scripts and browser fixture come from
  [TauCeti #29477](https://github.com/TauCetiProject/TauCeti/pull/29477) and
  [#30562](https://github.com/TauCetiProject/TauCeti/pull/30562).
- `.github/workflows/pages.yml` ("Pages") publishes each merge in a few minutes, with the newest data and Atlas
  made already. It builds the Atlas itself, in about a quarter of an hour, only when the Atlas's code has changed.
  Start it by hand on another branch to try everything but the deploy.
- `.github/workflows/site-data.yml` ("Site data") regenerates `data/` and the Atlas every three hours, or when a
  script that makes the data changes, and then starts "Pages". Both workflows pass them on through the Actions
  cache, under `site-data-*` and `atlas-build-*`. A page that needs a new data file shows it after the next run
  (`gh workflow run site-data.yml`).
- The home page's Atlas picture, `static/img/atlas-mathlib.webp`, is made again once a day from the
  Atlas just built: `scripts/atlas_hero.py` opens it in headless Chromium with the Mathlib disk open,
  hides everything but the map and writes a transparent WebP. The first Pages run of a UTC day makes it
  and caches it for the day's other runs (or by hand: run the workflow with `refresh_hero`); it replaces
  the committed picture in the deployed site only, and if anything fails the day's cached one, or else
  the committed one, stays. If the open pull requests' list (from GitHub's API) does not come in time,
  the script fails rather than make a picture without them, and the next run tries again;
  `--allow-no-live` takes the picture without them, for local use. The framing (where the sun goes,
  the disk's size) is set at the top of the script.

Charts are plain SVG drawn by `static/js/common.js`; there are no dependencies.

## News posts

The news section, `/blog/`, is written in [Verso](https://verso.lean-lang.org/), in the Lean
project under `blog/`. Each post is a file `blog/TauCetiBlog/Posts/Name.lean`: a title, an
authors-and-date block, then Markdown-like text.

```
import VersoBlog
open Verso Genre Blog
open TauCetiBlog

#doc (Post) "An example post" =>

%%%
authors := ["Kim Morrison"]
date := {year := 2026, month := 12, day := 10}
%%%

A paragraph, with a [link](https://lean-lang.org/), _emphasis_ and *bold*. Links within the site
are root-absolute, like [growth](/growth.html) or ![a chart](/static/img/blog/chart.svg).

# A section

:::table (label := "What the table is")
* * Header
  * Header
* * Row heading
  * Cell
:::
```

To publish it, import the file in `blog/TauCetiBlog.lean`, and list it in `blog/Main.lean` with a
one-line description (the build fails without one). The post's address is
`/blog/<year>-<month>-<day>-<title>/`, from its date and title. `scripts/build_blog.sh` builds the
section (it needs [elan](https://github.com/leanprover/elan)); `blog/TauCetiBlog/Theme.lean` lays
out the posts inside the top bar and footer that `scripts/build_site.py --blog-shell` renders, so
they match every other page. To preview:

```bash
scripts/build_blog.sh _blog
python3 scripts/build_site.py --blog _blog
```

The migration's browser regressions run with `npm ci`, `npx playwright install --with-deps chromium`,
`python3 -m unittest discover -s tests`, and `npm test`. They exercise the generated `/ci/` page,
pagination, PR lookup, independent source failures, desktop/mobile layout, audit tables and
the growth chart's keyboard and touch tooltips.

## Local preview

```bash
git clone https://github.com/TauCetiProject/TauCeti.git /tmp/TauCeti
git clone https://github.com/TauCetiProject/TauCetiRoadmap.git /tmp/TauCetiRoadmap
SKIP_PRS=1 scripts/build_static.sh /tmp/TauCeti /tmp/TauCetiRoadmap data/static   # needs an authenticated gh
python3 scripts/build_data.py --tauceti-repo /tmp/TauCeti
python3 scripts/goals.py --roadmap-repo /tmp/TauCetiRoadmap
python3 scripts/build_site.py
python3 -m http.server -d _site 8765
```

The review app is always included, reading its data from `--review-data` (default
`$REVIEW_DATA_URL`). To include the Atlas, build it and pass its output:

```bash
scripts/build_atlas.sh /tmp/atlas-data /tmp/atlas-out
python3 scripts/build_site.py --atlas /tmp/atlas-out
```

With the Atlas in `_site`, the home page's picture can be made again locally (it needs Playwright's
Chromium and Pillow); `--png` also keeps the screenshot:

```bash
python3 -m pip install -r scripts/requirements-hero.txt && python3 -m playwright install chromium
python3 scripts/atlas_hero.py _site static/img/atlas-mathlib.webp
```

`build_data.py --skip-prs` skips the pull-request walk; without `--tauceti-repo` it skips the
line-count history, and the growth page falls back to the chart in `static/`. `SKIP_PRS=1` leaves
out the pull-request walk and everything drawn from it (`pr-stats.json`, `pipeline-health.json`, the
contributor charts), so `build_data.py` also needs `--skip-prs` unless `data/static/` already has them.
