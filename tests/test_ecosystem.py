import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ecosystem", ROOT / "scripts/ecosystem.py")
eco = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eco)
import ecosystem_graph as graph  # noqa: E402  (on the path once ecosystem is loaded)
import ecosystem_layout as place  # noqa: E402

CTX = {"target": "v4.37.0", "oldest": "v4.36.0", "oldest_date": "2026-11-16", "zulip": None, "max_age": 30, "reports_since": "2026-11-21", "reports": {}}


def issue(**over):
    return {"url": "https://github.com/o/r/issues/1", "createdAt": "2026-12-20T00:00:00Z", "authorAssociation": "MEMBER", "author": {"login": "alice"},
            "labels": {"nodes": [{"name": "overlap-report"}]},
            "body": "### Library\n\norg/Repo\n\n### Report\n\nhttps://example.org/r.md\n\n### Date of the comparison\n\n2026-12-19\n"} | over


def lib(**over):
    return {"id": "x", "repo": "org/x", "toolchain": "v4.37.0", "outdated": False, "tauceti": True, "reports": []} | over


class Versions(unittest.TestCase):
    TAGS = ["v4.35.0", "v4.36.0", "v4.37.0", "v4.37.1", "v4.38.0-rc2"]

    def test_the_last_two_stable_series(self):
        self.assertEqual(eco.oldest_supported(self.TAGS), "v4.36.0")

    def test_outdated(self):
        for chain, want in [("leanprover/lean4:v4.36.0", False), ("v4.36.0-rc2", True), ("v4.34.1", True), ("v4.38.0-rc1", False),
                            ("leanprover/lean4:nightly-2026-01-01", True), ("leanprover/lean4:nightly-2026-12-01", False), ("mine", None), (None, None)]:
            self.assertEqual(eco.is_outdated(chain, "v4.36.0", "2026-11-16"), want, chain)

    def test_target_is_tagged_by_every_foundation(self):
        self.assertEqual(eco.upgrade_target(self.TAGS + ["v4.38.0"], self.TAGS), "v4.37.0")


class Needs(unittest.TestCase):
    kinds = staticmethod(lambda l: [n["kind"] for n in eco.needs(l, CTX)])

    def test_each_state(self):
        self.assertEqual(self.kinds(lib()), ["unreported"])
        self.assertEqual(self.kinds(lib(tauceti=False, outdated=True)), ["outdated", "adopt"])
        self.assertEqual(self.kinds(lib(tauceti=False, pulls=[{"url": "u", "stale": False}])), ["moving"])
        stale = eco.needs(lib(tauceti=False, pulls=[{"url": "u", "stale": True}, {"url": "v", "stale": True}]), CTX)
        self.assertEqual([n["kind"] for n in stale], ["adopt"])
        self.assertIn("revive u and v", stale[0]["prompt"])
        self.assertEqual(len(stale[0]["pulls"]), 2)
        self.assertEqual(self.kinds(lib(tauceti=False, exempt=True)), [])
        self.assertEqual(self.kinds(lib(reports=[{"date": "2026-12-01"}])), ["reported"])
        self.assertEqual(self.kinds(lib(reports=[{"date": "2026-10-01"}])), ["unreported"])

    def test_the_state_decides_the_look(self):
        for over, want in [({"exempt": True, "tauceti": False}, "foundation"), ({}, "home"), ({"tauceti": False}, "away"), ({"tauceti": False, "pulls": [{"url": "u", "stale": True}]}, "away"), ({"tauceti": False, "pulls": [{"url": "u", "stale": False}]}, "moving")]:
            self.assertEqual(eco.state(lib(**over)), want)

    def test_zulip_is_named_only_once_there_is_a_channel(self):
        prompt = lambda ctx: eco.needs(lib(), ctx)[0]["prompt"]
        self.assertNotIn("Zulip", prompt(CTX))
        self.assertIn("post it in #x on Zulip, and register it", prompt(CTX | {"zulip": "#x"}))


class Repositories(unittest.TestCase):
    def node(self, **files):
        return {k: {"text": v} for k, v in files.items()}

    def test_packages(self):
        self.assertEqual(eco.packages(self.node(manifest='{"packages": [{"name": "mathlib"}, {"name": "«TauCeti»"}]}')), {"mathlib", "tauceti"})
        self.assertEqual(eco.packages(self.node(toml='git = "https://github.com/TauCetiProject/TauCetiRoadmap"')), set())
        self.assertEqual(eco.packages(self.node(toml='git = "https://github.com/TauCetiProject/TauCeti.git"')), {"tauceti"})

    def test_private_repositories_are_dropped(self):
        real, eco.graphql = eco.graphql, lambda q, t: {"r0": {"isPrivate": True}, "r1": {"isPrivate": False}, "r2": None}
        self.addCleanup(setattr, eco, "graphql", real)
        self.assertEqual(list(eco.fetch_repos([("o/a", ""), ("o/b", ""), ("o/c", "")], "")), ["o/b"])

    def test_toolchains_used(self):
        past = lambda *t: {"past": {"target": {"history": {"nodes": [{"file": {"object": {"text": x}}} for x in t] + [{"file": None}]}}}}
        self.assertEqual(eco.toolchains_used(past("leanprover/lean4:v4.36.0\n", "leanprover/lean4:v4.36.0", "leanprover/lean4:v4.36.0-rc1", "leanprover/lean4:nightly-2026-01-01")),
                         {"v4.36.0", "v4.36.0-rc1"})
        self.assertEqual(eco.toolchains_used({}), set())

    def test_pull_requests_that_add_tau_ceti(self):
        pull = lambda n, title, day="2026-12-20": {"number": n, "title": title, "bodyText": "", "url": f"u{n}", "isDraft": False, "updatedAt": day + "T00:00:00Z"}
        head = lambda text='git = "https://github.com/TauCetiProject/TauCeti"', mergeable="MERGEABLE": {"toml": {"text": text}, "pullRequest": {"mergeable": mergeable}}

        def graphql(q, t):
            if "pullRequests" in q:
                return {"r0": {"pullRequests": {"nodes": [pull(1, "port a lemma from Tau Ceti"), pull(5, "move to Tau Ceti, conflicting", "2026-12-21"), pull(2, "chore: move to TauCeti"), pull(3, "bump")]}},
                        "r1": {"pullRequests": {"nodes": [pull(4, "use Tau Ceti", "2026-10-28")]}}, "r2": None}
            self.assertIn("refs/pull/2/head:lakefile.toml", q)
            self.assertNotIn("refs/pull/3/", q)
            return {"p0": head(""), "p1": head(mergeable="CONFLICTING"), "p2": head(), "p3": head()}
        real, eco.graphql = eco.graphql, graphql
        self.addCleanup(setattr, eco, "graphql", real)
        found = eco.moves(["o/a", "o/b", "o/c"], "2026-12-08", "")
        self.assertEqual({r: [(p["url"], p["stale"]) for p in ps] for r, ps in found.items()}, {"o/a": [("u2", False), ("u5", True)], "o/b": [("u4", True)]})

    def test_lines_are_sampled_once_and_the_sample_kept(self):
        calls = []
        real, eco.sample = eco.sample, lambda r: calls.append(r) or {"o/a": 40.0, "o/b": None}[r]
        self.addCleanup(setattr, eco, "sample", real)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache/lines.json"
            self.assertEqual(eco.bytes_per_line(["o/a", "o/b"], cache), {"o/a": 40.0})
            self.assertEqual(eco.bytes_per_line(["o/a", "o/b"], cache), {"o/a": 40.0})
            self.assertEqual(calls, ["o/a", "o/b", "o/b"], "one that failed is tried again")
            self.assertEqual(eco.bytes_per_line(["o/a"], cache, days=-1), {"o/a": 40.0})
            self.assertEqual(calls[3:], ["o/a"], "and an old sample is taken again")

    def test_what_a_library_requires_itself(self):
        manifest = {"packages": [{"url": "https://github.com/O/A.git", "inherited": False}, {"url": "https://github.com/o/b", "inherited": True},
                                 {"url": "git@github.com:o/c.js.git"}, {"type": "path", "dir": "x"}]}
        self.assertEqual(eco.required(self.node(manifest=json.dumps(manifest))), {"o/a", "o/c.js"})
        self.assertEqual(eco.required({}), set())

    def test_requirements_carry_their_commits(self):
        rev = "a" * 40
        toml = f'[[require]]\nname = "b"\ngit = "https://github.com/Org/b.git"\nrev = "{rev}"\n# git = "https://github.com/Org/old"\n[[require]]\ngit = "https://github.com/Else/c"\n'
        self.assertEqual(eco.requirements(self.node(toml=toml), "Org"), {"b": rev})


class Reports(unittest.TestCase):
    def test_form_is_read(self):
        name, report = eco.parse_report(issue())
        self.assertEqual((name, report["url"], report["date"], report["by"]), ("org/repo", "https://example.org/r.md", "2026-12-19", "alice"))

    def test_outsiders_wait_for_a_maintainer(self):
        self.assertIsNone(eco.parse_report(issue(authorAssociation="NONE")))
        self.assertIsNotNone(eco.parse_report(issue(authorAssociation="NONE", labels={"nodes": [{"name": "accepted"}]})))

    def test_only_https_and_no_future_dates(self):
        self.assertIsNone(eco.parse_report(issue(body=issue()["body"].replace("https://example.org/r.md", "javascript:alert(1)"))))
        self.assertEqual(eco.parse_report(issue(body=issue()["body"].replace("2026-12-19", "2099-01-01")))[1]["date"], "2026-12-20")


class Announcements(unittest.TestCase):
    def message(self, content, sender=1, reactions=()):
        return {"sender_id": sender, "sender_full_name": "Alice", "timestamp": 1797984000, "content": content,
                "reactions": [{"user_id": u, "emoji_name": e} for u, e in reactions]}

    def test_the_line_is_found_however_it_is_marked_up(self):
        for text in ["Overlap report for org/Repo, 2026-12-20: https://example.org/r.md", "Hi!\n**Overlap report for `org/Repo`, 2026-12-20:** https://example.org/r.md.",
                     "Overlap report for [org/Repo](https://github.com/org/Repo), 2026-12-20: [here](https://example.org/r.md)",
                     "- overlap report for https://github.com/org/Repo, 2026-12-20: <https://example.org/r.md>"]:
            self.assertEqual(eco.announced(self.message(text), {1}), [("org/repo", {"url": "https://example.org/r.md", "date": "2026-12-20"})], text)

    def test_other_talk_is_not_a_report(self):
        for text in ["Is there an overlap report for org/repo?", "Overlap report for org/repo: http://example.org", "see https://example.org/r.md"]:
            self.assertEqual(eco.announced(self.message(text), {1}), [], text)

    def test_date_defaults_to_the_message_and_is_never_later(self):
        for date in ["", ", 2099-01-01", ", 2026-13-45"]:
            self.assertEqual(eco.announced(self.message(f"Overlap report for o/r{date}: https://e.org/x"), {1})[0][1]["date"], "2026-12-23")

    def test_someone_trusted_must_write_or_check_it(self):
        text = "Overlap report for o/r: https://e.org/x"
        self.assertEqual(eco.announced(self.message(text, 2), {1}), [])
        self.assertEqual(eco.announced(self.message(text, 2, [(2, "check"), (1, "tada")]), {1}), [])
        self.assertEqual(len(eco.announced(self.message(text, 2, [(1, "check")]), {1})), 1)

    def test_a_report_in_both_places_is_listed_once(self):
        merged = eco.merge_reports({"o/r": [{"url": "a", "date": "2026-12-01", "by": "x"}]}, [("o/r", {"url": "a", "date": "2026-12-02"}), ("o/r", {"url": "b", "date": "2026-12-03"})])
        self.assertEqual([(r["url"], r.get("by")) for r in merged["o/r"]], [("b", None), ("a", "x")])


class Graph(unittest.TestCase):
    BOX = [0, 0, 600, 300]

    def test_a_library_is_above_what_it_requires_and_nothing_overlaps(self):
        deps = {"a": set(), "b": {"a"}, "c": {"a", "b"}, "d": {"a"}, "e": set()}
        g = graph.layout(deps, {}, self.BOX)
        for n, ds in deps.items():
            for d in ds:
                self.assertLess(g["at"][n][1], g["at"][d][1])
        boxes = list(g["at"].values())
        for i, (x, y, w, h) in enumerate(boxes):
            self.assertTrue(0 <= x and x + w <= 600 and 0 <= y and y + h <= 300)
            self.assertFalse(any(x < X + W and X < x + w and y < Y + H and Y < y + h for X, Y, W, H in boxes[:i]))
        self.assertNotIn(("c", "a"), [(e["from"], e["to"]) for e in g["edges"]], "c requires a through b")

    def test_the_older_of_two_opposite_pins_is_the_superseded_one(self):
        deps, pins = {"a": {"b"}, "b": {"c"}, "c": {"a"}}, {("a", "b"): "2026-10-04", ("b", "c"): "2026-11-01", ("c", "a"): "2026-11-02"}
        g = graph.layout(deps, pins, self.BOX)
        self.assertEqual(sorted((e["from"], e["to"]) for e in g["edges"]), [("b", "c"), ("c", "a")])
        self.assertLess(g["at"]["b"][1], g["at"]["a"][1])


class Drawing(unittest.TestCase):
    def libraries(self, cells=12, away=20):
        make = lambda i, size, *uses, **k: {"id": i, "size": size, "uses": list(uses)} | k
        return ([make(i, "base") for i in ("mathlib", "cslib", "tauceti", "physlib")]
                + [make("papers", "cell", "tauceti", papers_above=True), make("both", "large", "cslib", "tauceti"), make("physics", "cell", "tauceti", "physlib"),
                   make("cs", "large", "cslib"), make("p", "large"), make("q", "large")]
                + [make(f"c{i}", "cell", "tauceti") for i in range(cells)] + [make(f"o{i}", "cell") for i in range(away)] + [make(f"s{i}", "cell", "cslib") for i in range(3)]
                + [make(str(y), "tiny", "tauceti", year=y) for y in [1499, 1500, 1900, 1910, *range(1920, 2000, 10), *range(2000, 2027)]])

    def check(self, libs):
        orgs = [{"id": "org"}]
        d = place.arrange(libs, orgs)
        for i, a in enumerate(libs + orgs):
            x, y, w, h = a["box"]
            self.assertTrue(-0.2 <= x and 0 <= y and x + w <= d["size"][0] + 0.2 and y + h <= d["size"][1] + 0.2 and w > 25 and h > 25, a)
            for b in (libs + orgs)[:i]:
                X, Y, W, H = b["box"]
                self.assertFalse(x < X + W - 0.2 and X < x + w - 0.2 and y < Y + H - 0.2 and Y < y + h - 0.2, f"{a} overlaps {b}")
        self.assertEqual(d["views"][-1] + d["view_width"], d["size"][0], "the last view ends where the drawing does")
        return {l["id"]: l["box"] for l in libs}, d

    def test_nothing_overlaps_as_libraries_come_and_go(self):
        for cells, away in [(12, 20), (0, 0), (1, 1), (30, 45)]:
            self.check(self.libraries(cells, away))
        self.check([l for l in self.libraries() if l["id"] not in ("both", "physics", "cs", "p", "q", "s0", "s1", "s2")])
        self.check(self.libraries() + [{"id": f"x{i}", "size": "cell", "uses": u} for i, u in enumerate([["physlib"], ["cslib", "tauceti"], ["tauceti", "physlib"]])]
                   + [{"id": "moved", "size": "large", "uses": ["tauceti"]}])

    def test_a_library_is_over_what_it_uses(self):
        at, d = self.check(self.libraries())
        over = lambda i, f: at[i][0] < at[f][0] + at[f][2] and at[f][0] < at[i][0] + at[i][2]
        for i, want in [("cs", {"cslib"}), ("both", {"cslib", "tauceti"}), ("c0", {"tauceti"}), ("2026", {"tauceti"}), ("physics", {"physlib"}), ("p", set())]:
            self.assertEqual({f for f in ("cslib", "tauceti", "physlib") if over(i, f)}, want, i)
        self.assertGreater(at["p"][0], d["frontier_x"])
        self.assertTrue(at["tauceti"][0] < at["cslib"][0] < at["physlib"][0] and at["cslib"][2] > at["physlib"][2])

    def test_a_library_on_several_foundations_has_their_colours(self):
        libs = self.libraries() + [{"id": "all", "size": "cell", "uses": ["cslib", "physlib", "tauceti", "mathlib"]}]
        self.check(libs)
        feet = {l["id"]: l["feet"] for l in libs if "feet" in l}
        self.assertEqual({i: [f for f, _ in fs] for i, fs in feet.items()}, {"both": ["tauceti", "cslib"], "physics": ["tauceti", "physlib"], "all": ["tauceti", "cslib", "physlib"]})
        for fs in feet.values():
            self.assertAlmostEqual(sum(p for _, p in fs), 1, 2)

    def test_larger_libraries_are_lower_but_never_above_their_users(self):
        make = lambda i, lines, *on: {"id": i, "size": "cell", "lines": lines, "builds_on": list(on)}
        order = lambda *ls: [l["id"] for l in place.stacked(list(ls))]
        self.assertEqual(order(make("big", 9), make("small", 1), make("mid", 5)), ["small", "mid", "big"])
        self.assertEqual(order(make("big", 9, "small"), make("small", 1), make("mid", 5)), ["mid", "big", "small"])
        self.assertEqual(sorted(order(make("a", 1, "b"), make("b", 2, "a"))), ["a", "b"], "and a loop does no harm")

    def test_the_file_names_each_library_once_and_places_none(self):
        c = json.loads((ROOT / "ecosystem/libraries.json").read_text())
        libs = c["foundations"] + c["libraries"]
        self.assertEqual(len(libs), len({l["id"] for l in libs}))
        self.assertEqual(len(libs), len({l["repo"].lower() for l in libs}))
        for l in libs:
            self.assertLessEqual(set(l), {"id", "repo", "name", "area", "size", "path", "parts", "young"}, l["id"])


if __name__ == "__main__":
    unittest.main()
