"""Recorded SVG references: what a part asks of its SVG pages and what they answer, kept on disk
and played back on later runs instead of opening the SVG pages, while nothing the SVG pages depend on has changed.

A tape is one part's (validate_gl_browser.py) or one sequence's (validate_equivalence_browser.py) conversation with its
SVG pages: every call made on them in order (page opened, evaluate, screenshot, mouse, keyboard, waits, ...), each with
its arguments and the answer. Played back, each call must be the very call recorded at that place (the same page, the
same method, the same arguments: compared by a hash of them); its recorded answer is then returned without a browser.
Any other call (the part asks something else, say because an argument comes from the GL page and GL changed, or it
takes another branch) is a miss (TapeMiss): the part or sequence is run again live, with the SVG pages, and recorded
anew. So a tape only ever answers the exact question it recorded the answer to.

The key of a tape (where it is stored) is a hash of:
  - the kind (gl-suite, equivalence) and the part or sequence;
  - the SVG page's HTML with the GL renderer's own scripts taken out (strip_gl: every inline script that sets a
    window.TauGL* or window.TauGraphGL global, the src/gl/ files; those only define the GL renderer, which an SVG page
    does not construct), so a change to src/gl/ keeps the SVG references;
  - the browser (its version string, or its executable), its launch flags and the drawing mode (software or GPU: the
    SVG pictures differ between them by 4-12% in light, so each has its own tapes);
and stored with it: the hash of every file the SVG pages loaded while recording (requests: the page itself, its lazy
data), checked before a tape is played (any file changed: stale, the part runs live and records again); and the hash
of the test file. validate_equivalence_browser.py has its own source and this file's in the key as well, so any change to them
records anew; for validate_gl_browser.py the hash is informational (the call-by-call check above is what keeps a changed
test from reading a stale answer).

Not recorded (the tape is marked so and never played; the part runs live every time): a part that uses an SVG page
in a way the tape cannot replay (a CDP session, the page's context, a locator other than aria_snapshot, ...), or whose
SVG call raised. The timing parts are always live (their callers decide).

Storage: one zip file per tape (tape.json, deflated; screenshots as PNG members), written under a temporary name and
renamed into place, so parallel parts and runs never see half a tape. Root: ATLAS_SVG_REFS, else tmp/svg-refs in the atlas folder.
"""
import hashlib
import json
import os
import re
import time
import zipfile
from pathlib import Path

BIG = 1 << 20  # answers longer than this (JSON) are kept as members of their own, read when played
VERSION = 4  # of the tape format and of the key: bump to drop every tape


class TapeMiss(Exception):
    """The recorded SVG page cannot answer this call: the part or sequence runs live."""


GL_GLOBAL = re.compile(r'window\.(?:TauGL\w*|TauGraphGL)\s*=(?!=)')


def strip_gl(html):
    """The page's HTML without the GL renderer's own inline scripts (those that set a window.TauGL* or TauGraphGL
    global). Returns (text, how many scripts were taken out)."""
    out, i, dropped = [], 0, 0
    while True:
        s = html.find('<script>', i)
        if s < 0:
            break
        e = html.find('</script>', s)
        if e < 0:
            break
        if GL_GLOBAL.search(html, s + 8, e):
            out.append(html[i:s]); dropped += 1
        else:
            out.append(html[i:e + 9])
        i = e + 9
    out.append(html[i:])
    return ''.join(out), dropped


_HASHES = {}


def file_hash(path):
    """sha256 of a file the SVG page loads (an HTML file without its GL scripts); 'missing' if there is none."""
    p = str(path)
    if p not in _HASHES:
        try:
            data = Path(p).read_bytes()
        except OSError:
            _HASHES[p] = 'missing'
            return 'missing'
        if p.endswith('.html'):
            data = strip_gl(data.decode('utf-8', 'surrogateescape'))[0].encode('utf-8', 'surrogateescape')
        _HASHES[p] = hashlib.sha256(data).hexdigest()
    return _HASHES[p]


def source_hash(*paths):
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:16]


def _plain(x):
    if hasattr(x, 'item'):  # numpy scalars
        return x.item()
    if hasattr(x, 'tolist'):
        return x.tolist()
    return repr(x)


def canon(x):
    return json.dumps(x, sort_keys=True, default=_plain, allow_nan=True, separators=(',', ':'))


def default_root(repo):
    return Path(os.environ.get('ATLAS_SVG_REFS') or (Path(repo) / 'tmp' / 'svg-refs'))


def key_of(parts):
    return hashlib.sha256(canon([VERSION, *parts]).encode()).hexdigest()[:40]


class Tape:
    """One recording (mode 'record') or one playback (mode 'replay') of a part's SVG pages.

    record: Tape('record', path, files_of=...) then open()/page calls through the page objects it hands out; save()
    when the part ended normally. replay: Tape.load(path) (None if absent or stale), then the same calls; each must match.
    on_error(text): called for each error the SVG page threw (recorded as it came, played back at the same call).
    sleep_waits: on playback, wait_for_timeout still waits (the GL page beside it may rely on the time passing)."""

    def __init__(self, mode, path, meta=None, files_of=None, on_error=None, sleep_waits=True):
        self.mode, self.path, self.meta = mode, Path(path), dict(meta or {})
        self.files_of, self.on_error, self.sleep_waits = files_of, on_error, sleep_waits
        self.entries, self.events, self.pos, self.pages = [], [], 0, 0
        self.cannot_why = None  # record: why this tape cannot be played back (None: it can)
        self.requested = set()  # record: the files the SVG pages loaded
        self.zip = self.tmp = None
        self.blobs = 0
        self.written = set()  # record: the members written (by content)
        self.missed = None
        if mode == 'record':
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # A record left half written by a run that was killed (its process gone): removed.
            for old in self.path.parent.glob(self.path.name + '.tmp.*'):
                try:
                    os.kill(int(old.name.split('.tmp.')[1].split('.')[0]), 0)
                except (ValueError, IndexError, ProcessLookupError):
                    old.unlink(missing_ok=True)
                except OSError:
                    pass
            self.tmp = self.path.with_name('%s.tmp.%d.%d' % (self.path.name, os.getpid(), int(time.time() * 1000)))
            self.zip = zipfile.ZipFile(self.tmp, 'w')

    # ----- loading and saving -----
    @classmethod
    def load(cls, path, on_error=None, sleep_waits=True, resolve=None):
        """The tape at path for playback, or (None, why) if there is none or it cannot be played: (tape, None)."""
        path = Path(path)
        if not path.is_file():
            return None, 'no record'
        z = None
        try:
            z = zipfile.ZipFile(path)
            data = json.loads(z.read('tape.json'))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
            if z is not None:
                z.close()
            return None, 'unreadable record (%s)' % e
        why = None
        if data.get('version') != VERSION:
            why = 'record of another format'
        elif data.get('cannot'):
            why = 'not replayable: ' + data['cannot']
        elif resolve:
            changed = next((rel for rel, h in data.get('files', {}).items() if file_hash(resolve(rel)) != h), None)
            if changed is not None:
                why = 'stale: %s changed' % changed
        if why is not None:
            z.close()
            return None, why
        t = cls('replay', path, data.get('meta'), on_error=on_error, sleep_waits=sleep_waits)
        t.zip, t.entries, t.events = z, data['entries'], data.get('events', [])
        return t, None

    def cannot(self, why):
        if self.mode == 'record' and not self.cannot_why:
            self.cannot_why = why

    def save(self, relative=None):
        """Record: the tape written into place (the files loaded hashed now, relative(path) their names)."""
        if self.mode != 'record' or self.zip is None:
            return
        files = {}
        if not self.cannot_why and relative:
            for url in sorted(self.requested):
                rel, path = relative(url)
                if rel is not None:
                    files[rel] = file_hash(path)
        data = {'version': VERSION, 'meta': self.meta, 'cannot': self.cannot_why, 'files': files,
                'entries': [] if self.cannot_why else self.entries, 'events': [] if self.cannot_why else self.events}
        if self.cannot_why:  # only the reason is kept: the blobs are of no use
            self.zip.close()
            self.zip = zipfile.ZipFile(self.tmp, 'w')
        self.zip.writestr('tape.json', json.dumps(data, allow_nan=True), compress_type=zipfile.ZIP_DEFLATED)
        self.zip.close(); self.zip = None
        os.replace(self.tmp, self.path)

    def discard(self):
        if self.zip is not None:
            try:
                self.zip.close()
            except Exception:
                pass
            self.zip = None
        if self.mode == 'record' and self.tmp and self.tmp.exists():
            self.tmp.unlink()

    def close(self):
        if self.mode == 'replay' and self.zip is not None:
            self.zip.close(); self.zip = None

    # ----- the calls -----
    def _event(self, text):
        """Record: an error the SVG page threw, at the call it came during."""
        self.events.append([len(self.entries), text])
        if self.on_error:
            self.on_error(text)

    def _emit(self, upto):
        while self.events and self.events[0][0] <= upto:
            text = self.events.pop(0)[1]
            if self.on_error:
                self.on_error(text)

    def call(self, pid, path, args, kwargs, live):
        sig = _sig(pid, path, args, kwargs)
        what = '%s %s' % ('.'.join(map(str, path)), canon(args)[:160])
        if self.mode == 'record':
            try:
                result = live()
            except Exception:
                self.cannot('an SVG call raised (%s)' % what[:80])
                raise
            entry = {'c': sig, 'w': what}
            if isinstance(result, (bytes, bytearray)):
                self.blobs += 1
                entry['b'] = self._member('b', bytes(result), '.png', zipfile.ZIP_STORED)
            elif path[-1] in ('wait_for_function', 'goto', 'close'):
                entry['r'] = None
                result = None
            else:
                try:
                    # Strictly JSON, and a copy: the caller may change the answer it is given (shot() pops a key).
                    text = json.dumps(result, allow_nan=True)
                    if len(text) > BIG:  # read back only when its call is played (a graph method's answer: the graph)
                        entry['j'] = self._member('j', text.encode(), '.json', zipfile.ZIP_DEFLATED)
                    else:
                        entry['r'] = json.loads(text)
                except (TypeError, ValueError):
                    self.cannot('an answer that cannot be kept (%s)' % what[:80])
                    entry['r'] = None
            self.entries.append(entry)
            return result
        # replay
        if self.pos >= len(self.entries):
            raise self._miss('a call past the end of the record: ' + what)
        entry = self.entries[self.pos]
        if entry['c'] != sig:
            raise self._miss('call %d differs: asked %s, recorded %s' % (self.pos, what, entry['w']))
        self._emit(self.pos)
        self.pos += 1
        if path[-1] == 'wait_for_timeout' and self.sleep_waits:
            time.sleep(float(args[0]) / 1000)
        if 'b' in entry:
            return self.zip.read(entry['b'])
        if 'j' in entry:
            return json.loads(self.zip.read(entry['j']))
        return entry.get('r')

    def _member(self, folder, data, suffix, how):
        """A picture or a large answer as a member of its own, stored once however often it recurs."""
        name = '%s/%s%s' % (folder, hashlib.sha1(data).hexdigest(), suffix)
        if name not in self.written:
            self.written.add(name)
            self.zip.writestr(name, data, compress_type=how)
        return name

    def _miss(self, why):
        if self.missed is None:  # the first reason is the one said (later calls, as the pages close, miss too)
            self.missed = why
        return TapeMiss(why)

    miss_now = _miss  # for callers: a question the record cannot answer (raise tape.miss_now(why))

    def finish(self):
        """Replay: the errors left (recorded after the last call)."""
        if self.mode == 'replay':
            self._emit(10 ** 9)

    # ----- pages -----
    def open(self, signature, live):
        """An SVG page opened. live(on_error, on_request) -> (ctx, page) opens it for real (record). Returns
        (ctx, page) objects that go through this tape."""
        pid = self.pages; self.pages += 1
        if self.mode == 'record':
            try:
                ctx, page = live(self._event, self.requested.add)
            except Exception:
                self.cannot('the SVG page did not open')
                raise
            self.entries.append({'c': _sig(pid, ('open',), [signature], {}), 'w': 'open ' + canon(signature)[:160], 'r': None})
            return TapedContext(self, pid, ctx), TapedPage(self, pid, page)
        self.call(pid, ('open',), [signature], {}, None)
        return TapedContext(self, pid, None), TapedPage(self, pid, None)


def _sig(pid, path, args, kwargs):
    return hashlib.sha1(canon([pid, path, args, {k: v for k, v in kwargs.items() if k != 'timeout'}]).encode()).hexdigest()


def _unwrap(x):
    return x._real if isinstance(x, (TapedPage, TapedContext, _Handle)) else x


class _Through:
    """Record: what a tape cannot replay, used live (the tape is marked not replayable); taped pages given to it as
    arguments are given as the real ones (page.context.new_cdp_session(page))."""

    def __init__(self, obj):
        self._obj = obj

    def __getattr__(self, name):
        return _through(getattr(self._obj, name))

    def __call__(self, *args, **kwargs):
        return _through(self._obj(*[_unwrap(a) for a in args], **{k: _unwrap(v) for k, v in kwargs.items()}))


def _through(value):
    return value if isinstance(value, (str, bytes, int, float, bool, type(None), list, dict, tuple)) else _Through(value)


class TapedContext:
    def __init__(self, tape, pid, real):
        self._tape, self._pid, self._real = tape, pid, real

    def close(self):
        # Not on the tape: it answers nothing, and a part or sequence that stops early (a difference) closes its
        # pages where the record went on.
        if self._real is not None:
            self._real.close()

    def __getattr__(self, name):
        if self._tape.mode == 'record':
            self._tape.cannot('context.' + name)
            return _through(getattr(self._real, name))
        raise self._tape._miss('context.%s cannot be played back' % name)


class _Sub:
    """page.mouse, page.keyboard, page.touchscreen."""

    def __init__(self, page, name):
        self._page, self._name = page, name

    def __getattr__(self, method):
        page = self._page

        def call(*args, **kwargs):
            return page._tape.call(page._pid, (self._name, method), list(args), kwargs,
                                   lambda: getattr(getattr(page._real, self._name), method)(*args, **kwargs))
        return call


class _Locator:
    def __init__(self, page, selector):
        self._page, self._selector = page, selector

    def aria_snapshot(self, **kwargs):
        p = self._page
        return p._tape.call(p._pid, ('locator', 'aria_snapshot'), [self._selector], kwargs, lambda: p._real.locator(self._selector).aria_snapshot(**kwargs))

    def __getattr__(self, name):
        p = self._page
        if p._tape.mode == 'record':
            p._tape.cannot('locator.' + name)
            return _through(getattr(p._real.locator(self._selector), name))
        raise p._tape._miss('locator.%s cannot be played back' % name)


class _Handle:
    """The element add_style_tag gives (mark_shots removes its style through it: style.evaluate('e => e.remove()'))."""

    def __init__(self, page, hid, real):
        self._page, self._hid, self._real = page, hid, real

    def evaluate(self, expression, arg=None):
        p = self._page
        return p._tape.call(p._pid, ('handle', self._hid, 'evaluate'), [expression, arg], {}, lambda: self._real.evaluate(expression, arg))

    def __getattr__(self, name):
        p = self._page
        if p._tape.mode == 'record':
            p._tape.cannot('element handle.' + name)
            return _through(getattr(self._real, name))
        raise p._tape._miss('element handle.%s cannot be played back' % name)


# The page methods a tape plays back (each answer JSON, bytes, or nothing).
METHODS = ('evaluate', 'screenshot', 'wait_for_timeout', 'wait_for_function', 'set_viewport_size', 'emulate_media',
           'focus', 'click', 'dblclick', 'hover', 'type', 'fill', 'press', 'close', 'bring_to_front')


class TapedPage:
    """An SVG page through a tape: live and recorded (record), or played back (replay)."""

    def __init__(self, tape, pid, real):
        self._tape, self._pid, self._real = tape, pid, real
        self.mouse, self.keyboard, self.touchscreen = _Sub(self, 'mouse'), _Sub(self, 'keyboard'), _Sub(self, 'touchscreen')

    def locator(self, selector):
        return _Locator(self, selector)

    def add_style_tag(self, **kwargs):
        hid = self._tape.handles = getattr(self._tape, 'handles', 0) + 1
        real = []

        def live():
            real.append(self._real.add_style_tag(**kwargs))
            return None  # the handle itself is not kept; its calls are (_Handle)
        self._tape.call(self._pid, ('add_style_tag',), [], kwargs, live)
        return _Handle(self, hid, real[0] if real else None)

    def __getattr__(self, name):
        if name in METHODS:
            def call(*args, **kwargs):
                return self._tape.call(self._pid, (name,), list(args), kwargs, lambda: getattr(self._real, name)(*args, **kwargs))
            return call
        if self._tape.mode == 'record':
            self._tape.cannot('page.' + name)
            return _through(getattr(self._real, name))
        raise self._tape._miss('page.%s cannot be played back' % name)
