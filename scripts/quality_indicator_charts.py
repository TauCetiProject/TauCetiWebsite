#!/usr/bin/env python3
"""Draw the bar charts of the blog post "Simple quality indicators for Lean libraries".

    python3 scripts/quality_indicator_charts.py

writes static/img/blog/quality-*.svg. The figures follow the quality-metrics slide of
github.com/kim-em/Formalization-of-PDEs-at-SLMath-20261207 (tools/fig_charts.py), itself after
Adam Topaz's October 2026 slide, recoloured for the dark field the site draws figures on. The
numbers are those of the post's tables, from github.com/RemyDegenne/lean-quality-indicators.
"""
from html import escape
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "static" / "img" / "blog"
FONT = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
INK = "#e2e8f0"
MUTED = "#94a3b8"
AXIS = "#475569"
CATEGORY = {"human": "#38bdf8", "library": "#ff9d4d", "project": "#64748b"}
LEGEND = [("Written by people", "human"), ("AI, built as a library", "library"),
          ("AI, one result at a time", "project")]

LIBRARIES = [
    ("Mathlib", "human"),
    ("Tau Ceti", "library"),
    ("Formal Frontier", "library"),
    ("AxiomMath Stacks", "library"),
    ("PaperLib (DeepMind)", "library"),
    ("Lean Pool", "project"),
    ("Anthropic FLT", "project"),
    ("OpenAI Math", "project"),
    ("AxiomMath CFSG", "project"),
    ("Formal Papers (DeepMind)", "project"),
]


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * p, 100 * (c - h), 100 * (c + h)


def rate(k, n):
    """A flag rate: k of n targets flagged, with its Wilson 95% interval."""
    p, lo, hi = wilson(k, n)
    return ("measured", f"{p:.1f}%" + (f" (n = {n})" if n < 300 else ""), p, lo, hi)


def value(v, lo, hi, n=None):
    """A value with a precomputed 95% interval."""
    return ("measured", f"{v:.2f}" + (f" (n = {n})" if n else ""), v, lo, hi)


def na(reason):
    return ("unavailable", reason)


# Each figure is a list of panels: (title, axis maximum, tick step, unit, one entry per library).
FIGURES = {
    "quality-unnecessary-hypotheses.svg": (
        "Theorems with an unnecessary hypothesis", [
            ("Opus 5.5 judge", 25, 5, "%",
             [rate(31, 1000), rate(68, 1000), rate(34, 1000), rate(103, 1000), rate(97, 1000),
              rate(150, 1000), rate(203, 1000), rate(17, 100), na("not measured"),
              rate(128, 1000)]),
            ("Sonnet 5.5 judge", 30, 5, "%",
             [rate(6, 300), rate(12, 300), rate(12, 300), na("not measured"), rate(8, 100),
              rate(39, 300), rate(52, 300), rate(48, 300), rate(70, 300), rate(6, 100)]),
        ]),
    "quality-mathlib-duplicates.svg": (
        "Theorems whose result Mathlib already has", [
            ("Opus 5.5 judge", 15, 5, "%",
             [na("the reference"), rate(50, 1000), rate(46, 1000), rate(64, 1000),
              rate(47, 1000), rate(68, 1000), rate(137, 1000), rate(1, 100),
              na("not measured"), rate(38, 1000)]),
            ("Sonnet 5.5 judge", 15, 5, "%",
             [na("the reference"), rate(35, 1000), rate(45, 1000), na("not measured"),
              rate(3, 100), rate(58, 1000), rate(118, 1000), rate(8, 300), rate(15, 300),
              rate(3, 100)]),
        ]),
    # Findings per 1,000 lines: bootstrap 95% intervals over files (2,000 resamples, seed 0),
    # from the Sonnet first-pass results of every sampled file.
    "quality-repeated-machinery.svg": (
        "Repeated proof machinery, Sonnet 5.5 judge", [
            ("Files with a finding", 100, 20, "%",
             [rate(60, 372), rate(64, 372), rate(128, 372), rate(118, 372), rate(89, 100),
              rate(180, 372), rate(189, 372), rate(154, 372), rate(162, 300), rate(95, 100)]),
            ("Findings per 1,000 lines", 4, 1, "",
             [value(0.82, 0.63, 1.00), value(1.11, 0.85, 1.38), value(2.10, 1.83, 2.40),
              na("not available"), value(2.11, 1.88, 2.34, 100), value(1.93, 1.59, 2.33),
              value(2.27, 2.06, 2.50), value(2.96, 2.49, 3.51), value(3.48, 3.15, 3.83),
              value(2.43, 2.22, 2.63, 100)]),
        ]),
}

W = 1000
LABEL_W = 290      # row-label column
TRACK = 520        # bar track
ROW = 32
BAR = 18
PAD = 24


def text(x, y, s, size=20, weight=400, fill=INK, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}">{escape(s)}</text>')


def panel(y0, title, maximum, step, unit, observations):
    """A panel whose subtitle baseline is at y0; returns (body, bottom)."""
    x0 = LABEL_W
    out = [text(x0, y0, title, size=20, weight=600, fill=MUTED)]
    top = y0 + 12
    scale = lambda v: x0 + TRACK * min(v, maximum) / maximum
    for i, ((name, category), obs) in enumerate(zip(LIBRARIES, observations)):
        cy = top + i * ROW + ROW / 2
        out.append(text(x0 - 14, cy + 7, name, anchor="end"))
        if obs[0] == "unavailable":
            out.append(text(x0 + 10, cy + 6, "– " + obs[1], size=18, fill=MUTED))
            continue
        _, label, v, lo, hi = obs
        out.append(f'<rect x="{x0}" y="{cy - BAR / 2}" width="{scale(v) - x0:.1f}" '
                   f'height="{BAR}" fill="{CATEGORY[category]}"/>')
        a, b = scale(lo), scale(hi)
        out.append(f'<path d="M{a:.1f} {cy} H{b:.1f} M{a:.1f} {cy - 4} V{cy + 4} '
                   f'M{b:.1f} {cy - 4} V{cy + 4}" stroke="{INK}" stroke-width="1.5" fill="none"/>')
        out.append(text(f"{max(b, scale(v)) + 8:.1f}", cy + 6, label, size=18, weight=600))
    bottom = top + len(observations) * ROW
    out.append(f'<path d="M{x0} {top} V{bottom} H{x0 + TRACK}" stroke="{AXIS}" '
               f'stroke-width="1.5" fill="none"/>')
    k = 0
    while k * step <= maximum:
        tx = scale(k * step)
        out.append(f'<line x1="{tx:.1f}" y1="{bottom}" x2="{tx:.1f}" y2="{bottom + 6}" '
                   f'stroke="{AXIS}" stroke-width="1.5"/>')
        out.append(text(f"{tx:.1f}", bottom + 26, f"{k * step:g}{unit}", size=17, fill=MUTED,
                        anchor="middle"))
        k += 1
    return out, bottom + 26


def figure(title, panels):
    body = [text(PAD, 40, title, size=24, weight=700)]
    y = 84
    for p in panels:
        out, bottom = panel(y, *p)
        body += out
        y = bottom + 50
    # Legend, centred; label widths estimated at 18px.
    widths = [16 + 8 + 8.6 * len(s) for s, _ in LEGEND]
    gap = 36
    lx = (W - sum(widths) - gap * (len(LEGEND) - 1)) / 2
    ly = y - 10
    for (s, cat), w in zip(LEGEND, widths):
        body.append(f'<rect x="{lx:.1f}" y="{ly - 14}" width="16" height="16" fill="{CATEGORY[cat]}"/>')
        body.append(text(f"{lx + 24:.1f}", ly, s, size=18))
        lx += w + gap
    h = ly + 22
    return (f'<svg viewBox="0 0 {W} {h:.0f}" xmlns="http://www.w3.org/2000/svg" role="img" '
            f'aria-label="{escape(title)}" font-family="{FONT}">\n'
            f'<rect width="{W}" height="{h:.0f}" fill="#0f1633"/>\n' + "\n".join(body) + "\n</svg>\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (title, panels) in FIGURES.items():
        assert all(len(p[4]) == len(LIBRARIES) for p in panels), name
        (OUT / name).write_text(figure(title, panels))
        print(OUT / name)


if __name__ == "__main__":
    main()
