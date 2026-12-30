"""The equivalence checker's own verdicts (validate_equivalence_browser.py), with no browser: its command line, its report
and exit status, run over stand-ins for the pages. A check that cannot do what it was asked must not say that it passed."""
import contextlib
import io
import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import playwright.sync_api  # noqa: F401
except ImportError:  # the checker only needs the name to load
    sys.modules['playwright'] = types.ModuleType('playwright')
    sys.modules['playwright.sync_api'] = types.ModuleType('playwright.sync_api')
    sys.modules['playwright.sync_api'].sync_playwright = None
import validate_equivalence_browser as checker  # noqa: E402


class FakePage:
    """Answers the checker's questions about the renderer; `after` records it falls back to SVG."""

    def __init__(self, drawing, after=None):
        self.drawing, self.after, self.records = drawing, after, 0

    def now(self):
        fallen = self.after is not None and self.records >= self.after
        return ('svg', 'context lost') if fallen else (self.drawing, None)

    def evaluate(self, js, arg=None):
        if js == checker.NEUTRAL:
            drawing, note = self.now()
            self.records += 1
            return {'renderer': drawing, 'rendererNote': note, 'drawn': True, 'stops': [], 'state': {}}
        if js == getattr(checker, 'DRAWING', None):
            return list(self.now())
        return True


class FakeSide:
    pages, starts, throws = {}, [], {}

    def __init__(self, label, args=None, renderer=None):
        self.label, self.renderer, self.errors, self.tape = label, renderer, [], None
        FakeSide.starts.append(label)

    def submit(self, fn):
        box = {'done': threading.Event()}
        try: box['value'] = fn(self)
        except BaseException as e: box['error'] = e
        box['done'].set()
        return box

    def open(self, *_):
        self.page, self.errors = FakeSide.pages[self.label](), list(FakeSide.throws.get(self.label, []))

    def close(self): pass
    def stop(self): pass


class Checker(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = Path(folder.name)
        (self.site / 'atlas').mkdir()
        (self.site / 'atlas' / 'index.html').write_text('<!doctype html>')
        FakeSide.pages, FakeSide.starts, FakeSide.throws = {'base': lambda: FakePage('svg'), 'head': lambda: FakePage('gl')}, [], {}
        for patch in (mock.patch.object(checker, 'Side', FakeSide), mock.patch.object(checker, 'neutral_diff', lambda *a, **k: []),
                      mock.patch.object(checker, 'RENDERERS', None), mock.patch.object(checker, 'SCOPE', None)):
            patch.start()
            self.addCleanup(patch.stop)

    def main(self, *args, steps=3):
        """(exit status, what it said, the JSON report or None)"""
        def seq_overview(run):
            for i in range(steps): run.snap_neutral(f'step {i}', False, False, None)
        report, said = self.site / 'report.json', io.StringIO()
        command = ['checker', '--site', str(self.site), '--report', str(report), *args]
        sequences = [(name, *rest[:-2], 3, seq_overview) if name == 'overview' else (name, *rest) for name, *rest in checker.SEQUENCES]
        with mock.patch.object(sys, 'argv', command), mock.patch.object(checker, 'SEQUENCES', sequences), contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            try: status = checker.main()
            except SystemExit as e: status = e.code
        return status, said.getvalue(), json.loads(report.read_text()) if report.exists() else None

    # ----- the renderer that draws
    def test_a_comparison_of_the_renderers_asked_for_passes(self):
        status, said, report = self.main('--renderers', 'svg,gl', '--svg-refs', 'off', '--only', 'overview')
        self.assertEqual((status, report['status'], report['sequences'][0]['ok']), (0, 0, True), said)

    def test_a_head_page_that_draws_with_svg_is_no_gl_comparison(self):
        for after, steps in ((0, 'from the start'), (1, 'after the first record'), (3, 'after the last')):
            with self.subTest(steps):
                FakeSide.pages['head'] = lambda: FakePage('gl', after)
                status, said, report = self.main('--renderers', 'svg,gl', '--svg-refs', 'off', '--only', 'overview')
                self.assertEqual((status, report['status'], report['sequences'][0]['ok']), (1, 1, False), said)
                self.assertIn('draws with svg, not the gl asked for (context lost)', said)

    def test_a_base_page_that_does_not_draw_with_svg_stops_the_check(self):
        FakeSide.pages['base'] = lambda: FakePage('gl')
        status, said, report = self.main('--renderers', 'svg,gl', '--svg-refs', 'off', '--only', 'overview')
        self.assertEqual((status, report['status']), (3, 3), said)

    # ----- the audit of a sequence played back
    def audit(self, throws):
        """A clean sequence played back, then run live (--svg-refs-check 1) with these page errors."""
        class Tape:
            missed, pos, entries, on_error = None, 0, [], None
            def close(self): pass

        class Replay(FakeSide):
            def __init__(self, tape, renderer='svg'): super().__init__('base', None, renderer)

            def open(self, *_):  # the first run, played back: no errors on either page
                super().open()
                self.errors = []

        def run(sides, *rest):
            FakeSide.throws = {} if isinstance(sides[0], Replay) else throws
            return real(sides, *rest)
        real, browser = checker.run, mock.MagicMock()
        browser.return_value.__enter__.return_value.chromium.executable_path = 'none'
        with mock.patch.object(checker, 'ReplaySide', Replay), mock.patch.object(checker, 'run', run), mock.patch.object(checker, 'sync_playwright', browser), \
                mock.patch.object(checker.svg_tape.Tape, 'load', lambda *a, **k: (Tape(), None)):
            return self.main('--renderers', 'svg,gl', '--svg-refs', 'use', '--svg-refs-check', '1', '--only', 'overview')

    def test_an_audit_that_agrees_passes(self):
        status, said, report = self.audit({})
        self.assertEqual((status, report['sequences'][0]['svg_refs_check']['same']), (0, True), said)
        self.assertEqual(report['svg_refs_audit'], {'asked': 1, 'done': 1, 'played_back': 1})
        self.assertIn('1 of 1 asked for audited', said)

    def test_the_same_page_errors_on_both_live_pages_fail_the_audit_as_they_fail_a_run(self):
        both = {'base': ['Error: x'], 'head': ['Error: x']}
        status, said, report = self.audit(both)
        audit = report['sequences'][0]['svg_refs_check']
        self.assertEqual((status, report['status'], audit['live']['ok'], audit['same']), (3, 3, False, False), said)
        self.assertEqual(audit['live']['page_errors'], both)
        FakeSide.throws = both
        self.assertEqual(self.main('--renderers', 'svg,gl', '--svg-refs', 'off', '--only', 'overview')[0], 3)

    def test_different_page_errors_fail_the_audit(self):
        status, said, report = self.audit({'head': ['Error: x']})
        self.assertEqual((status, report['sequences'][0]['svg_refs_check']['same']), (1, False), said)

    # ----- what may be played back
    def test_both_pages_are_live_unless_a_record_is_asked_for(self):
        with mock.patch.object(checker.svg_tape.Tape, 'load', side_effect=AssertionError('a record was looked for')):
            status, said, report = self.main('--renderers', 'svg,gl', '--only', 'overview')
        self.assertEqual((status, sorted(FakeSide.starts)), (0, ['base', 'head']), said)
        self.assertNotIn('svg_refs', report['sequences'][0])

    def test_a_changed_checker_does_not_use_an_older_record(self):
        keys, key_of = [], checker.svg_tape.key_of
        for source in ('one', 'one', 'another'):
            with mock.patch.object(checker.svg_tape, 'source_hash', lambda *paths: source), \
                    mock.patch.object(checker.svg_tape, 'key_of', lambda parts: keys.append(key_of(parts)) or keys[-1]):
                self.audit({})
        self.assertEqual(keys[0], keys[1])
        self.assertNotEqual(keys[0], keys[2])

    def test_an_audit_with_nothing_played_back_is_refused(self):
        status, said, report = self.main('--renderers', 'svg,gl', '--svg-refs-check', '1', '--only', 'overview')
        self.assertEqual((status, report, FakeSide.starts), (2, None, []), said)

    def test_an_audit_that_finds_no_record_says_that_nothing_was_audited(self):
        browser = mock.MagicMock()
        browser.return_value.__enter__.return_value.chromium.executable_path = 'none'
        with mock.patch.object(checker, 'sync_playwright', browser), mock.patch.object(checker.svg_tape.Tape, 'load', lambda *a, **k: (None, 'no record')):
            status, said, report = self.main('--renderers', 'svg,gl', '--svg-refs', 'use', '--svg-refs-check', '1', '--only', 'overview')
        self.assertEqual((status, report['svg_refs_audit']), (0, {'asked': 1, 'done': 0, 'played_back': 0}), said)
        self.assertIn('0 of 1 asked for audited', said)

    def test_records_are_refused_for_a_pair_that_always_runs_live(self):
        for mode in ('auto', 'record', 'use'):
            with self.subTest(mode=mode):
                status, said, report = self.main('--renderers', 'svg,svg', '--svg-refs', mode, '--only', 'overview')
                self.assertEqual((status, report, FakeSide.starts), (2, None, []), said)

    # ----- the sequences asked for
    def test_a_sequence_outside_the_scope_is_refused_before_a_page_opens(self):
        for scope, only in (('picking', 'disk'), ('picking', 'phone'), ('links', 'disk'), ('picking', 'overview,disk')):
            with self.subTest(scope=scope, only=only):
                status, said, report = self.main('--renderers', 'svg,svg', '--scope', scope, '--only', only)
                self.assertEqual((status, report, FakeSide.starts), (2, None, []), said)
                self.assertIn(f'not in --scope {scope}: {only.split(",")[-1]}', said)


if __name__ == '__main__':
    unittest.main()
