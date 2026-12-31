#!/usr/bin/env python3
"""Assemble the static site into _site/: each src/pages/*.html inside src/layout.html,
plus static/ and the generated data/.

A page begins with a JSON comment giving its title, description, page scripts and the data files its
figures draw on (linked from the footer, for download):

  <!-- {"title": "Growth", "description": "...", "scripts": ["growth.js"], "data": ["live:progress.json"]} -->

"live:NAME" is static/NAME, which scripts/build_static.sh generates into data/static/ (the paths
taucetiproject.org has always published them at); anything else is a path in this site.

A page in a subdirectory, src/pages/DIR/.../index.html, is built at the same path, its links relative
to the site root through {{root}}.

The news section, blog/, is written in Verso: its sources are blog/TauCetiBlog/Posts/*.lean, and
blog/'s generate-blog builds it inside the page shell that --blog-shell renders here from
src/layout.html and src/header.html, so it shares the top bar and footer of every other page:

  python3 scripts/build_site.py --blog-shell _blog-shell.html
  (cd blog && lake build && lake exe generate-blog --shell ../_blog-shell.html --output ../_blog)
  python3 scripts/build_site.py --blog _blog

--blog copies _blog/blog/ (and Verso's _blog/-verso-data/) into the site, and the homepage's
{{latest_post}} comes from _blog/blog/posts.json.

Usage: python3 scripts/build_site.py [--out _site] [--data data] [--blog DIR | --blog-shell FILE]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The top bar: a plain link (label, href), or a group (label, [(label, href), ...]) that opens as a
# dropdown. Every page in src/pages is built; the footer links the same pages.
# The API documentation stays with TauCeti, whose api-docs workflow builds it with the library.
DOCS = "https://taucetiproject.github.io/TauCeti/docs/"

NAV = [
    ("Home", "index.html"),
    ("Library", [("Overview", "contents.html"), ("Roadmaps", "structure.html"), ("Goals", "goals.html"), ("Examples", "examples.html"), ("Roadmap atlas", "atlas/"),
                 ("Statement review", "review/"), ("API docs", DOCS)]),
    ("Contribute", [("Quickstart", "contribute.html"), ("Run a worker", "contribute/worker.html"),
                    ("Run a fleet", "contribute/fleet.html"), ("Write a roadmap", "contribute/write-roadmap.html"),
                    ("Review roadmaps", "contribute/review-roadmaps.html"), ("Statement review", "contribute/statements.html")]),
    ("Project", [("News", "blog/"), ("Growth", "growth.html"), ("Library Ecosystem", "ecosystem.html"), ("People", "people.html"), ("Health", "health.html"), ("Infrastructure pull requests", "infra.html"), ("CI and runners", "ci/index.html"),
                 ("Acknowledgments", "acknowledgments.html")]),
    ("FAQ", "faq.html"),
]
# The Contribute pages' own bar, {{contribute_nav}}: (label, page, blurb).
CONTRIBUTE = [
    ("Quickstart", "contribute.html", "Hand your coding agent one paste; it sets up and runs a first round."),
    ("Run a worker", "contribute/worker.html", "Install, check, do one unit of work. Ten minutes on a laptop."),
    ("Run a fleet", "contribute/fleet.html", "Persistent workers, paced under your quota and GitHub’s limits."),
    ("Write a roadmap", "contribute/write-roadmap.html", "Open a pull request for your area, or ask for a roadmap on Zulip."),
    ("Review roadmaps", "contribute/review-roadmaps.html", "Say whether an AI-reviewed roadmap has the right scope and approach."),
    ("Statement review", "contribute/statements.html", "Say from the browser whether a declaration states what it should."),
]

# A page reached through another one in the bar is shown as that one.
SECTION = {"roadmap.html": "structure.html", "goal.html": "goals.html", "users.html": "growth.html"}

# Tau Ceti Review's data is built and published by the review data repository, on its own Pages.
REVIEW_DATA = "https://taucetiproject.github.io/TauCetiReviewSite/data/"

HEADER = re.compile(r"\A\s*<!--\s*(\{.*?\})\s*-->\s*", re.S)

# Before first paint, so a reader who chose light never sees the dark page flash. The review app reads
# the same key (review/web/index.html).
THEME_INIT = ("  <script>try { var t = localStorage.getItem('tauceti:theme'); "
              "if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t; } catch (e) {}</script>")


def site_header(current: str, root: str = "") -> str:
    """src/header.html for the page `current` (a file in src/pages, or review/), its links relative to `root`.
    The group holding the current page is marked current; the page itself is aria-current in its menu."""
    current = SECTION.get(current, current)

    def href(target: str) -> str:
        if target.startswith("http"):
            return target
        return (root or "./") if target == "index.html" else root + target

    def page_of(target: str) -> str:
        return target.split("#")[0]

    out = []
    for i, (label, target) in enumerate(NAV):
        if isinstance(target, str):
            here = ' aria-current="page"' if page_of(target) == current else ""
            out.append(f'          <a class="nav-top" href="{href(target)}"{here}>{html.escape(label)}</a>')
            continue
        mine = any(page_of(t) == current for _, t in target)
        items = []
        for sub, t in target:
            here = ' aria-current="page"' if page_of(t) == current and "#" not in t else ""
            ext = ' rel="noopener"' if t.startswith("http") else ""
            items.append(f'              <li><a href="{href(t)}"{here}{ext}>{html.escape(sub)}'
                         + (' <span aria-hidden="true">↗</span>' if t.startswith("http") else "") + "</a></li>")
        out.append(
            f'          <div class="nav-group{" current" if mine else ""}">\n'
            f'            <button class="nav-top" type="button" aria-expanded="false" aria-controls="nav-menu-{i}">'
            f'{html.escape(label)}<svg class="caret" viewBox="0 0 10 6" width="10" height="6" aria-hidden="true">'
            f'<path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button>\n'
            f'            <ul class="nav-menu" id="nav-menu-{i}">\n' + "\n".join(items) + "\n            </ul>\n          </div>")
    nav = "\n".join(out)
    return (ROOT / "src/header.html").read_text().replace("{{nav}}", nav).replace("{{home}}", root or "./").replace("{{root}}", root).rstrip("\n")


def data_links(files: list[str], root: str = "") -> str:
    if not files:
        return ""
    links = []
    for f in files:
        url = root + ("static/" + f.removeprefix("live:") if f.startswith("live:") else f)
        links.append(f'<a href="{html.escape(url)}" download>{html.escape(url.rsplit("/", 1)[-1])}</a>')
    return ("        <p class=\"small muted data-links\">The data behind this page, to download: "
            + " · ".join(links) + ".</p>")


def contribute_nav(current: str, root: str) -> str:
    cards = []
    for label, page, blurb in CONTRIBUTE:
        here = page == current
        cards.append(f'  <a class="card{" accent" if here else ""}" href="{root}{page}"'
                     + (' aria-current="page"' if here else "")
                     + f'><h3>{html.escape(label)}</h3><p>{html.escape(blurb)}</p></a>')
    return '<nav class="cards subnav" aria-label="Ways to contribute">\n' + "\n".join(cards) + "\n</nav>"


# A root-absolute link in an attribute: href="/x" or src="/x", but not a protocol-relative //host.
ROOT_LINK = re.compile(r'\b(href|src)="/(?!/)')


def latest_post(posts: list[dict], root: str) -> str:
    """The newest post, from the posts.json that blog/'s generate-blog writes."""
    if not posts:
        return ""
    post = posts[0]
    return (f'<p class="latest small">Latest news: <a href="{root}{html.escape(post["url"])}">{html.escape(post["title"])}</a>'
            f' <span class="muted">· {dt.date.fromisoformat(post["date"]):%-d %b %Y}</span></p>')


def blog_shell(layout: str) -> str:
    """The page shell of the news section, for blog/'s generate-blog: the layout with the blog's top bar
    and footer, leaving {{title}}, {{description}}, {{page}}, {{root}} and {{content}} for Verso to fill
    and {{verso_head}} where Verso's own stylesheets and scripts go."""
    return (layout
            .replace("{{scripts}}", "{{verso_head}}")
            .replace("{{styles}}", "")
            .replace("{{theme_init}}", THEME_INIT)
            .replace("{{header}}", site_header("blog/", "{{root}}"))
            .replace("{{data_links}}", "")
            .replace("{{version}}", dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d%H%M%S"))
            .replace("{{docs}}", DOCS))


def review_app(out: Path, data_url: str, version: str) -> None:
    """The review app from review/web/, reading its data/ from data_url (review/web/data.js), under the
    site's own top bar (its stylesheet scopes the bar; review/web/style.css places its own bar below)."""
    shutil.copytree(ROOT / "review" / "web", out)
    index = out / "index.html"
    page = index.read_text()
    assert "<head>" in page and "<body>" in page, "review/web/index.html has no <head> or <body>"
    head = "\n".join([
        f'<meta name="tau-review-data" content="{html.escape(data_url.rstrip("/") + "/")}">',
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@400;500;600;700&display=swap">',
        f'<link rel="stylesheet" href="../static/sitebar.css?v={version}">',
        f'<script src="../static/js/sitebar.js?v={version}" defer></script>',
    ])
    page = page.replace("<head>", "<head>\n" + head, 1).replace("<body>", "<body>\n" + site_header("review/", "../"), 1)
    index.write_text(page)


def release_info(path: Path) -> dict:
    """The release the home page tells a downstream project to pin, from build_data.py."""
    try:
        r = json.loads(path.read_text())
        day = dt.date.fromisoformat(r["date"])
        return {"tag": r["tag"], "toolchain": r["toolchain"], "date": f"{day.day} {day:%B %Y}"}
    except (OSError, KeyError, ValueError) as e:
        print(f"::warning::no release data ({e}); the home page shows placeholders", file=sys.stderr)
        return {"tag": "vX.Y.Z", "toolchain": "leanprover/lean4:vX.Y.Z", "date": "an unknown date"}


def compatibility_pages(out: Path, data: Path) -> None:
    """Serve old entry points as real pages, including machine-readable docs facts."""
    for name, target in [('Statistics', '../growth.html'), ('statistics', '../growth.html'), ('docs', DOCS),
                         # The guest post's address before the news section moved to Verso.
                         ('blog/2026-12-06-jane-shis-slides-from-the-fields-institute',
                          '../2026-12-6-guest-post-jane-shis-slides-from-the-fields-institute/')]:
        directory = out / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'index.html').write_text(
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<title>Page moved — Tau Ceti</title>'
            f'<link rel="canonical" href="{html.escape(target, quote=True)}">'
            f'<meta http-equiv="refresh" content="0;url={html.escape(target, quote=True)}">'
            f'<script>location.replace({json.dumps(target)} + location.search + location.hash)</script>'
            f'<p>This page has moved. <a href="{html.escape(target, quote=True)}">Continue to the page</a>.</p></html>')
    facts = [data / 'docs' / name for name in ['facts.json.gz', 'SOURCE_SHA']]
    if all(path.is_file() for path in facts):
        for path in facts:
            shutil.copyfile(path, out / 'docs' / path.name)
    else:
        print("::warning::no documentation facts; docs/facts.json.gz is not published", file=sys.stderr)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "_site")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--atlas", type=Path, help="the Atlas as scripts/build_atlas.sh built it, copied to atlas/")
    ap.add_argument("--review-data", default=os.environ.get("REVIEW_DATA_URL") or REVIEW_DATA,
                    help="where Tau Ceti Review's built data/ is published (default $REVIEW_DATA_URL, else %(default)s)")
    ap.add_argument("--blog", type=Path, help="the news section as blog/'s generate-blog built it (its --output)")
    ap.add_argument("--blog-shell", type=Path, help="only write the news section's page shell to this file")
    args = ap.parse_args()

    layout = (ROOT / "src/layout.html").read_text()
    if args.blog_shell:
        args.blog_shell.write_text(blog_shell(layout))
        print(f"wrote the news section's page shell to {args.blog_shell}")
        return
    now = dt.datetime.now(dt.timezone.utc)
    version = now.strftime("%Y%m%d%H%M%S")

    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)
    shutil.copytree(ROOT / "static", args.out / "static")
    if args.data.exists():
        shutil.copytree(args.data, args.out / "data", ignore=shutil.ignore_patterns("cache", "static", "docs"))
    if (args.data / "static").exists():
        shutil.copytree(args.data / "static", args.out / "static", dirs_exist_ok=True)
    (args.out / ".nojekyll").write_text("")
    if args.atlas:
        shutil.copytree(args.atlas, args.out / "atlas")
    review_app(args.out / "review", args.review_data, version)
    (args.out / "404.html").write_text((ROOT / "src/404.html").read_text().replace("{{docs}}", DOCS))
    # Files for agents (start.md), served from the site root.
    for f in sorted((ROOT / "src/agent").glob("*")):
        if f.is_file():  # not the __pycache__ that running library_overlaps.py's code can leave
            shutil.copy(f, args.out / f.name)

    release = release_info(args.data / "release.json")
    pages = {}
    for path in sorted((ROOT / "src/pages").rglob("*.html")):
        file = path.relative_to(ROOT / "src/pages").as_posix()
        src = path.read_text()
        m = HEADER.match(src)
        pages[file] = (json.loads(m.group(1)) if m else {}, src[m.end():] if m else src)
    posts = []
    if args.blog:
        shutil.copytree(args.blog / "blog", args.out / "blog")
        # Posts link within the site root-absolutely (/growth.html); like every other page, they are
        # published with links relative to the page, so the site works under any path.
        for page in (args.out / "blog").rglob("*.html"):
            root = "../" * len(page.relative_to(args.out).parts[:-1])
            page.write_text(ROOT_LINK.sub(lambda m: f'{m.group(1)}="{root}', page.read_text()))
        if (args.blog / "-verso-data").exists():
            shutil.copytree(args.blog / "-verso-data", args.out / "-verso-data")
        posts = json.loads((args.blog / "blog" / "posts.json").read_text())
    else:
        print("::warning::no --blog; the site has no news section", file=sys.stderr)
    for file, (meta, body) in pages.items():
        root = "../" * file.count("/")
        scripts = "\n".join(f'  <script src="{root}static/js/{s}?v={version}" defer></script>'
                            for s in meta.get("scripts", []))
        title = meta.get("title", "Tau Ceti")
        page = (layout
                .replace("{{title}}", html.escape(title if title == "Tau Ceti" else f"{title} — Tau Ceti"))
                .replace("{{description}}", html.escape(meta.get("description", "")))
                .replace("{{scripts}}", scripts)
                .replace("{{styles}}", "\n".join(f'  <link rel="stylesheet" href="{root}static/{s}?v={version}">' for s in meta.get("styles", [])))
                .replace("{{theme_init}}", THEME_INIT)
                .replace("{{header}}", site_header("blog/" if file.startswith("blog/") else file, root))
                .replace("{{data_links}}", data_links(meta.get("data", []), root))
                .replace("{{page}}", file.removesuffix(".html").removesuffix("/index").replace("/", "-"))
                .replace("{{version}}", version)
                .replace("{{content}}", body)
                .replace("{{latest_post}}", latest_post(posts, root))
                .replace("{{release_tag}}", html.escape(release["tag"]))
                .replace("{{release_toolchain}}", html.escape(release["toolchain"]))
                .replace("{{release_date}}", release["date"])
                .replace("{{contribute_nav}}", contribute_nav(file, root))
                .replace("{{docs}}", DOCS)
                .replace("{{root}}", root)
                .replace("{{review_data}}", html.escape(args.review_data.rstrip("/") + "/")))
        (args.out / file).parent.mkdir(parents=True, exist_ok=True)
        (args.out / file).write_text(page)
    compatibility_pages(args.out, args.data)
    print(f"built {len(pages)} pages into {args.out}")


if __name__ == "__main__":
    main()
