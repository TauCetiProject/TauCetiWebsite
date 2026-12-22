#!/usr/bin/env python3
"""Generate data/ecosystem.json, the state of every library drawn on ecosystem.html.

The libraries are named in ecosystem/libraries.json. This reads each one's toolchain, Lake dependencies,
size and tags from GitHub, and the overlap reports people registered (issues labelled overlap-report) or
announced (in a Zulip topic). From these come its place on the map (ecosystem_layout.py), its state, which
decides how it looks (ecosystem.css):

  foundation  Mathlib, CSLib, Tau Ceti, PhysLib
  home        it depends on Tau Ceti
  moving      it does not yet, and a live pull request (updated lately, no conflicts) adds the dependency
  away        neither

and what it needs, with a prompt for each need:

  outdated   its toolchain is older than the last two stable Lean releases
  moving     that pull request, to be landed
  adopt      it does not depend on Tau Ceti, and could; with the stale pull requests for it, if any
  overlaps   it depends on Tau Ceti; the overlap reports known for it, or that there is no recent one

Private repositories are never written, whatever the token can read.

The Zulip topic is read without a key when its channel is web-public, and otherwise as the bot
$ZULIP_EMAIL with $ZULIP_API_KEY; with neither, only the issues are read.

Lines of code are the bytes of Lean GitHub reports, at every run, over the bytes per line of a sample of the
library's files, which is kept in data/cache and taken again after a month.

Usage: GH_TOKEN=... python3 scripts/ecosystem.py [--out data/ecosystem.json]
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ecosystem_graph import layout  # noqa: E402
from ecosystem_layout import arrange  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://taucetiproject.org/"
BATCH = 12
LAKE = (("toml", "lakefile.toml"), ("lean", "lakefile.lean"), ("manifest", "lake-manifest.json"))
ACCEPTED = {"OWNER", "MEMBER", "COLLABORATOR"}
YEAR_NAME = re.compile(r"(pre)?\d{4}s?")
VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-rc(\d+))?$")


def token() -> str:
    t = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    return t or subprocess.check_output(["gh", "auth", "token"], text=True).strip()


def graphql(query: str, tok: str) -> dict:
    req = urllib.request.Request("https://api.github.com/graphql", json.dumps({"query": query}).encode(),
                                 {"Authorization": f"Bearer {tok}", "User-Agent": "tauceti-website"})
    for wait in (3, 10, None):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                answer = json.load(r)
            break
        except urllib.error.HTTPError as e:  # GitHub drops a query now and then
            if e.code < 500 or wait is None:
                raise
            time.sleep(wait)
    # A repository that is gone gives an error and a null beside the others' data.
    bad = [e for e in answer.get("errors", []) if e.get("type") != "NOT_FOUND"]
    if bad or not answer.get("data"):
        raise RuntimeError(f"GitHub: {bad or answer}")
    return answer["data"]


# --- Lean versions ---

def version(toolchain: str | None):
    """A sortable version of "leanprover/lean4:v4.36.0-rc2"; a release sorts after its candidates."""
    m = VERSION.search((toolchain or "").strip())
    return (int(m[1]), int(m[2]), int(m[3]), int(m[4]) if m[4] else 10**6) if m else None


def oldest_supported(tags: list[str]) -> str:
    """The first release of the older of the last two stable series: v4.36.0 when v4.37.1 is out."""
    stable = [v for v in map(version, tags) if v and v[3] == 10**6]
    series = sorted({v[:2] for v in stable})[-2:]
    return "v{}.{}.0".format(*series[0])


def upgrade_target(*tag_lists: list[str]) -> str:
    """The newest v4.X.0 that every one of these repositories has tagged."""
    common = set.intersection(*(set(t) for t in tag_lists))
    done = [t for t in common if (v := version(t)) and v[2] == 0 and v[3] == 10**6]
    return max(done, key=version)


def is_outdated(toolchain: str | None, oldest: str, oldest_date: str) -> bool | None:
    if v := version(toolchain):
        return v < version(oldest)
    if m := re.search(r"nightly-(\d{4}-\d\d-\d\d)", toolchain or ""):
        return m[1] < oldest_date
    return None


# --- repositories ---

def repo_query(repo: str, path: str = "") -> str:
    owner, name = repo.split("/")
    chain = json.dumps(path + "lean-toolchain")
    files = " ".join(f'{k}: object(expression: {json.dumps(f"HEAD:{path}{f}")}) {{ ... on Blob {{ text }} }}' for k, f in (("toolchain", "lean-toolchain"), *LAKE))
    return (f"repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ nameWithOwner description isPrivate isArchived "
            f"stargazerCount pushedAt languages(first: 20, orderBy: {{field: SIZE, direction: DESC}}) {{ edges {{ size node {{ name }} }} }} tags: refs(refPrefix: \"refs/tags/\", query: \"v4.\", first: 100, "
            f"orderBy: {{field: TAG_COMMIT_DATE, direction: DESC}}) {{ nodes {{ name }} }} {files} "
            f"past: defaultBranchRef {{ target {{ ... on Commit {{ history(path: {chain}, first: 40) {{ nodes {{ file(path: {chain}) {{ object "
            f"{{ ... on Blob {{ text }} }} }} }} }} }} }} }} }}")


def packages(node: dict) -> set[str]:
    """The Lake packages a repository uses, directly or not, in lower case."""
    text = lambda k: (node.get(k) or {}).get("text") or ""
    found = set()
    try:
        found = {p["name"].strip("«»").lower() for p in json.loads(text("manifest")).get("packages", [])}
    except (ValueError, KeyError, AttributeError):
        pass
    if re.search(r"(?i)github\.com/TauCetiProject/TauCeti\b(?!\w)", text("toml") + text("lean")):
        found.add("tauceti")
    return found


def required(node: dict) -> set[str]:
    """The GitHub repositories a repository's Lake manifest requires itself, not through another, in lower case."""
    try:
        found = json.loads((node.get("manifest") or {}).get("text") or "{}").get("packages", [])
    except ValueError:
        return set()
    urls = (re.search(r"(?i)github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", p.get("url") or "") for p in found if not p.get("inherited"))
    return {m[1].lower() for m in urls if m}


def toolchains_used(node: dict) -> set[str]:
    """The Lean releases and release candidates a repository's default branch has been on."""
    commits = (((node.get("past") or {}).get("target") or {}).get("history") or {}).get("nodes") or []
    texts = [((c.get("file") or {}).get("object") or {}).get("text") or "" for c in commits]
    return {t.strip().split(":")[-1] for t in texts if version(t)}


def lean_bytes(node: dict) -> int:
    return sum(e["size"] for e in (node.get("languages") or {}).get("edges", []) if e["node"]["name"].startswith("Lean"))


def moves(repos: list[str], since: str, tok: str) -> dict[str, list[dict]]:
    """The open pull requests of each repository that add Tau Ceti to its dependencies: those that mention
    it and whose own Lake files require it, live ones first, then latest first. One that conflicts, or was last updated
    before since, is stale."""
    named, out = [], {}
    ask = lambda parts: graphql("query {" + " ".join(parts) + "}", tok)
    of = lambda repo: "repository(owner: {}, name: {})".format(*map(json.dumps, repo.split("/")))
    for i in range(0, len(repos), 25):
        data = ask([f"r{j}: {of(r)} {{ pullRequests(states: OPEN, first: 40, orderBy: {{field: UPDATED_AT, direction: DESC}}) "
                    "{ nodes { number title bodyText url isDraft updatedAt } } }" for j, r in enumerate(repos[i:i + 25])])
        for j, r in enumerate(repos[i:i + 25]):
            named += [(r, p) for p in ((data.get(f"r{j}") or {}).get("pullRequests") or {}).get("nodes", [])
                      if re.search(r"(?i)\btau\s?ceti", p["title"] + "\n" + p["bodyText"])]
    for i in range(0, len(named), 25):
        part = named[i:i + 25]
        data = ask([f"p{j}: {of(r)} {{ pullRequest(number: {p['number']}) {{ mergeable }} "
                    + " ".join(f'{k}: object(expression: "refs/pull/{p["number"]}/head:{f}") {{ ... on Blob {{ text }} }}' for k, f in LAKE) + " }"
                    for j, (r, p) in enumerate(part)])
        for j, (r, p) in enumerate(part):
            head = data.get(f"p{j}") or {}
            if "tauceti" in packages(head):
                day, conflicts = p["updatedAt"][:10], (head.get("pullRequest") or {}).get("mergeable") == "CONFLICTING"
                out.setdefault(r, []).append({"url": p["url"], "title": p["title"], "draft": p["isDraft"], "updated": day, "conflicts": conflicts, "stale": conflicts or day < since})
    for pulls in out.values():
        pulls.sort(key=lambda p: p["updated"], reverse=True)
        pulls.sort(key=lambda p: p["stale"])
    return out


def sample(repo: str, enough: int = 20_000_000, seconds: float = 25) -> float | None:
    """Bytes per line of a repository's Lean files, from the first of them in its archive."""
    size = lines = 0
    end = time.monotonic() + seconds
    try:
        with urllib.request.urlopen(f"https://codeload.github.com/{repo}/tar.gz/HEAD", timeout=20) as r, tarfile.open(fileobj=r, mode="r|gz") as tar:
            for f in tar:
                if f.isfile() and f.name.endswith(".lean"):
                    text = tar.extractfile(f).read()
                    size, lines = size + len(text), lines + text.count(b"\n")
                if size >= enough or time.monotonic() > end:
                    break
    except (OSError, tarfile.TarError, EOFError) as e:
        print(f"::warning::{repo} could not be sampled for its lines: {e}", file=sys.stderr)
    return round(size / lines, 2) if lines else None


def bytes_per_line(repos: list[str], cache: Path, seconds: float = 60, days: int = 30) -> dict[str, float]:
    """From the cache, after sampling the libraries that are new or were sampled longest ago, for a limited
    time; the others wait for the next run, a new one without its lines until then."""
    try:
        known = json.loads(cache.read_text())
    except (OSError, ValueError):
        known = {}
    today, end = dt.date.today(), time.monotonic() + seconds
    due = sorted((r for r in repos if r not in known or known[r]["date"] < (today - dt.timedelta(days=days)).isoformat()),
                 key=lambda r: known.get(r, {}).get("date", ""))
    with ThreadPoolExecutor(8) as ex:
        for repo, ratio in zip(due, ex.map(lambda r: sample(r) if time.monotonic() < end else None, due)):
            if ratio:
                known[repo] = {"date": today.isoformat(), "bytes_per_line": ratio}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({r: known[r] for r in sorted(known) if r in repos}, indent=1) + "\n")
    return {r: known[r]["bytes_per_line"] for r in repos if r in known}


def requirements(node: dict, org: str) -> dict[str, str]:
    """The repositories of the same organization its lakefile requires, in lower case, with the commits."""
    text = lambda k: (node.get(k) or {}).get("text") or ""
    out = {}
    for block in re.split(r"(?m)^\s*\[\[?|^\s*require\b", re.sub(r"(?m)^\s*(#|--).*$", "", text("toml") + "\n" + text("lean"))):
        if m := re.search(rf"(?i)github\.com/{re.escape(org)}/([\w.-]+)", block):
            rev = re.search(r"\b[0-9a-f]{40}\b", block)
            out[m[1].lower().removesuffix(".git")] = rev[0] if rev else ""
    return out


def pin_dates(org: str, pins: dict[tuple[str, str], str], tok: str) -> dict[tuple[str, str], str]:
    """When each required commit was made. pins: (library, required) -> commit."""
    known = sorted((k, rev) for k, rev in pins.items() if rev)
    out = {}
    for i in range(0, len(known), 50):
        part = known[i:i + 50]
        data = graphql("query {" + " ".join(f'r{j}: repository(owner: {json.dumps(org)}, name: {json.dumps(k[1])}) {{ object(oid: "{rev}") '
                                            f'{{ ... on Commit {{ committedDate }} }} }}' for j, (k, rev) in enumerate(part)) + "}", tok)
        out |= {k: ((data[f"r{j}"] or {}).get("object") or {}).get("committedDate", "") for j, (k, _) in enumerate(part)}
    return out


def draw_org(panel: dict, libraries: list[dict], nodes: dict[str, dict], tok: str) -> None:
    """Place an organization's libraries, as their dependency graph, in its box."""
    libs = {l["id"]: l for l in libraries}
    pins = {(i, d): rev for i, l in libs.items() for d, rev in requirements(nodes[l["repo"]], panel["org"]).items() if d in libs and d != i}
    deps = {i: {d for a, d in pins if a == i} for i in libs}
    x, y, w, h = panel["box"]
    graph = layout(deps, pin_dates(panel["org"], pins, tok), [x + 14, y + 44, w - 28, h - 60])
    for i, l in libs.items():
        l["box"] = graph["at"][i]
        l["name"] = l["name"].replace("-", " ").capitalize()
    panel["edges"] = graph["edges"]


def fetch_repos(wanted: list[tuple[str, str]], tok: str) -> dict[str, dict]:
    chunks = [wanted[i:i + BATCH] for i in range(0, len(wanted), BATCH)]

    def run(chunk):
        data = graphql("query {" + " ".join(f"r{i}: {repo_query(*w)}" for i, w in enumerate(chunk)) + "}", tok)
        return [(chunk[int(k[1:])][0], v) for k, v in data.items() if v and not v["isPrivate"]]
    with ThreadPoolExecutor(4) as ex:
        return {repo: node for part in ex.map(run, chunks) for repo, node in part}


def org_repos(org: str, tok: str) -> list[dict]:
    out, after = [], "null"
    while True:
        d = graphql(f'query {{ organization(login: {json.dumps(org)}) {{ repositories(first: 100, after: {after}, privacy: PUBLIC, '
                    f'orderBy: {{field: NAME, direction: ASC}}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ '
                    f'nameWithOwner name isArchived isPrivate }} }} }} }}', tok)["organization"]["repositories"]
        out += [n for n in d["nodes"] if not n["isPrivate"] and not n["isArchived"]]
        if not d["pageInfo"]["hasNextPage"]:
            return out
        after = json.dumps(d["pageInfo"]["endCursor"])


def paper_toolchains(repo: str) -> Counter:
    """How many of a per-period repository's packages (one per paper) are on each toolchain. The file
    list of the larger ones is too long for GitHub's API, so this reads a clone without file contents."""
    with tempfile.TemporaryDirectory() as tmp:
        git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, text=True, timeout=120).stdout
        git("clone", "--quiet", "--depth", "1", "--filter=blob:none", "--no-checkout", f"https://github.com/{repo}.git", ".")
        blobs = Counter(line.split()[2] for line in git("ls-tree", "-r", "HEAD").splitlines() if line.endswith("lean-toolchain"))
        out = Counter()
        for blob, n in blobs.items():
            out[git("cat-file", "-p", blob).strip().split(":")[-1]] += n
        return out


def period_order(label: str) -> int:
    return int(re.search(r"\d{4}", label)[0]) - (1 if label.startswith("pre") else 0)


# --- overlap reports ---

def issue_fields(body: str) -> dict[str, str]:
    """The answers of an issue form, by lower-case heading."""
    parts = re.split(r"^### +(.+?) *$", (body or "").replace("\r", ""), flags=re.M)
    return {k.strip().lower(): v.strip() for k, v in zip(parts[1::2], parts[2::2])}


def parse_report(issue: dict) -> tuple[str, dict] | None:
    """(library, report) from an overlap-report issue. A report is shown when its author belongs to the
    project or a maintainer labelled it `accepted`: agents are pointed at what is listed here."""
    labels = {n["name"] for n in issue["labels"]["nodes"]}
    if issue["authorAssociation"] not in ACCEPTED and "accepted" not in labels:
        return None
    f = issue_fields(issue["body"])
    library = f.get("library", "").removeprefix("https://github.com/").strip("/ ")
    url, date = f.get("report", ""), f.get("date of the comparison", "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", library) or not re.fullmatch(r"https://[^\s<>\"']+", url):
        return None
    try:
        date = dt.date.fromisoformat(date).isoformat()
    except ValueError:
        date = issue["createdAt"][:10]
    return library.lower(), {"url": url, "date": min(date, issue["createdAt"][:10]), "by": (issue["author"] or {}).get("login"),
                             "issue": issue["url"]}


def fetch_reports(repo: str, tok: str) -> dict[str, list[dict]]:
    owner, name = repo.split("/")
    nodes = graphql(f'query {{ repository(owner: "{owner}", name: "{name}") {{ issues(first: 100, labels: ["overlap-report"], states: OPEN, '
                    f'orderBy: {{field: CREATED_AT, direction: DESC}}) {{ nodes {{ url createdAt body authorAssociation author {{ login }} '
                    f'labels(first: 20) {{ nodes {{ name }} }} }} }} }} }}', tok)["repository"]["issues"]["nodes"]
    out: dict[str, list[dict]] = {}
    for parsed in map(parse_report, nodes):
        if parsed:
            out.setdefault(parsed[0], []).append(parsed[1])
    return out


# "Overlap report for org/repo, 2026-12-22: https://...", with or without a date, Markdown links and emphasis.
ANNOUNCED = re.compile(r"(?im)^\W*overlap report for \W*(?:https://github\.com/)?([\w.-]+/[\w.-]+?)(?:\]\([^)\s]*\))?[`*]*"
                       r"(?:,? *(\d{4}-\d\d-\d\d))?[`*]*:[ *]*(?:\[[^\]\n]*\]\()?<?(https://[^\s<>\"')]+)")


def announced(message: dict, accepted_by: set[int]) -> list[tuple[str, dict]]:
    """The reports a Zulip message announces, if someone trusted wrote it or marked it with a check. Only the
    library, address and date are kept: the channel may be private, and this is published."""
    trusted = {message["sender_id"]} | {r["user_id"] for r in message["reactions"] if r["emoji_name"] in ("check", "check_mark")}
    if not trusted & accepted_by:
        return []
    posted = dt.datetime.fromtimestamp(message["timestamp"], dt.timezone.utc).date().isoformat()
    out = []
    for library, date, url in ANNOUNCED.findall(message["content"]):
        try:
            date = min(dt.date.fromisoformat(date).isoformat(), posted)
        except ValueError:
            date = posted
        out.append((library.lower(), {"url": url.rstrip(".,;"), "date": date}))
    return out


def fetch_announced(zulip: dict) -> list[tuple[str, dict]]:
    """The reports announced in the topic. One that cannot be read for want of a key is skipped; any other
    failure is an error, so that the page keeps the reports it had."""
    narrow = [{"operator": "channel", "operand": zulip["channel_id"]}, {"operator": "topic", "operand": zulip["topic"]}]

    def read(path, narrow, headers):
        query = urllib.parse.urlencode({"anchor": "newest", "num_before": 1000, "num_after": 0, "apply_markdown": "false", "narrow": json.dumps(narrow)})
        with urllib.request.urlopen(urllib.request.Request(f"{zulip['site']}/{path}?{query}", headers=headers), timeout=30) as r:
            return json.load(r)["messages"]
    agent = {"User-Agent": "tauceti-website"}
    email, key = os.environ.get("ZULIP_EMAIL"), os.environ.get("ZULIP_API_KEY")
    if email and key:
        login = base64.b64encode(f"{email}:{key}".encode()).decode()
        messages = read("api/v1/messages", narrow, agent | {"Authorization": f"Basic {login}"})
        if not messages:  # what Zulip answers, without an error, to a bot that is not in a private channel
            print("::warning::the Zulip topic looks empty; is the bot subscribed to its channel?", file=sys.stderr)
    else:
        try:
            messages = read("json/messages", [{"operator": "channels", "operand": "web-public"}] + narrow, agent)
        except urllib.error.HTTPError as e:
            if e.code not in (400, 401, 403):
                raise
            print("::warning::the Zulip channel is not web-public and there is no ZULIP_API_KEY; only registered reports are listed", file=sys.stderr)
            return []
    return [r for m in messages for r in announced(m, set(zulip["accepted_by"]))]


def merge_reports(registered: dict[str, list[dict]], others: list[tuple[str, dict]]) -> dict[str, list[dict]]:
    """All reports by library, newest first, each address once; a registered one says more, so it wins."""
    out = {k: list(v) for k, v in registered.items()}
    for library, report in others:
        if all(report["url"] != r["url"] for r in out.setdefault(library, [])):
            out[library].append(report)
    return {k: sorted(v, key=lambda r: r["date"], reverse=True) for k, v in out.items()}


# --- what a library needs ---

def needs(lib: dict, ctx: dict) -> list[dict]:
    """The things to do about a library, most pressing first, each with its prompt."""
    repo, out = lib["repo"], []
    if lib["outdated"]:
        out.append({"kind": "outdated", "text": f"On {lib['toolchain']}, older than the last two stable Lean releases.",
                    "prompt": f"/goal Update {repo} to the {ctx['target']} toolchain, and publish a tag."})
    if lib.get("exempt") or lib.get("period"):
        return out
    if pulls := lib.get("pulls"):
        urls = " and ".join(p["url"] for p in pulls[:3])
        it, adds = ("them", "add") if len(pulls[:3]) > 1 else ("it", "adds")
        if pulls[0]["stale"]:
            out.append({"kind": "adopt", "text": "Does not depend on Tau Ceti yet. Work on this has stalled in:", "pulls": pulls[:3],
                        "prompt": f"/goal Please revive {urls}, which {adds} Tau Ceti as a dependency to {repo}: bring {it} up to date with the default branch, "
                                  f"resolve conflicts, fix what CI and reviewers find, and help land {it}. After that's merged, prepare PRs refactoring the "
                                  "library to use material from Tau Ceti."})
        else:
            out.append({"kind": "moving", "text": "An open pull request moves it to Tau Ceti:", "pulls": pulls[:1],
                        "prompt": f"/goal Please help land {pulls[0]['url']}, which adds Tau Ceti as a dependency to {repo}: review it, and fix what its CI and reviewers find."})
        return out
    if not lib["tauceti"]:
        out.append({"kind": "adopt", "text": "Does not depend on Tau Ceti yet.",
                    "prompt": f"/goal Please add Tau Ceti as a dependency to {repo}. After that's merged, prepare PRs refactoring "
                              "the library to use material from Tau Ceti."})
        return out
    reports = lib["reports"]
    if reports and reports[0]["date"] >= ctx["reports_since"]:
        out.append({"kind": "reported", "text": "The most recent known overlap reports for this library:",
                    "prompt": f"/goal Please investigate the overlap reports for {repo} listed at {SITE}ecosystem.html#{lib['id']}, and prepare PRs, "
                              "according to the policies of this library, which refactor it to properly use the material available upstream."})
    else:
        post = (f" When it's ready, please post it in {ctx['zulip']} on Zulip, and register it" if ctx["zulip"] else " When it's ready, please register it")
        out.append({"kind": "unreported", "text": f"No overlap report against its upstream libraries in the last {ctx['max_age']} days.",
                    "prompt": f"/goal Please run the library overlaps skill at {SITE}library-overlaps.md on {repo}.{post} as that skill describes."})
    return out


def state(lib: dict) -> str:
    """Which of the four looks a library has; see the top of this file."""
    return "foundation" if lib.get("exempt") else "home" if lib.get("tauceti") else "moving" if any(not p["stale"] for p in lib.get("pulls", [])) else "away"


def describe(entry: dict, node: dict | None, ctx: dict, **extra) -> dict:
    """One library of the output, but for its place, from its entry and what GitHub says of it."""
    lib = {k: entry[k] for k in ("id", "repo", "name", "area", "size") if k in entry} | extra
    if node is None:
        return lib | {"missing": True, "needs": [], "state": state(lib)}
    chain = extra.get("toolchain") or ((node.get("toolchain") or {}).get("text") or "").strip().split(":")[-1] or None
    used = packages(node)
    lib.update(toolchain=chain, outdated=bool(is_outdated(chain, ctx["oldest"], ctx["oldest_date"])),
               tauceti=extra.get("tauceti", "tauceti" in used), uses=sorted(used & {"mathlib", "tauceti", "cslib", "physlib"}),
               stars=node["stargazerCount"], pushed=node["pushedAt"][:10], description=node["description"],
               tagged=chain in {t["name"] for t in node["tags"]["nodes"]}, reports=ctx["reports"].get(entry["repo"].lower(), []))
    if entry["repo"] in ctx["moves"] and not lib["tauceti"] and not lib.get("exempt"):
        lib["pulls"] = ctx["moves"][entry["repo"]]
    if ratio := ctx["bytes_per_line"].get(entry["repo"]):
        lib["lines"] = round(lean_bytes(node) / ratio)
        size, sampled = ctx["parts"].get(entry["repo"], (0, None))
        if sampled in ctx["bytes_per_line"]:
            lib["lines"] += round(size / ctx["bytes_per_line"][sampled])
    lib["needs"], lib["state"] = needs(lib, ctx), state(lib)
    return lib


def build(config: dict, tok: str, cache: Path) -> dict:
    lean = graphql('query { repository(owner: "leanprover", name: "lean4") { releases(first: 60, orderBy: {field: CREATED_AT, direction: DESC}) '
                   '{ nodes { tagName isPrerelease publishedAt } } } }', tok)["repository"]["releases"]["nodes"]
    stable = {r["tagName"]: r["publishedAt"][:10] for r in lean if not r["isPrerelease"]}
    oldest = oldest_supported(list(stable))

    members = {o["id"]: [{"id": r["name"].lower(), "repo": r["nameWithOwner"], "name": r["name"].replace("-", " ").capitalize(), "size": "node"}
                         for r in org_repos(o["org"], tok) if not any(r["name"].startswith(x) for x in o.get("exclude", []))] for o in config["orgs"]}
    y = config["papers"]
    periods = [r for r in org_repos(y["org"], tok) if r["name"].startswith(y["prefix"]) and YEAR_NAME.fullmatch(r["name"].removeprefix(y["prefix"]))]

    foundations = [e | {"size": "base"} for e in config["foundations"]]
    named = [{"size": "cell"} | e for e in config["libraries"]]
    entries = foundations + named + [e for m in members.values() for e in m]
    wanted = [(e["repo"], e.get("path", "")) for e in entries] + [(r["nameWithOwner"], "") for r in periods]
    with ThreadPoolExecutor(8) as ex:
        chains = ex.map(paper_toolchains, [r["nameWithOwner"] for r in periods])
        nodes = fetch_repos(wanted, tok)
        # An organization's libraries are its repositories with a Lean toolchain at the root.
        members = {o: [e for e in m if (nodes.get(e["repo"]) or {}).get("toolchain")] for o, m in members.items()}
        pulls = ex.submit(moves, [e["repo"] for e in named + [e for m in members.values() for e in m] if "tauceti" not in packages(nodes.get(e["repo"]) or {})],
                          (dt.date.today() - dt.timedelta(days=config["move_max_age_days"])).isoformat(), tok)
        # A library whose code is in several repositories: their bytes together, at the lines of the largest.
        parts = {e["repo"]: {r: lean_bytes(n) for r, n in fetch_repos([(r["nameWithOwner"], "") for r in org_repos(e["parts"].split("/")[0], tok)
                                                                       if r["nameWithOwner"].startswith(e["parts"])], tok).items()} for e in named if "parts" in e}
        largest = {repo: max(p, key=p.get) for repo, p in parts.items() if p}
        wanted += [(r, "") for r in largest.values()]
        nodes |= {r: {"languages": {"edges": [{"size": parts[repo][r], "node": {"name": "Lean"}}]}} for repo, r in largest.items()}
        ratios = ex.submit(bytes_per_line, [r for r in dict.fromkeys(w[0] for w in wanted) if r in nodes and lean_bytes(nodes[r])], cache)
        chains, pulls, ratios = list(chains), pulls.result(), ratios.result()
    # A library belongs on the map once it has kept up with Lean for a while. This only warns: the drawing is made by hand.
    for e in foundations + named:
        used = toolchains_used(nodes[e["repo"]]) if e["repo"] in nodes else None
        if used is not None and len(used) < config["min_toolchains"] and not e.get("young"):
            print(f"::warning::{e['repo']} has been on {len(used)} Lean toolchains, fewer than {config['min_toolchains']}", file=sys.stderr)
    tags = lambda repo: [t["name"] for t in nodes[repo]["tags"]["nodes"]]
    max_age = config["report_max_age_days"]
    ctx = {"parts": {repo: (sum(parts[repo].values()), r) for repo, r in largest.items()}, "moves": pulls, "bytes_per_line": ratios, "oldest": oldest, "oldest_date": stable[oldest], "zulip": config["zulip"]["link"], "max_age": max_age,
           "target": upgrade_target(tags("leanprover-community/mathlib4"), tags("TauCetiProject/TauCeti")),
           "reports": merge_reports(fetch_reports(config["report_repo"], tok), fetch_announced(config["zulip"])),
           "reports_since": (dt.date.today() - dt.timedelta(days=max_age)).isoformat()}

    one = lambda e, **k: describe(e, nodes.get(e["repo"]), ctx, **k)
    libs = [one(e, exempt=True) for e in foundations] + [one(e) for e in named]
    # What the libraries named here require of each other; the foundations are drawn, and so is an organization's own graph.
    ids = {l["repo"].lower(): l["id"] for l in libs if l["size"] != "base"}
    for l in libs:
        if l["size"] != "base" and (on := sorted(ids[r] for r in required(nodes.get(l["repo"]) or {}) & ids.keys() if ids[r] != l["id"])):
            l["builds_on"] = on
    for l in libs:
        if l["id"] == y["library"]:
            l["papers_above"] = True
    for r, chain in sorted(zip(periods, chains), key=lambda rc: period_order(rc[0]["name"].removeprefix(y["prefix"]))):
        if not chain:  # a year with no papers yet
            continue
        label = r["name"].removeprefix(y["prefix"])
        # The oldest toolchain any of its papers is on: each paper is a package of its own.
        libs.append(one({"id": r["name"], "repo": r["nameWithOwner"], "name": label, "size": "tiny"}, toolchain=min(chain, key=lambda c: version(c) or (0,)),
                        tauceti=True, period=True, papers=sum(chain.values()), year=period_order(label)))
    orgs, inside = [], {}
    for o in config["orgs"]:
        inside[o["id"]] = own = [one(e, group=o["id"]) for e in members[o["id"]]]
        org = {"id": o["id"], "org": o["org"], "name": o["name"], "count": len(own), "lines": sum(l.get("lines", 0) for l in own), "needs": []}
        late, without = sum(bool(l.get("outdated")) for l in own), sum(not l.get("tauceti") for l in own)
        if late and "note" not in o:
            org["needs"].append({"kind": "outdated", "text": f"{late} of {len(own)} libraries are on a toolchain older than the last two stable Lean releases.",
                                 "prompt": f"/goal Update the libraries of https://github.com/{o['org']} to the {ctx['target']} toolchain, "
                                           "starting from those the others require, and publish a tag of each."})
        if without and "note" not in o:
            org["needs"].append({"kind": "adopt", "text": f"{without} of {len(own)} libraries do not depend on Tau Ceti yet.",
                                 "prompt": f"/goal Please add Tau Ceti as a dependency to the libraries of https://github.com/{o['org']}, starting "
                                           "from those the others require. After that's merged, prepare PRs refactoring them to use material from Tau Ceti."})
        if "note" in o:  # someone is seeing to them
            for l in [org, *own]:
                l.update(note=o["note"], needs=[])
        # Outlined once, not once and again in every box.
        org["outdated"] = late > 0
        org["all_outdated"] = bool(own) and late == len(own)
        org["state"] = "away" if without else "home"
        orgs.append(org)
    drawing = arrange(libs, orgs)
    for org in orgs:
        draw_org(org, inside[org["id"]], nodes, tok)
        libs += inside[org["id"]]
    return {"generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "lean": {"latest": max(stable, key=version), "oldest_supported": oldest, "target": ctx["target"]},
            "report_max_age_days": max_age, **drawing, "views": [v | {"x": at} for v, at in zip(config["views"], drawing["views"])],
            "libraries": libs, "orgs": orgs}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "data/ecosystem.json")
    ap.add_argument("--config", type=Path, default=ROOT / "ecosystem/libraries.json")
    args = ap.parse_args()
    data = build(json.loads(args.config.read_text()), token(), args.out.parent / "cache/ecosystem-lines.json")
    libs = data["libraries"]
    for l in libs:
        if l.get("missing"):
            print(f"::warning::{l['repo']} is gone or private; the map shows it without a state", file=sys.stderr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(libs)} libraries, " + ", ".join(f"{n} {k}" for k, n in Counter(n["kind"] for l in libs for n in l["needs"]).items()))


if __name__ == "__main__":
    main()
