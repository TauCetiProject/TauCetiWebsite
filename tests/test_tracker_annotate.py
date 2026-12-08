import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tracker_annotate", ROOT / "scripts/tracker_annotate.py")
annotate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(annotate)


def row(ident, title="A change", **over):
    repo, number = ident.split("#")
    return dict({"id": ident, "repo": repo, "number": int(number), "title": title, "author": "alice", "draft": False, "stacked_on": [], "refs": []}, **over)


DATA = {"generated_at": "2026-12-08T00:00:00Z", "owner": "TauCetiProject", "failed": [],
        "prs": [row("TauCetiWorker#1"), row("TauCetiWorker#2", stacked_on=["TauCetiWorker#1"]), row("TauCetiFleet#3"), row("TauCetiTools#4")]}
NOTES = {"groups": [{"id": "repair", "title": "Wasted repair rounds"}, {"id": "docs", "title": "Docs"}],
         "prs": {"TauCetiWorker#1": {"group": "repair", "rank": 1}, "TauCetiWorker#99": {"group": "docs"}, "TauCetiTools#4": {"group": "gone-group"}}}


class Prepare(unittest.TestCase):
    def test_the_work_is_what_is_not_placed_in_an_existing_group(self):
        seen = []
        work = annotate.prepare(DATA, NOTES, describe=lambda prs, owner: seen.extend(p["id"] for p in prs) or {"TauCetiFleet#3": {"description": "d", "files": ["a.py"], "file_count": 1}})
        self.assertEqual(seen, ["TauCetiWorker#2", "TauCetiFleet#3", "TauCetiTools#4"], "a group that no longer exists does not place a pull request")
        self.assertEqual([p["id"] for p in work["to_place"]], seen)
        self.assertEqual(work["to_place"][0]["stacked_on"], ["TauCetiWorker#1"])
        self.assertEqual(work["to_place"][0]["linked"], [{"id": "TauCetiWorker#1", "group": "repair", "stacked": True}], "what it is stacked on, and where that already is")
        self.assertEqual(work["to_place"][1]["files"], ["a.py"])
        self.assertEqual([(g["id"], [h["id"] for h in g["holds"]]) for g in work["groups"]], [("repair", ["TauCetiWorker#1"]), ("docs", [])])
        self.assertEqual(work["no_longer_open"], ["TauCetiWorker#99"])

    def test_a_hidden_pull_request_is_not_work(self):
        notes = dict(NOTES, prs={"TauCetiFleet#3": {"hidden": True, "why": "x"}})
        work = annotate.prepare(DATA, notes, describe=lambda prs, owner: {})
        self.assertNotIn("TauCetiFleet#3", [p["id"] for p in work["to_place"]])


class FromTheSnapshot(unittest.TestCase):
    def test_the_snapshot_carries_enough_to_prepare_and_check(self):
        data = dict(DATA, groups=[{"id": "repair", "title": "Wasted repair rounds", "scope": "s"}],
                    prs=[row("TauCetiWorker#1", group="repair", note="n", rank=1), row("TauCetiWorker#2", group=None, note=None, rank=None)])
        notes = annotate.notes_from_data(data)
        self.assertEqual(notes, {"groups": [{"id": "repair", "title": "Wasted repair rounds", "scope": "s"}],
                                 "prs": {"TauCetiWorker#1": {"group": "repair", "note": "n", "rank": 1}}})
        work = annotate.prepare(data, notes, describe=lambda prs, owner: {})
        self.assertEqual([p["id"] for p in work["to_place"]], ["TauCetiWorker#2"])


class Publish(unittest.TestCase):
    """scripts/tracker_publish.sh against a bare repository standing in for GitHub."""

    def setUp(self):
        import subprocess, tempfile
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.run = lambda *a, **k: subprocess.run(a, capture_output=True, text=True, **k)
        self.run("git", "init", "-q", "--bare", str(t / "origin.git"))
        self.clone = t / "clone"
        self.run("git", "clone", "-q", str(t / "origin.git"), str(self.clone))
        (self.clone / "scripts").mkdir()
        (self.clone / "tracker").mkdir()
        for f in ("scripts/tracker_annotate.py", "scripts/tracker_publish.sh"):
            (self.clone / f).write_bytes((ROOT / f).read_bytes())
        (self.clone / "scripts/tracker_publish.sh").chmod(0o755)
        (self.clone / "tracker/annotations.json").write_text(json.dumps(NOTES))
        git = ["git", "-C", str(self.clone), "-c", "user.name=t", "-c", "user.email=t@example.org"]
        self.run(*git, "add", "-A")
        self.run(*git, "commit", "-qm", "seed")
        self.run(*git, "push", "-q", "origin", "HEAD:main")
        self.data = t / "data.json"
        self.data.write_text(json.dumps(DATA))
        self.t = t

    def tearDown(self):
        self.tmp.cleanup()

    def origin(self, *args):
        return self.run("git", "-C", str(self.t / "origin.git"), *args)

    def publish(self, proposal, why="test"):
        p = self.t / "proposal.json"
        p.write_text(json.dumps(proposal))
        return self.run("scripts/tracker_publish.sh", str(p), str(self.data), "alice", why, cwd=self.clone)

    def published(self):
        out = self.origin("show", "tracker-data:annotations.json")
        return json.loads(out.stdout) if out.returncode == 0 else None

    def test_the_first_run_starts_the_branch_from_the_seed_and_later_runs_build_on_it(self):
        self.assertIsNone(self.published())
        r = self.publish({"prs": {"TauCetiFleet#3": {"group": "docs", "note": "A note"}}}, "First pass")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        first = self.published()
        self.assertEqual(first["prs"]["TauCetiFleet#3"], {"group": "docs", "note": "A note"})
        self.assertEqual(first["prs"]["TauCetiWorker#1"], {"group": "repair", "rank": 1}, "the seed's placements are kept")
        self.assertNotIn("TauCetiWorker#99", first["prs"], "a closed pull request's entry is dropped")
        log = self.origin("log", "--format=%s%n%b", "tracker-data").stdout
        self.assertIn("Annotations: First pass", log)
        self.assertIn("Published by alice.", log)
        r = self.publish({"prs": {"TauCetiWorker#2": {"group": "repair", "rank": 2}}}, "Second pass")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        second = self.published()
        self.assertEqual((second["prs"]["TauCetiWorker#2"], second["prs"]["TauCetiFleet#3"]), ({"group": "repair", "rank": 2}, {"group": "docs", "note": "A note"}))
        self.assertEqual(self.origin("rev-list", "--count", "tracker-data").stdout.strip(), "2")
        self.assertEqual(self.origin("ls-tree", "--name-only", "tracker-data").stdout.split(), ["README.md", "annotations.json"],
                         "the data branch holds the data and nothing of main")

    def test_a_refused_proposal_publishes_nothing(self):
        self.publish({"prs": {"TauCetiFleet#3": {"group": "docs"}}})
        before = self.published()
        r = self.publish({"prs": {"TauCetiFleet#3": {"group": "nowhere"}}})
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not a group", r.stderr + r.stdout)
        self.assertEqual(self.published(), before)

    def test_a_proposal_that_changes_nothing_is_not_a_commit(self):
        self.publish({"prs": {"TauCetiFleet#3": {"group": "docs"}}})
        r = self.publish({"prs": {"TauCetiFleet#3": {"group": "docs"}}})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("changes nothing", r.stdout)
        self.assertEqual(self.origin("rev-list", "--count", "tracker-data").stdout.strip(), "1")


class Check(unittest.TestCase):
    def check(self, proposal):
        return annotate.check(proposal, DATA, NOTES)

    def test_a_good_proposal(self):
        data = dict(DATA, prs=DATA["prs"] + [row("TauCetiFleet#5")])
        errors, result = annotate.check({"groups": [{"id": "disk", "title": "Disk use on worker hosts", "scope": " What rounds leave behind ", "after": "repair"}],
                                         "prs": {"TauCetiWorker#2": {"group": "repair", "rank": 1.5, "note": " The CI half "}, "TauCetiFleet#5": {"group": "disk"},
                                                 "TauCetiFleet#3": {"group": "disk"}, "TauCetiTools#4": {"hidden": True, "why": "A roadmap"}}}, data, NOTES)
        self.assertEqual(errors, [])
        self.assertEqual([g["id"] for g in result["groups"]], ["repair", "disk", "docs"])
        self.assertEqual(result["groups"][1], {"id": "disk", "title": "Disk use on worker hosts", "scope": "What rounds leave behind"})
        self.assertEqual(result["prs"]["TauCetiWorker#2"], {"group": "repair", "note": "The CI half", "rank": 1.5}, "a rank between two others")
        self.assertEqual(result["prs"]["TauCetiTools#4"], {"hidden": True, "why": "A roadmap"})
        self.assertEqual(result["prs"]["TauCetiWorker#1"], {"group": "repair", "rank": 1}, "what was placed stays as it was")
        self.assertEqual(NOTES["prs"]["TauCetiTools#4"], {"group": "gone-group"}, "the annotations given are not changed")

    def test_what_is_refused(self):
        cases = {
            "not an open pull request": {"prs": {"TauCetiWorker#99": {"group": "repair"}}},
            "is not a group": {"prs": {"TauCetiFleet#3": {"group": "nowhere"}}},
            "at most 160": {"prs": {"TauCetiFleet#3": {"group": "docs", "note": "x" * 161}}},
            "one line": {"prs": {"TauCetiFleet#3": {"group": "docs", "note": "a\nb"}}},
            "a number above 0": {"prs": {"TauCetiFleet#3": {"group": "docs", "rank": 0}}},
            "names a problem": {"groups": [{"id": "misc", "title": "Other fixes"}], "prs": {"TauCetiFleet#3": {"group": "misc"}}},
            "holds one pull request": {"groups": [{"id": "disk", "title": "Disk"}], "prs": {"TauCetiFleet#3": {"group": "disk"}}},
            "needs `why`": {"prs": {"TauCetiFleet#3": {"hidden": True}}},
            "an entry is": {"prs": {"TauCetiFleet#3": {"group": "docs", "status": "ready"}}},
            "already exists": {"groups": [{"id": "docs", "title": "Docs again"}], "prs": {}},
            "lower-case": {"groups": [{"id": "Other Stuff", "title": "Other"}], "prs": {}},
            "holds no pull request": {"groups": [{"id": "empty", "title": "Nothing in it"}], "prs": {}},
            "which is not a group": {"groups": [{"id": "disk", "title": "Disk", "after": "nowhere"}], "prs": {"TauCetiFleet#3": {"group": "disk"}}},
            "at most 200": {"groups": [{"id": "disk", "title": "Disk", "scope": "x" * 201}], "prs": {"TauCetiFleet#3": {"group": "disk"}}},
            "only `groups` and `prs`": {"config": {}},
        }
        for needle, proposal in cases.items():
            errors, _ = self.check(proposal)
            self.assertTrue(any(needle in e for e in errors), (needle, errors))

    def test_what_is_allowed_but_pointed_out(self):
        warnings = []
        errors, _ = annotate.check({"prs": {"TauCetiWorker#1": {"group": "docs", "note": "Ready once the parent lands"}}}, DATA, NOTES, warnings)
        self.assertEqual(errors, [])
        self.assertTrue(any("moved from 'repair' to 'docs'" in w for w in warnings), warnings)
        self.assertTrue(any("not its state" in w for w in warnings), warnings)

    def test_closed_pull_requests_are_dropped(self):
        _, result = self.check({"prs": {}})
        self.assertEqual(annotate.prune(result, DATA), ["TauCetiWorker#99"])
        self.assertNotIn("TauCetiWorker#99", result["prs"])


if __name__ == "__main__":
    unittest.main()
