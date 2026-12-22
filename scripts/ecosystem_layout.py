"""Place every library of ecosystem.html, from what each depends on. Nothing is positioned by hand.

Mathlib lies along the bottom, and on it CSLib, Tau Ceti and PhysLib. A library goes above the ones of
those three it uses: over one, or across the joint of two. One that uses none of them goes to the right,
straight on Mathlib, where the second view of the map is. When a library's dependencies change, so does
its place, at the next build.

A library has a size: "base" (the foundations), "large", "cell" (the usual), "tiny" (the yearly paper
repositories) or "node" (in an organization's graph). It says how the box is drawn as well as its place.
"""
from __future__ import annotations

from math import ceil

VIEW, HEIGHT = 1400, 660     # one view of the map
TOP, GAP, TIGHT = 10, 10, 6  # above everything; between groups; between boxes of a group
GROUND, BASE = 68, 132       # heights of Mathlib and of what stands on it
SHELF = HEIGHT - GROUND - GAP - BASE - GAP  # where the libraries on CSLib, Tau Ceti and PhysLib stand
FLOOR = HEIGHT - GROUND - 8                 # where those straight on Mathlib stand
LARGE, CELL, ACROSS, OVERHANG = 126, 100, 176, 44  # widths; OVERHANG is how far a box across a joint reaches over Tau Ceti
EDGE = 5                     # the boxes off Tau Ceti lean, and need this much at the end of the map
SIGN = 220                   # kept clear at the top of the last column of the first view, for the signpost
PAPERS, OFF = 404, 424       # widths of the yearly papers, and of the libraries straight on Mathlib


def group(lib: dict) -> str:
    """Where a library belongs, from what it uses."""
    uses = set(lib.get("uses", ()))
    if "tauceti" in uses:
        return "cslib+tauceti" if "cslib" in uses else "tauceti+physlib" if "physlib" in uses else "tauceti"
    return "cslib" if "cslib" in uses else "physlib" if "physlib" in uses else "mathlib"


def split(libs: list[dict]) -> tuple[list[dict], list[dict]]:
    return [l for l in libs if l["size"] == "large"], [l for l in libs if l["size"] == "cell"]


def grid(libs: list[dict], x: float, bottom: float, width: float, columns: int, tallest: float, room: float) -> None:
    """Rows of equal boxes, first library top left, standing on bottom and at most room high."""
    rows = ceil(len(libs) / columns)
    if not rows:
        return
    w, h = (width - TIGHT * (columns - 1)) / columns, min(tallest, (room - TIGHT * (rows - 1)) / rows)
    for i, l in enumerate(libs):
        l["box"] = [x + (w + TIGHT) * (i % columns), bottom - h - (h + TIGHT) * (rows - 1 - i // columns), w, h]


def over(libs: list[dict], x: float, room: float) -> float:
    """The libraries on one foundation only, from x: small ones in columns, then large ones. Gives their width."""
    large, cells = split(libs)
    start = x
    for i in range(0, len(cells), 4):
        grid(cells[i:i + 4], x, SHELF, CELL, 1, 66, room)
        x += CELL + TIGHT
    for l in large:
        h = min(214, room)
        l["box"] = [x, SHELF - h, LARGE, h]
        x += LARGE + TIGHT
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
    groups: dict[str, list[dict]] = {g: [] for g in ("cslib", "cslib+tauceti", "tauceti", "tauceti+physlib", "physlib", "mathlib")}
    for l in libs:
        if l["size"] in ("large", "cell"):
            groups[group(l)].append(l)
    tiny, hub = [l for l in libs if l["size"] == "tiny"], next((l for l in libs if l.get("papers_above")), None)
    if hub:
        groups[group(hub)].remove(hub)
    full = SHELF - TOP

    # The first view: CSLib, Tau Ceti, PhysLib, each as wide as what is on it needs; Tau Ceti has the rest.
    x = over(groups["cslib"], EDGE, full) + (EDGE if groups["cslib"] else 0)
    if groups["cslib+tauceti"]:
        x += TIGHT if x else 0
        across(groups["cslib+tauceti"], x, full)
        x += ACROSS - OVERHANG - GAP
    cslib = max(x, 200)
    inner = 200 - (ACROSS - OVERHANG - GAP if groups["tauceti+physlib"] else 0)
    alone = over(groups["physlib"], 0, full - SIGN)
    physlib = max(alone + TIGHT, inner) + 200 - inner
    left, right = cslib + GAP, VIEW - physlib - GAP
    for l in groups["physlib"]:
        l["box"][0] += VIEW - alone
    across(groups["tauceti+physlib"], right - OVERHANG, full - SIGN)
    for i, b, w in (("cslib", 0, cslib), ("tauceti", left, right - left), ("physlib", VIEW - physlib, physlib)):
        base[i]["box"] = [b, SHELF + GAP, w, BASE]

    lo = left + (OVERHANG + GAP if groups["cslib+tauceti"] else 0)
    hi = right - (OVERHANG + GAP if groups["tauceti+physlib"] else 0)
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

    # The second view starts where PhysLib and what is on it can be seen whole.
    start = right - OVERHANG - 4 if groups["tauceti+physlib"] else VIEW - physlib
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
