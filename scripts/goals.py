#!/usr/bin/env python3
"""Generate the data of the goal pages, goals.html and goal.html, from the roadmap repository.

A goal (goals/README.md in TauCetiRoadmap) names the roadmap sections someone wants formalized. The
branch `lists` there carries, for each goals/NAME.toml, the generated goals/NAME-items.md: every
section the goal needs, with what it needs. This reads both from one commit of that branch, and the
roadmaps' READMEs at the same commit to link each section to its place in them.

Writes into data/ (or --out), all of it or nothing:

  goals.json        every goal: its description, roots and counts, and the commit it was read from
  goals/NAME.json   one goal's items by roadmap: title, state, needs, link; and the ones ready to work on

A section's state comes from one step, the function `build` is given as `states`. Today that is
`published_states`, the marks of the lists themselves. The project's rule for a section's state is
`tauceti_tools.section_state.effective`, over the pull requests' target markers, credits, assessments
and migrations; to use it, pass a function that returns its `status` and `unlocks_dependants` for
each item, with a `basis` saying to a reader what the states rest on. Nothing after that step decides
a state. Those records are not all here to read: the pull requests' markers take a walk of both
forges, with proof that each landed, which only TauCetiWorker does.

Usage:
  python3 scripts/goals.py --roadmap-repo CLONE [--ref origin/lists] [--out data]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tomllib
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

FORMAT = re.compile(r"<!--\s*tauceti-targets:v([0-9]+)\s*-->")
FP_RULE = re.compile(r"<!--\s*fingerprint-rule:\s*([0-9]+)\s*-->")
AREA = re.compile(r"## (\S+)\s*$")
ITEM = re.compile(r"- \[([ ~xX])\] `([^`]+)` — (.*?)(?: \(([^()]*)\))?\s*$")
GOAL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
FORMATS = (1, 2)

# section_state's statuses, and `unrecorded`: a v2 list says nothing about a section it does not hold
# or archive, which is not the same as saying that it is open. Nor does a list of unknown format.
STATUSES = ("done", "in-flight", "provisional", "held", "open", "unrecorded")
GROUP = {"done": "done", "in-flight": "progress", "provisional": "progress", "held": "held",
         "open": "open", "unrecorded": "unrecorded"}
GROUPS = ("done", "progress", "held", "open", "unrecorded")


class State(NamedTuple):
    status: str
    unlocks: bool


@dataclass(frozen=True)
class Item:
    key: str
    area: str
    title: str
    mark: str
    needs: tuple[str, ...]
    held: str | None
    archived: bool
    partial: str | None
    fp: str | None


@dataclass(frozen=True)
class GoalList:
    format: int | None  # None when not known
    fp_rule: int | None
    assignable: bool
    items: tuple[Item, ...]


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# ---------- the lists ----------

def list_format(text: str) -> int | None:
    """The format a list's marker names; None for a list without one, which no worker takes work from."""
    m = FORMAT.search(text)
    if m and int(m.group(1)) not in FORMATS:
        raise ValueError(f"list format v{m.group(1)} is not one this reads ({', '.join(f'v{f}' for f in FORMATS)})")
    return int(m.group(1)) if m else None


def parse_list(text: str, unmarked: int | None = None) -> GoalList:
    """The items of a goals/NAME-items.md. `unmarked` is the format of a list that carries no marker, if known."""
    marked = list_format(text)
    rule = FP_RULE.search(text)
    items, seen, area = [], set(), None
    for n, line in enumerate(text.splitlines(), 1):
        heading = AREA.match(line)
        if heading:
            area = heading.group(1)
        if area is None or not re.match(r"\s*- \[", line):
            continue
        m = ITEM.match(line)
        if not m:
            raise ValueError(f"line {n} is not an item: {line[:120]}")
        mark, key, title, meta = m.groups()
        clauses: dict[str, str] = {}
        for clause in filter(None, (c.strip() for c in (meta or "").split(";"))):
            name, _, value = clause.partition(":")
            if name in clauses:
                raise ValueError(f"line {n} has two `{name}:` clauses")
            clauses[name] = value.strip()
        if key in seen:
            raise ValueError(f"line {n}: a second item `{key}`")
        seen.add(key)
        needs = clauses.get("needs", "none")
        items.append(Item(
            key=key, area=area, title=title, mark=mark.lower(),
            needs=() if needs.lower() == "none" else tuple(dict.fromkeys(s.strip().strip("`") for s in needs.split(","))),
            held=clauses.get("held"), archived="archived" in clauses, partial=clauses.get("partial"),
            fp=clauses.get("fp")))
    missing = sorted({s for it in items for s in it.needs} - seen)
    if missing:
        raise ValueError(f"needs name no item: {', '.join(missing[:5])}")
    if not items:
        raise ValueError("no items")
    return GoalList(marked or unmarked, int(rule.group(1)) if rule else None, marked is not None, tuple(items))


# ---------- the state of each section ----------

PUBLISHED = (
    "A section counts as done when its roadmap is archived as complete or the goal’s published list marks it done. "
    "The pull requests, credits and assessments that workers also go by are not read here yet, so a section shown as "
    "open or ready may already be claimed, under review or in the library, and in progress counts only what the list "
    "itself marks.")


def published_states(goal: GoalList) -> dict[str, State]:
    """Each item's state as its list publishes it, and nothing inferred beyond that. An item without a mark is
    open only in a list known to have format 1."""
    out = {}
    for it in goal.items:
        if it.mark == "x":
            out[it.key] = State("done", True)
        elif it.held is not None:
            out[it.key] = State("held", False)
        elif it.mark == "~":
            out[it.key] = State("in-flight", False)
        else:
            out[it.key] = State("open" if goal.format == 1 else "unrecorded", False)
    return out


def group_of(item: Item, state: State) -> str:
    """The count an item falls in. A hold is about scheduling, not evidence, so a done section stays done."""
    if state.status != "done" and item.held is not None:
        return "held"
    return GROUP[state.status]


# ---------- links into the READMEs ----------

def github_anchor(heading: str) -> str:
    """The fragment GitHub gives a heading, before the suffix that tells repeated ones apart."""
    text = re.sub(r"[`*]", "", heading).strip().lower()
    kept = (c for c in text if c in " -" or unicodedata.category(c)[0] in "LM" or unicodedata.category(c) in ("Nd", "Pc"))
    return "".join(kept).replace(" ", "-")


def letters(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


class Readme:
    """Where a README defines the sections a list names: a heading's anchor, else a line."""

    HEADING = re.compile(r" {0,3}#{1,6}\s+(.*?)\s*#*\s*$")
    # What GitHub renders into other text than its source, so that its anchor cannot be read off it.
    RENDERED = re.compile(r"[$<\[&]")
    OWN_ID = re.compile(r"(?:§\s*)?(Layer\s+)?([A-Za-z0-9][\w.-]*?)[.:,]?(?:\s|$)")
    LAST_IDS = re.compile(r"\(([\w.-]+(?:, [\w.-]+)*)\)$")
    BOLD = re.compile(r"\s*(?:[-*]\s+)?\*\*§?\s*([A-Za-z0-9][\w.-]*?)[.:,]?(?:\s|\*\*)")

    def __init__(self, text: str):
        self.headings: dict[str, str | int] = {}
        self.lines: list[tuple[int, str]] = []
        self.heading_ids: dict[str, set[str | int]] = {}
        self.bold_ids: dict[str, set[str | int]] = {}
        fence, used = None, Counter()
        for n, line in enumerate(text.splitlines(), 1):
            f = re.match(r"\s*(`{3,}|~{3,})([^`]*)$", line)
            if fence:
                if f and f.group(1).startswith(fence) and not f.group(2).strip():
                    fence = None
                continue
            if f:
                fence = f.group(1)
                continue
            h = self.HEADING.match(line)
            if not h:
                self.lines.append((n, letters(line)))
                bold = self.BOLD.match(line)
                if bold:
                    self.bold_ids.setdefault(bold.group(1), set()).add(n)
                continue
            anchor = github_anchor(h.group(1))
            repeat = used[anchor]
            used[anchor] += 1
            where = n if self.RENDERED.search(h.group(1)) else anchor + (f"-{repeat}" if repeat else "")
            self.headings.setdefault(letters(h.group(1)), where)
            own = self.OWN_ID.match(h.group(1))
            last = self.LAST_IDS.search(h.group(1))
            for i in ([("Layer" if own.group(1) else "") + own.group(2)] if own else []) + (
                    last.group(1).split(", ") if last else []):
                self.heading_ids.setdefault(i, set()).add(where)

    def find(self, ident: str, title: str) -> str | int | None:
        """The place of the section `ident` (`1.4`, `Layer3`). An item's title is `§ID Title` or `Layer N: Title`,
        with any other ids of it in brackets, and where the README words it so that is the surest match."""
        title = re.sub(r"^((?:§|Layer )\S+) \[[^\]]*\]", r"\1", title)
        want = letters(title)
        if want in self.headings:
            return self.headings[want]
        named = self.heading_ids.get(ident, ())
        if len(named) == 1:
            return next(iter(named))
        line = next((n for n, line in self.lines if len(want) > 7 and line.startswith(want)), None)
        named = self.bold_ids.get(ident, ())
        return line or (next(iter(named)) if len(named) == 1 else None)


# ---------- the repository ----------

class Tree:
    """The files of one commit, read without checking it out."""

    def __init__(self, repo: Path, ref: str):
        self.repo = repo
        self.commit = self._git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()
        self.date = dt.datetime.fromisoformat(self._git("show", "-s", "--format=%cI", self.commit).strip()) \
            .astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
        self.files = frozenset(self._git("ls-tree", "-r", "--name-only", "-z", self.commit).split("\0")) - {""}

    def _git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, check=True).stdout.decode()

    def read(self, path: str) -> str:
        return self._git("show", f"{self.commit}:{path}")

    def declared_ids(self) -> dict[str, str]:
        found = subprocess.run(["git", "-C", str(self.repo), "grep", "-lE", "^[[:space:]]*id[[:space:]]*=",
                                self.commit, "--", "*metadata.toml"],
                               capture_output=True, text=True)
        if found.returncode not in (0, 1):  # 1 is no match
            raise ValueError(f"git grep: {found.stderr.strip()}")
        paths = [line.split(":", 1)[1] for line in found.stdout.splitlines()]
        return {p.rpartition("/")[0]: c["id"] for p in paths if "id" in (c := tomllib.loads(self.read(p)))}


def roadmap_ids(files, declared: dict[str, str]) -> dict[str, str]:
    """Each roadmap's id to its directory, as TauCetiRoadmap's roadmap_ids.py gives them: the `id` its
    metadata.toml declares (`declared`, by directory), else the directory's name."""
    out: dict[str, str] = {}
    for path in sorted(files):
        folder, _, file = path.rpartition("/")
        if file == "README.md" and "/" in folder and folder.split("/")[0] in ("TauCetiRoadmap", "Completed"):
            ident = declared.get(folder, folder.rsplit("/", 1)[-1])
            if ident in out:
                raise ValueError(f"{out[ident]} and {folder} share the id {ident}")
            out[ident] = folder
    return out


# ---------- the pages' data ----------

def build_goal(name: str, config: dict, goal: GoalList, states: dict[str, State], ids: dict[str, str],
               readme: Callable[[str], Readme]) -> tuple[dict, dict]:
    """The goal's entry in goals.json and the content of goals/NAME.json, whose `ready`, `waits` and `depends`
    number the items through all of its roadmaps, from 0. An item `waits` for what it needs that is not done.
    In a goal with a section of no recorded state `ready` is null, and an item `depends` on what it needs that
    is not known to be done."""
    unknown = {s.status for s in states.values()} - set(STATUSES)
    if unknown or states.keys() != {it.key for it in goal.items}:
        raise ValueError(f"{name}: the states are not one of {', '.join(STATUSES)} for each item")

    def ident(ref: str) -> str:
        """A goal file names a roadmap by its id, its directory's name or its path."""
        return ref if ref in ids else next((i for i, p in ids.items() if ref in (p, p.rsplit("/", 1)[-1])), ref)

    roots = [{"roadmap": (i := ident(r["roadmap"])), "path": ids.get(i),
              **({"sections": r["sections"]} if "sections" in r else {})} for r in config["root"]]
    root_order = {r["roadmap"]: i for i, r in enumerate(roots)}
    # A key is its roadmap's id, a dot and the section's id; an area heading can hold several roadmaps.
    by_roadmap: dict[str, list[Item]] = {}
    for it in goal.items:
        by_roadmap.setdefault(it.key.split(".", 1)[0], []).append(it)
    order = sorted(by_roadmap, key=lambda i: (root_order.get(i, len(roots)), i.lower()))
    index = {it.key: n for n, it in enumerate(it for i in order for it in by_roadmap[i])}
    # Without a state for every section, whether one still waits for another cannot be said.
    decided = all(group_of(it, states[it.key]) != "unrecorded" for it in goal.items)

    roadmaps, ready, counts = [], [], Counter()
    for rid in order:
        path, rows, mine, ready_here = ids.get(rid), [], Counter(), 0
        for it in by_roadmap[rid]:
            group = group_of(it, states[it.key])
            mine[group] += 1
            waits = [index[k] for k in it.needs if not states[k].unlocks]
            row = {"id": it.key.split(".", 1)[-1], "title": it.title, "state": group}
            at = readme(path).find(row["id"], it.title) if path else None
            if at is not None:
                row["at"] = at
            if group == "held" and it.held:
                row["held"] = it.held
            if group != "done" and it.partial:
                row["partial"] = it.partial
            if group != "done" and waits:
                row["waits" if decided else "depends"] = waits
            if group == "open" and not waits:
                ready.append(index[it.key])
                ready_here += 1
            rows.append(row)
        roadmaps.append({"id": rid, "path": path, **({"root": True} if rid in root_order else {}),
                         "counts": {g: mine[g] for g in GROUPS if mine[g]}, "ready": ready_here, "items": rows})
        counts += mine
    summary = {
        "name": name, "description": " ".join(config["description"].split()), "assignable": goal.assignable,
        "format": goal.format, "items": len(goal.items), "roadmaps": len(roadmaps),
        "counts": {g: counts[g] for g in GROUPS}, "archived": sum(it.archived for it in goal.items),
        "ready": len(ready) if decided else None, "roots": roots,
        "exclude": [{"roadmap": ident(e["roadmap"]), "layer": e["layer"]} for e in config.get("exclude", [])],
    }
    return summary, {"name": name, "roadmaps": roadmaps, "ready": ready if decided else None}


def build(tree, states: Callable[[GoalList], dict[str, State]] = published_states, basis: str = PUBLISHED) -> tuple[dict, dict]:
    """goals.json, and the goals/NAME.json by name. The pages print `basis`, what the states rest on."""
    names = sorted(m.group(1) for f in tree.files if (m := re.fullmatch(r"goals/([^/]+)\.toml", f))
                   and f"goals/{m.group(1)}-items.md" in tree.files)
    if not names:
        raise ValueError(f"no goal with an items file at {tree.commit}")
    bad = [n for n in names if not GOAL_NAME.fullmatch(n)]
    if bad:
        raise ValueError(f"not a goal's name: {', '.join(bad)}")
    ids = roadmap_ids(tree.files, tree.declared_ids())
    texts = {n: tree.read(f"goals/{n}-items.md") for n in names}
    # A goal no worker takes work from has no marker; one generator run writes every list in one format. When
    # none has a marker, as when the only work list has lost its own, nothing says which format that is.
    unmarked = max((f for f in map(list_format, texts.values()) if f), default=None)
    readmes: dict[str, Readme] = {}

    def readme(path: str) -> Readme:
        if path not in readmes:
            readmes[path] = Readme(tree.read(f"{path}/README.md"))
        return readmes[path]

    summaries, details = [], {}
    for name in names:
        goal = parse_list(texts[name], unmarked)
        config = tomllib.loads(tree.read(f"goals/{name}.toml"))
        summary, details[name] = build_goal(name, config, goal, states(goal), ids, readme)
        summaries.append(summary)
    index = {"generated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
             "commit": tree.commit, "as_of": tree.date, "basis": basis, "goals": summaries}
    for name, detail in details.items():
        detail["commit"] = tree.commit
    return index, details


def write(out: Path, index: dict, details: dict) -> None:
    folder = out / "goals"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        if old.stem not in details:
            old.unlink()
    for path, obj in [*((folder / f"{n}.json", d) for n, d in details.items()), (out / "goals.json", index)]:
        path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
        log(f"wrote {path} ({path.stat().st_size:,} bytes)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--roadmap-repo", type=Path, required=True, help="a clone of TauCetiRoadmap with its branch `lists`")
    ap.add_argument("--ref", default="origin/lists", help="the commit to read the lists from (default %(default)s)")
    ap.add_argument("--out", type=Path, default=Path("data"))
    args = ap.parse_args()
    index, details = build(Tree(args.roadmap_repo, args.ref))
    write(args.out, index, details)
    for g in index["goals"]:
        log(f"{g['name']}: {g['items']} items, {g['counts']}, {g['ready']} ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
