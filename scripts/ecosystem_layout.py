"""Place every library of ecosystem.html, from what each depends on. Nothing is positioned by hand.

Mathlib lies along the bottom, and on it Tau Ceti, CSLib and PhysLib. A library goes above the one of
those three it uses, and one that uses both Tau Ceti and CSLib across their joint. One that uses PhysLib and
another goes over PhysLib. Any that uses more than one has "feet": a strip along its bottom edge in their
colours, so that the picture is whole whatever is next to what. One that uses none goes to the right, straight
on Mathlib, where the second view of the map is. When a library's dependencies change, so does its place, at
the next build.

A library has a size: "base" (the foundations), "large", "cell" (the usual), "tiny" (the yearly paper
repositories) or "node" (in an organization's graph). It says how the box is drawn as well as its place.
"""
from __future__ import annotations

from math import ceil

VIEW, HEIGHT = 1400, 660     # one view of the map
TOP, GAP, TIGHT = 10, 10, 6  # above everything; between groups; between boxes of a group
GROUND, BASE = 68, 132       # heights of Mathlib and of what stands on it
SHELF = HEIGHT - GROUND - GAP - BASE - GAP  # where the libraries on Tau Ceti, CSLib and PhysLib stand
FLOOR = HEIGHT - GROUND - 8                 # where those straight on Mathlib stand
LARGE, CELL, ACROSS, OVERHANG = 126, 100, 176, 44  # widths; OVERHANG is how far a box across a joint reaches over Tau Ceti
EDGE = 5                     # the boxes off Tau Ceti lean, and need this much
ON = ("tauceti", "cslib", "physlib")  # from left to right
NARROW = 210                 # the least width of PhysLib, which the signpost over it needs
SIGN = 220                   # kept clear above CSLib and PhysLib, for the signpost
PAPERS, OFF = 404, 424       # widths of the yearly papers, and of the libraries straight on Mathlib


def group(lib: dict) -> str:
    """Where a library belongs, from what it uses."""
    uses = set(lib.get("uses", ()))
    if "physlib" in uses:
        return "physlib"
    return "tauceti+cslib" if {"tauceti", "cslib"} <= uses else next((f for f in ON if f in uses), "mathlib")


def split(libs: list[dict]) -> tuple[list[dict], list[dict]]:
    """The large ones, and the small ones in the order they are stacked."""
    return [l for l in libs if l["size"] == "large"], stacked([l for l in libs if l["size"] == "cell"])


def stacked(libs: list[dict]) -> list[dict]:
    """From the top of a stack down: more lines of code lower, but a library always above those it builds on."""
    left, out = sorted(libs, key=lambda l: (l.get("lines", 0), l["id"])), []
    while left:
        # The first that nothing still waiting builds on.
        l = next((l for l in left if not any(l["id"] in m.get("builds_on", ()) for m in left if m is not l)), left[0])
        left.remove(l)
        out.append(l)
    return out


def grid(libs: list[dict], x: float, bottom: float, width: float, columns: int, tallest: float, room: float) -> None:
    """Rows of equal boxes, first library top left, standing on bottom and at most room high. A row that is
    not full is the top one."""
    rows = ceil(len(libs) / columns)
    if not rows:
        return
    w, h = (width - TIGHT * (columns - 1)) / columns, min(tallest, (room - TIGHT * (rows - 1)) / rows)
    for i, l in enumerate(libs, rows * columns - len(libs)):
        l["box"] = [x + (w + TIGHT) * (i % columns), bottom - h - (h + TIGHT) * (rows - 1 - i // columns), w, h]


def over(libs: list[dict], x: float, room: float) -> float:
    """The libraries on one foundation only, from x: large ones, then small ones in columns. Gives their width."""
    large, cells = split(libs)
    start = x
    for l in large:
        h = min(214, room)
        l["box"] = [x, SHELF - h, LARGE, h]
        x += LARGE + TIGHT
    for i in range(0, len(cells), 3):
        grid(cells[i:i + 3], x, SHELF, CELL, 1, 66, room)
        x += CELL + TIGHT
    return max(0, x - TIGHT - start)


def across(libs: list[dict], x: float, room: float) -> None:
    """The libraries across a joint, one above another."""
    y = SHELF
    each = (room - TIGHT * (len(libs) - 1)) / max(1, len(libs))
    for l in libs:
        h = min(214 if l["size"] == "large" else 110, each)
        y -= h
        l["box"] = [x, y, ACROSS, h]
        y -= TIGHT


def papers(libs: list[dict], x: float, y: float, bottom: float) -> None:
    """The yearly paper repositories, newest at the top: the 2020s, 2010s and 2000s, then decades, then older."""
    groups: dict[int, list[dict]] = {}
    for l in libs:
        year = l["year"]
        groups.setdefault(year // 10 * 10 if year >= 2000 else 1900 if year >= 1920 else 0, []).append(l)
    rows = []
    for _, g in sorted(groups.items(), reverse=True):
        size = len(g) if len(g) <= 8 else ceil(len(g) / 2)
        rows += [r for r in (g[size:], g[:size]) if r]  # within a group too, newer above
    gap = 4
    h = (bottom - y - gap * (len(rows) - 1)) / max(1, len(rows))
    for i, row in enumerate(rows):
        w = (PAPERS - gap * (len(row) - 1)) / len(row)
        for j, l in enumerate(row):
            l["box"] = [x + (w + gap) * j, y + (h + gap) * i, w, h]


def arrange(libs: list[dict], orgs: list[dict]) -> dict:
    """Give each library and organization its box; returns the drawing's measures. A library has id, size and
    uses, those of size "tiny" also a year; one with papers above it has "papers": true."""
    base = {l["id"]: l for l in libs if l["size"] == "base"}
    groups: dict[str, list[dict]] = {g: [] for g in (*ON, "tauceti+cslib", "mathlib")}
    for l in libs:
        if l["size"] in ("large", "cell"):
            groups[group(l)].append(l)
            feet = [f for f in ON if f in l.get("uses", ())]
            if len(feet) > 1:
                # Across a joint, the colours change over it.
                parts = [(OVERHANG + GAP / 2) / ACROSS, 1 - (OVERHANG + GAP / 2) / ACROSS] if group(l) == "tauceti+cslib" else [1 / len(feet)] * len(feet)
                l["feet"] = [[f, round(p, 3)] for f, p in zip(feet, parts)]
    tiny, hub = [l for l in libs if l["size"] == "tiny"], next((l for l in libs if l.get("papers_above")), None)
    if hub:
        groups[group(hub)].remove(hub)
    full = SHELF - TOP

    # The first view: Tau Ceti, CSLib, PhysLib. The last two are as wide as what is on them needs; Tau Ceti has the rest.
    alone = over(groups["physlib"], 0, full - SIGN)
    physlib = max(alone + 2 * EDGE, NARROW)
    for l in groups["physlib"]:
        l["box"][0] += VIEW - physlib / 2 - alone / 2
    joint = ACROSS - OVERHANG - GAP + TIGHT if groups["tauceti+cslib"] else EDGE
    own = over(groups["cslib"], 0, full - SIGN)
    cslib = max(joint + own + EDGE, 260)
    right = VIEW - physlib - GAP - cslib - GAP  # the end of Tau Ceti
    for l in groups["cslib"]:
        l["box"][0] += right + GAP + joint
    across(groups["tauceti+cslib"], right - OVERHANG, full)
    for i, b, w in (("tauceti", 0, right), ("cslib", right + GAP, cslib), ("physlib", VIEW - physlib, physlib)):
        base[i]["box"] = [b, SHELF + GAP, w, BASE]

    lo, hi = 0, right - (OVERHANG + GAP if groups["tauceti+cslib"] else 0)
    if hub:
        hub["box"] = [hi - PAPERS, SHELF - 86, PAPERS, 86]
        papers(tiny, hi - PAPERS, TOP, SHELF - 86 - 6)
        hi -= PAPERS + GAP
    large, cells = split(groups["tauceti"])
    floor = SHELF
    if large:
        grid(large, lo, SHELF, hi - lo, min(2, len(large)), 90, full / 2)
        floor = min(l["box"][1] for l in large) - TIGHT
    grid(cells, lo, floor, hi - lo, max(1, ceil(len(cells) / 6)), 66, floor - TOP)

    # The second view starts at PhysLib.
    start = VIEW - physlib
    size, x = [start + VIEW, HEIGHT], VIEW + 24
    large, cells = split(groups["mathlib"])
    floor = FLOOR
    if large:
        grid(large, x, FLOOR, OFF, 2, 126, 200)
        floor = min(l["box"][1] for l in large) - TIGHT - 4
    grid(cells, x, floor, OFF, max(3, ceil(len(cells) / 9)), 66, floor - TOP)
    x += OFF + GAP
    each = (size[0] - 10 - x - GAP * (len(orgs) - 1)) / max(1, len(orgs))
    for i, o in enumerate(orgs):
        o["box"] = [x + (each + GAP) * i, TOP, each, FLOOR - TOP]
    base["mathlib"]["box"] = [0, HEIGHT - GROUND, size[0], GROUND]
    for l in libs + orgs:
        l["box"] = [round(v, 1) for v in l["box"]]
    return {"size": size, "view_width": VIEW, "views": [0, start], "frontier_x": VIEW + 12, "signpost": [(start + VIEW) / 2, 26]}
