"""scripts/library_counts.py counts each day once, and gives what counting everything again would."""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import library_counts as lc  # noqa: E402


FIRST = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=8)


class LibraryCounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.out = Path(tmp.name) / "repo", Path(tmp.name) / "counts.json"
        (self.repo / "TauCeti").mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.commit(0, "theorem a : True := trivial\ndef b := 1\n")
        self.commit(2, "theorem a : True := trivial\n@[simp] lemma c : True := trivial\ninstance : X := y\n")

    def git(self, *args, day=0):
        date = f"{FIRST + dt.timedelta(days=day)}T12:00:00Z"
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                       env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})

    def commit(self, day, text):
        (self.repo / "TauCeti" / "A.lean").write_text(text)
        self.git("add", ".")
        self.git("commit", "-q", "-m", f"day {day}", day=day)

    def run_main(self):
        """The output, and how many commits were counted."""
        with (mock.patch("sys.argv", ["library_counts.py", "--tauceti-repo", str(self.repo), "--out", str(self.out)]),
              mock.patch.object(lc, "count", side_effect=lc.count) as count, mock.patch("builtins.print")):
            lc.main()
        out = json.loads(self.out.read_text())
        out.pop("generated_at")
        return out, count.call_count

    def test_a_day_is_counted_once(self):
        first, counted = self.run_main()
        self.assertEqual(counted, 2)
        self.assertEqual(first["theorems"][:3], [1, 1, 2])
        self.assertEqual(first["definitions"][:3], [1, 1, 0])
        self.assertEqual(first["instances"][:3], [0, 0, 1])
        self.assertEqual(self.run_main(), (first, 0))
        self.commit(4, "theorem a : True := trivial\n")
        later, counted = self.run_main()
        self.assertEqual((counted, later["theorems"][:5]), (1, [1, 1, 2, 2, 1]))
        self.out.unlink()
        self.assertEqual(self.run_main(), (later, 3))

    def test_counts_that_cannot_be_kept_are_made_again(self):
        first, _ = self.run_main()
        for name, text in [("another rule", json.dumps({**first, "rule": "older"})),
                           ("from before commits were kept", json.dumps({k: v for k, v in first.items() if k not in ("rule", "commits")})),
                           ("not JSON", "{")]:
            with self.subTest(name):
                self.out.write_text(text)
                self.assertEqual(self.run_main(), (first, 2))


if __name__ == "__main__":
    unittest.main()
