#!/usr/bin/env python3
"""The browser check: serves a built site as GitHub Pages would and checks, in Chromium, what a
reader does: the shell and its two themes, the old addresses, the home page, the Named page, search,
a declaration, its review box (its one question, the reviews, people's then AI agents', and the AI review
in a twisty), the Reviewed page, formulas typeset, its dependency map, the other pages, and a phone.
Without --site it builds the fixture's site first (tests/fixture_site.py).

  python3 tests/validate_site.py [--site DIR | --url URL] [--only NAME,NAME] [--smoke]

`--smoke` checks a real build instead of the fixture's (`--site _site`, or the published site with
`--url`): the pages open without errors, and the first named declarations draw their maps.
Prints one line per check, then PASS (exit 0) or FAIL (exit 1). Errors in the page's console fail
the check that met them.
"""
from __future__ import annotations

import argparse
import base64
import functools
import gzip
import hashlib
import http.server
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
# label_issue and the issue forms are the review data repository's: TAU_REVIEW_DATA, else a checkout
# beside the website's.
DATA_REPO = Path(os.environ.get("TAU_REVIEW_DATA") or HERE.parents[2] / "tauceti-review-data")
CHECKS = {}


class Fail(AssertionError):
    pass


def check(fn):
    CHECKS[fn.__name__] = fn
    return fn


def expect(condition, what: str) -> None:
    if not condition:
        raise Fail(what)


def visit(browser, url: str, route: str, errors: list, before=None, **context):
    page = browser.new_context(**({"viewport": {"width": 1440, "height": 900}} | context)).new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    if before:
        before(page)
    page.goto(url + route, wait_until="load")
    page.wait_for_function("window.TauReview && window.TauReview.ready", timeout=30000)
    return page


def settle(page, route: str) -> None:
    page.wait_for_function(f"TauReview.route() === {route!r} && TauReview.ready", timeout=30000)


@check
def shell(browser, url, errors):
    page = visit(browser, url, "#/", errors)
    expect(page.locator(".brand").inner_text().strip() == "Tau Ceti Review", "the top bar names the site")
    expect(page.locator(".nav a").all_inner_texts() == ["Named", "Reviewed", "Browse", "Activity", "How to review"], "and its sections")
    expect("Fixture at B" in page.locator("#foot").inner_text(), "the footer names the pinned commit")
    background = "getComputedStyle(document.body).backgroundColor"
    expect(page.evaluate(background) == "rgb(11, 16, 22)", "dark at first, in the Atlas's colours")
    page.click("#theme")
    expect(page.evaluate(background) == "rgb(251, 250, 247)", "light at a click")
    page.reload(wait_until="load")
    page.wait_for_function("window.TauReview && window.TauReview.ready", timeout=30000)
    expect(page.evaluate(background) == "rgb(251, 250, 247)", "and light it stays")
    expect(page.evaluate("[TauReview.fnv('TauCeti.Place', 64), TauReview.fnv('Fixture.«term𝟚_»', 64), TauReview.fnv('ℝ', 64)]")
           == [47, 38, 8], "the page shards names as scripts/common.py does")


@check
def old_addresses(browser, url, errors):
    page = visit(browser, url, "#d=Fixture.double", errors)
    expect(page.evaluate("location.hash") == "#/d/Fixture.double", "#d= opens the declaration")
    page = visit(browser, url, "#q=triple", errors)
    expect(page.evaluate("location.hash") == "#/search/triple", "#q= searches")


@check
def home(browser, url, errors):
    page = visit(browser, url, "#/", errors)
    expect(page.locator("h1").inner_text() == "Review the mathematics in Fixture", "the home page")
    expect(page.locator(".stat").count() == 6 and page.locator("a.card").count() == 5, "its counts and its tiles")
    expect(page.locator("a.stat[href='#/reviewed'] b").inner_text() == "11", "how many are reviewed, a click from the list of them")
    expect(page.locator(".section", has_text="Latest named").locator(".list > li").count() == 2, "the latest named")
    expect(page.locator(".section", has_text="Areas").locator("a.chip").count() == 3, "the areas")
    still = page.locator("a.stat[href='#/activity/open']")
    expect(still.locator("span").inner_text() == "no, still open", "the noes still open, counted")
    n = still.locator("b").inner_text()
    still.click()
    page.wait_for_function("location.hash === '#/activity/open' && window.TauReview.ready")
    open_ = page.locator("section#open")
    expect(open_.locator("h2").inner_text().startswith("Answered no, still open")
           and str(open_.locator(".records > .thread").count()) == n and open_.locator("a.decl-link").count() == int(n),
           "and a click from which they are")
    # Scrolled to them: at the top, below the bar that stays there.
    expect(page.evaluate("(() => { const top = document.getElementById('open').getBoundingClientRect().top;"
                         " return top >= 0 && top < 150; })()"), "scrolled to them")


@check
def named(browser, url, errors):
    page = visit(browser, url, "#/named", errors)
    expect(page.locator(".list > li").count() == 2, "both announcements are listed")
    expect([h.split("\n")[0] for h in page.locator("main h2").all_inner_texts()] == ["Basic", "Uses"], "grouped by area")
    expect(page.locator("#ai").count() == 0, "no switch to count AI reviews: one reviewed by AI agents alone says so")
    page.click("[data-what=definition]")
    expect(page.locator(".list > li").count() == 1 and "Being double" in page.locator(".list > li").inner_text(), "the definitions filter")
    page.click(".list > li a")
    settle(page, "decl:Fixture.IsDouble")
    expect(page.locator("h1").inner_text() == "Being double", "an item opens its declaration, titled by Voyager")
    expect("is twice" not in page.locator("main").inner_text() and page.locator(".links a", has_text="Voyager's post").count() == 1,
           "Voyager's sentence is not repeated on the page, its post a link away")


@check
def search(browser, url, errors):
    page = visit(browser, url, "#/", errors)
    page.fill("#q", "triple")
    settle(page, "search:triple")
    expect(page.locator(".list .item-sub").first.inner_text().startswith("Fixture.triple"), "a name finds its declarations")
    page.fill("#q", "leaves alone")
    settle(page, "search:leaves alone")
    expect("Fixture.triple" in page.locator(".list .item-sub").all_inner_texts(), "words from a title find it")


@check
def declaration(browser, url, errors):
    page = visit(browser, url, "#/d/Fixture.triple", errors)
    expect(page.locator("h1").inner_text() == "A definition that version B leaves alone.", "titled by its docstring")
    expect(page.locator(".kind-row .kind").inner_text().lower() == "definition", "its kind")
    expect(page.locator(".lean pre").first.inner_text() == "def Fixture.triple (n : Nat) : Nat", "its signature, as the docs show it")
    expect(page.locator(".lean details:not([open]) summary", has_text="Definition").count() == 1, "its value, folded as in the docs")
    expect(page.locator("main > .md.prose").count() == 0, "a docstring that is all title is not said twice")
    expect(page.evaluate("[TauReview.afterTitle('First, wrapped\\nhere. Then more.', 'First, wrapped here.'), "
                         "TauReview.afterTitle('# A heading\\nText.', 'Text.'), TauReview.afterTitle('Only this.', 'Only this.')]")
           == ["Then more.", "# A heading\nText.", ""], "below a title, the docstring goes on from its second sentence")
    leads = page.evaluate("""[
      ["**Strassmann's theorem.** Let f be.", "Strassmann's theorem"],
      ["**Molien's formula**: the image.", "Molien's formula"],
      ["**Invariance of domain.** Let M.", "Brouwer's invariance of domain"],
      ["**Max-flow/min-cut theorem.** For c.", "The max-flow min-cut theorem"],
      ["**The Lindemann–Weierstrass theorem**, in Baker's form.", "The Lindemann–Weierstrass theorem"],
      ["**The cyclic Hasse norm theorem, placewise.** For L.", "The Hasse norm theorem"],
      ["**Construction B** of a code.", "Construction B"],
    ].map(([doc, title]) => TauReview.afterLead(doc, title))""")
    expect(leads == ["Let f be.", "The image.", "Let M.", "For c.", "**The Lindemann–Weierstrass theorem**, in Baker's form.",
                     "**The cyclic Hasse norm theorem, placewise.** For L.", "**Construction B** of a code."],
           "under Voyager's title, a bold opening that only names it goes, and one that says more stays")
    hrefs = page.eval_on_selector_all(".links a", "as => as.map(a => a.href)")
    expect("https://example.org/docs/Fixture/Basic.html#Fixture.triple" in hrefs, "the API docs")
    expect("https://github.com/test/fixture/blob/B/Fixture/Basic.lean#L15-L16" in hrefs, "the source at the pin")
    expect(page.locator("h2", has_text="Results about it").count() == 0 and page.locator("h2", has_text="What it is built from").count() == 0,
           "what it is built from and the results about it are the map's, not lists")
    page = visit(browser, url, "#/d/Fixture.triple_pos", errors)
    expect(page.locator(".lean pre").first.inner_text() == "theorem Fixture.triple_pos (n : Nat) (h : 0 < n) : 0 < Fixture.triple n",
           "a theorem's signature, section variables and all")
    ref = page.locator(".lean a.ref", has_text="Fixture.triple")
    expect(ref.get_attribute("href") == "#/d/Fixture.triple", "its names link")
    expect(page.locator(".lean details").count() == 0 and "omega" not in page.inner_text("main"), "no proof")
    expect(page.locator("h2", has_text="What it is about").count() == 0, "what a theorem is about is the map's, not a list")
    ref.hover()
    page.wait_for_selector(".tip")
    card = page.locator(".tip").first
    expect("Fixture.triple · Definition" in card.inner_text() and "def Fixture.triple (n : Nat) : Nat" in card.locator(".lean pre").first.inner_text(),
           "a name's card on hover: what it is, and its signature")
    inner = card.locator("a.ref[data-name]").first
    inner_name = inner.get_attribute("data-name")
    inner.hover()
    page.wait_for_function("document.querySelectorAll('.tip').length === 2")
    expect(inner_name in page.locator(".tip").nth(1).inner_text(), "a name in the card opens its own card on top")
    page.mouse.move(2, 2)
    page.wait_for_function("document.querySelectorAll('.tip').length === 0")
    page.locator(".lean .var[data-var=n]").first.hover()
    page.wait_for_selector(".tip")
    expect("n : Nat" in page.locator(".tip").first.inner_text() and page.locator("main .lean .var.hit").count() == 3,
           "a variable's card is its type, and its uses light up")


def on_github(url: str, kind: str):
    """What a "Send on GitHub" address files, as GitHub, the Label answers workflow and intake read it: its
    title, the label scripts/label_issue.py gives it, and its answers as evidence-store parses them. A title and
    a body only: no form (`template`), which GitHub has opened as an empty issue, dropping what was written
    (#79, #80), and no `labels`, which GitHub refuses to anyone who may not label."""
    sys.path.insert(0, str(HERE.parent / "scripts"))
    sys.path.append(str(DATA_REPO / "scripts"))
    from evidence_store import forms
    from label_issue import TEMPLATES, label_for, template_forms
    u, q = urlparse(url), parse_qs(urlparse(url).query)
    expect(f"{u.scheme}://{u.netloc}{u.path}" == "https://github.com/example/fixture-store/issues/new"
           and sorted(q) == ["body", "title"], f"a new issue on GitHub, its title and body only: {url}")
    title, body = q["title"][0], q["body"][0]
    return title, label_for({"title": title, "body": body}, template_forms(TEMPLATES)), forms.parse(kind, body)


def fixture():
    """tests/fixture_site.py, for the standard reviews it holds."""
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE.parent / "scripts"))
    import fixture_site
    return fixture_site


def its_standard_review(name: str, text: str) -> str:
    """What the copy instructions say of a declaration whose standard review is ``text``: its version, as
    scripts/standard.py hashes a text, and where its text is, in the shard scripts/common.py gives its name (the
    page computes both its own way, so this is the build's)."""
    from common import fnv_shard
    from standard import version_of
    return (f"Its standard review is version {version_of(text)}; "
            f"its text is under its name in https://example.org/data/standard/{fnv_shard(name, 256)}.json.")


def without_signin(page):
    """The site as it is with no sign-in in its settings: data/meta.json without `signin`."""
    def handle(route):
        r = route.fetch()
        meta = r.json()
        meta.pop("signin", None)
        route.fulfill(response=r, json=meta)
    page.route("**/data/meta.json", handle)


@check
def review(browser, url, errors):
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=without_signin)
    box = page.locator(".review")
    expect(box.locator(".ask").inner_text() == "Is this definition correctly stated?", "one question, naming what it asks about")
    expect(box.locator(".actions button").all_inner_texts() == ["Yes", "No"], "and two answers")
    page.evaluate("window.__opened = []; window.open = u => { window.__opened.push(u); return null; }")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    opened = lambda: page.evaluate("window.__opened[window.__opened.length - 1]")
    shown = box.locator("form.unfold:visible")
    box.locator(".actions button", has_text="Yes").click()
    expect(shown.count() == 1 and shown.locator("button.send").is_enabled(), "yes unfolds its form in the box, a reason optional")
    shown.locator("textarea").fill("Checked against Stacks.")
    shown.locator("button.send").click()
    expect(on_github(opened(), "review") == ("Correctly stated: Fixture.triple", "evidence:review",
                                             {"decl": "Fixture.triple", "commit": "B", "rationale": "Checked against Stacks."})
           and shown.count() == 0 and box.locator(".sent-note:visible").count() == 1,
           "Send opens a new issue on GitHub with the answer written in it as the review form writes it, and says so")
    page.wait_for_function("document.querySelector('.review .sent-note:not([hidden])').textContent.includes('clipboard')")
    expect("### Why\n\nChecked against Stacks." in page.evaluate("navigator.clipboard.readText()"),
           "and what was written is on the clipboard too, should GitHub lose it")
    box.locator(".actions button", has_text="No").click()
    expect(shown.locator("button.send").is_disabled(), "no unfolds the form that asks why, and will not send without it")
    shown.locator("textarea").fill("It is the wrong object.")
    shown.locator("button.send").click()
    expect(on_github(opened(), "problem") == ("Not correctly stated: Fixture.triple", "evidence:problem",
                                              {"decl": "Fixture.triple", "commit": "B", "rationale": "It is the wrong object."}),
           "and opens a new issue on GitHub with the no and its why written in it")
    expect(box.locator(".actions a", has_text="Read it in the API docs").get_attribute("href")
           == "https://example.org/docs/Fixture/Basic.html#Fixture.triple", "the review box links to the docs")
    tally = box.locator(".mark.tally.yes")
    expect(tally.locator(".trailer").inner_text() == "Correctly stated" and tally.locator(".who").inner_text() == "1 person · 2 AI",
           "the yeses counted: the person's, and the AI agents' that approved the AI review")
    expect(box.locator(".reviews-list .mark.person").count() == 1 and box.locator(".reviews-list .mark.agent:not(.stale)").count() == 2,
           "each review's mark, the person's and the two approving AI agents'")
    colours = page.evaluate("""() => { const probe = document.createElement('span'); document.body.append(probe);
      const of = v => { probe.style.color = `var(${v})`; return getComputedStyle(probe).color; };
      const person = of('--result'), ai = of('--ai'); probe.remove();
      const q = s => getComputedStyle(document.querySelector(s));
      return [q('.reviews-list .mark.person .tick').backgroundColor === person, q('.reviews-list .mark.agent:not(.stale) .tick').color === ai,
              q('.reviews-list .mark.agent:not(.stale) .ai').color === ai, person !== ai]; }""")
    expect(all(colours), f"a person's yes is a green tick, an approving AI agent's a blue one, its AI mark blue too ({colours})")
    why = box.locator(".reviews-list details.why")
    people = box.locator(".reviews-list details.people-box")
    expect(why.count() == 1 and why.evaluate("d => d.open") and people.count() == 1 and people.evaluate("d => d.open")
           and people.locator("details.why").count() == 1,
           "the person's reasons, open, in the green box of people's reviews, itself open (asked 2026-11-07)")
    listed = box.locator(".reviews-list").inner_text()
    expect(box.locator(".reviews-list .mark.stale .who").all_inner_texts() == ["Codex, GPT-6 Astra AI via @example"]
           and "Opus 5" not in listed and "withdrawn" not in listed and "earlier version" not in tally.inner_text(),
           "an answer withdrawn under an old name, and one superseded, left out: greyed, only the AI agent that said yes earlier")
    expect(why.evaluate("d => d.open") and "Compared with Fixture documentation" in why.inner_text(), "showing why")
    expect("Compared with its definition" not in box.inner_text(), "no AI agent's reasons on a declaration's page")
    expect(box.locator(".mark.tally.tested").count() == 1 and box.locator(".tests-list .pass").count() == 1, "Tested by: the listed test passes")
    test = box.locator(".tests-list details.test").first
    expect("triple_two" in test.locator("summary").inner_text() and "its value at 2" in test.locator("summary").inner_text(),
           "a test, a twisty saying which and what it checks")
    test.locator("summary").click()
    page.wait_for_function("document.querySelector('.tests-list details.test .lean pre')")
    expect("= 6" in test.locator(".lean pre").inner_text(), "which opens to its statement, as the docs show it")
    box.locator(".offer button", has_text="Suggest an improvement").click()
    shown.locator("textarea").fill("State it for any semiring.")
    shown.locator("button.send").click()
    expect(on_github(opened(), "question") == ("What could be better: Fixture.triple", "evidence:question",
                                               {"decl": "Fixture.triple", "commit": "B", "question": "State it for any semiring."}),
           "What could be better: a suggestion unfolds its form, and Send opens it on GitHub with the suggestion in it")
    box.locator(".offer button", has_text="Suggest a test").click()
    expect(shown.locator("textarea").count() == 3, "a test asks what it should satisfy, its Lean statement and what it would catch")
    shown.locator("textarea").first.fill("its value at 0")
    shown.locator("textarea").nth(1).fill("triple 0 = 0 ∧ ∀ n, triple (n + 1) = triple n + 3")
    shown.locator("button.send").click()
    expect(on_github(opened(), "challenge") == ("Suggested test: Fixture.triple", "evidence:challenge",
                                                {"decl": "Fixture.triple", "commit": "B", "property": "its value at 0",
                                                 "statement": "triple 0 = 0 ∧ ∀ n, triple (n + 1) = triple n + 3"}),
           "Tests: a test to suggest unfolds its form, and Send opens it on GitHub with the test in it, symbols and all")
    suggestion = box.locator(".report.question").inner_text()
    expect("suggested by @someone" in suggestion and "any semiring" in suggestion and "Issue #15" in suggestion,
           "and each suggestion shows, with who made it and its issue")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    box.locator(".ai-offer button").click()
    page.wait_for_function("document.querySelector('.ai-offer button').textContent.startsWith('Copied')")
    expected = ("Review Fixture.triple for the Fixture review site, following\n"
                "https://github.com/example/fixture-store/blob/main/AI-REVIEWS.md\n"
                "Read its Lean in depth and look for errors first; then approve, edit or write its standard review.\n"
                f"{its_standard_review('Fixture.triple', fixture().TRIPLE_V2)}\n"
                "Give your exact model, as AI-REVIEWS.md says: GPT-6 Astra, not GPT-6.\n"
                "The site shows it at Fixture commit B: https://example.org/#/d/Fixture.triple")
    expect(box.locator(".ai-prompt").is_visible() and box.locator(".ai-prompt").inner_text() == expected,
           "instructions for an AI agent to review it, filled in and shown: the Lean first, then its standard review's version")
    expect(page.evaluate("navigator.clipboard.readText()") == expected, "and copied with one click")
    expect(page.evaluate("[TauRender.questionWord('theorem', 'lemma'), TauRender.questionWord('structure', 'structure')]")
           == ["lemma", "structure"], "a lemma is asked about as a lemma")
    page = visit(browser, url, "#/d/Fixture.triple_comm", errors)
    box = page.locator(".review")
    expect(box.locator(".ask").inner_text() == "Is this theorem correctly stated?", "a theorem, as a theorem")
    no = box.locator(".mark.tally.no")
    expect(no.locator(".trailer").inner_text() == "Not correctly stated" and no.locator(".who").inner_text() == "1 person",
           "a no still open, counted apart from the yes")
    expect(box.locator(".reviews-list .mark.no.person").count() == 1 and box.locator(".reviews-list .mark.yes").count() == 1,
           "a cross for the no and a tick for the yes")
    report = box.locator(".reviews-list details.no[open] .report").inner_text()
    expect("answered no by @someone" in report and "the definition, unfolded" in report and "Issue #14" in report,
           "the no in full, open under its answerer's name: who, why, and its issue")
    expect(box.locator(".sub", has_text="Tests").count() == 1 and "No tests yet." in box.inner_text()
           and box.locator(".offer button", has_text="Suggest a test").count() == 1, "Tests, with a test to suggest, where nothing tests it yet")
    expect("No suggestions yet." in box.inner_text(), "What could be better, with nothing suggested yet")
    page = visit(browser, url, "#/d/Fixture.double_zero", errors)
    expect("what it rests on has changed" in page.locator(".review .reviews-list").inner_text(), "stale underneath, said")
    page = visit(browser, url, "#/d/Fixture.double", errors)
    box = page.locator(".review")
    expect(box.locator(".reviews-list .mark.person.stale").count() == 1
           and "earlier version" in box.locator(".reviews-list details.why > summary").inner_text()
           and "1 on an earlier version" in box.inner_text(), "a yes about an earlier version, greyed, its line saying so")
    suggested = box.locator(".tests-list details.test.suggested")
    expect(suggested.count() == 1 and "double n = n + n" in suggested.locator("summary").inner_text(), "the open suggested test")
    suggested.locator("summary").click()
    expect("Suggested by @example" in suggested.inner_text(), "which opens to who suggested it")
    page = visit(browser, url, "#/d/Int", errors)
    # Outside the library too, the statement asked about (asked for on 2026-10-26: `zero_smul` showed none):
    # Lean's printing at the version the library pins, where Mathlib's docs do not say the same.
    expect(page.locator(".lean pre").first.inner_text() == "inductive Int : Type", "outside the library, its statement")
    expect("As Lean prints it at the version Fixture uses" in page.locator(".lean-note").inner_text(), "and where it is from")
    box = page.locator(".review")
    expect("from the Test imports store" in box.inner_text(), "an imported review names its store")
    expect(box.locator(".actions button").all_inner_texts() == ["Yes", "No"] and page.locator(".map").count() == 0,
           "outside the library, a package the settings name is asked about too (Mathlib on the site), with no map")
    expect(box.locator(".actions a", has_text="Read it in Mathlib's docs").get_attribute("href")
           == "https://leanprover-community.github.io/mathlib4_docs/Init/Data/Int/Basic.html#Int", "and read in Mathlib's docs")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    box.locator(".ai-offer button").click()
    page.wait_for_function("document.querySelector('.ai-offer button').textContent.startsWith('Copied')")
    prompt = box.locator(".ai-prompt").inner_text()
    expect("The site shows it, from the Init that Fixture commit B builds on: https://example.org/#/d/Int" in prompt
           and its_standard_review("Int", fixture().INT_V1) in prompt, "its instructions for an AI agent say which version, and its review's")
    page = visit(browser, url, "#/d/Bool", errors)
    expect(page.locator(".review .actions").count() == 0, "a package the settings do not name is not asked about")
    expect("AI review" not in page.locator(".review").text_content(), "and has no AI review to say it lacks")


def parsed(resp):
    """The JSON of a file of the site as the server gave it: a module's file comes gzipped (data.js unpacks it)."""
    body = resp.body()
    return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)


def edited(*changes):
    """A `before` for `visit`: files of the site as the page gets them, but changed, to make a case the fixture lacks.
    Each change is a glob and a function that changes the file's parsed JSON in place. A changed file is answered
    as plain JSON, which the page reads as well as the gzipped file it asked for."""
    def answering(change):
        def answer(route):
            resp = route.fetch()
            data = parsed(resp)
            change(data)
            route.fulfill(status=resp.status, content_type="application/json", body=json.dumps(data, ensure_ascii=False))
        return answer

    def before(page):
        for pattern, change in changes:
            page.route(pattern, answering(change))
    return before


def in_module(name: str, change):
    """A change (for `edited`) of the entry of declaration ``name`` in its module's file, `change(entry)`."""
    def apply(data):
        for e in data["decls"]:
            if e["name"] == name:
                change(e)
    return apply


@check
def standard_review(browser, url, errors):
    """The standard review of `Fixture.triple`, which the page calls its AI review: the one current text in its three
    parts, who wrote it; and among the reviews, after the person's, the AI agents that approved it, what each checked
    (on hover), and greyed after them each AI agent that said yes earlier: here ASTRA, who wrote the first text."""
    page = visit(browser, url, "#/d/Fixture.triple", errors)
    box = page.locator(".review")
    expect(box.locator(".sub").all_text_contents() == ["Reviews", "AI review", "What could be better", "Tests"],
           "after the question, the reviews, then the AI review, the suggestions and the tests")
    ai = box.locator("details.standard-box")
    expect(ai.count() == 1 and ai.evaluate("d => d.open") and box.locator(".standard").is_visible(),
           "the AI review, a card, open (asked 2026-11-07)")
    expect(words(ai.locator("summary").text_content()) == "AI review · approved by 2 AI agents",
           "its line: the AI review, approved by two AI agents, and not marked out of date (the declaration has not changed)")
    expect([h.inner_text() for h in box.locator(".standard h2").all()] == ["What it says", "References and tests", "Lean subtleties"],
           "showing its three parts")
    ai.locator("summary").click()
    expect(not ai.evaluate("d => d.open") and not box.locator(".standard").is_visible(), "which its reader may close")
    ai.locator("summary").click()
    expect(box.locator(".standard").count() == 1 and "three times n." not in box.inner_text(),
           "one text, the current one: the earlier version of it is not on the page")
    version = fixture().standard.version_of(fixture().TRIPLE_V2)
    expect(box.locator(".std-version").inner_text()
           == f"Version {version[:8]} · 26 Oct 2026 · Claude Code, claude-opus-5-5 AI via @example", "its version, when it was written and by whom")
    reviews = box.locator(".reviews-list")
    marks = reviews.locator(".mark.agent:not(.stale)")
    expect(marks.count() == 2, "among the reviews, who approved this text")
    expect(marks.locator(".who").all_inner_texts() == ["Voyager, claude-fable-5-1 AI via @example",
                                                       "Claude Code, claude-opus-5-5 AI via @example"],
           "each AI agent, the latest first, with its exact model")
    # What each checked, on hover: the checks it made, those that did not apply, and when.
    axes = set(fixture().rb.STANDARD.names)
    voyager, claude = (m.get_attribute("title").split(" · ") for m in (marks.nth(0), marks.nth(1)))
    expect("Not applicable: choice" in marks.first.get_attribute("title"), "what each approver checked, on hover")
    expect(voyager[0].startswith("Checked: ") and set(voyager[0][9:].split(", ")) == axes - {"choice"}
           and voyager[1:] == ["Not applicable: choice", "27 Oct 2026"], f"Voyager found one not applicable ({voyager})")
    expect(claude[0].startswith("Checked: ") and set(claude[0][9:].split(", ")) == axes and claude[1:] == ["26 Oct 2026"],
           f"Claude Code checked all eight, with no half left empty ({claude})")
    comment = "https://github.com/example/fixture-store/issues/1#issuecomment-"
    expect([m.get_attribute("href") for m in marks.all()] == [comment + "4103", comment + "4102"]
           and box.locator(".std-version a").get_attribute("href") == comment + "4102",
           "each approval a link to its comment, and so the version to the comment that wrote it")
    expect(reviews.locator(".mark.person").count() == 1 and reviews.locator("details .mark.agent").count() == 0,
           "and the person's yes: no AI agent's reasons, an approval being a line")
    # After them, greyed, the AI agent that said yes earlier, in place of a count of them (asked for on 2026-11-02):
    # who, when, where it said so, which kind of yes, and on hover what it checked.
    earlier = reviews.locator(".mark.agent.stale")
    expect(earlier.count() == 1 and earlier.locator(".who").inner_text() == "Codex, GPT-6 Astra AI via @example"
           and earlier.locator(".note").inner_text() == "on an earlier version of the AI review"
           and earlier.get_attribute("href") == comment + "4101"
           and reviews.locator(".said", has=page.locator(".mark.stale")).locator("time").get_attribute("datetime") == "2026-10-25T10:00:00Z"
           and "said yes earlier" not in reviews.inner_text(),
           "then, greyed, the AI agent that approved an earlier text: who, when, its comment, and which kind of yes, with no count")
    astra = earlier.get_attribute("title").split(" · ")
    expect(astra[0].startswith("Checked: ") and set(astra[0][9:].split(", ")) == axes and astra[1:] == ["25 Oct 2026"],
           f"and on hover what it checked ({astra})")
    rows = reviews.locator(".mark.agent").evaluate_all("ms => ms.map(m => m.classList.contains('stale'))")
    expect(rows == [False, False, True], f"after the approvers ({rows})")


@check
def standard_review_states(browser, url, errors):
    """What the review box says of an AI review (the store's standard review) that is out of date, held, outside the
    library, or not there."""
    line = lambda box: words(box.locator("details.standard-box > summary").text_content())  # noqa: E731
    # Written for version A of the declaration, which has changed since: the text is still shown, and marked.
    page = visit(browser, url, "#/d/Fixture.double", errors)
    box = page.locator(".review")
    expect(line(box) == "AI review · not yet approved · written for an earlier version of this declaration",
           "a review written for an earlier version of the declaration says so, in its line")
    expect(box.locator(".standard h2").count() == 3 and box.locator(".standard").is_visible(), "and shows its text")
    stale = box.locator(".reviews-list .mark.agent.stale")
    expect(box.locator(".reviews-list .mark.agent:not(.stale)").count() == 0 and stale.count() == 1
           and stale.locator(".note").inner_text() == "on an earlier version of the declaration"
           and "Claude Code, claude-opus-5-5" in stale.locator(".who").inner_text(),
           "and has no approver for the declaration as it is: its writer approved it on an earlier one, greyed")
    # Held for the owner: written, not approved.
    page = visit(browser, url, "#/d/Fixture.triple_pos", errors)
    box = page.locator(".review")
    stale = box.locator(".reviews-list .mark.agent.stale")
    expect(line(box) == "AI review · not yet approved" and box.locator(".reviews-list .mark.agent:not(.stale)").count() == 0
           and stale.count() == 1 and stale.locator(".note").inner_text() == "before the AI review"
           and "Codex, GPT-6 Astra" in stale.locator(".who").inner_text() and "said yes earlier" not in box.inner_text(),
           "a review nobody has approved says so, and lists, greyed, the AI agent that said yes before it, in the earlier form")
    expect(box.locator(".std-version").inner_text().endswith("Tau Ceti review migration, claude-opus-5-5 AI via @example"),
           "and who wrote it")
    # More than one said yes earlier: each, the latest first, from the build (an approval of an earlier text) and from
    # the records (yeses of the earlier form, one of them made after the review was written: of the earlier form only).
    voyager = {"kind": "agent", "login": "example", "agent": {"tool": "Voyager", "model": "claude-fable-5-1"},
               "label": "Voyager (claude-fable-5-1) via example", "involvement": "unknown"}

    def approval(data):
        if "Fixture.triple_pos" in data:
            data["Fixture.triple_pos"]["earlierApprovals"] = [
                {"by": voyager, "at": "2026-10-26T08:00:00Z", "checked": {"object": "checked"},
                 "url": "https://github.com/example/fixture-store/issues/1#issuecomment-4110", "version": "0123456789abcdef"}]

    def later(e):
        astra = next(v for v in e["records"] if v["kind"] == "review" and v["by"]["kind"] == "agent")
        e["records"].append({**astra, "id": astra["id"] + "-later", "at": "2026-10-28T08:00:00Z"})
    page = visit(browser, url, "#/d/Fixture.triple_pos", errors,
                 before=edited(("**/data/standard/*.json", approval), ("**/data/m/*.json.gz", in_module("Fixture.triple_pos", later))))
    rows = page.locator(".review .reviews-list .mark.agent.stale").evaluate_all(
        "ms => ms.map(m => [m.querySelector('.who').textContent, m.querySelector('.note').textContent, m.parentElement.querySelector('time').dateTime])")
    expect(rows == [["Codex, GPT-6 Astra AI via @example", "earlier form", "2026-10-28T08:00:00Z"],
                    ["Voyager, claude-fable-5-1 AI via @example", "on an earlier version of the AI review", "2026-10-26T08:00:00Z"],
                    ["Codex, GPT-6 Astra AI via @example", "before the AI review", "2026-10-21T08:00:00Z"]],
           f"each AI agent that said yes earlier, the latest first, saying how ({rows})")
    # Outside the library, as inside it.
    page = visit(browser, url, "#/d/Int", errors)
    box = page.locator(".review")
    expect(line(box) == "AI review · approved by 1 AI agent", "a declaration of Mathlib has its AI review")
    expect([h.inner_text() for h in box.locator(".standard h2").all()] == ["What it says", "References and tests", "Lean subtleties"],
           "and shows it")
    expect(box.locator(".reviews-list .mark.agent .who").all_inner_texts() == ["Claude Code, claude-opus-5-5 AI via @example"]
           and "earlier" not in box.locator(".reviews-list").inner_text(), "approved by its writer, and by no one for an earlier text")
    # None yet.
    page = visit(browser, url, "#/d/Fixture.one", errors)
    box = page.locator(".review")
    expect("No AI review yet." in box.inner_text() and box.locator(".standard").count() == 0
           and box.locator("details.standard-box").count() == 0 and box.locator(".reviews-list .mark.agent").count() == 0
           and "said yes earlier" not in box.inner_text(),
           "a declaration without one says so, with nothing to open, and has no AI yes to count")
    expect(page.evaluate("Promise.all(['constructor', '__proto__', 'toString'].map(n => TauData.standard(n)))") == [None] * 3,
           "a name that every object has is not a declaration with a review")
    # An approver with no cell at all, and one that found every check not applicable: the half left empty is left out.
    def bare(data):
        if "Fixture.triple" in data:
            first, second = data["Fixture.triple"]["approvers"]
            first["checked"] = {}
            second["checked"] = {axis: "na" for axis in second["checked"]}
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=edited(("**/data/standard/*.json", bare)))
    titles = page.locator(".reviews-list .mark.agent:not(.stale)").evaluate_all("marks => marks.map(m => m.title)")
    expect(len(titles) == 2 and titles[0] == "27 Oct 2026" and titles[1].startswith("Not applicable: ")
           and titles[1].endswith(" · 26 Oct 2026") and "Checked" not in titles[1], f"on hover, only what there is ({titles})")


@check
def standard_review_where_the_site_asks(browser, url, errors):
    """The standard review, the page's AI review, belongs to the box's question (Ruling R16). `Bool` is outside the
    library, in a package the settings do not name, so the site does not ask about it: its page has no AI review
    section, no line saying it has none and no count of AI agents' yeses of the earlier form, though a store it imports
    holds one for it."""
    def earlier_yes(data):
        old = next(v for v in data["Int"]["records"] if v["kind"] == "review" and v["verdict"] == "accept" and v["by"]["kind"] == "agent")
        data["Bool"] = {"records": [{**{k: x for k, x in old.items() if k != "std"}, "id": "earlier-form", "decl": "Bool",
                                     "text": "Matches its definition."}]}
    page = visit(browser, url, "#/d/Bool", errors, before=edited(("**/data/upstream.json", earlier_yes)))
    expect(page.evaluate("async () => (await TauData.upstream()).Bool.records.map(v => [v.verdict, v.by.kind, v.std, v.inForce])")
           == [["accept", "agent", None, True]], "an AI agent's yes of the earlier form is on record for it")
    box = page.locator(".review")
    expect(box.locator(".actions").count() == 0, "the site does not ask about it")
    shown = box.text_content()
    expect(box.locator(".standard-box").count() == 0 and box.locator(".standard").count() == 0 and "AI review" not in shown
           and "No AI review yet." not in shown and box.locator(".mark.agent").count() == 0 and "earlier form" not in shown,
           "so its page has no AI review section, empty or listing that yes")
    page = visit(browser, url, "#/d/Int", errors)
    box = page.locator(".review")
    expect(box.locator("details.standard-box .standard").count() == 1 and "No AI review yet." not in box.text_content(),
           "a declaration of a package it does name keeps its section, its AI review in a twisty")


@check
def standard_review_html_is_inert(browser, url, errors):  # Review Focus 3: the fixture's V2 holds `<img src=x onerror="window.pwned=1">`
    page = visit(browser, url, "#/d/Fixture.triple", errors)
    ai = page.locator(".review details.standard-box")
    # the AI review is open: its text shows
    page.wait_for_timeout(500)  # the handler of an <img> that failed to load would have run by now
    expect(ai.evaluate("d => d.open") and page.evaluate("window.pwned") is None and "<img" in ai.locator(".standard").inner_text(),
           "raw HTML stays text, inside the AI review's twisty")
    expect(page.locator(".review .standard img").count() == 0, "and makes no element")


@check
def standard_review_unreachable(browser, url, errors):
    """A standard review that cannot be had leaves the page up, without it: a shard of data/standard/ that does not come,
    or a meta.json kept from before the shards, which names none."""
    page = visit(browser, url, "#/d/Fixture.triple", errors,
                 before=lambda p: p.route("**/data/standard/*.json", lambda route: route.abort()))
    box = page.locator(".review")
    expect(page.locator("main h1").first.inner_text() != "This page could not be shown"
           and box.locator(".ask").count() == 1 and box.locator(".standard").count() == 0 and "No AI review yet." in box.inner_text()
           and box.locator(".sub").all_text_contents() == ["Reviews", "AI review", "What could be better", "Tests"]
           and box.locator(".reviews-list .mark.person").count() == 1,
           "the shard blocked: the review box, its reviews, and no AI review")
    errors[:] = [e for e in errors if "net::ERR_FAILED" not in e]  # the browser's own line for the request blocked above
    asked = []

    def from_before_the_shards(p):
        p.on("request", lambda r: asked.append(r.url))
        edited(("**/data/meta.json", lambda meta: meta["shards"].pop("standard")))(p)
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=from_before_the_shards)
    expect(page.locator(".review .ask").count() == 1 and page.locator(".review .standard").count() == 0
           and not [u for u in asked if "/data/standard/" in u], "no shard named: none asked for, and the review box")


def without_standard(name: str, extra_yeses: int = 0):
    """A `before` for `visit`: the site as it was before ``name`` had a standard review, its entry gone from its
    shard in data/standard/. With ``extra_yeses``, that many more AI agents have said yes in the earlier form (copies
    of the one that has, under other ids)."""
    def more(e):
        yes = next(v for v in e["records"] if v["kind"] == "review" and v["verdict"] == "accept" and v["by"]["kind"] == "agent")
        e["records"] += [{**yes, "id": f"{yes['id']}-{i}"} for i in range(extra_yeses)]
    return edited(("**/data/standard/*.json", lambda data: data.pop(name, None)),
                  *([("**/data/m/*.json.gz", in_module(name, more))] if extra_yeses else []))


@check
def standard_review_earlier_form(browser, url, errors):
    """Without a standard review (an AI review, on the page), the AI agents that said yes in the earlier form are
    listed, last among the reviews and greyed: who, when, where they said so; what they wrote is not shown."""
    page = visit(browser, url, "#/d/Fixture.triple_pos", errors, before=without_standard("Fixture.triple_pos"))
    box = page.locator(".review")
    last = box.locator(".reviews-list > :last-child")
    expect("No AI review yet." in box.inner_text() and last.locator(".mark.agent.stale .note").inner_text() == "earlier form"
           and "Codex, GPT-6 Astra" in last.locator(".who").inner_text() and last.locator("time").get_attribute("datetime") == "2026-10-21T08:00:00Z"
           and last.locator("a.mark[href='https://github.com/example/fixture-store/issues/17']").count() == 1,
           "no AI review yet, and last among the reviews, greyed, the AI agent that said yes in the earlier form: who, when, where")
    expect("3 * n" not in box.inner_text() and box.locator(".reviews-list .mark.agent:not(.stale)").count() == 0
           and box.locator(".reviews-list .mark.person").count() == 1, "listed, its reasons not shown: the answers are people's")
    page = visit(browser, url, "#/d/Fixture.triple_pos", errors, before=without_standard("Fixture.triple_pos", extra_yeses=1))
    expect(page.locator(".review .reviews-list .mark.agent.stale").count() == 2, "and each of them")
    # An AI agent's yes of the new form (a write, an edit, an approval) is not one of the earlier form.
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=without_standard("Fixture.triple"))
    expect("No AI review yet." in page.locator(".review").inner_text() and page.locator(".review .reviews-list .mark.agent").count() == 0,
           "the new form's yeses are not listed as the earlier's")


def words(text: str) -> str:
    """A text as a reader reads it: its spaces, no-break ones too, one each."""
    return " ".join(text.split())


def person(login: str) -> dict:
    """A person, as a record the page reads names its author."""
    return {"kind": "person", "login": login, "agent": None, "label": login, "involvement": "unknown"}


def with_answers(name: str, *answers: dict):
    """A `before` for `visit`: more answers on ``name``, each a copy of its first review as the page gets it, under an id of
    its own, with no reference or checks, and with the fields given."""
    def add(e):
        first = next(v for v in e["records"] if v["kind"] == "review")
        e["records"] += [{**first, "id": f"{first['id']}-{i}", "reference": None, "checked": {}, **a} for i, a in enumerate(answers)]
    return edited(("**/data/m/*.json.gz", in_module(name, add)))


@check
def review_layout(browser, url, errors):
    """The review box as the owner asked for it on 2026-11-02: after the question, Reviews, people's first and then the
    AI agents' (their approvals of the AI review and their noes), the latest first in each, and after those, greyed,
    the AI agents that said yes earlier; then the AI review, one twisty, closed; then What could be better and Tests.
    Each person's answer is a twisty under their name that opens to
    what they said, a no still open open already; a yes with nothing more to say is just its line. Here `Fixture.triple`
    has four answers more, given out of order: two people's yeses, a person's no and an AI agent's no, both open."""
    astra = {"kind": "agent", "login": "example", "agent": {"tool": "Codex", "model": "GPT-6 Astra"},
             "label": "Codex (GPT-6 Astra) via example", "involvement": "unknown"}
    issue = "https://github.com/example/fixture-store/issues/"
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=with_answers(
        "Fixture.triple",
        {"by": person("reader"), "at": "2026-10-28T09:00:00Z", "url": issue + "90", "text": "Checked against Stacks, Tag 0001."},
        {"by": astra, "at": "2026-10-20T09:00:00Z", "url": issue + "92", "verdict": "problem", "state": "open",
         "text": "It is stated for `Nat` alone."},
        {"by": person("critic"), "at": "2026-10-29T09:00:00Z", "url": issue + "91", "verdict": "problem", "state": "open",
         "text": "It should be stated for any semiring."},
        {"by": person("quiet"), "at": "2026-10-27T12:00:00Z", "url": issue + "93"}))
    box = page.locator(".review")
    expect(box.locator(".sub").all_text_contents() == ["Reviews", "AI review", "What could be better", "Tests"],
           "after the question: Reviews, the AI review, What could be better, Tests")
    # Each line of the list: whose (a person's mark, or an AI agent's), who, when, and whether it opens.
    # People's reviews are one box, first and open; each of its reviews a row of its own, then the AI agents' rows.
    people = box.locator(".reviews-list > details.people-box")
    expect(people.count() == 1 and people.evaluate("d => d.open")
           and box.locator(".reviews-list > *").first.evaluate("r => r.classList.contains('people-box')"),
           "people's reviews together in one box, first in the list, open")
    rows = box.locator(".reviews-list > *").evaluate_all("""rows => rows.flatMap(r => r.classList.contains('people-box')
        ? [...r.querySelectorAll(':scope > .twisty-body > .person-review > *')] : [r]).map(r => {
      const m = r.querySelector('.mark'), t = r.querySelector('time'), note = m && m.querySelector(':scope > .note');
      return m ? [m.classList.contains('agent') ? 'agent' : 'person', m.querySelector('.who').textContent, t && t.dateTime, r.tagName === 'DETAILS',
                  note ? note.textContent : '']
               : ['line', r.textContent]; })""")
    expect(rows == [["person", "@critic", "2026-10-29T09:00:00Z", True, ""],
                    ["person", "@reader", "2026-10-28T09:00:00Z", True, ""],
                    ["person", "@quiet", "2026-10-27T12:00:00Z", False, ""],
                    ["person", "@example", "2026-09-25T10:00:00Z", True, ""],
                    ["agent", "Voyager, claude-fable-5-1 AI via @example", "2026-10-27T10:00:00Z", False, ""],
                    ["agent", "Claude Code, claude-opus-5-5 AI via @example", "2026-10-26T10:00:00Z", False, ""],
                    ["agent", "Codex, GPT-6 Astra AI via @example", "2026-10-20T09:00:00Z", True, ""],
                    ["agent", "Codex, GPT-6 Astra AI via @example", "2026-10-25T10:00:00Z", False, "on an earlier version of the AI review"]],
           f"people first, then the AI agents, the latest first in each; then those that said yes earlier ({rows})")
    yes, no = box.locator(".mark.tally.yes"), box.locator(".mark.tally.no")
    expect(yes.locator(".who").inner_text() == "3 people · 2 AI" and no.locator(".who").inner_text() == "1 person · 1 AI",
           "over them, the yeses and the noes still open, counted")
    # A person's yes: in its own box in the people's box, under their name, open to what they said (asked 2026-11-07).
    reader = box.locator(".people-box .person-review > details", has=page.locator(".who", has_text="@reader"))
    expect(reader.count() == 1 and reader.evaluate("d => d.open")
           and "@reader" in reader.locator("summary").inner_text() and "28 Oct 2026" in reader.locator("summary").inner_text()
           and "Checked against Stacks, Tag 0001." in reader.locator(".twisty-body").inner_text(),
           "a person's yes, in a box of its own: their name and when on its line, and what they said")
    reader.locator("summary").click()
    expect(not reader.evaluate("d => d.open"), "which its reader may fold")
    # A no still open: open already, in full.
    critic = box.locator(".people-box .person-review > details", has=page.locator(".who", has_text="@critic"))
    expect(critic.evaluate("d => d.open") and "answered no by @critic" in critic.locator(".twisty-body .report").inner_text()
           and "It should be stated for any semiring." in critic.locator(".twisty-body").inner_text(),
           "a person's no still open, open already: the no in full")
    agent_no = box.locator(".reviews-list > details", has=page.locator(".who", has_text="Codex"))
    expect(agent_no.evaluate("d => d.open") and "It is stated for" in agent_no.locator(".twisty-body").inner_text(),
           "and an AI agent's, as a person's")
    # A yes with nothing more to say: its line, its mark the link to its issue.
    quiet = box.locator(".people-box .person-review > :not(details)", has=page.locator(".who", has_text="@quiet"))
    expect(quiet.count() == 1 and quiet.locator(f"a.mark[href='{issue}93']").count() == 1, "a yes with no reasons, just its line")
    # The AI review: after the reviews, one card, open, that its reader may close.
    ai = box.locator("details.standard-box")
    after = page.evaluate("""() => { const list = document.querySelector('.review .reviews-list'), ai = document.querySelector('.review details.standard-box');
      return !!(list && ai && list.compareDocumentPosition(ai) & Node.DOCUMENT_POSITION_FOLLOWING); }""")
    expect(after and ai.count() == 1 and ai.evaluate("d => d.open") and ai.locator("summary").text_content().startswith("AI review")
           and box.locator(".standard").is_visible() and box.locator(".std-version").is_visible(),
           "the AI review after the reviews: a card, open, its line saying AI review, its text and its version shown")
    ai.locator("summary").click()
    expect(not box.locator(".standard").is_visible(), "which closes when its line is clicked")
    # Nothing at all.
    page = visit(browser, url, "#/d/Fixture.Pos", errors)
    box = page.locator(".review")
    expect(box.locator(".sub").all_text_contents() == ["Reviews", "AI review", "What could be better", "Tests"]
           and "No reviews yet." in box.inner_text() and "No AI review yet." in box.inner_text()
           and box.locator(".reviews-list, details.standard-box").count() == 0,
           "a declaration nobody has reviewed: no reviews yet, and no AI review yet")


@check
def noes_are_every_ones(browser, url, errors):
    """An AI agent's no is an answer as ever (its yes is an approver, or a number): here the no on `Fixture.triple_comm`
    is Astra's, not a person's."""
    def astra(e):
        no = next(v for v in e["records"] if v["kind"] == "review" and v["verdict"] == "problem")
        no["by"] = {"kind": "agent", "login": "example", "agent": {"tool": "Codex", "model": "GPT-6 Astra"},
                    "label": "Codex (GPT-6 Astra) via example", "involvement": "unknown"}
    page = visit(browser, url, "#/d/Fixture.triple_comm", errors,
                 before=edited(("**/data/m/*.json.gz", in_module("Fixture.triple_comm", astra))))
    box = page.locator(".review")
    expect(box.locator(".mark.tally.no .who").inner_text() == "1 AI" and box.locator(".reviews-list .mark.no.agent").count() == 1
           and box.locator(".reviews-list .mark.yes.person").count() == 1,
           "an AI agent's no counted as its own, beside the person's yes")
    marks = box.locator(".reviews-list .mark").evaluate_all("ms => ms.map(m => m.classList.contains('agent') ? 'agent' : 'person')")
    expect(marks == ["person", "agent"], f"the person's yes first, the AI agent's no after it, though it is the later ({marks})")
    no = box.locator(".reviews-list details.no")
    expect(no.evaluate("d => d.open") and "answered no by" in no.locator(".report").inner_text()
           and "Codex, GPT-6 Astra" in no.locator(".report").inner_text() and "the definition, unfolded" in no.locator(".report").inner_text(),
           "and shown in full, open as a person's no still open is")


@check
def standard_instructions(browser, url, errors):
    """The instructions for an AI agent say whether the declaration has a standard review and where its raw Markdown
    is: an agent edits Markdown, and the page shows it rendered."""
    def copied(route):
        page = visit(browser, url, route, errors)
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        page.locator(".ai-offer button").click()
        page.wait_for_function("document.querySelector('.ai-offer button').textContent.startsWith('Copied')")
        return page, page.locator(".ai-prompt").inner_text()
    page, prompt = copied("#/d/Fixture.one")
    expected = ("Review Fixture.one for the Fixture review site, following\n"
                "https://github.com/example/fixture-store/blob/main/AI-REVIEWS.md\n"
                "Read its Lean in depth and look for errors first; then approve, edit or write its standard review.\n"
                "It has no standard review yet.\n"
                "Give your exact model, as AI-REVIEWS.md says: GPT-6 Astra, not GPT-6.\n"
                "The site shows it at Fixture commit B: https://example.org/#/d/Fixture.one")
    expect(prompt == expected and page.evaluate("navigator.clipboard.readText()") == expected,
           "without a standard review, the instructions say so, and to write one")
    page, prompt = copied("#/d/Fixture.triple_pos")
    found = re.search(r"version (\w{16}); its text is under its name in https://example\.org/(data/standard/\d+\.json)\.", prompt)
    expect(found is not None and its_standard_review("Fixture.triple_pos", fixture().TRIPLE_POS_V1) in prompt,
           f"with one, its version and where its text is ({prompt!r})")
    # The address is the build's: its Markdown, raw, under the name, and of the version the instructions name.
    raw = page.evaluate("async path => (await (await fetch(path)).json())['Fixture.triple_pos']", found.group(2))
    expect(raw["version"] == found.group(1) and raw["text"] == fixture().TRIPLE_POS_V1,
           "and there the raw text of that version, which an agent can edit")


@check
def standard_activity(browser, url, errors):
    """A record of the standard review is one line in Activity's Latest: who did what, the declaration's link, no text. A
    reader sees it called the AI review there, as on a declaration's page (asked for on 2026-11-02)."""
    page = visit(browser, url, "#/activity", errors)
    latest = page.locator(".section", has=page.locator("h2", has_text="Latest"))
    lines = latest.locator(".thread.std")
    did = lambda line: re.search(r"(wrote|edited|restored|approved) the AI review", line.inner_text()).group(1)  # noqa: E731
    seen = [(line.locator("a.decl-link").inner_text(), did(line)) for line in lines.all()]
    expect(seen == [("Fixture.triple_pos", "wrote"), ("Fixture.triple", "approved"), ("Fixture.triple", "edited"),
                    ("Fixture.triple", "wrote"), ("Int", "wrote"), ("Fixture.double", "wrote")],
           f"what was done to each standard review, the latest first ({seen})")
    approved = lines.nth(1)
    expect("Voyager · claude-fable-5-1" in approved.inner_text() and "27 Oct 2026" in approved.inner_text(), "by whom, and when")
    expect(approved.locator("a[href='https://github.com/example/fixture-store/issues/1#issuecomment-4103']").inner_text() == "comment",
           "with a link to its comment")
    expect([line.evaluate("l => l.classList.contains('old')") for line in lines.all()] == [False] * 5 + [True],
           "dimmed when it no longer speaks for the declaration, as a record is (the one written for version A of `double`)")
    expect(lines.locator(".md, .verdict, details, pre, p").count() == 0
           and "What it says" not in page.inner_text("main") and "three times the natural number" not in page.inner_text("main"),
           "with no body: the text of a review is not in Activity")
    link, said = approved.locator("a.decl-link").bounding_box(), approved.locator(".thread-head").bounding_box()
    expect(abs(link["y"] - said["y"]) < 8, f"one line, the declaration's link beside what was done ({link['y']}, {said['y']})")
    # The version held for the owner (a comment, which must reply to a record) hangs from the AI agent's yes of the
    # earlier form; the build leaves it out of that yes's replies, so the yes is listed as it was, with no reply under it.
    yes = latest.locator(".thread", has_text="positive when")
    expect(yes.count() == 1 and yes.locator(".reply").count() == 0,
           "a version of the standard review is not a reply to the yes it hangs from")

    def restore(data):
        next(v for v in data["recent"] if v.get("std") == "approved")["std"] = "restored"
    page = visit(browser, url, "#/activity", errors, before=edited(("**/data/activity.json", restore)))
    expect(page.locator(".thread.std", has_text="restored the AI review").count() == 1, "a restore is said so")
    expect("standard review" not in page.inner_text("main"), "and nowhere on the page is it the standard review")


class FakeGitHub:
    """GitHub as the page meets it signing in and filing: its sign-in page sends the reader straight back with a code
    (or, denied, with an error); the helper swaps the code for a token; the API says whose it is, and files issues and
    comments, kept here to look at. `refuse` makes the next filings answer that status instead."""
    CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, X-GitHub-Api-Version"}

    def __init__(self, page, back_to: str):
        self.back_to, self.deny, self.refuse = back_to, False, None
        self.authorized, self.exchanged, self.issues, self.comments = [], [], [], []
        page.route(re.compile(r"^https://github\.com/login/oauth/authorize\?"), self.authorize)
        page.route("https://signin.example.org/token", self.exchange)
        page.route("https://api.github.com/**", self.api)

    def authorize(self, route):
        q = {k: v[0] for k, v in parse_qs(urlparse(route.request.url).query).items()}
        self.authorized.append(q)
        back = f"error=access_denied&state={q['state']}" if self.deny else f"code=the-code&state={q['state']}"
        route.fulfill(status=302, headers={"Location": f"{self.back_to}?{back}"})

    def exchange(self, route):
        if route.request.method == "OPTIONS":
            return route.fulfill(status=204, headers=self.CORS)
        self.exchanged.append(route.request.post_data_json)
        route.fulfill(status=200, headers=self.CORS, json={"access_token": "ghu_fixture", "token_type": "bearer", "expires_in": 28800})

    def api(self, route):
        req, path = route.request, urlparse(route.request.url).path
        if req.method == "OPTIONS":
            return route.fulfill(status=204, headers=self.CORS)
        auth = req.headers.get("authorization")
        if path == "/user" and auth == "Bearer ghu_fixture":
            return route.fulfill(status=200, headers=self.CORS, json={"login": "tester"})
        if self.refuse and req.method == "POST":
            return route.fulfill(status=self.refuse, headers=self.CORS, json={"message": "Bad credentials"})
        if path == "/repos/example/fixture-store/issues" and req.method == "POST":
            n = 40 + len(self.issues)
            self.issues.append({"auth": auth, **req.post_data_json})
            return route.fulfill(status=201, headers=self.CORS,
                                 json={"number": n, "html_url": f"https://github.com/example/fixture-store/issues/{n}"})
        m = re.fullmatch(r"/repos/example/fixture-store/issues/(\d+)/comments", path)
        if m and req.method == "POST":
            self.comments.append((int(m.group(1)), req.post_data_json["body"], auth))
            return route.fulfill(status=201, headers=self.CORS, json={"id": 1})
        route.fulfill(status=404, headers=self.CORS, json={"message": "Not Found"})


@check
def signin(browser, url, errors):
    import yaml
    from evidence_store import forms
    fake = {}

    def before(page):
        page.add_init_script("window.__opened = []; window.open = u => { window.__opened.push(u); return null; };")
        fake["gh"] = FakeGitHub(page, url)
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=before)
    gh, box = fake["gh"], page.locator(".review")
    note, shown = box.locator(".sent-note:visible"), box.locator("form.unfold:visible")
    opened = lambda: page.evaluate("window.__opened[window.__opened.length - 1]")
    kept = lambda: page.evaluate("JSON.parse(localStorage.getItem('tauceti-review:github') || 'null')")
    said = lambda pattern: page.wait_for_function(  # in the note showing: each form has its own
        f"[...document.querySelectorAll('.review .sent-note')].some(n => !n.hidden && /{pattern}/.test(n.textContent))", timeout=30000)

    def via_github(button):
        """Off to GitHub (the fake) and back, which loads the page afresh."""
        with page.expect_navigation(wait_until="load", timeout=30000):
            button.click()
        page.wait_for_function("window.TauReview && window.TauReview.ready", timeout=30000)
    issue = lambda i, kind: (gh.issues[i]["title"], gh.issues[i]["labels"], forms.parse(kind, gh.issues[i]["body"]))
    # The forms as the site writes them are the templates' forms: titles, labels, and fields in order.
    site_forms = page.evaluate("TauRender.FORMS")
    for name, f in site_forms.items():
        t = yaml.safe_load((DATA_REPO / ".github" / "ISSUE_TEMPLATE" / name).read_text(encoding="utf-8"))
        expect((f["title"], [f["label"]], [tuple(x) for x in f["fields"]])
               == (t["title"], t["labels"], [(b["id"], b["attributes"]["label"]) for b in t["body"] if b["type"] != "markdown"]),
               f"{name}: the site writes an issue as the form does")
    expect(sorted(site_forms) == ["evidence-challenge.yml", "evidence-problem.yml", "evidence-question.yml", "evidence-review.yml"],
           "each form the review box fills in")
    # Signed out: an answer goes to GitHub, filled in; signing in is offered to whoever reviews several.
    how = box.locator("p.how").inner_text()
    expect(how.startswith("Yes and No open a short form here") and "Reviewing several declarations?" in how
           and box.locator("p.how button", has_text="Sign in with GitHub").count() == 1, "signed out, said: GitHub first, signing in for several")
    box.locator(".actions button", has_text="Yes").click()
    offer = shown.locator(".signin-offer")
    expect(shown.count() == 1 and shown.locator("button.send").inner_text() == "Send on GitHub ↗"
           and offer.is_visible() and "Reviewing several declarations?" in offer.inner_text()
           and shown.locator("button", has_text="or send it on GitHub").is_hidden(), "signed out, Yes opens its form, and Send goes to GitHub")
    shown.locator("button.send").click()
    expect(on_github(opened(), "review") == ("Correctly stated: Fixture.triple", "evidence:review", {"decl": "Fixture.triple", "commit": "B"})
           and note.inner_text().startswith("Opened on GitHub"), "and answers on GitHub, filled in")
    box.locator(".actions button", has_text="Yes").click()
    via_github(shown.locator(".signin-offer button", has_text="Sign in with GitHub"))
    # GitHub sends the reader back; the page signs in, and files the yes it was given.
    said("Filed")
    a = gh.authorized[0]
    expect((a["client_id"], a["redirect_uri"], a["code_challenge_method"]) == ("Iv23fixture", "https://example.org/", "S256")
           and len(a["code_challenge"]) == 43 and len(a["state"]) >= 20, "off to GitHub with the app's client ID, a state and PKCE")
    x = gh.exchanged[0]
    verifier = base64.urlsafe_b64encode(hashlib.sha256(x["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    expect(x["code"] == "the-code" and x["redirect_uri"] == "https://example.org/" and verifier == a["code_challenge"],
           "the helper is given the code and the verifier that matches the challenge")
    expect(issue(0, "review") == ("Correctly stated: Fixture.triple", ["evidence:review"], {"decl": "Fixture.triple", "commit": "B"})
           and gh.issues[0]["auth"] == "Bearer ghu_fixture", "the yes is filed as the form files it: intake reads it so")
    expect(page.evaluate("location.search") == "" and page.evaluate("location.hash") == "#/d/Fixture.triple",
           "and the page's address is as it was")
    expect("issue #40" in note.inner_text() and "by @tester" in note.inner_text()
           and note.locator("a[href='https://github.com/example/fixture-store/issues/40']").count() == 1, "it says so, with its issue")
    expect(kept()["login"] == "tester" and kept()["token"] == "ghu_fixture" and "Answering as @tester" in box.locator("p.how").inner_text(),
           "and whom it answers as")
    # Undo: /withdraw on its issue.
    note.locator("button", has_text="Undo").click()
    said("Taken back")
    expect(gh.comments == [(40, "/withdraw", "Bearer ghu_fixture")], "Undo comments /withdraw on the issue")
    # Signed in, Yes is one click.
    box.locator(".actions button", has_text="Yes").click()
    said("issue #41")
    expect(len(gh.issues) == 2 and shown.count() == 0, "signed in, Yes files at once, with no form")
    box.locator(".actions button", has_text="Yes").click()
    expect(len(gh.issues) == 2 and note.count() == 1, "and again says so, filing nothing twice")
    note.locator("button", has_text="Add why").click()
    expect(shown.count() == 1 and shown.locator("label").inner_text() == "Why is it correctly stated?"
           and shown.locator("button.send").is_disabled() and shown.locator(".again").is_visible(), "Add why: the reason is the point")
    shown.locator("textarea").fill("Checked against Stacks.")
    shown.locator("button.send").click()
    said("issue #42")
    expect(issue(2, "review")[2] == {"decl": "Fixture.triple", "commit": "B", "rationale": "Checked against Stacks."},
           "filed again, with why")
    # No, a suggestion, a test: their forms, and Send files them.
    box.locator(".actions button", has_text="No").click()
    expect(shown.locator("button.send").inner_text() == "Send" and shown.locator("button.send").is_disabled(), "No asks why")
    shown.locator("textarea").fill("It is the wrong object.")
    shown.locator("button.send").click()
    said("your no, issue #43")
    expect(issue(3, "problem") == ("Not correctly stated: Fixture.triple", ["evidence:problem"],
                                   {"decl": "Fixture.triple", "commit": "B", "rationale": "It is the wrong object."}), "the no, filed")
    expect(note.locator("button", has_text="Add why").count() == 0 and note.locator("button", has_text="Undo").count() == 1,
           "a no can be taken back too")
    box.locator(".offer button", has_text="Suggest an improvement").click()
    shown.locator("textarea").fill("State it for any semiring.")
    shown.locator("button.send").click()
    said("your suggestion, issue #44")
    expect(issue(4, "question") == ("What could be better: Fixture.triple", ["evidence:question"],
                                    {"decl": "Fixture.triple", "commit": "B", "question": "State it for any semiring."}), "the suggestion")
    box.locator(".offer button", has_text="Suggest a test").click()
    shown.locator("textarea").nth(0).fill("its value at 0")
    shown.locator("textarea").nth(1).fill("triple 0 = 0")
    shown.locator("textarea").nth(2).fill("a definition off by one")
    shown.locator("button.send").click()
    said("your test, issue #45")
    expect(issue(5, "challenge") == ("Suggested test: Fixture.triple", ["evidence:challenge"],
                                     {"decl": "Fixture.triple", "commit": "B", "property": "its value at 0", "statement": "triple 0 = 0",
                                      "catches": "a definition off by one"}), "the test")
    box.locator(".actions button", has_text="No").click()
    shown.locator("textarea").fill("Off by one.")
    shown.locator("button", has_text="or send it on GitHub").click()
    expect(on_github(opened(), "problem")[2] == {"decl": "Fixture.triple", "commit": "B", "rationale": "Off by one."}
           and len(gh.issues) == 6, "signed in, it still opens on GitHub if asked")
    # A sign-in that has ended: say so, sign in again, and file it then.
    gh.refuse = 401
    box.locator(".actions button", has_text="No").click()
    shown.locator("textarea").fill("Off by two.")
    shown.locator("button.send").click()
    said("sign-in has ended")
    expect(kept() is None, "an ended sign-in is forgotten")
    gh.refuse = None
    via_github(note.locator("button", has_text="Sign in with GitHub and send"))
    said("your no, issue #46")
    expect(issue(6, "problem")[2]["rationale"] == "Off by two." and len(gh.authorized) == 2, "signed in again, the no is filed")
    # Sign out.
    box.locator("p.how button", has_text="Sign out").click()
    expect(kept() is None and box.locator("p.how").inner_text().startswith("Yes and No open a short form here"), "Sign out forgets the sign-in")
    # GitHub not given access: back with the answer, and another way to send it.
    gh.deny = True
    box.locator(".actions button", has_text="Yes").click()
    via_github(shown.locator(".signin-offer button", has_text="Sign in with GitHub"))
    said("not given access")
    expect(shown.count() == 1 and note.locator("button", has_text="Send it on GitHub instead").count() == 1
           and len(gh.exchanged) == 2 and len(gh.issues) == 7, "denied: said, nothing filed, and GitHub's form offered")
    # A reply GitHub did not send (no sign-in under way here, or another state) is not used.
    page.goto(url + "?code=forged&state=forged#/d/Fixture.triple", wait_until="load")
    settle(page, "decl:Fixture.triple")
    expect(len(gh.exchanged) == 2 and kept() is None and page.evaluate("location.search") == "", "a forged reply is not used")
    # A sign-in whose token has ended counts as none.
    page.evaluate("localStorage.setItem('tauceti-review:github', JSON.stringify({token: 'ghu_old', login: 'tester', expires: Date.now() - 1}))")
    page.reload(wait_until="load")
    settle(page, "decl:Fixture.triple")
    expect(page.locator(".review p.how").inner_text().startswith("Yes and No open a short form here"), "an ended sign-in shows as signed out")
    errors[:] = [e for e in errors if "status of 401" not in e]  # the browser's own line for the 401 above, asked for


@check
def reviewed(browser, url, errors):
    page = visit(browser, url, "#/reviewed", errors)
    expect(page.locator("h1").inner_text() == "Reviewed" and page.locator(".nav a.on").inner_text() == "Reviewed", "the Reviewed page")
    items = page.locator(".list > li")
    expect(items.count() == 11, "every declaration answered for")
    expect(page.locator(".list a[href='#/d/Int'] .answers .badge").inner_text() == "Init", "one outside the library, its package said")
    first = items.first
    expect(first.locator(".item-sub").inner_text() == "Fixture.triple", "the latest answer first: Voyager's approval of its standard review")
    expect(first.locator(".answer.yes").text_content() == "✓1 person · 3 AI" and first.locator(".answer.no").count() == 0,
           "with its yes, a person's and three AI agents' (who wrote, edited and approved its standard review)")
    both = items.filter(has=page.locator("a[href='#/d/Fixture.triple_comm']"))
    expect(both.locator(".answer.yes").count() == 1 and both.locator(".answer.no").count() == 1, "one with its yes and its no")
    page.click("[data-answer=no]")
    expect(page.locator(".list > li").count() == 1, "the noes still open")
    page.click("[data-answer=yes]")
    expect(page.locator(".list > li").count() == 6, "the yeses")
    page.select_option("select[aria-label='Answered by']", "ai")
    expect(page.locator(".list .item-sub").all_inner_texts() == ["Fixture.triple", "Int", "Fixture.triple_pos"], "the AI agents' yeses")
    expect(page.locator(".list .answer.yes").all_text_contents() == ["✓3 AI", "✓1 AI", "✓1 AI"], "counted as AI")
    page.click(".list > li a")
    settle(page, "decl:Fixture.triple")
    expect(page.locator(".review .mark.tally.yes").count() == 1, "an item opens its declaration")


@check
def reviewed_filters(browser, url, errors):
    page = visit(browser, url, "#/reviewed", errors)
    names = lambda: page.locator(".list .item-sub").all_inner_texts()  # noqa: E731
    who, order, roadmap = (f"select[aria-label='{label}']" for label in ("Answered by", "Order", "Roadmap"))
    # One AI model's answers: each model that answered, how many it answered for, the withdrawn one not among them.
    models = page.locator(who + " optgroup option").all_inner_texts()
    expect(models == ["claude-opus-5-5 (3)", "GPT-6 Astra (2)", "claude-fable-5-1 (1)"], f"the models that answered ({models})")
    page.select_option(who, "model:GPT-6 Astra")
    expect(names() == ["Fixture.triple", "Fixture.triple_pos"], "one model's answers")
    expect(page.locator(".list .answer.yes").all_text_contents() == ["✓1 AI", "✓1 AI"], "counted alone")
    # Those with most answers standing first (this version's yeses and the noes still open, of whoever is counted),
    # the latest first among as many; there is no filter by how many (the user, 2026-10-30).
    page.select_option(who, "anyone")
    expect(page.locator("select[aria-label='How many answers']").count() == 0, "no filter by how many answers")
    latest = names()
    page.select_option(order, "most")
    expect(names() == ["Fixture.triple", "Int", "Fixture.triple_comm", "Fixture.triple_pos", "Fixture.triple_two",
                       "Fixture.triple_three'", "Fixture.double", "Fixture.one", "Fixture.triple_one", "Fixture.double_zero",
                       "Fixture.double_triple"], f"the most answers first ({names()})")
    page.select_option(order, "latest")
    expect(names() == latest and latest.index("Fixture.one") < latest.index("Fixture.triple_two"), "the latest first again")
    # A roadmap's declarations: each roadmap, how many of its declarations have been answered for.
    expect(page.locator(roadmap + " option").all_inner_texts() == ["Every roadmap", "Arithmetic (3)", "Doubling (2)"], "the roadmaps")
    page.select_option(roadmap, "Doubling")
    expect(names() == ["Fixture.double", "Fixture.double_triple"], "a roadmap's declarations, their earlier answers too")
    page.click("[data-answer=yes]")
    expect(names() == [], "neither with a yes for this version")


@check
def formulas(browser, url, errors):
    page = visit(browser, url, "#/", errors)
    doc = "The theta series `Θ_L(τ) = ∑_{v ∈ L} exp (π i ‖v‖² τ)` of `L : Submodule ℤ E` (`ZLattice.summable_thetaSeries`)."
    said = "Θ_L(τ) = Σ_{v∈L} exp(πi‖v‖²τ) for a lattice L; both converge on ℍ (Serre, *A Course in Arithmetic*, VII §6)."
    got = page.evaluate("""texts => texts.map(t => { const b = TauRender.md(t);
        return {math: b.querySelectorAll('math').length, code: [...b.querySelectorAll('code')].map(c => c.textContent),
                em: [...b.querySelectorAll('em')].map(e => e.textContent)}; })""", [doc, said])
    expect(got[0]["math"] == 1 and got[0]["code"] == ["L : Submodule ℤ E", "ZLattice.summable_thetaSeries"],
           "a docstring's formula typeset, its Lean left as code")
    expect(got[1]["math"] == 1 and got[1]["em"] == ["A Course in Arithmetic"], "Voyager's formula typeset, its underscores not emphasis")


@check
def dependency_map(browser, url, errors):
    page = visit(browser, url, "#/d/Fixture.triple_pos", errors)
    map_drawn(page)
    names = page.evaluate("TauReview.mapNodes()")
    expect("Fixture.triple" in names and "Nat" not in names, "what it rests on in the library, Mathlib hidden")
    expect(page.locator(".map .node.k-concept[data-name='Fixture.triple']").count() == 1, "a node in its kind's colour")
    # Fixture.triple rests on nothing else of the library: no arrow offers to unfold it.
    expect(page.locator(".map .node[data-name='Fixture.triple'] .open").count() == 0, "no arrow where there is nothing to unfold")
    page.click(".map-tools button:has-text('Full screen')")
    expect(page.locator(".map.full").count() == 1 and page.locator(".map-tools button", has_text="Leave full screen").is_visible(),
           "full screen says how to leave it")
    page.keyboard.press("Escape")
    expect(page.locator(".map.full").count() == 0 and page.locator(".map-tools button", has_text="Full screen").is_visible(), "Esc leaves it")
    page.click(".map-tools button:has-text('Full screen')")
    page.click(".map-tools button:has-text('Leave full screen')")
    expect(page.locator(".map.full").count() == 0, "and so does its button")
    node = page.locator(".map .node[data-name='Fixture.triple'] rect")
    node.scroll_into_view_if_needed()
    box = node.bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.mouse.move(box["x"] + 70, box["y"] + 50, steps=5)
    page.mouse.up()
    page.wait_for_timeout(800)
    expect(page.evaluate("TauReview.route()") == "decl:Fixture.triple_pos", "a drag that starts on a node does not open it")
    page.click(".map-tools button:has-text('Mathlib')")
    page.wait_for_function("TauReview.mapNodes().includes('Nat')")
    names = page.evaluate("TauReview.mapNodes()")
    expect("OfNat" not in names and "LT" not in names, "Lean's plumbing left out: the classes behind notation")
    page.click(".map .node[data-name='Fixture.triple'] rect")
    settle(page, "decl:Fixture.triple")
    page.wait_for_selector(".map .node[data-name='Fixture.triple_pos']")
    # With proofs an arrow is a guess: one that finds nothing says so, and goes.
    page.click(".map-tools button:has-text('Proof uses')")
    leaf = ".map .node[data-name='Fixture.triple_two'] .open"
    page.wait_for_selector(leaf)
    page.click(leaf)
    page.wait_for_selector(".map-note.on")
    expect("Nothing else in Fixture rests on" in page.inner_text(".map-note") and page.locator(leaf).count() == 0
           and page.evaluate("TauReview.route()") == "decl:Fixture.triple", "an arrow that finds nothing says so, and goes")
    page = visit(browser, url, "#/d/Fixture.one", errors)
    page.wait_for_selector(".map .node[data-name]")
    expect("Fixture.one_pos'" not in page.evaluate("TauReview.mapNodes()"), "proofs left out at first")
    page.click(".map-tools button:has-text('Proof uses')")
    page.wait_for_function("TauReview.mapNodes().includes(\"Fixture.one_pos'\")")
    # Resting on nothing of the library, a map opens on what it rests on outside it, plumbing aside (asked for on
    # 2026-10-26: the Kronecker symbol's map was empty above it).
    page = visit(browser, url, "#/d/Fixture.triple", errors)
    page.wait_for_function("TauReview.mapNodes().includes('Nat')")
    expect(page.locator(".map-tools button", has_text="Mathlib").get_attribute("aria-pressed") == "true", "with the Mathlib layer on")
    names = page.evaluate("TauReview.mapNodes()")
    expect("HAdd" not in names and "outParam" not in names, "and without Lean's plumbing")


@check
def other_pages(browser, url, errors):
    page = visit(browser, url, "#/m/Fixture.Uses", errors)
    expect(page.locator(".list > li").count() >= 4, "a module lists its declarations")
    page = visit(browser, url, "#/area/Basic", errors)
    expect(page.locator(".list a[href^='#/m/']").count() == 1 and page.locator(".list a[href^='#/d/']").count() == 1,
           "an area: its files and its named")
    page = visit(browser, url, "#/browse", errors)
    expect(page.locator("a.card").count() == 3, "Browse: a tile for each area")
    page = visit(browser, url, "#/activity", errors)
    expect("double n = n + n" in page.locator(".section", has_text="Suggested tests").inner_text(), "the open suggested test")
    better = page.locator(".section", has=page.locator("h2", has_text="What could be better"))
    expect("any semiring" in better.inner_text(), "the open suggestions")
    answered = page.locator(".section", has=page.locator("h2", has_text="Answered no, resolved"))
    fold = answered.locator(".thread details.twisty.fold")
    expect(answered.locator("a.decl-link").all_inner_texts() == ["Fixture.one"] and fold.count() == 1
           and not fold.evaluate("d => d.open") and "Behaves as intended" in fold.locator("summary").inner_text(),
           "each no answered, folded: where it stands and who said it")
    fold.locator("summary").click()
    expect(fold.locator(".answer-box.decision", has_text="Behaves as intended").locator(".md p").count() == 2
           and fold.locator(".answer-box.decision .md p").first.is_visible(), "which opens to why, in full, in its box")
    page = visit(browser, url, "#/d/Fixture.one", errors)
    box = page.locator(".review")
    settled = box.locator(".reviews-list .mark.yes.resolved")
    expect(settled.count() == 1 and "behaves as intended" in settled.inner_text() and settled.locator(".tick").inner_text() == "✓"
           and box.locator(".reviews-list .mark.no").count() == 0 and box.locator(".mark.tally.no").count() == 0,
           "a no decided in its favour is a green tick, saying how, and no cross is left")
    row = box.locator(".reviews-list details.no")
    expect(row.count() == 1 and not row.evaluate("d => d.open") and row.locator("summary .mark.resolved").count() == 1
           and row.locator("details").count() == 0,
           "a no answered, a closed twisty under its answerer's name, its line saying how it stands, with no fold inside")
    row.locator("summary").click()
    report = row.locator(".report.closed.resolved")
    expect(report.locator(".state").inner_text() == "Behaves as intended" and report.locator(".answer-box.decision").count() == 2
           and report.locator(".answer-box.decision").last.locator(".md p").all_inner_texts()
           == ["Pos admits 0 on purpose: it is the predicate, and the theorems about it assume 0 < n where they need it.",
               "With that usual hypothesis it is the positive integers, so the declaration says what it should."],
           "which opens to the no in full: how it stands, by whom, and why")
    page = visit(browser, url, "#/help", errors)
    body = page.inner_text("body")
    expect("<!-- agent: tool=Claude Code; model=claude-opus-5-5 -->\nApprove: TauCeti.Foo.bar — dd83c85a488e22c8 — object, convention, "
           "edge-cases, junk, vacuous, choice n/a, generality, naming" in body and "Reviewed-by:" not in body,
           "the bulk issue's lines: an approval with its checks, and no yes with reasons")
    expect(page.locator("a[href='https://github.com/example/fixture-store/blob/main/AI-REVIEWS.md']").count() == 1
           and "Review TauCeti.Foo.bar for the Tau Ceti review site" in body, "how to ask an AI agent for a review")
    expect("Read its Lean in depth and look for errors first; then approve, edit or write its standard review." in body,
           "which starts with the Lean, then approves, edits or writes the standard review")
    # A reader is told of the AI review, as the declaration's page calls it; the instructions for an agent, and the
    # lines it files, keep the store's name for it (asked for on 2026-11-02).
    expect("If not, it reads the AI review, the one text a declaration's page shows (the standard review, in AI-REVIEWS.md)," in body
           and "the version of its AI review and where its text is" in body,
           "the paragraphs for readers say AI review, and which name the instructions give it")
    expect("Writing and editing a standard review are lines of their own" in body and body.count("standard review") == 3,
           "the agents' own lines keep the standard review, and nothing else does")


@check
def phone(browser, url, errors):
    for route in ("#/d/Fixture.triple_pos", "#/d/Fixture.triple", "#/d/Fixture.triple_comm", "#/named", "#/reviewed"):
        page = visit(browser, url, route, errors, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        expect(page.locator("#q").is_visible() and page.locator(".nav a").first.is_visible(), "search and the sections at the top")
        expect(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{route}: nothing is wider than the screen")
        if route.startswith("#/d/"):
            # The reviews and the AI review (`triple_comm` has none), every twisty of the box opened, as a reader would.
            expect(page.locator(".review details.standard-box").count() == (0 if route == "#/d/Fixture.triple_comm" else 1),
                   f"{route}: the AI review, a twisty")
            page.evaluate("document.querySelectorAll('.review details').forEach(d => { d.open = true; })")
            expect(page.locator(".review .reviews-list .twisty-body").first.is_visible()
                   and page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
                   f"{route}: opened, still nothing wider than the screen")
    # The AI review's line of `Fixture.double` (not yet approved, written for an earlier version) wraps on a phone, between
    # words: no "·" is left at the end of a line, or starts one (asked for on 2026-11-02).
    page = visit(browser, url, "#/d/Fixture.double", errors, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    lines, stray = page.evaluate(STRAY_SEPARATORS)
    expect(lines > 1 and stray == 0, f"the AI review's line wraps with no '·' left at either end of a line ({lines} lines, {stray} stray)")


#: The lines the AI review's line in the review box takes, and how many of its separators ("·") are not on the line of
#: the words either side of them: each character's middle, a line apart from the one before it when 6px off.
STRAY_SEPARATORS = r"""() => {
  const line = document.querySelector('.review details.standard-box > summary'), chars = [];
  const walk = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const t = walk.currentNode;
    for (let i = 0; i < t.length; i++) {
      if (/\s/.test(t.data[i])) continue;
      const r = document.createRange();
      r.setStart(t, i); r.setEnd(t, i + 1);
      const b = r.getBoundingClientRect();
      chars.push([t.data[i], (b.top + b.bottom) / 2]);
    }
  }
  const apart = (a, b) => Math.abs(a[1] - b[1]) > 6;
  const lines = 1 + chars.filter((c, k) => k && apart(c, chars[k - 1])).length;
  const stray = chars.filter((c, k) => c[0] === '·' && (!k || k === chars.length - 1 || apart(c, chars[k - 1]) || apart(c, chars[k + 1])));
  return [lines, stray.length];
}"""


def map_drawn(page) -> None:
    """Waits for the map to be drawn: nodes, or the sentence that says there are none."""
    page.wait_for_function("document.querySelector('.map .node[data-name]') || [...document.querySelectorAll('.map-wait')]"
                           ".some(e => !e.textContent.startsWith('Drawing'))", timeout=60000)


def smoke(browser, url, errors):
    """Any build: every kind of page opens, and the first named declarations draw their maps."""
    for route in ("#/", "#/named", "#/reviewed", "#/browse", "#/activity", "#/help", "#/search/theorem"):
        visit(browser, url, route, errors)
    page = visit(browser, url, "#/named", errors)
    expect(page.locator("h1").inner_text() == "Named results and notable definitions", "the Named page")
    first = "as => as.slice(0, 5).map(a => decodeURIComponent(a.hash.slice(4)))"
    names = page.eval_on_selector_all(".list > li > a", first)
    if not names:  # Voyager's announcements not recorded yet: declarations found by a search instead
        page = visit(browser, url, "#/search/theorem", errors)
        names = page.eval_on_selector_all(".list > li > a", first)
    expect(len(names) == 5, "five declarations to open")
    for name in names:
        page = visit(browser, url, "#/d/" + name, errors)
        map_drawn(page)
        expect(page.locator("h1").count() == 1 and page.locator(".review .actions button").count() == 2,
               f"{name}: its page and its question's two answers")
        # What the reader sees is the signature the site's data has, character for character: the docs' own
        # header where they have one (scripts/docs_signatures.py), each checked against the docs before the
        # dataset is published (scripts/check_signatures.py).
        kw, sig = page.evaluate("async n => { const d = await TauData.decl(n); return [d.entry.kw || '', d.entry.sig || '']; }", name)
        if sig:
            shown = " ".join(page.locator(".lean pre").first.inner_text().split())
            expect(shown == " ".join(f"{kw} {sig}".split()), f"{name}: its signature shown as the dataset has it")
        arrow = page.locator(".map .node .open:not(.opened)")
        if arrow.count():  # an arrow unfolds something, or says it found nothing
            before = page.locator(".map .node").count()
            arrow.first.dispatch_event("click")
            page.wait_for_function(f"document.querySelectorAll('.map .node').length > {before} || document.querySelector('.map-note.on')")
        page = visit(browser, url, "#/d/" + name, errors, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        expect(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{name}: nothing is wider than a phone")
    outside_statements(browser, url, errors)


@check
def fields(browser, url, errors):
    """A structure's or class's fields, as the docs list them under its header (asked for on 2026-10-28, when a
    structure's page said only `: Type`): its parents' first, in grey, then its own, each with its docstring; a
    name's card lists them too. The fixture's docs list none, so its module's file is given some here."""
    def give(page):
        def answer(route):
            resp = route.fetch()
            data = parsed(resp)
            names = data["names"]
            if "Nat" not in names:
                names.append("Nat")
            for e in data["decls"]:
                if e["name"] == "Fixture.Pos":
                    e["fields"] = [{"t": "carrier : Type", "r": [], "i": 1}, {"t": "val : Nat", "r": [[6, 9, names.index("Nat")]]},
                                   {"t": "pos : 0 < self.val", "r": [], "d": "It is `positive`."}]
                    e.pop("rest", None)
            route.fulfill(status=resp.status, content_type="application/json", body=json.dumps(data, ensure_ascii=False))
        page.route("**/data/m/*.json.gz", answer)
    page = visit(browser, url, "#/d/Fixture.Pos", errors, before=give)
    box = page.locator(".lean details[open]", has_text="Fields")
    expect(box.count() == 1, "the fields, open under the header")
    expect(box.locator("summary").inner_text() == "Fields: 2 of its own, 1 from what it extends", "how many, and whose")
    expect(box.locator(".field pre").all_inner_texts() == ["carrier : Type", "val : Nat", "pos : 0 < self.val"],
           "each as the docs list it, its parents' first")
    expect(box.locator(".field.inherited pre").all_inner_texts() == ["carrier : Type"], "a parent's in grey")
    expect(box.locator(".field a.ref", has_text="Nat").get_attribute("href") == "#/d/Nat", "their names link")
    expect(box.locator(".field-doc").inner_text().strip() == "It is positive.", "a field's docstring")
    page = visit(browser, url, "#/d/Fixture.one", errors, before=give)
    page.locator(".lean a.ref", has_text="Fixture.Pos").first.hover()
    page.wait_for_selector(".tip .fields")
    expect(page.locator(".tip .fields .field pre").all_inner_texts() == ["carrier : Type", "val : Nat", "pos : 0 < self.val"],
           "a name's card lists them too")


@check
def examples_in_the_library(browser, url, errors):
    """The library's `example`s of a declaration, which the review data repository's build reads from the sources
    (its scripts/examples.py, from 2026-12-09) and publishes as data/examples/, by declaration id as data/nodes/ is
    sharded: listed under Tests, after the recorded tests and counted apart from them. The fixture built here has
    none, as the data had none before: the page then asks for none and is as it was. The data that has them is
    given to the page here as that build writes it."""
    asked = []
    watch = lambda page: page.on("request", lambda r: asked.append(r.url) if "/examples/" in r.url else None)
    page = visit(browser, url, "#/d/Fixture.IsSmall", errors, before=watch)
    expect(not asked and page.locator("details.examples-box").count() == 0
           and "No tests yet." in page.locator(".review").inner_text(), "data with no examples: none asked for, none shown")
    ident = page.evaluate("async () => await TauData.idOf('Fixture.IsSmall')")
    shard = {"commit": "c0ffee", "decls": {str(ident): {"n": 14, "x": [
        {"file": "Fixture/Uses.lean", "line": 28, "end": 29, "statement": "example : IsSmall 3 ∧\n    ¬ IsSmall 12",
         "doc": "*test_small*: three is, twelve is not. <img src=x onerror=\"window.pwned=1\">"},
        {"file": "Fixture/Deep/Other.lean", "line": 7, "end": 7, "statement": "example := isSmall_three"}]}}}

    def given(page):
        def meta(m):
            m["shards"]["examples"] = 2048
            m["packed"] = [*m.get("packed", ["m/", "u/"]), "examples/"]
        edited(("**/data/meta.json", meta))(page)
        page.route("**/data/examples/0.json.gz", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(shard, ensure_ascii=False)))
        watch(page)
    page = visit(browser, url, "#/d/Fixture.IsSmall", errors, before=given)
    box = page.locator(".review")
    expect(any(u.endswith("/data/examples/0.json.gz") for u in asked), "the shard of its id, asked for packed")
    expect(" ".join(box.locator(".mark.tally.tested .who").inner_text().split()) == "14 examples in the library"
           and box.locator(".tests-list details").count() == 0, "Tested by: its examples, and no test listed")
    group = box.locator("details.examples-box")
    expect(group.count() == 1 and group.evaluate("d => d.open")
           and "examples in the library · 14" in " ".join(group.locator("summary").inner_text().lower().split()),
           "Examples in the library, open, saying how many")
    expect(group.locator(".example .lean pre").all_inner_texts() == ["example : IsSmall 3 ∧\n    ¬ IsSmall 12", "example := isSmall_three"],
           "each example's statement, as it is written")
    expect(group.locator(".example a").evaluate_all("as => as.map(a => a.href)") ==
           ["https://github.com/test/fixture/blob/c0ffee/Fixture/Uses.lean#L28-L29",
            "https://github.com/test/fixture/blob/c0ffee/Fixture/Deep/Other.lean#L7-L7"],
           "each linked to its lines, at the commit its shard names")
    expect(group.locator(".example a").all_inner_texts() == ["Uses.lean, lines 28–29 ↗", "Other.lean, line 7 ↗"], "named by file and lines")
    expect("*test_small*: three is, twelve is not." in group.locator(".example .gist").inner_text()
           and group.locator("img").count() == 0 and not page.evaluate("window.pwned"), "its docstring, as text and never as HTML")
    expect("and 12 more examples, not listed here" in group.inner_text(), "and how many more there are")
    # Beside a recorded test: counted apart, the tests first.
    triple = page.evaluate("async () => await TauData.idOf('Fixture.triple')")
    shard["decls"] = {str(triple): {"n": 1, "x": shard["decls"][str(ident)]["x"][:1]}}
    page = visit(browser, url, "#/d/Fixture.triple", errors, before=given)
    box = page.locator(".review")
    expect("1 test that passes · 1 example in the library" in " ".join(box.locator(".mark.tally.tested .who").inner_text().split())
           and box.locator(".tests-list details.test").count() >= 1 and box.locator(".tests-list details.examples-box").count() == 0
           and box.locator("details.examples-box .example").count() == 1, "beside a recorded test: counted apart, after the tests")
    # A shard that cannot be had: the page lists none, and goes on.
    def gone(page):
        edited(("**/data/meta.json", lambda m: m["shards"].update(examples=2048)))(page)
        page.route("**/data/examples/**", lambda route: route.fulfill(status=404, body="Not Found"))
    quiet = []
    page = visit(browser, url, "#/d/Fixture.triple", quiet, before=gone)
    expect(page.locator("details.examples-box").count() == 0 and page.locator(".tests-list details.test").count() >= 1
           and page.locator("h1").count() == 1, "a shard that is not there: no examples, and the page as it was")


@check
def roadmap_checks(browser, url, errors):
    """The roadmap Check an example is, and its target's tagged Checks: the review data repository's build ties an
    example to the Check whose tag heads its docstring (its scripts/roadmap_checks.py, from 2026-12-09) and publishes
    data/checks.json, every tagged Check by target, "passes" or "missing". The fixture built here has neither, as the
    data had none before: the data that has them is given to the page here as that build writes it."""
    road = "https://github.com/TauCetiProject/TauCetiRoadmap/blob/c0ffee/TauCetiRoadmap/Doubling/README.md"
    key = "TauCetiRoadmap/Doubling/README.md#L8"
    view = lambda tag, line: {"tag": tag, "roadmap": "Doubling", "target": "1.1 The double of a number",
                              "file": "TauCetiRoadmap/Doubling/README.md", "line": line, "url": f"{road}#L{line}"}
    page = visit(browser, url, "#/d/Fixture.IsSmall", errors)
    ident = page.evaluate("async () => await TauData.idOf('Fixture.IsSmall')")
    shard = {"commit": "beef", "decls": {str(ident): {"n": 1, "targets": [key, "a target the file has not"], "x": [
        {"file": "Fixture/Uses.lean", "line": 37, "end": 39, "statement": "example : IsSmall 3 ∧ ¬ IsSmall 12",
         "doc": "*Double.test_small*, *Double.test_twelve*: three is small, twelve is not.",
         "checks": [view("Double.test_small", 18), view("test_twelve", 18)]}]}}}
    checks = {"repo": "TauCetiProject/TauCetiRoadmap", "commit": "c0ffee", "library": "beef", "targets": {key: {
        "roadmap": "Doubling", "target": "1.1 The double of a number", "file": "TauCetiRoadmap/Doubling/README.md",
        "line": 8, "url": road + "#L8", "checks": [
            {"tag": "test_double_three", "line": 15, "url": road + "#L15", "state": "passes",
             "examples": [{"file": "Fixture/Uses.lean", "line": 28, "end": 29}]},
            {"tag": "<img src=x onerror=\"window.pwned=1\">", "line": 16, "url": road + "#L16", "state": "missing"},
            {"tag": "Double.test_small", "line": 18, "url": road + "#L18", "state": "passes",
             "examples": [{"file": "Fixture/Uses.lean", "line": 37, "end": 39}]}]}}}
    asked = []

    def given(with_checks=True, roadmaps=True):
        def before(page):
            def meta(m):
                m["shards"]["examples"] = 2048
                m["packed"] = [*m.get("packed", ["m/", "u/"]), "examples/"]
                if roadmaps:
                    m["roadmaps"] = {"repo": "TauCetiProject/TauCetiRoadmap", "commit": "c0ffee"}
            edited(("**/data/meta.json", meta))(page)
            page.route("**/data/examples/0.json.gz", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(shard, ensure_ascii=False)))
            page.route("**/data/checks.json", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(checks, ensure_ascii=False))
                if with_checks else route.fulfill(status=404, body="Not Found"))
            page.on("request", lambda r: asked.append(r.url) if "checks.json" in r.url else None)
        return before
    page = visit(browser, url, "#/d/Fixture.IsSmall", errors, before=given())
    ex = page.locator(".review details.examples-box .example")
    expect(ex.locator(".line").inner_text().count("roadmap check:") == 1
           and ex.locator("a").nth(1).inner_text() == "Doubling §1.1 The double of a number ↗"
           and ex.locator("a").nth(1).get_attribute("href") == road + "#L18"
           and ex.locator("a").nth(1).get_attribute("title") == "Check Double.test_small, test_twelve",
           "an example that is a roadmap Check says of which roadmap and target, once, linked to the Check's line")
    group = page.locator(".review details.checks-box")
    expect(group.count() == 1 and not group.evaluate("d => d.open")
           and "roadmap checks · 2 of 3 tagged checks have an example" in " ".join(group.locator("summary").inner_text().lower().split()),
           "Roadmap Checks: a group after the examples, closed, saying how many have an example")
    group.locator("summary").click()
    expect(group.locator(".target > .line a").first.get_attribute("href") == road + "#L8", "the target, linked to its heading")
    expect([" ".join(t.split()) for t in group.locator(".check-row").all_inner_texts()] ==
           ["passes · test_double_three · Uses.lean, lines 28–29 ↗", 'missing · <img src=x onerror="window.pwned=1">',
            "passes · Double.test_small · Uses.lean, lines 37–39 ↗"],
           "each tagged Check of the target: passes, with its example, or missing; a tag is text")
    expect(group.locator("img").count() == 0 and not page.evaluate("window.pwned"), "and never HTML")
    expect(group.locator(".check-row a").nth(1).get_attribute("href") == "https://github.com/test/fixture/blob/beef/Fixture/Uses.lean#L28-L29",
           "an example linked at the commit its shard names")
    # A Check an AI model suggested an example is, where no tag ties it (the data repository's
    # scripts/check_suggestions.py, from 2026-12-09): the example's entry has it under `suggested`, a declaration's
    # entry the targets under `possible`, and checks.json lists it under its target's `suggested`. It is said as a
    # suggestion, in other words and another style than a tie, and it is never a state.
    other = "TauCetiRoadmap/Doubling/README.md#L20"
    entry = shard["decls"][str(ident)]
    tied = entry["x"][0]
    entry["possible"] = [other]
    entry["x"] = [tied, {"file": "Fixture/Uses.lean", "line": 32, "end": 33, "statement": "example : double n + n = triple n",
                         "suggested": [{"suggested": True, "roadmap": "Doubling", "target": "1.2 Doubling and tripling",
                                        "file": "TauCetiRoadmap/Doubling/README.md", "line": 22, "url": road + "#L22",
                                        "text": "doubling, then once more, is <b>tripling</b>.", "confidence": 95,
                                        "reason": "Both say the same."}]}]
    entry["n"] = 2
    checks["targets"][key]["suggested"] = [{"suggested": True, "line": 17, "url": road + "#L17", "text": "The double of a number is even.",
                                            "examples": [{"file": "Fixture/Uses.lean", "line": 40, "end": 41}]}]
    checks["targets"][other] = {"roadmap": "Doubling", "target": "1.2 Doubling and tripling", "file": "TauCetiRoadmap/Doubling/README.md",
                                "line": 20, "url": road + "#L20",
                                "checks": [{"tag": "test_shared", "line": 22, "url": road + "#L22", "state": "missing"}],
                                "suggested": [{"suggested": True, "line": 22, "url": road + "#L22", "text": "doubling, then once more, is tripling.",
                                               "examples": [{"file": "Fixture/Uses.lean", "line": 32, "end": 33}]}]}
    page = visit(browser, url, "#/d/Fixture.IsSmall", errors, before=given())
    notes = page.locator(".review details.examples-box .example .suggestion")
    expect(notes.count() == 1 and " ".join(notes.inner_text().split()) ==
           "possibly roadmap check: Doubling §1.2 Doubling and tripling ↗ — doubling, then once more, is <b>tripling</b>. (suggested, not confirmed)"
           and notes.locator("a").get_attribute("href") == road + "#L22" and notes.locator("b").count() == 0
           and "AI model" in notes.get_attribute("title") and "Both say the same." in notes.get_attribute("title"),
           "a suggested Check: 'possibly roadmap check', its text in short as text, marked a suggestion, linked to its line")
    expect(notes.evaluate("e => getComputedStyle(e).fontStyle") == "italic" and notes.evaluate("e => getComputedStyle(e).borderTopStyle") == "dashed"
           and page.locator(".review details.examples-box").inner_text().count("roadmap check:") == 2,
           "not in the style of a tie; the tied example keeps its own line")
    group = page.locator(".review details.checks-box")
    expect("roadmap checks · 2 of 3 tagged checks have an example · 2 possibly covered" in " ".join(group.locator("summary").inner_text().lower().split()),
           "Roadmap Checks: what is possibly covered, counted apart from what has an example")
    group.locator("summary").click()
    rows = [" ".join(t.split()) for t in group.locator(".check-row").all_inner_texts()]
    expect(rows[3:] == ["possibly covered · The double of a number is even. · by Uses.lean, lines 40–41 ↗ (suggested, not confirmed)",
                        "possibly covered · doubling, then once more, is tripling. · by Uses.lean, lines 32–33 ↗ (suggested, not confirmed)"]
           and group.locator(".check-row .pass").count() == 2 and group.locator(".check-row .fail").count() == 1,
           "a suggested Check is 'possibly covered by' its example; of a target that only a suggestion names, only what is suggested; no state changes")
    del entry["possible"], checks["targets"][key]["suggested"], checks["targets"][other]
    entry["x"], entry["n"] = [tied], 1
    # checks.json not there, or data that names no roadmaps: the examples as they were, and no group.
    quiet = []
    page = visit(browser, url, "#/d/Fixture.IsSmall", quiet, before=given(with_checks=False))
    expect(page.locator(".review details.checks-box").count() == 0 and page.locator(".review details.examples-box .example").count() == 1
           and "roadmap check:" in page.locator(".review details.examples-box").inner_text(),
           "checks.json not there: the example still says which Check it is, and no Checks are listed")
    asked.clear()
    page = visit(browser, url, "#/d/Fixture.IsSmall", errors, before=given(roadmaps=False))
    expect(not asked and page.locator(".review details.checks-box").count() == 0, "data that names no roadmaps: checks.json not asked for")


def outside_statements(browser, url, errors):
    """A declaration outside the library that someone reviewed shows its statement too (`zero_smul` showed
    none on 2026-10-26), as the site's data has it."""
    page = visit(browser, url, "#/", errors)
    for name in page.evaluate("async () => Object.keys(await TauData.upstream()).slice(0, 2)"):
        page = visit(browser, url, "#/d/" + name, errors)
        kw, sig = page.evaluate("async n => { const d = await TauData.decl(n); return [d.entry ? d.entry.kw || '' : '', d.entry ? d.entry.sig || '' : '']; }", name)
        expect(bool(sig), f"{name}: a statement outside the library")
        shown = " ".join(page.locator(".lean pre").first.inner_text().split())
        expect(shown == " ".join(f"{kw} {sig}".split()), f"{name}: its statement shown as the site's data has it")


def carried_by(name: str, carried: dict, extra: dict | None = None):
    """A `before` for `visit`: the first review of ``name`` as the site shows one its store's carrier carried to this
    version (S3's carry; scripts/site_data.py gives evidence-core's view of it): current, and `carried` saying by
    which bridges."""
    def carry(e):
        first = next(v for v in e["records"] if v["kind"] == "review")
        first.update({"status": "current", "applies": True, "carried": carried, **(extra or {})})
    return edited(("**/data/m/*.json.gz", in_module(name, carry)))


def held_up_to(name: str, up_to: dict):
    """A `before` for `visit`: the first review of ``name`` with a carry through a structure's bridge that the site
    does not count (`carries.up_to` at `skip` or `show`; scripts/site_data.py gives it as `upTo`): still stale
    underneath."""
    def hold(e):
        first = next(v for v in e["records"] if v["kind"] == "review")
        first.update({"status": "stale-underneath", "applies": False, "carried": None, "upTo": up_to})
    return edited(("**/data/m/*.json.gz", in_module(name, hold)))


@check
def carried_review(browser, url, errors):
    """A review carried to this version by bridges: its mark stands and says `carried`, and says how on hover; one
    bridge of the declaration itself, or the bridges of what it rests on, definitionally equal or proved equal. The
    rest of the review box is as it was, and a review that was not carried reads as before."""
    bridge = "Fixture.Bridges.FromA.bridge.Fixture.double"
    page = visit(browser, url, "#/d/Fixture.double_triple", errors)
    box = page.locator(".review")
    subs = box.locator(".sub").all_text_contents()
    expect(box.locator(".reviews-list .mark.person.stale .note").all_inner_texts() == ["what it rests on has changed"],
           "not carried: a review of what has changed underneath is greyed and says so")
    page = visit(browser, url, "#/d/Fixture.double_triple", errors,
                 before=carried_by("Fixture.double_triple", {"relation": "eq", "via": {"bridges": [bridge]}, "by": "carrier[bot]"}))
    box = page.locator(".review")
    mark = box.locator(".reviews-list .mark.person")
    expect(mark.count() == 1 and box.locator(".reviews-list .mark.stale").count() == 0
           and mark.locator(".note").all_inner_texts() == ["carried"], "carried: the review stands, and its mark says carried")
    expect("Made on an earlier version and carried to this one: what Mathlib rewrote underneath is proved equal to its "
           "old version by 1 bridge (Fixture.double)." in mark.get_attribute("title"), "and how, on hover: by which bridges")
    expect(box.locator(".sub").all_text_contents() == subs, "the rest of the review box is as it was")
    four = [f"Fixture.Bridges.FromA.bridge.Fixture.d{i}" for i in range(4)]
    page = visit(browser, url, "#/d/Fixture.triple", errors,
                 before=carried_by("Fixture.triple", {"relation": "defeq", "via": {"bridges": four}}))
    box = page.locator(".review")
    title = box.locator(".reviews-list .mark.person").first.get_attribute("title")
    expect("proved definitionally equal to its old version by 4 bridges (Fixture.d0, Fixture.d1, Fixture.d2, …)." in title,
           "definitional bridges say so, the first three named")
    expect(box.locator(".sub").all_text_contents() == ["Reviews", "AI review", "What could be better", "Tests"]
           and box.locator(".tests-list").count() == 1, "with the AI review, the suggestions and the tests as they were")
    page = visit(browser, url, "#/d/Fixture.double", errors,
                 before=carried_by("Fixture.double", {"relation": "eq", "via": {"theorem": bridge}}))
    mark = page.locator(".review .reviews-list .mark.person")
    expect(mark.locator(".note").all_inner_texts() == ["carried"]
           and "proved equal to its old version by the bridge Fixture.double." in mark.get_attribute("title"),
           "a review of the rewritten definition itself: carried by its own bridge")
    # Through a structure's bridge (relation up-to), when the settings count it (carries.up_to `count`).
    doubler = "Fixture.Bridges.FromA2.bridge.Fixture.Doubler"
    page = visit(browser, url, "#/d/Fixture.double_triple", errors,
                 before=carried_by("Fixture.double_triple", {"relation": "up-to", "via": {"bridges": [doubler]}}))
    mark = page.locator(".review .reviews-list .mark.person")
    expect(mark.locator(".note").all_inner_texts() == ["carried up to"]
           and "carried to this one up to a repackaging: a structure Mathlib rewrote underneath has the same data as its "
               "old version and equivalent axioms, as 1 bridge (Fixture.Doubler) proves. That is weaker than an equation."
           in mark.get_attribute("title"), "an up-to carry, counted: its mark says carried up to, and what that means")
    # Not counted (`skip` or `show`): the review stays greyed, and says a structure bridge would carry it.
    page = visit(browser, url, "#/d/Fixture.double_triple", errors,
                 before=held_up_to("Fixture.double_triple", {"relation": "up-to", "via": {"bridges": [doubler]},
                                                             "counted": False}))
    box = page.locator(".review")
    mark = box.locator(".reviews-list .mark.person.stale")
    expect(mark.count() == 1 and mark.locator(".note").all_inner_texts() == ["what it rests on has changed",
                                                                            "up to: not counted"]
           and "A structure bridge would carry it to this version up to a repackaging" in mark.get_attribute("title")
           and "The site does not count such carries." in mark.get_attribute("title"),
           "an up-to carry not counted: greyed as before, and saying what would carry it")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="validate_site.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", type=Path)
    ap.add_argument("--url")
    ap.add_argument("--only", default="")
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args(argv)
    site = a.site
    if site is None and a.url is None:
        sys.path.insert(0, str(HERE))
        import fixture_site
        site = Path(tempfile.mkdtemp(prefix="site-check-")) / "site"
        fixture_site.build(site)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle(self):
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser closed a page while a file was on its way
    server = None
    if a.url:
        url = a.url.rstrip("/") + "/index.html"
    else:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    checks = {"smoke": smoke} if a.smoke else CHECKS
    names = [n for n in checks if not a.only or n in a.only.split(",")]
    failed = False
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name in names:
            errors: list = []
            try:
                checks[name](browser, url, errors)
                if errors:
                    raise Fail(f"errors in the page: {errors[:3]}")
                print(f"ok    {name}")
            except Exception as e:  # a failed check, a timeout, or the page's own error
                failed = True
                print(f"FAIL  {name}: {e}")
        browser.close()
    if server:
        server.shutdown()
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
