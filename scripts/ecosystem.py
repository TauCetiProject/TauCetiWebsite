#!/usr/bin/env python3
"""Generate data/ecosystem.json, the state of every library drawn on ecosystem.html.

The drawing is ecosystem/libraries.json, made by hand. This reads each library's toolchain, Lake
dependencies and tags from GitHub, and the overlap reports people registered (issues labelled
overlap-report) or announced (in a Zulip topic), and works out what each library needs, with a prompt for each need:

  outdated   its toolchain is older than the last two stable Lean releases
  adopt      it does not depend on Tau Ceti, and could
  overlaps   it depends on Tau Ceti; the overlap reports known for it, or that there is no recent one

Private repositories are never written, whatever the token can read.

The Zulip topic is read without a key when its channel is web-public, and otherwise as the bot
$ZULIP_EMAIL with $ZULIP_API_KEY; with neither, only the issues are read.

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
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ecosystem_graph import layout  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://taucetiproject.org/"
BATCH = 12
ACCEPTED = {"OWNER", "MEMBER", "COLLABORATOR"}
YEAR_NAME = re.compile(r"(pre)?\d{4}s?")
VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-rc(\d+))?$")


def token() -> str:
    t = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    return t or subprocess.check_output(["gh", "auth", "token"], text=True).strip()


def graphql(query: str, tok: str) -> dict:
    req = urllib.request.Request("https://api.github.com/graphql", json.dumps({"query": query}).encode(),
                                 {"Authorization": f"Bearer {tok}", "User-Agent": "tauceti-website"})
    with urllib.request.urlopen(req, timeout=60) as r:
        answer = json.load(r)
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
    files = " ".join(f'{k}: object(expression: {json.dumps(f"HEAD:{path}{f}")}) {{ ... on Blob {{ text }} }}' for k, f in
                     (("toolchain", "lean-toolchain"), ("toml", "lakefile.toml"), ("lean", "lakefile.lean"), ("manifest", "lake-manifest.json")))
    return (f"repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ nameWithOwner description isPrivate isArchived "
            f"stargazerCount pushedAt tags: refs(refPrefix: \"refs/tags/\", query: \"v4.\", first: 100, "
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


def toolchains_used(node: dict) -> set[str]:
    """The Lean releases and release candidates a repository's default branch has been on."""
    commits = (((node.get("past") or {}).get("target") or {}).get("history") or {}).get("nodes") or []
    texts = [((c.get("file") or {}).get("object") or {}).get("text") or "" for c in commits]
    return {t.strip().split(":")[-1] for t in texts if version(t)}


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


def draw_org(panel: dict, nodes: dict[str, dict], tok: str) -> None:
    """Place an organization's libraries as their dependency graph."""
    libs = {l["id"]: l for l in panel["libraries"]}
    pins = {(i, d): rev for i, l in libs.items() for d, rev in requirements(nodes[l["repo"]], panel["org"]).items() if d in libs and d != i}
    deps = {i: {d for a, d in pins if a == i} for i in libs}
    x, y, w, h = panel["box"]
    graph = layout(deps, pin_dates(panel["org"], pins, tok), [x + 14, y + 48, w - 28, h - 64])
    for i, l in libs.items():
        l["at"] = graph["at"][i]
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


def describe(entry: dict, node: dict | None, ctx: dict, **extra) -> dict:
    """One library of the output, from its place on the page and what GitHub says of it."""
    lib = {k: entry[k] for k in ("id", "repo", "name", "area", "box", "role", "style") if k in entry} | extra
    if entry.get("tauceti") == "exempt":
        lib["exempt"] = True
    if node is None:
        return lib | {"missing": True, "needs": []}
    chain = extra.get("toolchain") or ((node.get("toolchain") or {}).get("text") or "").strip().split(":")[-1] or None
    used = packages(node)
    lib.update(toolchain=chain, outdated=bool(is_outdated(chain, ctx["oldest"], ctx["oldest_date"])),
               tauceti=extra.get("tauceti", "tauceti" in used), uses=sorted(used & {"mathlib", "tauceti", "cslib", "physlib"}),
               stars=node["stargazerCount"], pushed=node["pushedAt"][:10], description=node["description"],
               tagged=chain in {t["name"] for t in node["tags"]["nodes"]}, reports=ctx["reports"].get(entry["repo"].lower(), []))
    lib["needs"] = needs(lib, ctx)
    return lib


def build(config: dict, tok: str) -> dict:
    lean = graphql('query { repository(owner: "leanprover", name: "lean4") { releases(first: 60, orderBy: {field: CREATED_AT, direction: DESC}) '
                   '{ nodes { tagName isPrerelease publishedAt } } } }', tok)["repository"]["releases"]["nodes"]
    stable = {r["tagName"]: r["publishedAt"][:10] for r in lean if not r["isPrerelease"]}
    oldest = oldest_supported(list(stable))

    panels = []
    for p in config["panels"]:
        libs = p.get("libraries")
        if "org" in p:
            libs = [{"id": r["name"].lower(), "repo": r["nameWithOwner"], "name": r["name"]} for r in org_repos(p["org"], tok)
                    if not any(r["name"].startswith(x) for x in p.get("exclude", []))]
        panels.append(p | {"libraries": libs})
    y = config["years"]
    periods = [r for r in org_repos(y["org"], tok) if r["name"].startswith(y["prefix"]) and YEAR_NAME.fullmatch(r["name"].removeprefix(y["prefix"]))]

    entries = config["libraries"] + [e for p in panels for e in p["libraries"]]
    wanted = [(e["repo"], e.get("path", "")) for e in entries] + [(r["nameWithOwner"], "") for r in periods]
    with ThreadPoolExecutor(8) as ex:
        chains = ex.map(paper_toolchains, [r["nameWithOwner"] for r in periods])
        nodes = fetch_repos(wanted, tok)
        chains = list(chains)
    # A library belongs on the map once it has kept up with Lean for a while. This only warns: the drawing is made by hand.
    for e in config["libraries"] + [e for p in config["panels"] for e in p.get("libraries", [])]:
        used = toolchains_used(nodes[e["repo"]]) if e["repo"] in nodes else None
        if used is not None and len(used) < config["min_toolchains"] and not e.get("young"):
            print(f"::warning::{e['repo']} has been on {len(used)} Lean toolchains, fewer than {config['min_toolchains']}", file=sys.stderr)
    tags = lambda repo: [t["name"] for t in nodes[repo]["tags"]["nodes"]]
    max_age = config["report_max_age_days"]
    ctx = {"oldest": oldest, "oldest_date": stable[oldest], "zulip": config["zulip"]["link"], "max_age": max_age,
           "target": upgrade_target(tags("leanprover-community/mathlib4"), tags("TauCetiProject/TauCeti")),
           "reports": merge_reports(fetch_reports(config["report_repo"], tok), fetch_announced(config["zulip"])),
           "reports_since": (dt.date.today() - dt.timedelta(days=max_age)).isoformat()}

    one = lambda e, **k: describe(e, nodes.get(e["repo"]), ctx, **k)
    out_panels = []
    for p in panels:
        # An organization's libraries are its repositories with a Lean toolchain at the root.
        libs = [one(e) for e in p["libraries"] if "org" not in p or (nodes.get(e["repo"]) or {}).get("toolchain")]
        panel = {k: p[k] for k in ("id", "title", "box", "columns", "org") if k in p} | {"libraries": libs, "needs": []}
        if "org" in p:
            late, without = (sum(1 for l in libs if any(n["kind"] == k for n in l["needs"])) for k in ("outdated", "adopt"))
            if late:
                panel["needs"].append({"kind": "outdated", "text": f"{late} of {len(libs)} libraries are on a toolchain older than the last two stable Lean releases.",
                                       "prompt": f"/goal Update the libraries of https://github.com/{p['org']} to the {ctx['target']} toolchain, "
                                                 "starting from those the others require, and publish a tag of each."})
            if without:
                panel["needs"].append({"kind": "adopt", "text": f"{without} of {len(libs)} libraries do not depend on Tau Ceti yet.",
                                       "prompt": f"/goal Please add Tau Ceti as a dependency to the libraries of https://github.com/{p['org']}, starting "
                                                 "from those the others require. After that's merged, prepare PRs refactoring them to use material from Tau Ceti."})
            draw_org(panel, nodes, tok)
        out_panels.append(panel)
    years = []
    for r, chain in sorted(zip(periods, chains), key=lambda rc: period_order(rc[0]["name"].removeprefix(y["prefix"]))):
        if not chain:  # a year with no papers yet
            continue
        label = r["name"].removeprefix(y["prefix"])
        entry = {"id": r["name"], "repo": r["nameWithOwner"], "name": label}
        # The oldest toolchain any of its papers is on: each paper is a package of its own.
        oldest_chain = min(chain, key=lambda c: version(c) or (0,))
        years.append(one(entry, toolchain=oldest_chain, tauceti=True, period=True, papers=sum(chain.values())))
    return {"generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "lean": {"latest": max(stable, key=version), "oldest_supported": oldest, "target": ctx["target"]},
            "report_max_age_days": max_age, **{k: config[k] for k in ("size", "views", "view_width", "frontier_x")},
            "libraries": [one(e) for e in config["libraries"]], "panels": out_panels, "years": {"box": y["box"], "libraries": years}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "data/ecosystem.json")
    ap.add_argument("--config", type=Path, default=ROOT / "ecosystem/libraries.json")
    args = ap.parse_args()
    data = build(json.loads(args.config.read_text()), token())
    libs = data["libraries"] + [l for p in data["panels"] for l in p["libraries"]] + data["years"]["libraries"]
    for l in libs:
        if l.get("missing"):
            print(f"::warning::{l['repo']} is gone or private; the map shows it without a state", file=sys.stderr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(libs)} libraries, " + ", ".join(f"{n} {k}" for k, n in Counter(n["kind"] for l in libs for n in l["needs"]).items()))


if __name__ == "__main__":
    main()
