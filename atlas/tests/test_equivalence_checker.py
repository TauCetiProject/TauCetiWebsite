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

REAL_SIDE, REAL_DIFF, svg_tape = checker.Side, checker.neutral_diff, checker.svg_tape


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
    def audit(self, throws=None, *args, missed=None, load=None, live_steps=3):
        """A clean sequence played back, then run live (--svg-refs-check 1) with these page errors. missed: why the record
        does not answer; load: called with what the record is asked for; live_steps: how many steps the live run takes."""
        throws = throws or {}

        class Tape:
            pos, entries, on_error = 0, [], None
            def __init__(self): self.missed = missed
            def close(self): pass

        class Replay(FakeSide):
            def __init__(self, tape, renderer='svg'): super().__init__('base', None, renderer)

            def open(self, *_):  # the first run, played back: no errors on either page
                super().open()
                self.errors = []

        def run(sides, *rest):
            FakeSide.throws = {} if isinstance(sides[0], Replay) else throws
            result = real(sides, *rest)
            return result if isinstance(sides[0], Replay) else (min(result[0], live_steps), *result[1:])
        real, browser = checker.run, mock.MagicMock()
        browser.return_value.__enter__.return_value.chromium.executable_path = 'none'
        with mock.patch.object(checker, 'ReplaySide', Replay), mock.patch.object(checker, 'run', run), mock.patch.object(checker, 'sync_playwright', browser), \
                mock.patch.object(checker.svg_tape.Tape, 'load', lambda *a, **k: (load and load(*a, **k), (Tape(), None))[1]):
            return self.main('--renderers', 'svg,gl', '--svg-refs', 'use', '--svg-refs-check', '1', '--only', 'overview', *args)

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

    def test_a_record_is_kept_apart_by_scope_and_page_and_checked_against_the_site(self):
        asked = []
        load = lambda where, **options: asked.append((where, options['resolve']('atlas/data.json')))
        self.audit(load=load)
        self.audit(None, '--scope', 'links', load=load)
        (self.site / 'atlas' / 'index.html').write_text('<!doctype html><p>')
        checker.svg_tape._HASHES.clear()
        self.audit(load=load)
        self.assertEqual(len({where for where, _ in asked}), 3, asked)
        self.assertEqual({file for _, file in asked}, {self.site / 'atlas' / 'data.json'})

    def test_a_record_that_does_not_answer_is_no_result(self):
        status, said, report = self.audit(missed='another call')
        self.assertEqual((status, report['sequences'][0]['svg_refs'], report['svg_refs_audit']['done']), (0, 'live', 0), said)
        self.assertEqual(self.audit({'head': ['Error: x']}, missed='another call')[0], 1)

    def test_an_audit_that_takes_too_few_steps_stops_the_check(self):
        status, said, report = self.audit(live_steps=2)
        self.assertEqual((status, report['sequences'][0]['svg_refs_check']['same']), (3, False), said)

    def test_names_placed_again_at_over_a_tenth_of_the_steps_fail_the_run(self):
        for again, expected in ((2, 0), (3, 1)):
            def snap(run, *_, again=again): run.count += 1; run.reseeded = again
            with self.subTest(again=again), mock.patch.object(checker.Run, 'snap_neutral', snap):
                status, said, _ = self.main('--renderers', 'svg,gl', '--scope', 'links', '--only', 'overview', steps=20)
                self.assertEqual(status, expected, said)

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

    def test_options_that_would_do_nothing_are_refused(self):
        for args in (('svg,svg', '--gpu'), ('svg,svg', '--gpu', '--chrome', '/none'), ('svg,gl', '--svg-refs', 'use', '--svg-refs-check', '-1')):
            with self.subTest(args=args):
                status, said, report = self.main('--renderers', *args, '--only', 'overview')
                self.assertEqual((status, report, FakeSide.starts), (2, None, []), said)

    # ----- the browsers started and the pages opened
    def launched(self, *args):
        """A run over the real Side and a stand-in for Playwright: {renderer: (launch's options, the address opened)}."""
        seen = {}

        class Page(FakePage):
            def __init__(self, options): super().__init__(None); self.options = options
            def on(self, *_): pass
            def wait_for_function(self, *_, **__): pass

            def goto(self, url):
                self.drawing = url.rpartition('#renderer=')[2]
                seen[self.drawing] = (self.options, url)

        def launch(**options):
            browser = mock.MagicMock()
            browser.new_context.return_value.new_page = lambda: Page(options)
            return browser
        playwright = mock.MagicMock()
        playwright.return_value.__enter__.return_value.chromium.launch = launch
        with mock.patch.object(checker, 'Side', REAL_SIDE), mock.patch.object(checker, 'sync_playwright', playwright), mock.patch.object(checker, 'CHROME', None):
            status, said, _ = self.main('--renderers', *args, '--only', 'overview')
        self.assertEqual(status, 0, said)
        return seen

    def test_each_page_gets_its_renderer_and_its_browser(self):
        for args, flags, chrome in (((), checker.GL_SOFTWARE, None), (('--gpu',), checker.GL_GPU, None), (('--gpu', '--chrome', '/a/chrome'), checker.GL_GPU, '/a/chrome')):
            with self.subTest(args=args):
                seen = self.launched('svg,gl', *args)
                self.assertEqual(set(seen), {'svg', 'gl'})
                self.assertTrue(all(url.endswith('/atlas/#renderer=' + renderer) for renderer, (_, url) in seen.items()), seen)
                self.assertEqual(seen['svg'][0], {'args': checker.LAUNCH_ARGS})
                self.assertEqual(seen['gl'][0], {'args': checker.LAUNCH_ARGS + flags, **({'executable_path': chrome} if chrome else {})})
        self.assertEqual(set(self.launched('svg,svg')), {'svg'})


def record():
    """A step's record as NEUTRAL gives it, one roadmap named and in reach."""
    box = {'id': 'constellation:a', 'nodeId': 'a', 'kind': 'constellation', 'lines': ['Name'], 'x': 10, 'y': 20, 'w': 60, 'h': 17}
    return {'state': {'hoveredId': None, 'selectedId': 'a', 'transform': [1, 2, 3], 'size': [800, 600], 'disk': None, 'focus': {'id': None}, 'app': {}},
            'query': {'selectedId': 'a', 'transform': {'x': 1, 'y': 2, 'k': 3}, 'visible': {'stars': 4, 'labels': 1}, 'labelVisible': [True, False], 'headingVisible': [True, True],
                      'labelBoxes': [box]},
            'stops': [['a', 'constellation', 'Name']], 'joinOrder': False, 'reach': [['40,30', 'a', 'name'], ['80,90', 'a', 'mark'], ['99,99', None, None]],
            'pointer': {'coarse': False, 'cursor': 'pointer', 'pick': ['a', 'mark'], 'tooltip': 'Name', 'shown': None}, 'tooltips': {'a': 'Name'}, 'drawn': True, 'box': [0, 0], 'fit': 1,
            'linkCardLive': {'links': [{'id': 'star:0'}], 'card': None, 'live': [], 'nova': []}, 'renderer': 'svg', 'rendererNote': None}


def changed(path, value):
    r = record()
    at = r
    for k in path[:-1]: at = at[k]
    at[path[-1]] = value
    return r


class LinksScope(unittest.TestCase):
    def setUp(self):
        for name, value in (('RENDERERS', ('svg', 'gl')), ('SCOPE', 'links')):
            patch = mock.patch.object(checker, name, value)
            patch.start()
            self.addCleanup(patch.stop)


class Comparison(LinksScope):
    """What the comparison of two records finds (neutral_diff and the rules that excuse)."""

    def test_equal_records_are_equal(self):
        self.assertEqual(REAL_DIFF(record(), record()), [])

    def test_every_part_of_a_record_is_compared(self):
        for path, value in ((('state', 'selectedId'), 'b'), (('state', 'transform'), [1, 2, 3.1]), (('query', 'visible'), {'stars': 5, 'labels': 1}), (('query', 'labelVisible'), [True, True]),
                            (('query', 'labelBoxes', 0, 'w'), 61.2), (('query', 'labelBoxes', 0, 'y'), 20.1), (('query', 'labelBoxes', 0, 'lines'), ['Other']), (('query', 'labelBoxes'), []),
                            (('stops',), []), (('reach', 1), ['80,90', None, None]), (('reach',), []), (('pointer', 'pick'), None), (('pointer', 'cursor'), 'auto'), (('pointer',), None),
                            (('tooltips', 'a'), 'Other'), (('linkCardLive', 'links'), []), (('linkCardLive', 'card'), {'linkId': 'star:0'})):
            with self.subTest(path=path, value=value):
                self.assertNotEqual(REAL_DIFF(record(), changed(path, value)), [])

    def test_a_name_box_may_be_off_by_the_width_tolerance(self):
        self.assertEqual(REAL_DIFF(record(), changed(('query', 'labelBoxes', 0, 'w'), 61)), [])

    def test_links_reported_by_one_page_only_are_a_difference(self):
        for one, other in ((record(), changed(('linkCardLive',), None)), (changed(('linkCardLive',), None), record())):
            self.assertIn('page only', ' '.join(REAL_DIFF(one, other)))
        self.assertEqual(REAL_DIFF(changed(('linkCardLive',), None), changed(('linkCardLive',), None)), [])

    def test_flags_excused_in_one_run_are_not_excused_in_the_next(self):
        a, b = record(), changed(('query', 'labelVisible'), [True, True])
        released, later = checker.flags_back('labelVisible'), checker.flags_back('labelVisible', carried=True)
        side = FakeSide('base'), FakeSide('head')
        FakeSide.pages, FakeSide.throws = {'base': lambda: FakePage('svg'), 'head': lambda: FakePage('gl')}, {}
        before, after = [], []

        def drag(r): before.append(later(a, b)); released(a, b); after.append(later(a, b))
        for _ in range(2): checker.run(side, ['', ''], '/', None, False, False, drag)
        self.assertEqual(before, [None, None])
        self.assertTrue(all(after))


class NamePage:
    """A page that places its one name by the width it holds for it: at a spot of 80 px beside, else elsewhere."""

    def __init__(self, own, drawing): self.own, self.width, self.drawing, self.asked = own, own, drawing, []

    def evaluate(self, js, arg=None):
        self.asked.append(js)
        if js == checker.NEUTRAL:
            r = record()
            r['query']['labelBoxes'][0].update({'w': self.width + 8, 'x': 10 if self.width < 80 else 300})
            r['renderer'] = self.drawing
            return r
        if 'nameWidths()' in js: return [['12n|Name', self.width]]
        if js == checker.SEED: self.width = arg[0][1]
        if js == checker.UNSEED: self.width = self.own
        if js == getattr(checker, 'OWN_WIDTHS', None): return [[k, w, self.own] for k, w in arg]
        return None if 'hoveredId' in js else True


class NameWidths(LinksScope):
    """Names placed again with the head's widths (Run.measured): those widths are checked too."""

    def steps(self, base, head, n=1):
        """n steps over an SVG page that measures `base` px and a GL page that measures `head`: the run."""
        sides = FakeSide('base', None, 'svg'), FakeSide('head', None, 'gl')
        sides[0].page, sides[1].page = self.page, _ = NamePage(base, 'svg'), NamePage(head, 'gl')
        r = checker.Run(*sides, False)
        for i in range(n): r.snap_neutral(f'step {i}', False, False, None)
        return r

    def test_a_name_placed_apart_by_a_small_width_difference_passes_and_every_later_step_is_counted(self):
        r = self.steps(79.6, 80.4, 3)
        self.assertEqual((r.reseeded, r.on_seeded, self.page.width), (1, 3, 80.4))

    def test_a_wrong_width_on_the_head_is_a_difference_though_the_places_then_agree(self):
        with self.assertRaises(checker.Differs) as e: self.steps(72, 108)
        self.assertIn("'Name' base 72.00 / head 108.00 px", ' '.join(e.exception.problems))
        self.assertEqual(self.page.width, 72)  # its own put back


class TapeRoundTrip(unittest.TestCase):
    """A record answers the very calls it holds, and nothing else (svg_tape.py)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at, self.site = Path(folder.name) / 'one.zip', Path(folder.name)
        (self.site / 'data.json').write_text('1')
        svg_tape._HASHES.clear()
        real, self.errors = mock.MagicMock(), []
        real.evaluate.side_effect = lambda js, arg=None: {'js': js, 'arg': arg}
        real.screenshot.return_value, real.mouse.move.return_value = b'png', None
        tape = svg_tape.Tape('record', self.at)

        def live(on_error, on_request):
            on_request('data.json'); on_error('Error: x')
            return mock.MagicMock(), real
        self.calls(tape.open(['/atlas/'], live)[1])
        tape.save(lambda url: (url, self.site / url))

    def calls(self, page):
        page.mouse.move(3, 4)
        return page.evaluate('a', [1]), page.screenshot()

    def load(self):
        svg_tape._HASHES.clear()
        return svg_tape.Tape.load(self.at, on_error=self.errors.append, resolve=lambda rel: self.site / rel)

    def play(self):
        tape, why = self.load()
        self.assertIsNone(why)
        self.addCleanup(tape.close)
        return tape

    def test_the_same_calls_are_answered(self):
        tape = self.play()
        self.assertEqual(self.calls(tape.open(['/atlas/'], None)[1]), ({'js': 'a', 'arg': [1]}, b'png'))
        self.assertEqual((tape.missed, self.errors), (None, ['Error: x']))

    def test_any_other_call_is_a_miss(self):
        for other in (lambda p: p.mouse.move(3, 5), lambda p: p.mouse.down(), lambda p: p.evaluate('a', [1]), lambda p: (self.calls(p), p.evaluate('a', [1]))):
            page = self.play().open(['/atlas/'], None)[1]
            with self.assertRaises(svg_tape.TapeMiss): other(page)
        with self.assertRaises(svg_tape.TapeMiss): self.play().open(['/atlas/tauceti/'], None)

    def test_a_record_of_what_cannot_be_played_back_is_refused(self):
        tape = svg_tape.Tape('record', self.at)
        tape.cannot('a CDP session'); tape.save()
        self.assertEqual(self.load(), (None, 'not replayable: a CDP session'))

    def test_a_changed_file_of_the_site_makes_the_record_stale(self):
        (self.site / 'data.json').write_text('2')
        self.assertEqual(self.load(), (None, 'stale: data.json changed'))


if __name__ == '__main__':
    unittest.main()
