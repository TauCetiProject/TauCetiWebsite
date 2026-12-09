import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tracker_annotate", ROOT / "scripts/tracker_annotate.py")
annotate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(annotate)
spec = importlib.util.spec_from_file_location("pr_tracker", ROOT / "scripts/pr_tracker.py")
tracker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracker)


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

    def test_a_hidden_pull_request_is_open_and_is_shown_as_hidden(self):
        # as the generator writes it: out of `prs`, in `hidden`
        data = dict(DATA, prs=[p for p in DATA["prs"] if p["id"] != "TauCetiFleet#3"],
                    hidden=[{"id": "TauCetiFleet#3", "title": "A change", "why": "A roadmap"}], groups=NOTES["groups"])
        notes = annotate.notes_from_data(data)
        self.assertEqual(notes["prs"]["TauCetiFleet#3"], {"hidden": True, "why": "A roadmap"})
        work = annotate.prepare(data, notes, describe=lambda prs, owner: {})
        self.assertEqual((work["hidden"], work["no_longer_open"]), ([{"id": "TauCetiFleet#3", "title": "A change", "why": "A roadmap"}], []))
        result = {"prs": dict(notes["prs"])}
        self.assertEqual(annotate.prune(result, data), [])


class FromTheSnapshot(unittest.TestCase):
    def test_the_snapshot_carries_enough_to_prepare_and_check(self):
        data = dict(DATA, groups=[{"id": "repair", "title": "Wasted repair rounds", "scope": "s"}],
                    prs=[row("TauCetiWorker#1", group="repair", note="n", rank=1), row("TauCetiWorker#2", group=None, note=None, rank=None)])
        notes = annotate.notes_from_data(data)
        self.assertEqual(notes, {"groups": [{"id": "repair", "title": "Wasted repair rounds", "scope": "s"}],
                                 "prs": {"TauCetiWorker#1": {"group": "repair", "note": "n", "rank": 1}}, "chores": {}})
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
        for f in ("scripts/tracker_annotate.py", "scripts/tracker_publish.sh", "scripts/tracker_fetch_annotations.sh"):
            (self.clone / f).write_bytes((ROOT / f).read_bytes())
            (self.clone / f).chmod(0o755)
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

    def snapshot_after(self, annotations):
        """The next snapshot the generator would write: hidden pull requests leave `prs` for `hidden`."""
        rows = [dict(p) for p in DATA["prs"]]
        for p in rows:
            p.setdefault("url", "u")
        hidden = tracker.annotate(rows, annotations)
        self.data.write_text(json.dumps(dict(DATA, prs=rows, hidden=hidden, groups=annotations["groups"])))
        return rows, hidden

    def test_a_hide_survives_later_publications_and_can_be_corrected(self):
        r = self.publish({"prs": {"TauCetiFleet#3": {"hidden": True, "why": "A roadmap"}}}, "Hide one")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        rows, hidden = self.snapshot_after(self.published())
        self.assertEqual(([p["id"] for p in rows if p["id"] == "TauCetiFleet#3"], [h["id"] for h in hidden]), ([], ["TauCetiFleet#3"]))
        # an unrelated publication, checked against the snapshot in which the hidden one is not shown
        r = self.publish({"prs": {"TauCetiWorker#2": {"group": "repair"}}}, "Unrelated")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertNotIn("TauCetiFleet#3", r.stderr + r.stdout, "not reported as dropped")
        self.assertEqual(self.published()["prs"]["TauCetiFleet#3"], {"hidden": True, "why": "A roadmap"})
        _, hidden = self.snapshot_after(self.published())
        self.assertEqual([h["id"] for h in hidden], ["TauCetiFleet#3"], "and the next build still hides it")
        # the hide was a mistake: placing it is accepted, though the page does not show it
        r = self.publish({"prs": {"TauCetiFleet#3": {"group": "docs"}}}, "Correct the hide")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.published()["prs"]["TauCetiFleet#3"], {"group": "docs"})
        rows, hidden = self.snapshot_after(self.published())
        self.assertEqual(([p["group"] for p in rows if p["id"] == "TauCetiFleet#3"], hidden), (["docs"], []))

    def fetch(self, out):
        return self.run("scripts/tracker_fetch_annotations.sh", str(out), cwd=self.clone)

    def test_the_build_reads_the_branch_and_the_seed_only_when_there_is_no_branch(self):
        out = self.t / "cache" / "annotations.json"
        r = self.fetch(out)
        self.assertEqual((r.returncode, json.loads(out.read_text())), (0, NOTES), "no branch yet: the seed")
        self.publish({"prs": {"TauCetiFleet#3": {"group": "docs", "note": "Published"}}})
        r = self.fetch(out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(out.read_text())["prs"]["TauCetiFleet#3"], {"group": "docs", "note": "Published"})

    def test_a_failed_read_keeps_the_earlier_copy_and_never_falls_back_to_the_seed(self):
        out = self.t / "cache" / "annotations.json"
        self.publish({"prs": {"TauCetiFleet#3": {"group": "docs", "note": "Published"}}})
        self.assertEqual(self.fetch(out).returncode, 0)
        (self.t / "origin.git").rename(self.t / "gone.git")   # the remote stops answering
        r = self.fetch(out)
        self.assertEqual(r.returncode, 0)
        self.assertIn("keeping the copy of an earlier run", r.stdout)
        self.assertEqual(json.loads(out.read_text())["prs"]["TauCetiFleet#3"], {"group": "docs", "note": "Published"}, "not the seed")
        out.unlink()
        r = self.fetch(out)
        self.assertEqual((r.returncode, out.exists()), (3, False), "with no earlier copy there is nothing to build from")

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
            "a finite number above 0": {"prs": {"TauCetiFleet#3": {"group": "docs", "rank": 0}}},
            "names a problem": {"groups": [{"id": "misc", "title": "Other fixes"}], "prs": {"TauCetiFleet#3": {"group": "misc"}}},
            "holds one pull request": {"groups": [{"id": "disk", "title": "Disk"}], "prs": {"TauCetiFleet#3": {"group": "disk"}}},
            "needs `why`": {"prs": {"TauCetiFleet#3": {"hidden": True}}},
            "an entry is": {"prs": {"TauCetiFleet#3": {"group": "docs", "status": "ready"}}},
            "already exists": {"groups": [{"id": "docs", "title": "Docs again"}], "prs": {}},
            "lower-case": {"groups": [{"id": "Other Stuff", "title": "Other"}], "prs": {}},
            "holds no pull request": {"groups": [{"id": "empty", "title": "Nothing in it"}], "prs": {}},
            "which is not a group": {"groups": [{"id": "disk", "title": "Disk", "after": "nowhere"}], "prs": {"TauCetiFleet#3": {"group": "disk"}}},
            "at most 200": {"groups": [{"id": "disk", "title": "Disk", "scope": "x" * 201}], "prs": {"TauCetiFleet#3": {"group": "disk"}}},
            "only `groups`, `prs` and `chores`": {"config": {}},
            "a chore is {text": {"chores": {"pins": {"text": "Move the pin", "when": "soon"}}},
            "`text` is one line": {"chores": {"pins": {"text": "Move the pin\nthen the other"}}},
            "each like TauCetiProgress#77": {"chores": {"pins": {"text": "Move the pin", "after": ["Progress 77"]}}},
            "`owner` is a GitHub login": {"chores": {"pins": {"text": "Move the pin", "owner": "David Roe"}}},
            "there is none to remove": {"chores": {"pins": None}},
            "chore id 'Pins!'": {"chores": {"Pins!": {"text": "Move the pin"}}},
        }
        for needle, proposal in cases.items():
            errors, _ = self.check(proposal)
            self.assertTrue(any(needle in e for e in errors), (needle, errors))

    def test_chores_are_declared_changed_and_removed(self):
        # The handoff of 2026-12-08: "After Progress#77 merges: move the TauCetiRoadmap gate pin first, then the fleets' Progress pin."
        pins = {"text": " Move the roadmap gate's TauCetiProgress pin, then the worker's ", "after": ["TauCetiProgress#77"], "owner": "roed-math"}
        errors, result = annotate.check({"chores": {"progress-pins": pins}}, DATA, NOTES)
        self.assertEqual(errors, [])
        self.assertEqual(result["chores"], {"progress-pins": {"text": "Move the roadmap gate's TauCetiProgress pin, then the worker's",
                                                              "after": ["TauCetiProgress#77"], "owner": "roed-math"}})
        self.assertEqual(result["prs"], NOTES["prs"], "the placements are untouched")
        # a later proposal that says nothing of chores keeps them; null removes one
        notes = dict(NOTES, chores=result["chores"])
        self.assertEqual(annotate.check({"prs": {"TauCetiFleet#3": {"group": "docs"}}}, DATA, notes)[1]["chores"], result["chores"])
        self.assertEqual(annotate.check({"chores": {"progress-pins": None}}, DATA, notes), ([], dict(annotate.check({}, DATA, notes)[1], chores={})))

    def test_a_chore_the_tracker_shows_done_is_dropped(self):
        result = {"groups": [], "prs": {}, "chores": {"a": {"text": "x"}, "b": {"text": "y"}}}
        data = dict(DATA, chores={"declared": [{"id": "a", "text": "x", "state": "done", "after": [], "done_when": []},
                                               {"id": "b", "text": "y", "state": "due", "after": [], "done_when": []}], "pins": []})
        self.assertEqual(annotate.prune(result, data), ["chore a"])
        self.assertEqual(result["chores"], {"b": {"text": "y"}})
        # and the snapshot alone gives back what was declared
        data["chores"]["declared"][1].update(owner="alice", after=[{"id": "TauCetiWorker#1", "state": "open"}])
        self.assertEqual(annotate.notes_from_data(data)["chores"]["b"], {"text": "y", "owner": "alice", "after": ["TauCetiWorker#1"]})

    def test_a_done_chore_whose_owner_the_tracker_spelled_as_github_does_is_dropped(self):
        # The tracker files a chore for "cbirkbeck" under GitHub's spelling, CBirkbeck: still the same definition.
        result = {"groups": [], "prs": {}, "chores": {"a": {"text": "x", "owner": "cbirkbeck"}, "b": {"text": "y", "owner": "alice"}}}
        data = dict(DATA, chores={"declared": [{"id": "a", "text": "x", "owner": "CBirkbeck", "state": "done", "after": [], "done_when": []},
                                               {"id": "b", "text": "y", "owner": "bob", "state": "done", "after": [], "done_when": []}], "pins": []})
        self.assertEqual(annotate.prune(result, data), ["chore a"])
        self.assertEqual(result["chores"], {"b": {"text": "y", "owner": "alice"}}, "another owner is another definition")

    def test_a_chore_declared_again_since_the_snapshot_judged_it_done_is_kept(self):
        import subprocess, tempfile
        done = {"id": "move-pin", "text": "Move the pin", "state": "done", "after": [],
                "done_when": [{"id": "TauCetiWorker#1", "state": "merged", "url": "u", "at": "2026-12-08T00:00:00Z"}]}
        newer = {"text": "Move the pin", "done_when": ["TauCetiWorker#2"]}
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "data.json").write_text(json.dumps(dict(DATA, chores={"declared": [done], "pins": []})))

            def apply(notes, proposal):
                (d / "notes.json").write_text(json.dumps(notes))
                (d / "proposal.json").write_text(json.dumps(proposal))
                p = subprocess.run(["python3", str(ROOT / "scripts/tracker_annotate.py"), "apply", str(d / "proposal.json"),
                                    "--data", str(d / "data.json"), "--annotations", str(d / "notes.json")], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                return json.loads((d / "notes.json").read_text())["chores"], p.stderr
            # the proposal gives it a new `done_when`: what the snapshot judged was the old one
            chores, said = apply(dict(NOTES, chores={"move-pin": {"text": "Move the pin", "done_when": ["TauCetiWorker#1"]}}), {"chores": {"move-pin": newer}})
            self.assertEqual((chores, "chore move-pin" in said), ({"move-pin": newer}, False))
            # the annotations already hold the newer definition and the snapshot is older than it
            self.assertEqual(apply(dict(NOTES, chores={"move-pin": newer}), {})[0], {"move-pin": newer})
            # the definition the snapshot judged done is dropped
            self.assertEqual(apply(dict(NOTES, chores={"move-pin": {"text": "Move the pin", "done_when": ["TauCetiWorker#1"]}}), {})[0], {})

    def test_a_rank_too_large_to_be_a_number_is_refused(self):
        # 1e309 is valid JSON and overflows to infinity, which would be written as `Infinity`: not JSON.
        proposal = json.loads('{"prs": {"TauCetiFleet#3": {"group": "docs", "rank": 1e309}}}')
        errors, result = self.check(proposal)
        self.assertTrue(any("finite" in e for e in errors), errors)
        self.assertNotIn("TauCetiFleet#3", result["prs"])
        for bad in (float("nan"), float("-inf")):
            self.assertTrue(self.check({"prs": {"TauCetiFleet#3": {"group": "docs", "rank": bad}}})[0])
        import tempfile
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            annotate.write(Path(d) / "a.json", {"groups": [], "prs": {"x": {"group": "docs", "rank": float("inf")}}})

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
