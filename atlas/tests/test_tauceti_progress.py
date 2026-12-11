import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from tauceti_progress import apply, counts  # noqa: E402


def atlas():
    return {
        "roadmaps": [{"id": "tauceti:TauCetiRoadmap/Curves", "origin": "tauceti"}, {"id": "tauceti:TauCetiRoadmap/Covers", "origin": "tauceti"},
                     {"id": "tauceti:TauCetiRoadmap/Gone", "origin": "tauceti"}, {"id": "Proposed", "origin": "campaign"}],
        "stages": [
            {"id": "c0", "owner": "tauceti:TauCetiRoadmap/Curves", "key": "Layer 0"},
            {"id": "c1", "owner": "tauceti:TauCetiRoadmap/Curves", "key": "Layer 1"},
            {"id": "c1a", "owner": "tauceti:TauCetiRoadmap/Curves", "key": "Layer 1a", "parentStageId": "c1"},
            {"id": "c1b", "owner": "tauceti:TauCetiRoadmap/Curves", "key": "Layer 1b", "parentStageId": "c1"},
            {"id": "c1x", "owner": "tauceti:TauCetiRoadmap/Curves", "key": "refinement", "parentStageId": "c1", "expansion": {"kind": "lemma"}},
            {"id": "c2", "owner": "tauceti:TauCetiRoadmap/Curves", "key": "Layer 2"},
            {"id": "v0", "owner": "tauceti:TauCetiRoadmap/Covers", "key": "Layer 0"},
            {"id": "g0", "owner": "tauceti:TauCetiRoadmap/Gone", "key": "Layer 0"},
        ],
        "progress": {"stages": {"c2": {"status": "complete", "basis": "old snapshot"}, "g0": {"status": "planned"}}, "roadmaps": {}},
    }


PROGRESS = {
    "exported_at": "2026-09-28T12:00:00Z",
    "rows": [
        {"id": "TauCetiRoadmap/Curves", "title": "curves", "completed": False, "layer_ids": json.dumps(["Layer 0", "Layer 1", "Layer 2"]),
         "states": json.dumps(["done", "partial", "unassessed"]), "assessment": json.dumps({"source": "marker", "remaining": {"Layer 1": "the dual isogeny"}}),
         "activity": json.dumps({"total": 12, "recent": 5, "last": "2026-09-27T10:00:00Z", "open": 1}), "readme": "TauCetiRoadmap/Curves/README.md",
         "status": {"frontier": [{"name": "The dual isogeny.", "text": "The general construction."}, {"name": "Weil pairing.", "text": "Bilinearity."}]}},
        {"id": "Completed/Covers", "title": "covers", "completed": True, "layer_ids": json.dumps(["Layer 0"]), "states": json.dumps(["partial"]),
         "assessment": json.dumps({"source": "hand-read"}), "activity": json.dumps({"total": 3, "recent": 0})},
        {"id": "TauCetiRoadmap/Fresh", "title": "fresh roadmap", "completed": False, "layer_ids": json.dumps(["Layer 0", "Layer 1"]),
         "states": json.dumps(["untouched", "partial"]), "assessment": None, "activity": None},
    ],
}


class Overlay(unittest.TestCase):
    def setUp(self):
        self.atlas = atlas()
        apply(self.atlas, PROGRESS)
        self.stages = self.atlas["progress"]["stages"]

    def test_layer_states_become_statuses_of_the_layers_leaves(self):
        self.assertEqual(self.stages["c0"]["status"], "complete")
        # A layer with sub-layers passes its state to each of them, never to a refinement.
        self.assertEqual((self.stages["c1a"]["status"], self.stages["c1b"]["status"]), ("in_progress", "in_progress"))
        self.assertNotIn("c1x", self.stages)
        self.assertIn("Tau Ceti Progress page", self.stages["c0"]["basis"])

    def test_an_unassessed_layer_has_no_status_even_if_the_snapshot_had_one(self):
        self.assertNotIn("c2", self.stages)

    def test_a_roadmap_moved_to_completed_matches_its_completed_row(self):
        # The maintainers' archiving is final, whatever the report says of a layer.
        self.assertEqual(self.stages["v0"]["status"], "complete")
        self.assertEqual(self.atlas["progress"]["roadmaps"]["tauceti:TauCetiRoadmap/Covers"]["status"], "complete")

    def test_a_roadmap_the_page_no_longer_reports_keeps_its_snapshot(self):
        self.assertEqual(self.stages["g0"]["status"], "planned")

    def test_notes_activity_and_roadmaps_not_on_the_map_are_kept_for_the_page(self):
        info = self.atlas["taucetiProgress"]
        self.assertEqual(info["exportedAt"], "2026-09-28T12:00:00Z")
        self.assertEqual(info["remaining"]["c1"], "the dual isogeny")
        self.assertEqual(info["roadmaps"]["tauceti:TauCetiRoadmap/Curves"]["activity"]["recent"], 5)
        self.assertEqual(info["roadmaps"]["tauceti:TauCetiRoadmap/Curves"]["status"], "https://github.com/TauCetiProject/TauCetiRoadmap/blob/main/TauCetiRoadmap/Curves/STATUS.md")
        self.assertEqual(info["roadmaps"]["tauceti:TauCetiRoadmap/Curves"]["frontier"], ["The dual isogeny.", "Weil pairing."])
        self.assertEqual([row["id"] for row in info["unplaced"]], ["TauCetiRoadmap/Fresh"])

    def test_counts_are_the_boards_own_layer_counts(self):
        self.assertEqual(counts(PROGRESS), {"done": 1, "partial": 3, "untouched": 1, "unassessed": 1, "total": 6})



class TauCetiOnly(unittest.TestCase):
    def test_the_tau_ceti_build_keeps_only_the_roadmaps_the_board_reports(self):
        from tauceti_progress import tauceti_only
        data = atlas()
        data["stages"].append({"id": "p0", "owner": "Proposed", "key": "P0"})
        data.update({
            "stageEdges": [{"source": "c0", "target": "c1"}, {"source": "p0", "target": "c0"}],
            "edges": [{"source": "tauceti:TauCetiRoadmap/Curves", "target": "tauceti:TauCetiRoadmap/Covers"}, {"source": "Proposed", "target": "tauceti:TauCetiRoadmap/Curves"}],
            "roadmapLinks": [], "decompositions": [], "papers": [{"id": "paper:X"}], "restructurings": [{"id": "RS-1"}], "blueprintLayers": ["Proposed:P0"],
            "opportunities": {"areas": [{"id": "gap"}], "groups": [{"id": "g"}], "notes": []}, "deferredLinks": [], "unresolvedRepositoryLinks": [],
            "stagePresentation": {"c0": {"summary": "x"}, "p0": {"summary": "y"}}, "mappedStageStatuses": {}, "libraryStatuses": {"p0": {"status": "complete"}},
            "landmarkHidden": {"p0::landmark:1": "why"}, "landmarkLabels": {"c0::landmark:1": "Name"}, "roadmapSummaries": {"Proposed": "s", "tauceti:TauCetiRoadmap/Curves": "t"},
            "roadmapClassification": {"roadmaps": {"Proposed": {}, "tauceti:TauCetiRoadmap/Curves": {}}}, "roadmapDistances": {"roadmaps": {"Proposed": {}}},
            "libraryCoverage": {"reviews": {}, "pendingReview": [], "layers": {"p0": {}}},
        })
        apply(data, PROGRESS)
        cut = tauceti_only(data)
        self.assertEqual(cut["variant"], "tauceti")
        self.assertEqual([r["id"] for r in cut["roadmaps"]], ["tauceti:TauCetiRoadmap/Curves", "tauceti:TauCetiRoadmap/Covers"])
        self.assertEqual({s["owner"] for s in cut["stages"]}, {"tauceti:TauCetiRoadmap/Curves", "tauceti:TauCetiRoadmap/Covers"})
        self.assertEqual(cut["stageEdges"], [{"source": "c0", "target": "c1"}])
        self.assertEqual(len(cut["edges"]), 1)
        self.assertEqual((cut["papers"], cut["restructurings"], cut["blueprintLayers"], cut["opportunities"]["areas"]), ([], [], [], []))
        self.assertEqual(list(cut["stagePresentation"]), ["c0"])
        self.assertEqual((cut["libraryStatuses"], cut["landmarkHidden"], cut["libraryCoverage"]["layers"]), ({}, {}, {}))
        self.assertEqual(list(cut["roadmapSummaries"]), ["tauceti:TauCetiRoadmap/Curves"])
        self.assertEqual(list(cut["roadmapClassification"]["roadmaps"]), ["tauceti:TauCetiRoadmap/Curves"])
        self.assertNotIn("g0", cut["progress"]["stages"])



class NewRoadmaps(unittest.TestCase):
    """A roadmap Tau Ceti accepts appears on the Tau Ceti atlas at the next refresh."""
    README = """# Roadmap: restricted products and adelic diagonals

The generic infrastructure for restricted products, used by [global number fields](../GlobalFields/README.md).

## Layer 0: reference families and the integral subgroup

Families of open subgroups.

## Layer 1: functoriality and reindexing

Change of family.
"""

    def board(self, *rows):
        return {"exported_at": "2026-09-28T12:00:00Z", "rows": list(rows)}

    def row(self, name, layers, states, readme=True):
        return {"id": "TauCetiRoadmap/" + name, "title": name.lower(), "completed": False, "readme": f"TauCetiRoadmap/{name}/README.md" if readme else None,
                "layer_ids": json.dumps([layer.split(":")[0] for layer in layers]), "layers": json.dumps(layers), "states": json.dumps(states)}

    def atlas(self):
        return {"roadmaps": [{"id": "tauceti:TauCetiRoadmap/GlobalFields", "origin": "tauceti", "group": "classical", "stages": []},
                             {"id": "tauceti:TauCetiRoadmap/Schemes", "origin": "tauceti", "group": "schemes", "stages": []}],
                "stages": [], "roadmapLinks": [], "progress": {"stages": {}, "roadmaps": {}},
                "groups": [{"id": "classical", "label": "Number fields and class field theory"}, {"id": "schemes", "label": "Schemes, curves and moduli"},
                           {"id": "etale", "label": "Etale cohomology"}],
                "fields": [{"id": "algebraic-geometry", "label": "Algebraic geometry", "groupIds": ["schemes", "etale"]}]}

    def test_a_new_roadmap_is_built_from_its_readme_and_placed_by_its_links(self):
        from tauceti_progress import add_new_roadmaps
        data = self.atlas()
        board = self.board(self.row("RestrictedProducts", ["Layer 0: reference families and the integral subgroup", "Layer 1: functoriality and reindexing"], ["partial", "untouched"]))
        added = add_new_roadmaps(data, board, {"TauCetiRoadmap/RestrictedProducts": self.README})
        self.assertEqual(added, ["tauceti:TauCetiRoadmap/RestrictedProducts"])
        roadmap = data["roadmaps"][-1]
        self.assertEqual((roadmap["title"], roadmap["group"], roadmap["origin"]), ("Restricted products and adelic diagonals", "classical", "tauceti"))
        stages = [s for s in data["stages"] if s["owner"] == roadmap["id"]]
        self.assertEqual([(s["key"], s["title"]) for s in stages], [("Layer 0", "reference families and the integral subgroup"), ("Layer 1", "functoriality and reindexing")])
        self.assertEqual(stages[1]["requires"], [stages[0]["id"]])
        self.assertIn("Families of open subgroups.", stages[0]["description"])
        self.assertEqual(data["roadmapLinks"][-1]["target"], "tauceti:TauCetiRoadmap/GlobalFields")
        apply(data, board)
        self.assertEqual(data["progress"]["stages"][stages[0]["id"]]["status"], "in_progress")
        self.assertEqual(data["taucetiProgress"]["unplaced"], [])

    def test_a_new_roadmap_is_summarised_by_its_opening_prose(self):
        from tauceti_progress import summary
        text = ("# Roadmap: x\n\n| a | b |\n|---|---|\n\nShort opening, see [the ring roadmap](../Rings/README.md).\n\n## Scope\n\n- a list item\n\n```lean\nexample : 1 = 1 := rfl\n```\n\n"
                "**Bold opening.** It still counts as prose.\n\n"
                + " ".join(["Every layer is planned against Mathlib and the sources."] * 8) + "\n")
        words = summary(text).split()
        self.assertTrue(40 <= len(words) <= 160)
        self.assertTrue(summary(text).startswith("Short opening, see the ring roadmap."))
        self.assertNotIn("|", summary(text))
        self.assertIn("Bold opening", summary(text))
        self.assertNotIn("rfl", summary(text))
        # The panel shows a summary as plain text, so emphasis and code marks go.
        self.assertTrue(summary("**Summary.** The bound `Det(C) = g` holds for __every__ tower. " + "More words. " * 30).startswith(
            "Summary. The bound Det(C) = g holds for every tower."))

    def test_a_summary_starts_where_the_readme_says_what_the_roadmap_does(self):
        from tauceti_progress import summary
        text = ("# Roadmap: y\n\nMathlib has the algebra and nothing for it to act on. It has " + "a great many things, " * 90 + "and more.\n\n"
                "This roadmap develops " + "the arithmetic of the groups, " * 12 + "and their local theory.\n")
        self.assertTrue(summary(text).startswith("This roadmap develops"))
        self.assertGreaterEqual(len(summary("# Roadmap: z\n\nShort first sentence. It has " + "a great many things, " * 90 + "and more.\n").split()), 40)

    def test_a_roadmap_with_no_links_is_placed_by_its_title_and_one_with_no_signal_waits(self):
        from tauceti_progress import add_new_roadmaps
        data = self.atlas()
        board = self.board(self.row("RealAlgebraicGeometry", ["Layer 1: univariate real algebra"], ["done"]),
                           self.row("Mystery", ["Layer 0: things"], ["untouched"]))
        added = add_new_roadmaps(data, board, {"TauCetiRoadmap/RealAlgebraicGeometry": "# Real algebraic geometry: sign determination\n\n## Layer 1: univariate real algebra\n\nSturm sequences.\n",
                                                "TauCetiRoadmap/Mystery": "# Roadmap: things\n\n## Layer 0: things\n\nStuff.\n"})
        self.assertEqual(added, ["tauceti:TauCetiRoadmap/RealAlgebraicGeometry"])
        self.assertEqual(data["roadmaps"][-1]["group"], "schemes")
        apply(data, board)
        self.assertEqual([row["id"] for row in data["taucetiProgress"]["unplaced"]], ["TauCetiRoadmap/Mystery"])

    def test_the_title_comes_before_the_roadmaps_a_readme_names_and_a_tie_waits_for_a_choice(self):
        from tauceti_progress import add_new_roadmaps
        data = {"roadmaps": [{"id": "tauceti:TauCetiRoadmap/PDE", "origin": "tauceti", "group": "pde", "stages": []},
                             {"id": "tauceti:TauCetiRoadmap/AlgebraicTopology", "origin": "tauceti", "group": "topology", "stages": []}],
                "stages": [], "roadmapLinks": [], "progress": {"stages": {}, "roadmaps": {}},
                "groups": [{"id": "pde", "label": "Partial differential equations"}, {"id": "topology", "label": "Topology"},
                           {"id": "diffgeom", "label": "Differential geometry"}, {"id": "grouptheory", "label": "Group theory"}],
                "fields": [{"id": "differential-geometry", "label": "Differential geometry", "groupIds": ["diffgeom"]}]}
        # Both READMEs name one roadmap in each of two areas: the roadmaps they build on.
        names = "It builds on [PDE](../PDE/README.md) and [algebraic topology](../AlgebraicTopology/README.md).\n\n## Layer 0: forms\n\nForms.\n"
        board = self.board(self.row("DifferentialGeometry", ["Layer 0: forms"], ["untouched"]), self.row("Peripheral", ["Layer 0: forms"], ["untouched"]))
        readmes = {"TauCetiRoadmap/DifferentialGeometry": "# Roadmap: differential geometry — forms, flows, and degree\n\n" + names,
                   "TauCetiRoadmap/Peripheral": "# Roadmap: peripheral actions\n\n" + names}
        self.assertEqual(add_new_roadmaps(data, board, readmes, {}), ["tauceti:TauCetiRoadmap/DifferentialGeometry"])
        self.assertEqual(data["roadmaps"][-1]["group"], "diffgeom")
        self.assertEqual(data["roadmapClassification"]["roadmaps"]["tauceti:TauCetiRoadmap/DifferentialGeometry"]["rationale"],
                         "Placed provisionally in the area its title names.")
        # The tie is not broken by name; a maintainer's choice settles it.
        chosen = {"TauCetiRoadmap/Peripheral": {"galaxy": "grouptheory", "reason": "group theory about free pro-p groups."}}
        self.assertEqual(add_new_roadmaps(data, board, readmes, chosen), ["tauceti:TauCetiRoadmap/Peripheral"])
        self.assertEqual(data["roadmaps"][-1]["group"], "grouptheory")
        record = data["roadmapClassification"]["roadmaps"]["tauceti:TauCetiRoadmap/Peripheral"]
        self.assertEqual((record["basis"], record["rationale"]), ("provisional", "Placed where the maintainers chose: group theory about free pro-p groups."))

    def test_a_roadmap_the_page_lists_without_layers_takes_them_from_its_readme_unassessed(self):
        # The board reads `## Layer 1: …` and `## A1: …` but not `## A1. …`, so a README written that
        # way reaches it with no layers (34 of its 137 roadmaps on 2026-10-20), and such a roadmap
        # used to stay off the map.
        from tauceti_progress import add_new_roadmaps
        data = self.atlas()
        readme = ("# Etale cohomology of curves\n\n## Scope and conventions\n\nWhat is consumed.\n\n"
                  "## A1. Constructible sheaves\n\nFinite locally constant sheaves.\n\n"
                  "## A2. Cohomology with supports\n\n### A2.1. Excision\n\nThe long exact sequence.\n\n## References\n\nMilne.\n")
        board = self.board(self.row("EtaleCurves", [], []))
        added = add_new_roadmaps(data, board, {"TauCetiRoadmap/EtaleCurves": readme}, {})
        self.assertEqual(added, ["tauceti:TauCetiRoadmap/EtaleCurves"])
        self.assertEqual(data["roadmaps"][-1]["group"], "etale")
        stages = [s for s in data["stages"] if s["owner"] == added[0]]
        self.assertEqual([(s["key"], s["title"]) for s in stages], [("A1", "Constructible sheaves"), ("A2", "Cohomology with supports")])
        self.assertEqual(stages[1]["requires"], [stages[0]["id"]])
        self.assertIn("The long exact sequence.", stages[1]["description"])
        apply(data, board)
        info = data["taucetiProgress"]
        self.assertEqual(info["unplaced"], [])
        self.assertFalse({s["id"] for s in stages} & set(data["progress"]["stages"]))
        self.assertEqual(info["roadmaps"][added[0]]["layers"], "readme")
        self.assertEqual(info["readmeLayers"], added)
        # They count, unassessed, so the share done dips when such a roadmap is accepted.
        self.assertEqual(info["counts"], {"done": 0, "partial": 0, "untouched": 0, "unassessed": 2, "total": 2})

    def test_the_boards_own_layers_come_before_the_readmes(self):
        from tauceti_progress import add_new_roadmaps
        data = self.atlas()
        board = self.board(self.row("EtaleCurves", ["Layer 0: sheaves"], ["done"]))
        readme = "# Etale cohomology of curves\n\n## Layer 0: sheaves\n\nSheaves.\n\n### A1. Constructible sheaves\n\nMore.\n"
        added = add_new_roadmaps(data, board, {"TauCetiRoadmap/EtaleCurves": readme}, {})
        self.assertEqual([s["key"] for s in data["stages"] if s["owner"] == added[0]], ["Layer 0"])
        apply(data, board)
        self.assertNotIn("layers", data["taucetiProgress"]["roadmaps"][added[0]])
        self.assertEqual((data["taucetiProgress"]["readmeLayers"], data["taucetiProgress"]["counts"]["total"]), ([], 1))


class RewrittenRoadmaps(unittest.TestCase):
    """A roadmap of the snapshot that Tau Ceti has rewritten since is shown with the layers it has now."""
    PDE = "tauceti:TauCetiRoadmap/PDE"
    FORMS = "tauceti:TauCetiRoadmap/Forms"
    CURVES = "tauceti:TauCetiRoadmap/Curves"
    OTHER = "tauceti:TauCetiRoadmap/Other"
    PDE_README = "# Roadmap: partial differential equations\n\nIntro.\n\n" + "".join(
        f"## Layer {n}: topic {n}\n\nThe mathematics of layer {n}.\n\n" for n in range(1, 10))
    FORMS_README = "# Roadmap: forms\n\n## Layer 0: basics\n\nBasics.\n\n## Layer 1: Hecke operators\n\nHecke.\n\n## Layer 9: newforms\n\nNewforms.\n"
    CURVES_README = "# Roadmap: curves\n\n## Layer 0: Weierstrass equations\n\n### 0A. Models\n\nModels.\n\n## Layer 1: the group law\n\nLaw.\n"

    def sha(self, text):
        import hashlib
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def stage(self, roadmap, key, title, parent=None, **extra):
        return {"id": f"{roadmap}#{key.lower().replace(' ', '-').replace('.', '-')}", "owner": roadmap, "key": key, "title": title,
                "parentStageId": parent, "requires": [], "consumers": [], **extra}

    def atlas(self, curves_readme=None):
        pde, forms, curves, other = self.PDE, self.FORMS, self.CURVES, self.OTHER
        stages = [self.stage(pde, "Lane A", "Lane A: function spaces"), self.stage(pde, "A.1", "Sobolev spaces", f"{pde}#lane-a"),
                  self.stage(pde, "A.2", "Density", f"{pde}#lane-a"), self.stage(pde, "Lane B", "Lane B: harmonic analysis"),
                  self.stage(pde, "refinement", "A lemma", f"{pde}#a-1", expansion={"kind": "lemma"}),
                  self.stage(forms, "Layer 0", "Layer 0: basics"), self.stage(forms, "Layer 1", "Layer 1: Hecke operators"),
                  self.stage(forms, "Layer 8G", "Layer 8G: a detour"),
                  self.stage(curves, "Layer 0", "Layer 0: Weierstrass equations"), self.stage(curves, "0A", "0A. Models", f"{curves}#layer-0"),
                  self.stage(curves, "Layer 1", "Layer 1: the group law (Silverman III)"),
                  self.stage(other, "Layer 0", "Layer 0: transport", requires=[f"{pde}#a-1"])]
        # A layer of another roadmap rests on PDE's A.1, and PDE's own layers are linked in a chain.
        stage_edges = [{"source": f"{pde}#a-1", "target": f"{other}#layer-0"}, {"source": f"{pde}#lane-a", "target": f"{pde}#lane-b"},
                       {"source": f"{curves}#layer-0", "target": f"{curves}#layer-1"}]
        old = [f"{pde}#a-1", f"{pde}#lane-b", f"{forms}#layer-8g"]
        return {
            "roadmaps": [{"id": pde, "origin": "tauceti", "group": "pde", "title": "PDE", "readme": "# Old PDE\n", "sourcePath": "content/tau-ceti/PDE/README.md",
                          "stages": [s["id"] for s in stages if s["owner"] == pde], "sections": [{"line": 1}]},
                         {"id": forms, "origin": "tauceti", "group": "nt", "title": "Forms", "readme": "# Old forms\n", "stages": [s["id"] for s in stages if s["owner"] == forms]},
                         {"id": curves, "origin": "tauceti", "group": "ag", "title": "Curves", "readme": curves_readme or self.CURVES_README,
                          "stages": [s["id"] for s in stages if s["owner"] == curves]},
                         {"id": other, "origin": "tauceti", "group": "pde", "title": "Other", "readme": "# Other\n", "stages": [f"{other}#layer-0"]}],
            "stages": stages, "stageEdges": stage_edges, "edges": [{"source": pde, "target": other}],
            "deferredLinks": [{"source": f"{pde}#a-2", "target": f"{other}#layer-0"}],
            "roadmapLinks": [{"source": other, "target": pde, "kind": "reference", "targetStageId": f"{pde}#lane-a"}],
            "progress": {"stages": {f"{pde}#lane-b": {"status": "complete"}, f"{pde}#a-1": {"status": "complete"}, f"{curves}#0a": {"status": "planned"}},
                         "roadmaps": {pde: {"status": "in_progress", "basis": "September report"}}},
            "mappedStageStatuses": {f"{pde}#a-1": {"status": "complete"}}, "libraryStatuses": {f"{forms}#layer-8g": {"status": "complete"}},
            "libraryCoverage": {"layers": {f"{pde}#lane-b": {"verdict": "built"},
                                           f"{other}#layer-0": {"verdict": "built", "duplicates": [{"layer": f"{pde}#a-1", "note": "also here"}]}}},
            "stagePresentation": {f"{pde}#a-1": {"summary": "Sobolev"}, f"{curves}#layer-0": {"summary": "Curves"}},
            "landmarkLabels": {f"{pde}#a-1::landmark:1": "Rellich", f"{curves}#0a::landmark:1": "Weierstrass"},
            "landmarkHidden": {f"{forms}#layer-8g::landmark:2": "process"},
            "decompositions": [{"roadmapId": pde, "nodes": 1}], "papers": [{"id": "paper:X", "needs": old + [f"{curves}#0a"]}],
            "old": old,
        }

    def board(self, curves_sha=None):
        def row(name, ids, states, readme, completed=False):
            return {"id": "TauCetiRoadmap/" + name, "title": name, "completed": completed, "readme": f"TauCetiRoadmap/{name}/README.md",
                    "readme_sha": self.sha(readme), "layer_ids": json.dumps([i.split(":")[0] for i in ids]), "layers": json.dumps(ids), "states": json.dumps(states)}
        return {"exported_at": "2026-12-08T08:51:19Z", "rows": [
            row("PDE", [f"Layer {n}: topic {n}" for n in range(1, 10)], ["done"] * 9, self.PDE_README),
            row("Forms", ["Layer 0: basics", "Layer 1: Hecke operators", "Layer 9: newforms"], ["done", "partial", "untouched"], self.FORMS_README),
            dict(row("Curves", ["Layer 0: Weierstrass equations", "Layer 1: the group law"], ["done", "partial"], self.CURVES_README),
                 **({"readme_sha": curves_sha} if curves_sha else {})),
            row("Other", ["Layer 0: transport"], ["partial"], "# Other\n")]}

    def readmes(self):
        return {"TauCetiRoadmap/PDE": self.PDE_README, "TauCetiRoadmap/Forms": self.FORMS_README}

    def refreshed(self, data=None, board=None, readmes=None):
        from tauceti_progress import refresh_roadmaps
        data = data or self.atlas()
        board = board or self.board()
        gone = refresh_roadmaps(data, board, self.readmes() if readmes is None else readmes)
        apply(data, board)
        return data, gone

    def owned(self, data, roadmap):
        return [s for s in data["stages"] if s["owner"] == roadmap]

    def test_a_roadmap_with_no_layer_in_common_is_shown_with_the_boards_layers(self):
        # PDE's snapshot has lanes and milestones; the board now lists Layer 1 to Layer 9, all done.
        data, gone = self.refreshed()
        stages = self.owned(data, self.PDE)
        self.assertEqual([s["key"] for s in stages], [f"Layer {n}" for n in range(1, 10)])
        self.assertEqual(stages[0]["title"], "topic 1")
        self.assertIn("The mathematics of layer 3.", stages[2]["description"])
        self.assertEqual(stages[1]["requires"], [stages[0]["id"]])
        self.assertEqual({data["progress"]["stages"][s["id"]]["status"] for s in stages}, {"complete"})
        roadmap = data["roadmaps"][0]
        self.assertEqual(roadmap["stages"], [s["id"] for s in stages])
        # Its text is now its current README's, which is in the roadmap repository, not in the snapshot's mirror of it.
        self.assertEqual((roadmap["readme"], roadmap["sections"], roadmap["sourcePath"]), (self.PDE_README, [], "TauCetiRoadmap/PDE/README.md"))
        self.assertEqual(roadmap["layersRefreshed"]["snapshotLayers"], 4)
        self.assertIn("no longer lists Lane A, Lane B", roadmap["layersRefreshed"]["reason"])
        # The September report described the lanes: it goes, and the page says the layers were read again.
        self.assertNotIn(self.PDE, data["progress"]["roadmaps"])
        info = data["taucetiProgress"]
        self.assertEqual(info["roadmaps"][self.PDE]["layers"], "refreshed")
        self.assertEqual(info["refreshedLayers"], [self.PDE, self.FORMS])
        self.assertTrue({s["id"] for s in stages}.isdisjoint(gone))

    def test_added_and_dropped_layers_are_both_followed(self):
        data, _ = self.refreshed()
        stages = self.owned(data, self.FORMS)
        self.assertEqual([s["key"] for s in stages], ["Layer 0", "Layer 1", "Layer 9"])
        self.assertEqual([data["progress"]["stages"].get(s["id"], {}).get("status") for s in stages], ["complete", "in_progress", "planned"])
        reason = data["roadmaps"][1]["layersRefreshed"]["reason"]
        self.assertIn("lists Layer 9, which the snapshot lacks", reason)
        self.assertIn("no longer lists Layer 8G", reason)
        # The snapshot's audit verdict on the dropped layer goes with it.
        self.assertNotIn(f"{self.FORMS}#layer-8g", data["libraryStatuses"])

    def test_a_roadmap_whose_layers_have_not_changed_is_left_as_it_was(self):
        import copy
        before = self.atlas()
        untouched = copy.deepcopy([s for s in before["stages"] if s["owner"] == self.CURVES])
        data, _ = self.refreshed(before)
        self.assertEqual(self.owned(data, self.CURVES), untouched)
        # The board's states reach its sub-layers as before, and what the atlas keeps of its layers stays.
        self.assertEqual(data["progress"]["stages"][f"{self.CURVES}#0a"]["status"], "complete")
        self.assertIn(f"{self.CURVES}#layer-0", data["stagePresentation"])
        self.assertIn(f"{self.CURVES}#0a::landmark:1", data["landmarkLabels"])
        self.assertNotIn("layersRefreshed", data["roadmaps"][2])
        self.assertNotIn("layers", data["taucetiProgress"]["roadmaps"][self.CURVES])
        # The same atlas without the rewritten roadmaps' READMEs: the board alone still rebuilds them, and Curves stays.
        data, _ = self.refreshed(readmes={})
        self.assertEqual(len(self.owned(data, self.PDE)), 9)
        self.assertEqual(data["roadmaps"][0]["readme"], "# Old PDE\n")

    def test_a_changed_readme_with_the_same_layers_keeps_the_snapshots_sub_layers(self):
        from tauceti_progress import stale_roadmaps
        # The README changed elsewhere; its headings differ only as the board writes them (no closing parenthetical).
        readme = self.CURVES_README.replace("Law.", "The law, now with more words.")
        data = self.atlas()
        self.assertEqual(set(stale_roadmaps(data, self.board(self.sha(readme)), {"TauCetiRoadmap/Curves": readme})), {self.PDE, self.FORMS})

    def test_a_retitled_layer_or_a_lost_sub_layer_makes_the_roadmap_stale(self):
        # ModularCurves: the same keys, Layer 0 to Layer 10, but its README regrouped the layers and renamed the sub-layers.
        from tauceti_progress import stale_roadmaps
        regrouped = self.CURVES_README.replace("### 0A. Models", "### 0.1 Models")
        found = stale_roadmaps(self.atlas(), self.board(self.sha(regrouped)), {"TauCetiRoadmap/Curves": regrouped})
        self.assertIn("no longer has the sub-layers 0A", found[self.CURVES])
        retitled = self.CURVES_README.replace("Layer 1: the group law", "Layer 1: isogenies")
        board = self.board(self.sha(retitled))
        board["rows"][2]["layers"] = json.dumps(["Layer 0: Weierstrass equations", "Layer 1: isogenies"])
        found = stale_roadmaps(self.atlas(), board, {"TauCetiRoadmap/Curves": retitled})
        self.assertEqual(found[self.CURVES], "its README has changed the headings of its layers")
        data, _ = self.refreshed(board=board, readmes={**self.readmes(), "TauCetiRoadmap/Curves": retitled})
        self.assertEqual([(s["key"], s["title"]) for s in self.owned(data, self.CURVES)], [("Layer 0", "Weierstrass equations"), ("Layer 1", "isogenies")])

    def test_the_same_headings_under_other_keys_make_the_roadmap_stale(self):
        # The README swapped two layers' topics and kept the keys: each state belongs to the topic its key has now.
        from tauceti_progress import stale_roadmaps
        swapped = "# Roadmap: curves\n\n## Layer 0: the group law\n\nLaw.\n\n## Layer 1: Weierstrass equations\n\nModels.\n"
        board = self.board(self.sha(swapped))
        board["rows"][2].update(layers=json.dumps(["Layer 0: the group law", "Layer 1: Weierstrass equations"]), states=json.dumps(["done", "untouched"]))
        readmes = {**self.readmes(), "TauCetiRoadmap/Curves": swapped}
        self.assertEqual(stale_roadmaps(self.atlas(), board, readmes)[self.CURVES], "its README has changed the headings of its layers")
        data, _ = self.refreshed(board=board, readmes=readmes)
        self.assertEqual([(s["key"], s["title"], data["progress"]["stages"][s["id"]]["status"]) for s in self.owned(data, self.CURVES)],
                         [("Layer 0", "the group law", "complete"), ("Layer 1", "Weierstrass equations", "planned")])

    def test_a_rewritten_roadmap_since_moved_to_completed_is_cited_where_the_board_says(self):
        # Its id stays the snapshot's, under TauCetiRoadmap/; its README is now under Completed/, as its row says.
        import build
        blob = "https://github.com/TauCetiProject/TauCetiRoadmap/blob/"
        data, board = self.atlas(), self.board()
        data["roadmaps"][0].update(repositoryPath="TauCetiRoadmap/PDE/README.md", statusSnapshot={"head": "0123abc"})
        board["rows"][0].update(id="Completed/PDE", readme="Completed/PDE/README.md", completed=True)
        from tauceti_progress import matches
        row = matches(data, board)[self.PDE]
        # Before the layers are read again, the snapshot's copy is cited at the snapshot's commit.
        self.assertEqual(build.readme_address(data["roadmaps"][0], row), blob + "0123abc/TauCetiRoadmap/PDE/README.md")
        data, _ = self.refreshed(data, board, {"Completed/PDE": self.PDE_README})
        roadmap = data["roadmaps"][0]
        self.assertEqual((roadmap["id"], roadmap["readme"], len(self.owned(data, self.PDE))), (self.PDE, self.PDE_README, 9))
        self.assertEqual(build.readme_address(roadmap, row), blob + "main/Completed/PDE/README.md")
        # A roadmap still in its folder, and one with no row at all, are cited as before.
        self.assertEqual(build.readme_address(data["roadmaps"][3], matches(data, board)[self.OTHER]), blob + "main/TauCetiRoadmap/Other/README.md")
        self.assertEqual(build.readme_address(data["roadmaps"][3], None), blob + "main/TauCetiRoadmap/Other/README.md")

    def test_a_rewritten_roadmaps_text_is_where_its_readme_is_now(self):
        # The relative links of a README are written against the folder it is in: a layer's text read from the current
        # README has that README's path in the roadmap repository, not the path of the snapshot's copy.
        data, _ = self.refreshed()
        self.assertEqual({s["sourcePath"] for s in self.owned(data, self.PDE)}, {"TauCetiRoadmap/PDE/README.md"})
        self.assertEqual({e["evidence"]["sourcePath"] for e in data["stageEdges"] if e["source"].startswith(self.PDE + "#")}, {"TauCetiRoadmap/PDE/README.md"})
        # Since moved to Completed/: the board's path, as the README is cited (readme_address).
        board = self.board()
        board["rows"][0].update(id="Completed/PDE", readme="Completed/PDE/README.md", completed=True)
        data, _ = self.refreshed(board=board, readmes={"Completed/PDE": self.PDE_README})
        self.assertEqual(data["roadmaps"][0]["sourcePath"], "Completed/PDE/README.md")
        self.assertEqual({s["sourcePath"] for s in self.owned(data, self.PDE)}, {"Completed/PDE/README.md"})
        # Without its current README the layers have no text, and the roadmap keeps the snapshot's README and place.
        data, _ = self.refreshed(readmes={})
        self.assertEqual((data["roadmaps"][0]["readme"], data["roadmaps"][0]["sourcePath"]), ("# Old PDE\n", "content/tau-ceti/PDE/README.md"))
        self.assertEqual({(s["sourcePath"], s["description"]) for s in self.owned(data, self.PDE)}, {("content/tau-ceti/PDE/README.md", "")})
        # A roadmap that was not rewritten is where it was.
        self.assertNotIn("sourcePath", data["roadmaps"][2])

    HF = "tauceti:TauCetiRoadmap/HeegaardFloer"
    HF_README = ("# Roadmap: Heegaard Floer homology\n\n## Layer 1: Morse homology\n\nBuilds on [Morse theory](../MorseTheory/README.md), "
                 "on [curves](../Curves/README.md) and on [the plan](notes/plan.md).\n\n"
                 "## Layer 3: holomorphic disks\n\nNeeds [compactness](../PseudoholomorphicCurveAnalysis/README.md#layer-2-gromov-compactness).\n")

    def floer(self):
        """The atlas with a roadmap of the snapshot, rewritten since, whose current README links to two roadmaps Tau
        Ceti accepted after the snapshot (the finding on HeegaardFloer, 2026-12-08), built as the build builds it."""
        from tauceti_progress import add_new_roadmaps, refresh_roadmaps
        other = "# Roadmap: {}\n\n## Layer 0: basics\n\nBasics.\n"
        data, board = self.atlas(), self.board()
        data["roadmaps"].append({"id": self.HF, "origin": "tauceti", "group": "pde", "title": "Heegaard Floer", "readme": "# Old\n",
                                 "sourcePath": "content/tau-ceti/HeegaardFloer/README.md", "stages": [self.HF + "#hf0"]})
        data["roadmaps"][2]["sourcePath"] = "content/tau-ceti/Curves/README.md"
        data["stages"].append(dict(self.stage(self.HF, "HF0", "HF0. Morse homology"), sourcePath="content/tau-ceti/HeegaardFloer/README.md"))
        data.update(groups=[{"id": "pde", "label": "Analysis of PDE"}], fields=[])
        row = lambda name, layers, text: {"id": "TauCetiRoadmap/" + name, "title": name, "completed": False, "readme": f"TauCetiRoadmap/{name}/README.md",
                                          "readme_sha": self.sha(text), "layer_ids": json.dumps([layer.split(":")[0] for layer in layers]),
                                          "layers": json.dumps(layers), "states": json.dumps(["partial"] * len(layers))}
        readmes = {**self.readmes(), "TauCetiRoadmap/HeegaardFloer": self.HF_README}
        board["rows"].append(row("HeegaardFloer", ["Layer 1: Morse homology", "Layer 3: holomorphic disks"], self.HF_README))
        for name in ("MorseTheory", "PseudoholomorphicCurveAnalysis"):
            readmes["TauCetiRoadmap/" + name] = other.format(name + ", in the analysis of PDE")
            board["rows"].append(row(name, ["Layer 0: basics"], readmes["TauCetiRoadmap/" + name]))
        refresh_roadmaps(data, board, readmes)
        added = add_new_roadmaps(data, board, readmes, placements={}, categories={})
        self.assertEqual(added, ["tauceti:TauCetiRoadmap/MorseTheory", "tauceti:TauCetiRoadmap/PseudoholomorphicCurveAnalysis"])
        return data

    def test_a_rewritten_roadmap_links_to_roadmaps_of_the_atlas_and_to_files_where_they_are(self):
        # Through the page's own reading of a link (src/links.js), which needs Node, as the build does.
        import os
        import shutil
        import subprocess
        node = os.environ.get("ATLAS_NODE") or shutil.which("node") or shutil.which("nodejs")
        if not node:
            self.skipTest("needs Node")
        data = self.floer()
        stages = self.owned(data, self.HF)
        self.assertEqual({s["sourcePath"] for s in stages}, {"TauCetiRoadmap/HeegaardFloer/README.md"})
        import re
        asked = [[link, stage["sourcePath"]] for stage in stages for link in re.findall(r"\]\(([^)\s]+)\)", stage["description"])]
        self.assertEqual(len(asked), 4)
        page = "https://taucetiproject.org/atlas/tauceti/"
        script = ("const vm=require('vm'),fs=require('fs');const box={window:{},URL};vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),box);"
                  "const input=JSON.parse(fs.readFileSync(0,'utf8')),links=box.window.TauLinks.create(input.data);"
                  "console.log(JSON.stringify(input.asked.map(([raw,base])=>{const to=links.resolve(raw,base,input.page);"
                  "return to.roadmap?[to.roadmap.id,to.kind,to.hash]:to.href;})));")
        roadmaps = [{key: roadmap.get(key) for key in ("id", "origin", "sourcePath")} for roadmap in data["roadmaps"]]
        result = subprocess.run([node, "-e", script, str(ROOT / "src" / "links.js")], input=json.dumps({"data": {"roadmaps": roadmaps}, "asked": asked, "page": page}),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        blob = "https://github.com/TauCetiProject/TauCetiRoadmap/blob/main/TauCetiRoadmap/"
        self.assertEqual(json.loads(result.stdout), [
            ["tauceti:TauCetiRoadmap/MorseTheory", "readme", ""],          # added after the snapshot
            [self.CURVES, "readme", ""],                                     # of the snapshot, still read from its mirror
            blob + "HeegaardFloer/notes/plan.md",                            # a file, on GitHub beside the README
            ["tauceti:TauCetiRoadmap/PseudoholomorphicCurveAnalysis", "readme", "#layer-2-gromov-compactness"]])

    def test_a_layer_whose_heading_has_not_changed_keeps_the_id_the_snapshot_gave_it(self):
        # The snapshot named a layer as GitHub anchors its heading, which is not how a new layer is named (slug): ReductiveGroups'
        # `Layer 9: pinned Chevalley–Demazure group schemes over ℤ`. A link to the layer by its id must still open it.
        from tauceti_progress import refresh_roadmaps
        forms = self.FORMS
        kept = [f"{forms}#layer-0-basics-the-specification", f"{forms}#layer-1-pinned-chevalleydemazure-group-schemes-over-ℤ"]
        headings = ["Layer 0: basics", "Layer 1: pinned Chevalley–Demazure group schemes over ℤ", "Layer 2: Tate's theorem", "Layer 9: newforms"]
        readme = "# Roadmap: forms\n\n" + "".join(f"## {heading}\n\nText of {heading.split(':')[0]}.\n\n" for heading in headings)

        def atlas():
            data = self.atlas()
            old = {s["id"]: s for s in data["stages"]}
            old[f"{forms}#layer-0"].update(id=kept[0], title="Layer 0: basics (the specification)")
            old[f"{forms}#layer-1"].update(id=kept[1], title=headings[1])
            # A layer retitled since, and a sub-layer with the heading of a current layer: neither id is kept.
            data["stages"] += [dict(self.stage(forms, "Layer 2", "Layer 2: Tate cohomology"), id=f"{forms}#layer-2-old"),
                               dict(self.stage(forms, "Layer 9", "Layer 9: newforms", kept[0]), id=f"{forms}#sub")]
            data["stagePresentation"][kept[1]] = {"summary": "Of the snapshot's layer"}
            return data
        board = self.board()
        board["rows"][1].update(layer_ids=json.dumps([heading.split(":")[0] for heading in headings]), layers=json.dumps(headings),
                                states=json.dumps(["done", "partial", "untouched", "untouched"]), readme_sha=self.sha(readme))
        data = atlas()
        gone = refresh_roadmaps(data, board, {**self.readmes(), "TauCetiRoadmap/Forms": readme})
        stages = self.owned(data, forms)
        self.assertEqual([s["id"] for s in stages], kept + [f"{forms}#layer-2-tate-s-theorem", f"{forms}#layer-9-newforms"])
        self.assertEqual(data["roadmaps"][1]["stages"], [s["id"] for s in stages])
        # The layers are chained under the ids they have, and each is the current README's section.
        self.assertEqual((stages[1]["requires"], stages[1]["consumers"], stages[1]["description"]), ([kept[0]], [stages[2]["id"]], "Text of Layer 1."))
        self.assertIn({"source": kept[0], "target": kept[1]}, [{k: e[k] for k in ("source", "target")} for e in data["stageEdges"]])
        # Nothing recorded of the old layer stays under the kept id, and tables read later leave it out as before.
        self.assertNotIn(kept[1], data["stagePresentation"])
        self.assertTrue(set(kept) <= gone)
        apply(data, board)
        self.assertEqual([data["progress"]["stages"][s["id"]]["status"] for s in stages], ["complete", "in_progress", "planned", "planned"])
        # Two layers never share an id: when the snapshot's id for one layer is the name a different current layer gets,
        # the roadmap's layers are all named afresh.
        data = atlas()
        next(s for s in data["stages"] if s["id"] == kept[1])["id"] = f"{forms}#layer-9-newforms"
        refresh_roadmaps(data, board, {**self.readmes(), "TauCetiRoadmap/Forms": readme})
        self.assertEqual([s["id"] for s in self.owned(data, forms)],
                         [f"{forms}#layer-0-basics", f"{forms}#layer-1-pinned-chevalley-demazure-group-schemes-over", f"{forms}#layer-2-tate-s-theorem", f"{forms}#layer-9-newforms"])

    def test_nothing_in_the_atlas_refers_to_a_replaced_layer(self):
        from tauceti_progress import tauceti_only
        data = self.atlas()
        # Forms' Layer 0 and Layer 1 keep their headings, and so their ids: what the snapshot recorded of them goes all the same.
        same = {f"{self.FORMS}#layer-0", f"{self.FORMS}#layer-1"}
        data["stagePresentation"][f"{self.FORMS}#layer-1"] = {"summary": "Hecke, as the snapshot's section had it"}
        data["landmarkLabels"][f"{self.FORMS}#layer-0::landmark:1"] = "Of the snapshot's section"
        data, gone = self.refreshed(data)
        self.assertTrue(set(data.pop("old")) | same <= gone)
        from tauceti_progress import STAGE_TABLES
        self.assertEqual({s["id"] for s in data["stages"]} & gone, same)
        self.assertFalse([key for table in STAGE_TABLES for key in data.get(table, {}) if key.split("::landmark:")[0] in same])
        # The ids still in use name current layers; every other replaced id is nowhere.
        gone = gone - same
        # The roadmaps stay linked; the links between their old layers go.
        self.assertEqual(data["edges"], [{"source": self.PDE, "target": self.OTHER}])
        self.assertIsNone(data["roadmapLinks"][0]["targetStageId"])
        self.assertEqual(self.owned(data, self.OTHER)[0]["requires"], [])
        for atlas in (data, tauceti_only(data)):
            found = []

            def walk(value, path):
                if isinstance(value, dict):
                    for key, item in value.items():
                        if str(key).split("::landmark:")[0] in gone:
                            found.append(path + "/" + key)
                        walk(item, path + "/" + str(key))
                elif isinstance(value, list):
                    for item in value:
                        walk(item, path + "[]")
                elif isinstance(value, str) and value.split("::landmark:")[0] in gone:
                    found.append(path)
            walk(atlas, "")
            self.assertEqual(found, [])
        # A refinement of a replaced layer goes too, and so does the roadmap's decomposition.
        self.assertFalse([s for s in data["stages"] if s.get("expansion")])
        self.assertEqual(data["decompositions"], [])

    def test_fetch_keeps_the_readmes_of_rewritten_roadmaps_only(self):
        import tempfile
        from unittest import mock
        import tauceti_progress
        texts = {"TauCetiRoadmap/PDE/README.md": self.PDE_README, "TauCetiRoadmap/Forms/README.md": self.FORMS_README,
                 "TauCetiRoadmap/Curves/README.md": self.CURVES_README.replace("Law.", "More law."), "TauCetiRoadmap/Other/README.md": "# Other, again\n"}
        asked = []

        def urlopen(url, timeout):
            path = url.split("/main/", 1)[1]
            asked.append(path)
            return mock.MagicMock(**{"__enter__.return_value.read.return_value": texts[path].encode("utf-8")})
        board = self.board(self.sha(texts["TauCetiRoadmap/Curves/README.md"]))
        board["rows"][3]["readme_sha"] = self.sha(texts["TauCetiRoadmap/Other/README.md"])
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(tauceti_progress.urllib.request, "urlopen", urlopen):
            snapshot, copy = Path(folder) / "atlas.json", Path(folder) / "readmes.json"
            snapshot.write_text(json.dumps(self.atlas()), encoding="utf-8")
            readmes = tauceti_progress.fetch_readmes(board, snapshot, copy)
            self.assertEqual(json.loads(copy.read_text(encoding="utf-8")), readmes)
        # Every changed README is read; only the rewritten roadmaps' are kept.
        self.assertEqual(sorted(asked), sorted(texts))
        self.assertEqual(sorted(readmes), ["TauCetiRoadmap/Forms", "TauCetiRoadmap/PDE"])


class ReadmeLayers(unittest.TestCase):
    """The layers of a README whose headings Tau Ceti's Progress page cannot read."""

    def test_the_labels_tau_ceti_roadmaps_use(self):
        from tauceti_progress import readme_layers
        cases = [
            ("a full stop after the label", "## Scope and conventions\n\n## A1. Currents and cohomology\n\n## A2. Levels (draft)\n",
             [("A1", "A1. Currents and cohomology"), ("A2", "A2. Levels")]),
            ("a longer prefix and a dash", "### CG1 — Contact distributions\n\n### CG2 — Reeb dynamics\n",
             [("CG1", "CG1 — Contact distributions"), ("CG2", "CG2 — Reeb dynamics")]),
            ("numbers, with sub-numbers beneath", "## Milestones at a glance\n\n## 1. Shared foundations\n\n### 1.1. Walks\n\n## 2. Cuts and separators\n",
             [("1", "1. Shared foundations"), ("2", "2. Cuts and separators")]),
            ("dotted labels with no separator", "## G.1 Compactification objects\n\n## F.0.A1 Decomposition groups\n\n## 0.5 Finite presentation\n",
             [("G.1", "G.1 Compactification objects"), ("F.0.A1", "F.0.A1 Decomposition groups"), ("0.5", "0.5 Finite presentation")]),
            ("a sub-label at the same level stays, in order", "## I1. Involutive functions\n\n## I2.0. Circles\n\n## I2. Liouville–Arnold\n\n### I2.1. Action-angle\n",
             [("I1", "I1. Involutive functions"), ("I2.0", "I2.0. Circles"), ("I2", "I2. Liouville–Arnold")]),
            ("a bare letter among the labels", "## Scope\n\n### K1. Resolution circles\n\n### G. Plane geometry\n\n### K2. Frobenius object\n",
             [("K1", "K1. Resolution circles"), ("G", "G. Plane geometry"), ("K2", "K2. Frobenius object")]),
            ("worded headings, as the board reads them", "## Layer 1: Poisson summation\n\n### A1. detail\n\n## Layer 2: theta series\n",
             [("Layer 1", "Layer 1: Poisson summation"), ("Layer 2", "Layer 2: theta series")]),
            ("a later mention of a layer", "## A1. Constructions\n\n## A2. Calculus\n\n## A1. Constructions, revisited\n",
             [("A1", "A1. Constructions"), ("A2", "A2. Calculus")]),
            ("the sub-headings of a section about the layers", "## Introduction\n\n## The build, in layers\n\n### Gram rigidity\n\n### Orthogonal series\n\n## References\n",
             [("Gram rigidity", "Gram rigidity"), ("Orthogonal series", "Orthogonal series")]),
            ("an umbrella over other roadmaps", "## Scope\n\n## The roadmaps\n\n## How they depend on one another\n", []),
            ("titles that start with a name such as L2 or K3", "## L2 cohomology\n\n## K3 surfaces and H1 classes\n", []),
        ]
        for case, text, layers in cases:
            with self.subTest(case):
                self.assertEqual(readme_layers("# Roadmap\n\nIntro.\n\n" + text), layers)


class ArxivAreas(unittest.TestCase):
    """A Tau Ceti roadmap sits in an area its own arXiv category allows (data/tauceti-arxiv-areas.json)."""
    CATEGORIES = {"math.GR": {"areas": ["grouptheory"], "default": "grouptheory"},
                  "math.NT": {"areas": ["classical", "iwasawa"], "default": "classical"},
                  "math.RT": {"areas": ["representations"], "default": "representations"}}
    TOPICS = {"math.GR": "Group Theory", "math.NT": "Number Theory", "math.RT": "Representation Theory"}

    def atlas(self):
        return {"roadmaps": [{"id": "tauceti:TauCetiRoadmap/GlobalFields", "origin": "tauceti", "group": "classical", "stages": [],
                              "title": "Global fields", "readme": "# Global fields\n"},
                             {"id": "tauceti:TauCetiRoadmap/GrothendieckForms", "origin": "tauceti", "group": "homological", "stages": [],
                              "title": "Grothendieck groups, Cartan maps and Euler forms", "readme": "# Grothendieck groups\n"}],
                "stages": [], "roadmapLinks": [], "progress": {"stages": {}, "roadmaps": {}},
                "groups": [{"id": "classical", "label": "Number fields and class field theory"}, {"id": "iwasawa", "label": "Iwasawa theory and special values"},
                           {"id": "grouptheory", "label": "Group theory"}, {"id": "representations", "label": "Representation theory"},
                           {"id": "homological", "label": "Homological algebra"}],
                "fields": []}

    def row(self, name, arxiv):
        return {"id": "TauCetiRoadmap/" + name, "title": name, "completed": False, "readme": f"TauCetiRoadmap/{name}/README.md",
                "arxiv": arxiv, "topic": self.TOPICS[arxiv], "layer_ids": json.dumps(["Layer 0"]), "layers": json.dumps(["Layer 0: things"]),
                "states": json.dumps(["untouched"])}

    def test_a_new_roadmap_goes_where_its_category_allows_even_against_its_readme(self):
        from tauceti_progress import add_new_roadmaps
        data = self.atlas()
        board = {"exported_at": "2026-10-14T00:00:00Z", "rows": [self.row("RestrictedProducts", "math.GR")]}
        # The README names a number-field roadmap, which used to put it among the number fields.
        readme = "# Roadmap: restricted products of topological groups\n\nUsed by [global fields](../GlobalFields/README.md).\n\n## Layer 0: things\n\nStuff.\n"
        added = add_new_roadmaps(data, board, {"TauCetiRoadmap/RestrictedProducts": readme}, {}, self.CATEGORIES)
        self.assertEqual(added, ["tauceti:TauCetiRoadmap/RestrictedProducts"])
        self.assertEqual(data["roadmaps"][-1]["group"], "grouptheory")
        self.assertEqual(data["roadmapClassification"]["roadmaps"][added[0]]["rationale"], "Placed by its arXiv category, math.GR (Group Theory).")

    def test_the_title_still_chooses_among_the_areas_the_category_allows(self):
        from tauceti_progress import add_new_roadmaps
        data = self.atlas()
        board = {"exported_at": "2026-10-14T00:00:00Z", "rows": [self.row("PadicMeasures", "math.NT")]}
        readme = "# Roadmap: p-adic measures for Iwasawa theory and special values\n\n## Layer 0: things\n\nStuff.\n"
        added = add_new_roadmaps(data, board, {"TauCetiRoadmap/PadicMeasures": readme}, {}, self.CATEGORIES)
        self.assertEqual(data["roadmaps"][-1]["group"], "iwasawa")
        self.assertIn("among the areas its arXiv category (math.NT) allows", data["roadmapClassification"]["roadmaps"][added[0]]["rationale"])

    def test_a_snapshot_roadmap_outside_its_category_moves_and_one_inside_stays(self):
        from tauceti_progress import fit_to_arxiv
        data = self.atlas()
        board = {"rows": [self.row("GrothendieckForms", "math.RT"), self.row("GlobalFields", "math.NT")]}
        self.assertEqual(fit_to_arxiv(data, board, self.CATEGORIES), ["tauceti:TauCetiRoadmap/GrothendieckForms"])
        self.assertEqual({r["id"].split("/")[-1]: r["group"] for r in data["roadmaps"]},
                         {"GlobalFields": "classical", "GrothendieckForms": "representations"})
        record = data["roadmapClassification"]["roadmaps"]["tauceti:TauCetiRoadmap/GrothendieckForms"]
        self.assertEqual(record["basis"], "arxiv")
        self.assertIn("math.RT (Representation Theory)", record["rationale"])


if __name__ == "__main__":
    unittest.main()
