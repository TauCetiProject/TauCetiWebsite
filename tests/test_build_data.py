import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("build_data", Path(__file__).resolve().parents[1] / "scripts/build_data.py")
build_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_data)


class RoadmapLabelTests(unittest.TestCase):
    LONG = "PadicHodgeParametersInLocallyAnalyticRepresentations"

    def test_a_long_roadmap_is_labelled_as_tauceti_tools_labels_it(self):
        self.assertEqual(build_data.roadmap_label("PDE"), "roadmap/PDE")
        self.assertEqual(build_data.roadmap_label(self.LONG), "roadmap/PadicHodgeParametersInLocallyAnal-bfc80791")

    def test_lines_of_a_long_roadmap_count_for_it_by_name(self):
        label = build_data.roadmap_label(self.LONG)
        prs = [{"number": 1, "mergedAt": "2026-01-02T00:00:00Z", "labels": [label], "additions": 7, "deletions": 2}]
        progress = {"rows": [{"name": self.LONG, "arxiv": "math.NT", "topic": "Number Theory"}]}
        out = build_data.loc_by_topic(prs, progress, {}, None)
        self.assertEqual(out["unattributed"]["prs"], 0)
        self.assertEqual([t["net_lines"] for t in out["topics"]], [5])


class MathlibBaselineTests(unittest.TestCase):
    def test_counts_pinned_source_without_build_or_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            git = ["git", "-C", str(source)]
            subprocess.run(git + ["init", "-q"], check=True)
            (source / "Mathlib").mkdir()
            (source / "Mathlib/Example.lean").write_text("one\n\nthree\n")
            (source / "Mathlib/Notes.md").write_text("excluded\n" * 100)
            (source / "Mathlib.lean").write_text("import Mathlib.Example\n")
            subprocess.run(git + ["add", "."], check=True)
            commit = git + ["-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm"]
            subprocess.run(commit + ["baseline"], check=True)
            ref = subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip()
            (source / "Mathlib/Example.lean").write_text("newer\n" * 40)
            subprocess.run(git + ["add", "."], check=True)
            subprocess.run(commit + ["newer source"], check=True)
            cache = root / "cache"
            cache.mkdir()
            subprocess.run(["git", "clone", "--quiet", "--bare", str(source), str(cache / "mathlib.git")], check=True)
            project = root / "project"
            project.mkdir()
            (project / "lake-manifest.json").write_text(json.dumps({"packages": [{"name": "mathlib", "rev": ref}]}))
            baseline = build_data.mathlib_baseline(project, cache)
            self.assertEqual(baseline["ref"], ref)
            self.assertEqual(baseline["lines"], 4)

    def test_rejects_noncommit_pin_before_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lake-manifest.json").write_text('{"packages":[{"name":"mathlib","rev":"master"}]}')
            with self.assertRaises(ValueError):
                build_data.mathlib_baseline(root, root / "cache")


if __name__ == "__main__":
    unittest.main()


class DependentsTests(unittest.TestCase):
    def test_counts_by_day_and_lists_current_users(self):
        ledger = {
            "updated": "2026-12-04",
            "repos": {
                "a/dep": {"kind": "dependency", "added": "2026-12-01", "status": "active", "stars": 3, "description": "A"},
                "b/vendored": {"kind": "vendored", "added": "2026-12-02", "status": "active"},
                "c/gone": {"kind": "dependency", "added": "2026-12-01", "status": "dropped", "dropped_on": "2026-12-03"},
            },
            "palomar": {"entries": [{"id": "PALOMAR-1", "title": "x/y", "registered": "2026-12-03", "authors": ["Ann"]}]},
        }
        d = build_data.dependents(ledger)
        self.assertEqual(d["dates"], ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"])
        self.assertEqual(d["dependency"], [0, 2, 2, 1, 1])
        self.assertEqual(d["vendored"], [0, 0, 1, 1, 1])
        self.assertEqual(d["palomar"], [0, 0, 0, 1, 1])
        self.assertEqual([r["name"] for r in d["repos"]], ["b/vendored", "a/dep"])
        self.assertEqual(d["registrations"][0]["authors"], ["Ann"])
