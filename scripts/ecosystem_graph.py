"""Lay out the dependency graph of an organization's libraries for ecosystem.html: each library above
the ones it requires, with the longest chain marked.

Every library requires particular commits of others, so no build is ever circular. But this draws one
box for a library, whatever commit of it is required, and requirements move: A can pin a release of B
from before B came to require A. Such requirements are superseded ones; they are found by the age of
their pins, and drawn without deciding who sits above whom."""
from __future__ import annotations


def entangled(deps: dict[str, set[str]]) -> set[tuple[str, str]]:
    """The requirements that cannot all point downwards: those between libraries that reach each other."""
    def reach(start):
        seen, todo = set(), [start]
        while todo:
            for d in deps[todo.pop()] - seen:
                seen.add(d)
                todo.append(d)
        return seen
    reached = {n: reach(n) for n in deps}
    return {(n, d) for n in deps for d in deps[n] if n in reached[d]}


def current(deps: dict[str, set[str]], pinned: dict[tuple[str, str], str]) -> tuple[dict[str, set[str]], list[tuple[str, str]]]:
    """The requirements that order the drawing, and the superseded ones, oldest pin first."""
    deps, old = {n: set(d) for n, d in deps.items()}, []
    while edges := entangled(deps):
        edge = min(edges, key=lambda e: (pinned.get(e, ""), e))
        deps[edge[0]].discard(edge[1])
        old.append(edge)
    return deps, old


def reduce(deps: dict[str, set[str]]) -> dict[str, set[str]]:
    """Without the requirements that follow from others."""
    memo: dict[str, set[str]] = {}

    def below(n):
        if n not in memo:
            memo[n] = set(deps[n]).union(*(below(d) for d in deps[n]))
        return memo[n]
    return {n: {d for d in ds if not any(d in below(o) for o in ds if o != d)} for n, ds in deps.items()}


def layers(deps: dict[str, set[str]]) -> dict[str, int]:
    """Height above the bottom; a library that requires nothing sits just under the first that needs it."""
    memo: dict[str, int] = {}

    def height(n):
        if n not in memo:
            memo[n] = max((height(d) + 1 for d in deps[n]), default=0)
        return memo[n]
    for n in deps:
        height(n)
    users = {n: [m for m in deps if n in deps[m]] for n in deps}
    return {n: min(memo[u] for u in users[n]) - 1 if not deps[n] and users[n] else memo[n] for n in deps}


def layout(deps: dict[str, set[str]], pinned: dict[tuple[str, str], str], box: list[float], width: float = 90, height: float = 27) -> dict:
    """{"at": {library: [x, y, w, h]}, "edges": [{"from", "to", "points", "kind"}]} inside box."""
    acyclic, cut = current(deps, pinned)
    drawn = reduce(acyclic)
    used = set().union(*drawn.values(), *({a, b} for a, b in cut)) if drawn else set()
    single = sorted(n for n in drawn if not drawn[n] and n not in used)
    level = layers({n: d for n, d in drawn.items() if n not in single})
    x0, y0, w, h = box

    # A requirement across several layers passes a waypoint in each, which keeps it clear of the libraries.
    rows: list[list] = [[] for _ in range(max(level.values(), default=-1) + 1)]
    for n in sorted(level):
        rows[level[n]].append(n)
    links, near, paths = [], {n: [] for n in level}, {}
    for n in sorted(level):
        for d in sorted(drawn[n]):
            path = [d]
            for k in range(level[d] + 1, level[n]):
                way = (d, n, k)
                rows[k].append(way)
                near[way] = []
                path.append(way)
            path.append(n)
            paths[d, n] = path
            links += zip(path, path[1:])
    for a, b in links:
        near[a].append(b)
        near[b].append(a)

    size = lambda n: width if isinstance(n, str) else 10
    gap, x = 8, {}
    for row in rows:
        step = w / (len(row) + 1)
        x.update({n: x0 + step * (i + 1) for i, n in enumerate(row)})

    def place(row, want):
        """Positions as near `want` as the widths allow, in its order, inside the box."""
        order = sorted(row, key=lambda n: (want[n], str(n)))
        g = min(gap, (w - sum(map(size, order))) / max(1, len(order) - 1))
        pos, right = {}, x0 - g
        for n in order:
            pos[n] = max(want[n], right + g + size(n) / 2)
            right = pos[n] + size(n) / 2
        left = x0 + w + g
        for n in reversed(order):
            pos[n] = min(pos[n], left - g - size(n) / 2)
            left = pos[n] - size(n) / 2
        # Pushing only rightwards drifts; share the drift.
        drift = sum(want[n] - pos[n] for n in order) / len(order)
        lo, hi = x0 - (pos[order[0]] - size(order[0]) / 2), x0 + w - (pos[order[-1]] + size(order[-1]) / 2)
        drift = max(lo, min(hi, drift))
        return {n: p + drift for n, p in pos.items()}

    def crossings(pos):
        total = 0
        for k in range(len(rows) - 1):
            here = [(pos[a], pos[b]) for a, b in links if a in set(rows[k])]
            total += sum((a[0] - b[0]) * (a[1] - b[1]) < 0 for i, a in enumerate(here) for b in here[:i])
        return total
    best = None
    for sweep in range(60):
        for row in (rows if sweep % 2 else rows[::-1]):
            if row:
                x.update(place(row, {n: sum(x[m] for m in near[n]) / len(near[n]) if near[n] else x[n] for n in row}))
        cost = (crossings(x), sum(abs(x[a] - x[b]) for a, b in links))
        if best is None or cost < best[0]:
            best = (cost, dict(x))
    x = best[1] if best else x

    count = len(rows) + (1 if single else 0)
    pitch = (h - height) / max(1, count - 1)
    top = lambda k: y0 + h - height - pitch * (k + (1 if single else 0))
    at = {n: [round(x[n] - width / 2, 1), round(top(level[n]), 1), width, height] for n in level}
    for i, n in enumerate(single):
        at[n] = [round(x0 + (w - len(single) * (width + gap) + gap) / 2 + i * (width + gap), 1), round(y0 + h - height, 1), width, height]

    # The longest chain of requirements, as in Kim Morrison's slide of the same graph.
    chain: dict[str, list[str]] = {}
    for n in sorted(level, key=lambda n: level[n]):
        chain[n] = max((chain[d] for d in sorted(drawn[n]) if d in chain), key=len, default=[]) + [n]
    longest = max(chain.values(), key=len, default=[])
    steps = set(zip(longest, longest[1:]))
    edges = []
    for (d, n), path in paths.items():
        points = [[round(x[d], 1), at[d][1]]]
        for way in path[1:-1]:
            points.append([round(x[way], 1), round(top(way[2]) + height / 2, 1)])
        points.append([round(x[n], 1), round(at[n][1] + height, 1)])
        edges.append({"from": n, "to": d, "points": points, "kind": "chain" if (d, n) in steps else ""})
    for n, d in cut:
        a, b = at[n], at[d]
        edges.append({"from": n, "to": d, "kind": "old", "points": [[round(a[0] + width / 2, 1), a[1]], [round(b[0] + width / 2, 1), b[1] + height]]})
    return {"at": at, "edges": sorted(edges, key=lambda e: ("old", "", "chain").index(e["kind"]))}
