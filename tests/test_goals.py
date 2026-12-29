import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("goals", Path(__file__).resolve().parents[1] / "scripts/goals.py")
goals = importlib.util.module_from_spec(spec)
sys.modules["goals"] = goals
spec.loader.exec_module(goals)

V1 = """# G: items
<!-- tauceti-targets:v1 -->
<!-- fingerprint-rule: 1 -->

Goal: something. An item marked `[~]` with a `held:` clause waits.

## Alpha
- [ ] `Alpha.1.1` — §1.1 First things (serves: Root; fp: 0123456789ab; needs: none)
- [ ] `Alpha.1.2` — §1.2 [A2] The map φ (now) (fp: 0123456789ab; needs: Alpha.1.1, Old.2.1)
- [~] `Alpha.1.3` — §1.3 Choice (held: route choice Alpha §1.1 or Alpha §1.2; fp: 0123456789ab; needs: none)
- [~] `Alpha.Layer2` — Layer 2: under way (partial: #17; fp: 0123456789ab; needs: Old.2.1)
> Set aside to order the work: `Alpha.1.1` needs `Alpha.1.2`.

## Family
- [ ] `Root.1.1` — §1.1 The theorem (fp: 0123456789ab; needs: Old.2.1)

## Completed/OldDir
- [x] `Old.2.1` — §2.1 Archived (archived: Completed/OldDir; fp: 0123456789ab; needs: none)
"""
V2 = V1.replace("targets:v1", "targets:v2").replace("- [~] `Alpha.Layer2`", "- [ ] `Alpha.Layer2`").replace("partial: #17; ", "")
UNMARKED = {n: t.replace(f"<!-- tauceti-targets:v{n} -->\n", "") for n, t in ((1, V1), (2, V2))}
TOML = ('description = "A theorem,\\nand more"\nassignable = true\nexclude = [{ roadmap = "Alpha", layer = "9" }]\n'
        '[[root]]\nroadmap = "TauCetiRoadmap/Family/Root"\n[[root]]\nroadmap = "OldDir"\nsections = ["2.1"]\n')


class ListTests(unittest.TestCase):
    def test_v1_marks_and_clauses(self):
        g = goals.parse_list(V1)
        self.assertEqual((g.format, g.fp_rule, g.assignable, len(g.items)), (1, 1, True, 6))
        second = g.items[1]
        self.assertEqual((second.title, second.needs), ("§1.2 [A2] The map φ (now)", ("Alpha.1.1", "Old.2.1")))
        self.assertEqual({k: s.status for k, s in goals.published_states(g).items()}, {
            "Alpha.1.1": "open", "Alpha.1.2": "open", "Alpha.1.3": "held", "Alpha.Layer2": "in-flight",
            "Root.1.1": "open", "Old.2.1": "done"})

    def test_a_v2_list_says_nothing_of_an_unmarked_section(self):
        states = goals.published_states(goals.parse_list(V2))
        self.assertEqual({k: s.status for k, s in states.items()}, {
            "Alpha.1.1": "unrecorded", "Alpha.1.2": "unrecorded", "Alpha.1.3": "held", "Alpha.Layer2": "unrecorded",
            "Root.1.1": "unrecorded", "Old.2.1": "done"})

    def test_a_list_without_a_marker_is_not_assignable(self):
        self.assertFalse(goals.parse_list(UNMARKED[1]).assignable)
        self.assertIsNone(goals.parse_list(UNMARKED[1]).format)
        self.assertEqual(goals.parse_list(UNMARKED[1], unmarked=2).format, 2)

    def test_what_cannot_be_read_is_an_error(self):
        for bad in (V1.replace(":v1", ":v3"), V1.replace("needs: Old.2.1", "needs: Nowhere.1"),
                    V1.replace("`Root.1.1`", "`Alpha.1.1`"), V1.replace("- [ ] `Root.1.1`", "- [?] `Root.1.1`"),
                    "# G: items\n"):
            with self.subTest(bad[:40]), self.assertRaises(ValueError):
                goals.parse_list(bad)


class LinkTests(unittest.TestCase):
    def test_anchors_as_github_writes_them(self):
        self.assertEqual(goals.github_anchor("4.3 The vectors `z⁺` and `Υ_γ⁻¹z⁺`"), "43-the-vectors-z-and-υ_γz")
        self.assertEqual(goals.github_anchor("Layer 8: Stiefel–Whitney classes, w₂"), "layer-8-stiefelwhitney-classes-w")

    def test_places_in_a_readme(self):
        readme = goals.Readme("\n".join([
            "# T", "### 1.1 Setup", "```", "### 1.2 Not a heading", "```", "### 1.2 Setup (A2)", "## Setup", "## Setup",
            "### 1.3 A bound for $x$", "**1.4 Bold section.** Text", "- **1.5** other words", "**1.6** one", "**1.6** two"]))
        self.assertEqual(readme.find("1.1", "§1.1 Setup"), "11-setup")
        self.assertEqual(readme.find("1.2", "§1.2 [A2] Setup"), "12-setup-a2")
        self.assertEqual(readme.find("x", "Setup"), "setup")
        self.assertEqual(readme.find("1.3", "§1.3 A bound for x"), 9)
        self.assertEqual(readme.find("1.4", "§1.4 Bold section"), 10)
        self.assertEqual(readme.find("1.5", "§1.5 A paraphrase"), 11)
        self.assertIsNone(readme.find("1.6", "§1.6 Defined twice"))


class BuildTests(unittest.TestCase):
    def repo(self, root, items, other=None):
        files = {"goals/G.toml": TOML, "goals/G-items.md": items, "goals/README.md": "", "goals/cycle-exceptions.toml": "",
                 "TauCetiRoadmap/Alpha/README.md": "# A\n### 1.1 First things\n",
                 "TauCetiRoadmap/Family/README.md": "# F\n", "TauCetiRoadmap/Family/Root/README.md": "# R\n",
                 "Completed/OldDir/README.md": "# O\n", "Completed/OldDir/metadata.toml": 'topic = "math.NT"\nid = "Old"\n'}
        if other:
            files |= {"goals/H.toml": TOML, "goals/H-items.md": other}
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
        git = ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com"]
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "lists"]):
            subprocess.run(git + args, check=True)
        return goals.Tree(root, "HEAD")

    def build(self, items, other=None, **kw):
        with tempfile.TemporaryDirectory() as d:
            index, details = goals.build(self.repo(Path(d), items, other), **kw)
        return index["goals"][0], details["G"]

    def test_counts_readiness_and_grouping(self):
        summary, detail = self.build(V1)
        self.assertEqual(summary["counts"], {"done": 1, "progress": 1, "held": 1, "open": 3, "unrecorded": 0})
        self.assertEqual((summary["description"], summary["archived"], summary["ready"]), ("A theorem, and more", 1, 2))
        self.assertEqual(summary["roots"], [{"roadmap": "Root", "path": "TauCetiRoadmap/Family/Root"},
                                            {"roadmap": "Old", "path": "Completed/OldDir", "sections": ["2.1"]}])
        self.assertEqual([r["id"] for r in detail["roadmaps"]][-1], "Alpha", "the roots come first")
        flat = [f"{r['id']}.{i['id']}" for r in detail["roadmaps"] for i in r["items"]]
        self.assertEqual({flat[i] for i in detail["ready"]}, {"Root.1.1", "Alpha.1.1"})
        alpha = detail["roadmaps"][-1]
        self.assertEqual([flat[i] for i in alpha["items"][1]["waits"]], ["Alpha.1.1"], "a done need is not waited for")
        self.assertEqual(alpha["items"][0]["at"], "11-first-things")
        self.assertEqual(alpha["items"][2]["held"], "route choice Alpha §1.1 or Alpha §1.2")
        self.assertEqual(alpha["items"][3]["partial"], "#17")

    def test_v2_without_records_claims_nothing_ready(self):
        summary, detail = self.build(V2)
        self.assertEqual(summary["counts"], {"done": 1, "progress": 0, "held": 1, "open": 0, "unrecorded": 4})
        self.assertIsNone(summary["ready"])
        self.assertIsNone(detail["ready"])
        rows = [i for r in detail["roadmaps"] for i in r["items"]]
        self.assertEqual({i["id"]: [rows[n]["id"] for n in i["depends"]] for i in rows if "depends" in i}, {"1.2": ["1.1"]})
        self.assertFalse([i for i in rows if "waits" in i], "whether a need is unfinished is not known")

    def test_lists_without_any_marker_claim_nothing_ready(self):
        # the only work list was refused and lost its marker: its items are the same, and say no more than before
        for n, progress in ((1, 1), (2, 0)):
            with self.subTest(written_in=n):
                summary, detail = self.build(UNMARKED[n], UNMARKED[n])
                self.assertEqual(summary["counts"], {"done": 1, "progress": progress, "held": 1, "open": 0,
                                                     "unrecorded": 4 - progress})
                self.assertEqual((summary["format"], summary["ready"], detail["ready"]), (None, None, None))
                self.assertNotIn("waits", json.dumps(detail))

    def test_a_marked_list_gives_the_format_of_the_others(self):
        for n, marked, ready in ((1, V1, 2), (2, V2, None)):
            with self.subTest(written_in=n):
                summary, _ = self.build(UNMARKED[n], marked)
                self.assertEqual((summary["format"], summary["assignable"], summary["ready"]), (n, False, ready))

    def test_another_state_function_decides_every_state(self):
        def states(goal):
            by = {"Alpha.1.1": "done", "Alpha.1.3": "done", "Alpha.Layer2": "provisional", "Old.2.1": "done"}
            return {i.key: goals.State(by.get(i.key, "open"), by.get(i.key) == "done") for i in goal.items}
        summary, _ = self.build(V2, states=states, basis="records")
        self.assertEqual(summary["counts"], {"done": 3, "progress": 1, "held": 0, "open": 2, "unrecorded": 0},
                         "a hold does not undo a completion")
        self.assertEqual(summary["ready"], 2)
        with self.assertRaises(ValueError):
            self.build(V2, states=lambda g: {i.key: goals.State("finished", True) for i in g.items})

    def test_write_drops_a_goal_that_is_gone(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            goals.write(out, {"goals": []}, {"Gone": {}, "G": {}})
            goals.write(out, {"goals": [1]}, {"G": {}})
            self.assertEqual([p.name for p in (out / "goals").iterdir()], ["G.json"])
            self.assertEqual(json.loads((out / "goals.json").read_text()), {"goals": [1]})


if __name__ == "__main__":
    unittest.main()
