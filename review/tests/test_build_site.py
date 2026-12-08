import gzip
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import build_site  # noqa: E402
import common  # noqa: E402
import fixture_site  # noqa: E402
import site_data  # noqa: E402
import standard  # noqa: E402

from evidence_core import records as rec  # noqa: E402
from evidence_core.dataset import Dataset  # noqa: E402

OUT: Path
RESULT: dict


def setUpModule():
    global OUT, RESULT
    OUT = Path(tempfile.mkdtemp(prefix="site-test-"))
    RESULT = fixture_site.build(OUT / "site")


def tearDownModule():
    shutil.rmtree(OUT, ignore_errors=True)


def data(path: str, root: Path | None = None):
    """A file of the built site's data, parsed. A file of a packed family (build_site.PACKED: `m/`, `u/`, `nodes/`,
    `names/`, `search.json`, `titles.json`) is on disk gzipped, as `<path>.gz`."""
    file = (root or OUT / "site") / "data" / path
    if path.startswith(build_site.PACKED):
        return json.loads(gzip.decompress(file.with_name(file.name + ".gz").read_bytes()))
    return json.loads(file.read_text(encoding="utf-8"))


def node_id(name: str, root: Path | None = None) -> int:
    return next(r[0] for r in data(f"names/{common.fnv_shard(name, 64)}.json", root) if r[1] == name)


def node(name: str, root: Path | None = None) -> list:
    i = node_id(name, root)
    return data(f"nodes/{i // 2048}.json", root)[i % 2048]


def module_of(name: str, root: Path | None = None) -> dict:
    return data(f"m/{node(name, root)[3]}.json", root)


def entry(name: str, root: Path | None = None) -> dict:
    return next(e for e in module_of(name, root)["decls"] if e["name"] == name)


def outside_entry(name: str, root: Path | None = None) -> tuple[dict, list]:
    """A declaration outside the library: its entry in its module's file `u/<module>.json`, and that file's names."""
    f = data(f"u/{node(name, root)[3]}.json", root)
    return next(e for e in f["decls"] if e["name"] == name), f["names"]


def std(name: str, root: Path | None = None) -> dict:
    """The standard review of a declaration: its entry in its shard of `standard/`."""
    return data(f"standard/{common.fnv_shard(name, 256)}.json", root)[name]


class MetaTests(unittest.TestCase):
    def test_the_build(self):
        m = data("meta.json")
        self.assertEqual(m["library"]["commit"], "B")
        self.assertEqual(m["counts"]["declarations"], 21)
        self.assertEqual(m["shards"], {"nodes": 2048, "names": 64, "standard": 256})
        self.assertEqual(m["store"], {"repo": "example/fixture-store", "name": "Fixture", "bulk": 1})
        self.assertEqual([(i["name"], i["commit"]) for i in m["imports"]], [("Test imports", "c0ffee")])
        self.assertEqual(m["areas"], [["Basic", 15, 1], ["Uses", 4, 1], ["Notation", 2, 0]])

    def test_every_node_is_found_by_its_name(self):
        rows = [json.loads(l) for l in (fixture_site.DATASET / "decls.jsonl").read_text().splitlines() if l.strip()]
        for r in rows:
            self.assertEqual(node(r["name"])[0], r["name"])


class NodeTests(unittest.TestCase):
    def test_a_definition(self):
        n = node("Fixture.triple")
        self.assertEqual(n[1:5], ["d", 1 | 16, 1, "A definition that version B leaves alone."])
        self.assertEqual(n[5:7], [1, 1])  # covered, by a person; and counting AI agents

    def test_a_named_result_rests_on_the_library_first(self):
        n = node("Fixture.triple_pos")
        self.assertTrue(n[2] & 2)
        self.assertEqual(n[4], "The positivity of triple")
        self.assertEqual(n[7][0], node_id("Fixture.triple"))

    def test_what_a_proof_uses(self):
        self.assertEqual(node("Fixture.one")[8], [node_id("Fixture.one_pos'")])

    def test_states(self):
        self.assertEqual(node("Fixture.double")[5], 3)        # only an earlier version was reviewed
        self.assertEqual(node("Fixture.double_zero")[5], 3)   # stale underneath, which people-only does not count
        self.assertEqual(node("Fixture.IsDouble")[5], 0)

    def test_how_much_the_map_can_unfold(self):
        # Of what it rests on, how many are the library's (the map unfolds those); and how many rest on it.
        n = node("Fixture.triple_pos")
        self.assertEqual((n[9], n[12]), (len(n[7]), 1))  # Fixture.triple, then Lean's own
        e = entry("Fixture.triple")
        self.assertEqual(node("Fixture.triple")[13], e["nFacts"] + e.get("nBuiltOn", 0) + e.get("nExamples", 0))
        self.assertEqual(node("Fixture.triple_two")[13], 0)

    def test_what_it_states(self):
        self.assertEqual(node("Fixture.triple_pos")[11], "(n : Nat) (h : 0 < n) : 0 < triple n")
        self.assertEqual(node("Fixture.triple")[11], "(n : Nat) : Nat")
        self.assertEqual(node("Fixture.triple_two")[11], "triple 2 = 6")


def rests_on(name: str) -> list[str]:
    """What the map draws above a declaration, in its order: the names of its node's `m`."""
    return [data(f"nodes/{i // 2048}.json")[i % 2048][0] for i in node(name)[7]]


class RestsOnTests(unittest.TestCase):
    """What a declaration rests on, as the map draws it (asked for on 2026-10-26, when the Kronecker symbol's
    map showed `outParam`, `Eq` and `OfNat` before `jacobiSym` and `Nat.factorization`)."""

    def test_leans_plumbing_is_left_out(self):
        # The classes behind notation (`HAdd`) and the logic underneath (`outParam`, `Eq`): Lean's core types stay.
        self.assertEqual(rests_on("Fixture.triple"), ["Nat"])
        self.assertEqual(node("Fixture.triple")[9], 1)  # and the count says so
        self.assertEqual(rests_on("Fixture.triple_pos"), ["Fixture.triple", "Nat"])
        self.assertEqual(rests_on("Fixture.not_isSmall_twelve"), ["Fixture.IsSmall", "Nat"])  # `Not` too
        self.assertEqual(rests_on("Fixture.«term𝟚_»"), ["Nat"])  # and the metaprogramming a notation rests on

    def test_from_outside_the_most_particular_first(self):
        # The library's own first, as before; then the others, the least widely used first.
        ds = Dataset.load(fixture_site.DATASET)
        imp = site_data.Graphs(ds).importance
        own, nat, int_ = (ds.by_name[n].id for n in ("Fixture.triple", "Nat", "Int"))
        lo, hi = sorted((nat, int_), key=lambda x: imp[x])
        self.assertLess(imp[lo], imp[hi])
        self.assertEqual(site_data.rank_rests_on(ds, imp, [hi, own, lo]), [own, lo, hi])


def sig(text: str, *names: str) -> dict:
    """A signature facet row whose refs are `names`, each where it first occurs in `text`."""
    return {"text": text, "refs": [[text.index(n), text.index(n) + len(n), n] for n in names]}


class BriefTests(unittest.TestCase):
    brief = staticmethod(site_data.brief)

    def test_implicit_arguments_and_the_name_go(self):
        self.assertEqual(self.brief("Foo.bar", sig("Foo.bar {R : Type u_1} [CommRing R] ⦃x : R⦄ (h : x ≠ 0) : Foo.baz x = x", "Foo.baz")),
                         "[CommRing R] (h : x ≠ 0) : baz x = x")
        self.assertEqual(self.brief("Foo.bar", sig("Foo.bar.{u} {α : Type u} (a : α) : a = a")), "(a : α) : a = a")

    def test_types_and_universes_go(self):
        self.assertEqual(self.brief("T.r", sig("T.r (R : Type u_1) [CommRing R] [T.IsRegularRing R] : T.IsClosed R", "T.IsRegularRing", "T.IsClosed")),
                         "[CommRing R] [IsRegularRing R] : IsClosed R")
        text = "T.c (C D : Type u₁) (S : Sort*) [CategoryTheory.Category.{v, u} C] (F : C ⥤ D) : F = F"
        at = text.index("CategoryTheory")  # the extractor's reference covers the universes too
        self.assertEqual(self.brief("T.c", {"text": text, "refs": [[at, at + 30, "CategoryTheory.Category"]]}),
                         "[Category C] (F : C ⥤ D) : F = F")
        self.assertEqual(self.brief("T.f", sig("T.f (F : Type u → Type v) : Prop")), "(F : Type u → Type v) : Prop")

    def test_brackets_inside_an_argument(self):
        self.assertEqual(self.brief("Foo.f", sig("Foo.f (g : (ℕ → ℕ) → ℕ) [Fact (0 < {n | n = 1}.ncard)] : Prop")),
                         "(g : (ℕ → ℕ) → ℕ) [Fact (0 < {n | n = 1}.ncard)] : Prop")

    def test_one_line(self):
        self.assertEqual(self.brief("Foo.c", sig("Foo.c (x : ℕ)\n    (y : ℕ) : x + y =\n  y + x")), "(x : ℕ) (y : ℕ) : x + y = y + x")

    def test_too_long(self):
        long = "Foo.d [A " + "a" * 90 + "] (h : " + "b" * 50 + ") : c = c"
        self.assertEqual(self.brief("Foo.d", sig(long)), "… (h : " + "b" * 50 + ") : c = c")
        self.assertEqual(self.brief("Foo.d", sig("Foo.d (h : " + "b" * 150 + ") : c = c")), "… c = c")
        cut = self.brief("Foo.e", sig("Foo.e : " + "x + " * 60 + "x = x"))
        self.assertEqual((len(cut), cut[-1]), (site_data.BRIEF_CAP, "…"))

    def test_without_a_signature(self):
        self.assertEqual(self.brief("Foo.g", None), "")


class DocsSignatureTests(unittest.TestCase):
    """A declaration the docs have is shown as the docs show it (the facet docs-signature), its own
    notation and line breaks included; the others as Lean prints them."""

    #: Its hypothesis named as no other source names it, so that only this row can give what is shown.
    DOCS = "Fixture.triple_pos (n : Nat) (hn : 0 < n) :\n  0 < triple n"
    #: A declaration outside the library, as Mathlib's docs show it (`h` renamed, for the same reason).
    OUTSIDE = "Eq.symm {α : Sort u} {a b : α} (hab : a = b) :\n  b = a"

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="site-docs-"))
        dataset = cls.tmp / "dataset"
        shutil.copytree(fixture_site.DATASET, dataset)
        refs = [[cls.DOCS.index("Nat"), cls.DOCS.index("Nat") + 3, "Nat"], [cls.DOCS.index("<"), cls.DOCS.index("<") + 1, "LT.lt"],
                [cls.DOCS.index("triple n"), cls.DOCS.index("triple n") + 6, "Fixture.triple"]]
        outside = {"decl": "Eq.symm", "text": cls.OUTSIDE, "refs": [[cls.OUTSIDE.index("="), cls.OUTSIDE.index("=") + 1, "Eq"]]}
        pos = {"decl": "Fixture.Pos", "text": "Fixture.Pos :\n  Type", "refs": [],
               "fields": [{"text": "val : Nat", "refs": [[6, 9, "Nat"]]},
                          {"text": "pos : 0 < self.val", "refs": [[8, 9, "LT.lt"]], "doc": "It is `positive`."}]}
        constraint = {"decl": "Lean.Omega.Constraint", "text": "Lean.Omega.Constraint :\n  Type", "refs": [],
                      "fields": [{"text": "lowerBound : Option Int", "refs": [[20, 23, "Int"]], "inherited": True}]}
        (dataset / "facets" / "docs-signature.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in ({"decl": "Fixture.triple_pos", "text": cls.DOCS, "refs": refs},
                                                    outside, pos, constraint)), encoding="utf-8")
        meta = json.loads((dataset / "meta.json").read_text(encoding="utf-8"))
        meta["facets"].append({"name": "docs-signature", "file": "facets/docs-signature.jsonl", "schema": "docs-signature/1"})
        (dataset / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        cls.root = cls.tmp / "site"
        fixture_site.build(cls.root, dataset=dataset)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_page_shows_the_docs_statement(self):
        e, names = entry("Fixture.triple_pos", self.root), module_of("Fixture.triple_pos", self.root)["names"]
        self.assertEqual(e["sig"], self.DOCS)
        linked = {e["sig"][a:b]: names[k] for a, b, k in e["sigRefs"]}
        self.assertEqual(linked["triple"], "Fixture.triple")
        self.assertEqual(linked["<"], "LT")  # a class's field stands for its class, as before

    def test_lists_too(self):
        self.assertEqual(node("Fixture.triple_pos", self.root)[11], "(n : Nat) (hn : 0 < n) : 0 < triple n")

    def test_which_says_where_it_comes_from(self):
        self.assertEqual(entry("Fixture.triple_pos", self.root).get("docs"), 1)
        self.assertNotIn("docs", entry("Fixture.triple", self.root))

    def test_outside_the_library_from_the_docs(self):
        e, names = outside_entry("Eq.symm", self.root)
        self.assertEqual((e["sig"], e["kw"], e.get("docs")), (self.OUTSIDE, "theorem", 1))
        self.assertEqual({e["sig"][a:b]: names[k] for a, b, k in e["sigRefs"]}, {"=": "Eq"})

    def test_outside_the_library_as_lean_prints_it(self):
        # No docs row: Lean's printing at the pin, the version that is reviewed.
        e, _ = outside_entry("Int.add_one_le_of_lt", self.root)
        self.assertEqual(e["sig"], "Int.add_one_le_of_lt {a b : Int} (H : a < b) : a + 1 ≤ b")
        self.assertNotIn("docs", e)

    def test_the_others_as_lean_prints_them(self):
        self.assertEqual(entry("Fixture.triple", self.root)["sig"], "Fixture.triple (n : Nat) : Nat")

    def test_a_structures_fields_as_the_docs_list_them(self):
        e, names = entry("Fixture.Pos", self.root), module_of("Fixture.Pos", self.root)["names"]
        self.assertEqual([f["t"] for f in e["fields"]], ["val : Nat", "pos : 0 < self.val"])
        self.assertEqual((e["fields"][1]["d"], "d" in e["fields"][0], "i" in e["fields"][0]), ("It is `positive`.", False, False))
        self.assertEqual({f["t"][a:b]: names[k] for f in e["fields"] for a, b, k in f["r"]}, {"Nat": "Nat", "<": "LT"})
        self.assertNotIn("rest", e)  # the docs' fields stand for the source's text

    def test_and_outside_the_library(self):
        e, names = outside_entry("Lean.Omega.Constraint", self.root)
        self.assertEqual([(f["t"], f.get("i")) for f in e["fields"]], [("lowerBound : Option Int", 1)])
        self.assertEqual([names[k] for _, _, k in e["fields"][0]["r"]], ["Int"])


class EntryTests(unittest.TestCase):
    def test_the_source(self):
        e = entry("Fixture.triple")
        self.assertEqual((e["kw"], e["line"]), ("def", [15, 16]))
        self.assertNotIn("stmt", e)  # the signature stands for the statement
        self.assertTrue(e["rest"].startswith(":= n + n + n"))  # a definition's value, as the docs' Equations
        pos = entry("Fixture.Pos")  # without the docs' fields, a structure's from its source
        self.assertTrue(pos["rest"].startswith("where\n  val : Nat"))
        self.assertNotIn("fields", pos)

    def test_what_the_docs_show(self):
        # The signature as Lean prints it (section variables included), each name its declaration, from
        # one table of names for the module.
        e, names = entry("Fixture.triple_pos"), module_of("Fixture.triple_pos")["names"]
        self.assertEqual(e["sig"], "Fixture.triple_pos (n : Nat) (h : 0 < n) : 0 < Fixture.triple n")
        linked = {e["sig"][a:b]: names[k] for a, b, k in e["sigRefs"]}
        self.assertEqual(linked["Fixture.triple"], "Fixture.triple")
        self.assertEqual(linked["Nat"], "Nat")
        self.assertEqual(linked["<"], "LT")  # a class's field stands for its class
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("Nat", [names[k] for _, _, k in entry("Fixture.triple")["sigRefs"]])  # shared

    def test_no_proofs(self):
        self.assertNotIn("rest", entry("Fixture.triple_pos"))        # a theorem's proof
        self.assertNotIn("rest", entry("Fixture.instInhabitedPos"))  # an instance's value
        self.assertIn("val : Nat", entry("Fixture.Pos")["rest"])     # a structure's fields stay

    def test_what_rests_on_it(self):
        e = entry("Fixture.triple")
        self.assertEqual(e["nFacts"], 6)
        self.assertIn(node_id("Fixture.triple_pos"), e["facts"])
        self.assertNotIn("usedIn", e)

    def test_statuses_reach_the_page(self):
        status = lambda name: [v["status"] for v in entry(name)["records"] if v["kind"] == "review"]
        self.assertEqual(status("Fixture.double_zero"), ["stale-underneath"])
        # the person's yes, and an AI agent's standard review: both made for version A
        self.assertEqual(status("Fixture.double"), ["stale", "stale"])
        renamed = [v for v in entry("Fixture.triple_three'")["records"] if v["kind"] == "review"][0]
        self.assertEqual((renamed["status"], renamed["renamedFrom"]), ("renamed", "Fixture.triple_three"))
        problem = [v for v in entry("Fixture.one")["records"] if v["kind"] == "review"][0]
        # Closed as invalid, then said to behave as intended, with why: the latest status is where it stands.
        self.assertEqual((problem["verdict"], problem["state"]), ("problem", "intended"))

    def test_tests_pass(self):
        self.assertEqual([(t["test"], t["result"]) for t in entry("Fixture.triple")["tests"]],
                         [("Fixture.triple_two", "passes")])


class PageFilesTests(unittest.TestCase):
    def test_named(self):
        rows = {r["decl"]: r for r in data("named.json")}
        self.assertEqual(sorted(rows), ["Fixture.IsDouble", "Fixture.triple_pos"])
        r = rows["Fixture.triple_pos"]
        self.assertEqual((r["name"], r["what"], r["prs"], r["area"]), ("The positivity of triple", "result", [5], "Basic"))
        self.assertEqual(r["post"], "https://zulip.example.org/#narrow/channel/610393-Tau-Ceti/topic/new.20results/near/101")
        self.assertEqual(r["cov"], [2, 2, 2, 0])

    def test_search(self):
        names, titles = data("search.json"), data("titles.json")
        self.assertEqual(len(names), 21)
        self.assertEqual(len(titles), 21)
        i = [n[0] for n in names].index("Fixture.triple")
        self.assertEqual((names[i][1], titles[i]), ("d", "A definition that version B leaves alone."))

    def test_upstream(self):
        up = data("upstream.json")
        self.assertEqual(list(up), ["Int"])
        self.assertEqual(up["Int"]["records"][0]["source"], {"repo": "example/imports", "name": "Test imports"})

    def test_activity(self):
        act = data("activity.json")
        self.assertEqual([v["decl"] for v in act["problems"]], ["Fixture.triple_comm"])
        self.assertEqual([v["decl"] for v in act["questions"]], ["Fixture.triple"])  # what could be better
        self.assertEqual([v["decl"] for v in act["challenges"]], ["Fixture.double"])
        # The noes answered, the latest answer first, each with why: fixed, intended or not a problem.
        self.assertEqual([v["decl"] for v in act["answered"]], ["Fixture.one"])
        self.assertEqual([(s["state"], s["text"]) for s in act["answered"][0]["statuses"]],
                         [("invalid", ""), ("intended", fixture_site.INTENDED)])
        self.assertIn("Claude Code (claude-opus-5-5) via example", [r["label"] for r in act["reviewers"]])

    def test_reviewed(self):
        # Every declaration answered for, the latest answer first, its answers as [people, AI agents]: the
        # yeses of this version, the noes still open, and those that no longer stand.
        rows = {r["name"]: r for r in data("reviewed.json")}
        # Voyager's approval of 10-27 is the latest answer.
        self.assertEqual(data("reviewed.json")[0]["name"], "Fixture.triple")
        self.assertEqual((rows["Fixture.triple_comm"]["yes"], rows["Fixture.triple_comm"]["no"]), ([1, 0], [1, 0]))
        # A person, and three AI agents: the one who wrote the standard review, the one who edited it, and the one who
        # approved the edit. AGENT's yes from before its edit, which the edit superseded, is not a fourth.
        self.assertEqual(rows["Fixture.triple"]["yes"], [1, 3])
        # A yes of an earlier version, and an AI agent's standard review of one.
        self.assertEqual(rows["Fixture.double"]["earlier"], [1, 1])
        self.assertEqual((rows["Fixture.one"]["no"], rows["Fixture.one"]["earlier"]), ([0, 0], [1, 0]))  # a no resolved
        self.assertEqual(rows["Fixture.triple"]["id"], node_id("Fixture.triple"))
        # The AI agents' answers by model, [yeses, noes, earlier]: the yes withdrawn under its model's family name is
        # not one. A declaration only people answered for has none.
        self.assertEqual(rows["Fixture.triple"]["models"],
                         {"claude-opus-5-5": [1, 0, 0], "GPT-6 Astra": [1, 0, 0], "claude-fable-5-1": [1, 0, 0]})
        # The migration's review is held for the owner, a comment: no yes of its model's.
        self.assertEqual((rows["Fixture.triple_pos"]["yes"], rows["Fixture.triple_pos"]["models"]), ([1, 1], {"GPT-6 Astra": [1, 0, 0]}))
        self.assertNotIn("models", rows["Fixture.triple_two"])
        # The roadmap a declaration of the library belongs to, the dataset's facet `roadmap`, where it has one.
        self.assertEqual([rows[n].get("roadmap") for n in ("Fixture.triple", "Fixture.double", "Fixture.one")],
                         ["Arithmetic", "Doubling", None])
        # Outside the library, a package the settings name (Mathlib on the site; Init.Data here), its package said.
        self.assertEqual((rows["Int"]["yes"], rows["Int"]["from"]), ([1, 1], "Init"))
        self.assertNotIn("from", rows["Fixture.triple"])
        m = data("meta.json")
        # The AI agents' yeses: Fixture.triple's three, ASTRA's on Fixture.triple_pos, and the one on Int.
        self.assertEqual((m["counts"]["reviewed"], m["counts"]["accepts"]), (len(rows), {"people": 6, "ai": 5}))
        self.assertEqual(m["review"], {"outside": ["Init.Data"]})

    def test_signing_in_only_where_the_settings_say(self):
        self.assertEqual(data("meta.json")["signin"],
                         {"client_id": "Iv23fixture", "exchange": "https://signin.example.org/token"})
        root = OUT / "no-signin"
        fixture_site.build(root, settings={k: v for k, v in fixture_site.SETTINGS.items() if k != "signin"})
        self.assertNotIn("signin", data("meta.json", root))

    def test_reviewed_outside_only_where_the_settings_say(self):
        root = OUT / "inside-only"
        fixture_site.build(root, settings={**fixture_site.SETTINGS, "review_outside": []})
        self.assertNotIn("Int", {r["name"] for r in data("reviewed.json", root)})
        # Nor has it a standard review; the library's own declarations keep theirs.
        self.assertNotIn("Int", data(f"standard/{common.fnv_shard('Int', 256)}.json", root))
        self.assertIn("Fixture.triple", data(f"standard/{common.fnv_shard('Fixture.triple', 256)}.json", root))

    def test_a_cap_keeps_the_totals(self):
        root = OUT / "capped"
        fixture_site.build(root, cap=2)
        e = entry("Fixture.triple", root)
        self.assertEqual((len(e["facts"]), e["nFacts"]), (2, 6))

    def test_the_budget(self):
        with self.assertRaises(build_site.SiteTooLarge):
            fixture_site.build(OUT / "over", budget_mb=0)


class StandardReviewTests(unittest.TestCase):
    """A declaration's standard review is one text with the AI agents that approved it (`standard/<k>.json`); the
    history of how it came to be stays in the store."""

    def test_the_fixtures_texts_pass_the_check(self):
        texts = (fixture_site.TRIPLE_V1, fixture_site.TRIPLE_V2, fixture_site.DOUBLE_V1, fixture_site.TRIPLE_POS_V1,
                 fixture_site.INT_V1)
        self.assertEqual([standard.check(t) for t in texts], [[]] * len(texts))
        edit = standard.check(fixture_site.TRIPLE_V2, parent=fixture_site.TRIPLE_V1, note="Adds a reference.")
        self.assertEqual(edit, [])
        self.assertIn('<img src=x onerror="window.pwned=1">', fixture_site.TRIPLE_V2)

    def test_the_current_text_and_its_approvers(self):
        s = std("Fixture.triple")
        self.assertEqual(s["version"], standard.version_of(fixture_site.TRIPLE_V2))
        self.assertEqual(s["text"], fixture_site.TRIPLE_V2)
        self.assertEqual([a["by"]["agent"]["model"] for a in s["approvers"]], ["claude-fable-5-1", "claude-opus-5-5"])
        self.assertEqual((s["earlier"], s["current"], s["approving"]), (1, True, True))
        self.assertEqual(s["approvers"][0]["checked"]["choice"], "na")

    def test_who_wrote_it_when_and_where(self):
        s = std("Fixture.triple")
        self.assertEqual((s["by"]["kind"], s["by"]["agent"]["model"], s["at"]),
                         ("agent", "claude-opus-5-5", "2026-10-26T10:00:00Z"))
        self.assertEqual([a["at"] for a in s["approvers"]], ["2026-10-27T10:00:00Z", "2026-10-26T10:00:00Z"])
        self.assertEqual(s["approvers"][0]["by"]["agent"]["tool"], "Voyager")
        # A record of a line of the bulk issue links to its comment: the line is left off.
        for record in (s, *s["approvers"]):
            self.assertRegex(record["url"], r"^https://github\.com/example/fixture-store/issues/1#issuecomment-\d+$")
        # The page reads these keys, and the shard holds no others.
        self.assertEqual(set(s), {"text", "version", "at", "by", "approving", "url", "current", "approvers", "earlier",
                                  "earlierApprovals"})
        self.assertEqual(set(s["approvers"][0]), {"by", "at", "checked", "url"})
        self.assertEqual(set(s["earlierApprovals"][0]), {"by", "at", "checked", "url", "version"})

    def test_the_ai_agents_that_approved_another_text_or_on_an_earlier_version(self):
        # ASTRA wrote the first text of `triple`, which AGENT's edit replaced: who, when, where, what it checked, and
        # the version it approved, so that the page can list it among the reviews.
        s = std("Fixture.triple")
        (a,) = s["earlierApprovals"]
        self.assertEqual((a["by"]["agent"], a["at"], a["version"]),
                         ({"tool": "Codex", "model": "GPT-6 Astra"}, "2026-10-25T10:00:00Z", standard.version_of(fixture_site.TRIPLE_V1)))
        self.assertEqual(a["url"], "https://github.com/example/fixture-store/issues/1#issuecomment-4101")
        self.assertEqual(a["checked"], fixture_site.CELLS)
        # The writer of `double`'s text approved it for version A of the declaration: this version, on an earlier one.
        s = std("Fixture.double")
        (a,) = s["earlierApprovals"]
        self.assertEqual((a["by"]["agent"]["model"], a["at"], a["version"]), ("claude-opus-5-5", "2026-10-24T09:00:00Z", s["version"]))
        # ASTRA's yes of `triple_pos` is of the earlier form: it approved no text, and is among the page's records already.
        # With none, the shard has no such key: it stays small.
        for name in ("Fixture.triple_pos", "Int"):
            self.assertNotIn("earlierApprovals", std(name), name)
        self.assertEqual(std("Fixture.triple_pos")["earlier"], 1)

    def test_out_of_date_and_held(self):
        # Written for version A of `double`, which has changed: nothing that applies approves it.
        s = std("Fixture.double")
        self.assertEqual((s["text"], s["current"], s["approving"], s["approvers"], s["earlier"]),
                         (fixture_site.DOUBLE_V1, False, True, [], 1))
        # The migration's review of `triple_pos` is held for the owner: it approves nothing, and ASTRA's yes, in the
        # earlier form of review, stays an earlier approval.
        s = std("Fixture.triple_pos")
        self.assertEqual((s["text"], s["current"], s["approving"], s["approvers"], s["earlier"]),
                         (fixture_site.TRIPLE_POS_V1, True, False, [], 1))
        self.assertEqual(s["by"]["agent"]["tool"], "Tau Ceti review migration")

    def test_outside_the_library_too(self):
        s = std("Int")
        self.assertEqual((s["text"], s["current"], s["approving"], s["earlier"]), (fixture_site.INT_V1, True, True, 0))
        self.assertEqual([a["by"]["agent"]["model"] for a in s["approvers"]], ["claude-opus-5-5"])

    def test_every_shard_is_written(self):
        files = sorted(p.name for p in (OUT / "site" / "data" / "standard").iterdir())
        self.assertEqual(files, sorted(f"{k}.json" for k in range(256)))
        self.assertEqual(data("meta.json")["shards"]["standard"], 256)
        # Each name is in the shard of its hash, and only those with a version are in any.
        held = {name: k for k in range(256) for name in data(f"standard/{k}.json")}
        names = ("Fixture.triple", "Fixture.double", "Fixture.triple_pos", "Int")
        self.assertEqual(held, {n: common.fnv_shard(n, 256) for n in names})

    def test_history_stays_off_the_page(self):
        # A record of the standard review is one line wherever records are listed: what it did, and no text.
        for views in (entry("Fixture.triple")["records"], data("activity.json")["recent"]):
            mine = [v for v in views if v["decl"] == "Fixture.triple"]
            self.assertEqual(sorted((v["std"], v["text"]) for v in mine if "std" in v),
                             [("approved", ""), ("edited", ""), ("wrote", "")])
            # The others keep their words.
            self.assertIn("Compared with its definition, `n + n + n`.", [v["text"] for v in mine if "std" not in v])
        # A held version is a comment; one outside the library is in upstream.json.
        held = entry("Fixture.triple_pos")["records"]
        self.assertEqual([(v["kind"], v["std"], v["text"]) for v in held if "std" in v], [("comment", "wrote", "")])
        outside = data("upstream.json")["Int"]["records"]
        self.assertEqual([(v["std"], v["text"]) for v in outside if "std" in v], [("wrote", "")])
        recent = [v for v in data("activity.json")["recent"] if v["decl"] == "Int"]
        self.assertEqual([(v["std"], v["text"]) for v in recent if "std" in v], [("wrote", "")])
        # And of all the site's data, the shards alone hold the text of a review.
        data_dir = OUT / "site" / "data"
        holding = {p.relative_to(data_dir).parent.name for p in data_dir.rglob("*.json")
                   if standard.HEADINGS[0] in p.read_text(encoding="utf-8")}
        self.assertEqual(holding, {"standard"})


#: A version of the standard review of `triple_comm` held for the owner (it has an open no).
HELD_UNDER_A_NO = """## What it says
`Fixture.triple_comm` says `triple b = b + b + b`.

## References and tests
- Fixture documentation, §3.

## Lean subtleties
None."""


class StandardEdgeTests(unittest.TestCase):
    """What the fixture's own records do not hold, read from a build with more records: a held version made for
    version A of `double`, AGENT's withdrawal of its edit of `triple`, a version held under the open no on `triple_comm`,
    and a person's reply to the open suggestion on `triple`."""

    @classmethod
    def setUpClass(cls):
        yes = fixture_site.vector("Fixture.double")
        cls.held = {"schema": rec.SCHEMA, "kind": "comment", "subject": yes["subject"], "by": fixture_site.MIGRATION,
                    "text": fixture_site.DOUBLE_V1.replace("twice", "two times"), "standard": {"spec": standard.SPEC},
                    "links": {"replies_to": yes["id"]}, "at": "2026-10-29T09:00:00Z", "origin": fixture_site.bulk(4108)}
        extra = fixture_site.extra_records(Dataset.load(fixture_site.DATASET))
        edit = next(r for r in extra if r.get("text") == fixture_site.TRIPLE_V2)
        undo = {"schema": rec.SCHEMA, "kind": "status", "target": rec.with_id(edit)["id"], "state": "withdrawn",
                "by": fixture_site.AGENT, "text": "The edit was meant for another declaration.",
                "at": "2026-10-28T09:00:00Z", "origin": fixture_site.bulk(4107)}
        no = rec.with_id(next(r for r in extra if r["kind"] == "review" and r.get("verdict") == "problem"))
        suggestion = rec.with_id(next(r for r in extra if r["kind"] == "review" and r.get("verdict") == "question"))
        cls.hung = {"schema": rec.SCHEMA, "kind": "comment", "subject": no["subject"], "by": fixture_site.MIGRATION,
                    "text": HELD_UNDER_A_NO, "standard": {"spec": standard.SPEC}, "links": {"replies_to": no["id"]},
                    "at": "2026-10-29T10:00:00Z", "origin": fixture_site.bulk(4109)}
        cls.reply = {"schema": rec.SCHEMA, "kind": "comment", "subject": suggestion["subject"], "by": fixture_site.SOMEONE,
                     "text": "Good idea: any semiring will do.", "links": {"replies_to": suggestion["id"]},
                     "at": "2026-10-29T11:00:00Z", "origin": {"kind": "issue", "ref": "example/fixture-store#18"}}
        cls.root = OUT / "standard-edges"
        fixture_site.build(cls.root, more=[cls.held, undo, cls.hung, cls.reply])

    def test_a_held_version_is_as_current_as_its_own_subject(self):
        # evidence-core calls every comment current, but this one was made for version A of `double`.
        s = std("Fixture.double", self.root)
        self.assertEqual(s["text"], self.held["text"])
        self.assertEqual((s["current"], s["approving"], s["approvers"], s["earlier"]), (False, False, [], 1))

    def test_a_version_held_under_a_no_is_no_reply_to_it(self):
        # A comment must reply to a record, and this one hangs from the open no on `triple_comm`: it answers nothing, so
        # the no is not taken for answered.
        records = entry("Fixture.triple_comm", self.root)["records"]
        no = next(v for v in records if v["kind"] == "review" and v["verdict"] == "problem")
        held = next(v for v in records if v["kind"] == "comment")
        self.assertEqual((held["std"], held["repliesTo"]), ("wrote", no["id"]))  # it is a record of the page, hanging there
        self.assertEqual((no["replies"], no["statuses"], no["state"]), ([], [], "open"))
        # Activity lists the no open and unanswered, and the version as one line of its own.
        act = data("activity.json", self.root)
        self.assertEqual([(v["decl"], v["state"], v["replies"]) for v in act["problems"]],
                         [("Fixture.triple_comm", "open", [])])
        self.assertEqual([v["std"] for v in act["recent"] if v["id"] == held["id"]], ["wrote"])

    def test_a_reply_that_is_one_is_kept(self):
        records = entry("Fixture.triple", self.root)["records"]
        suggestion = next(v for v in records if v["kind"] == "review" and v["verdict"] == "question")
        reply = next(v for v in records if v["kind"] == "comment" and "std" not in v)
        self.assertEqual(suggestion["replies"], [reply["id"]])
        self.assertEqual(reply["text"], self.reply["text"])

    def test_an_edit_withdrawn_is_undone_and_what_it_superseded_stays_out(self):
        s = std("Fixture.triple", self.root)
        self.assertEqual(s["version"], standard.version_of(fixture_site.TRIPLE_V1))
        self.assertEqual([a["by"]["agent"]["model"] for a in s["approvers"]], ["GPT-6 Astra"])
        # Voyager approved the edit, a text no longer current. AGENT's yes before the edit, which the edit superseded,
        # does not come back when the edit is withdrawn.
        self.assertEqual((s["earlier"], s["approving"], s["current"]), (1, True, True))
        self.assertEqual([(a["by"]["agent"]["tool"], a["version"]) for a in s["earlierApprovals"]],
                         [("Voyager", standard.version_of(fixture_site.TRIPLE_V2))])


if __name__ == "__main__":
    unittest.main()
