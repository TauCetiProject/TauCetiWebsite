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
