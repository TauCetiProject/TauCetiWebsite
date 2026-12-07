#!/usr/bin/env python3
"""Make the head's site for the browser equivalence check from the base's, without building again, when that is
faithful: when the two checkouts differ only in the page's own code that scripts/build.py copies into the page as it
is (the scripts and styles of atlas/src it inlines), and in nothing the build reads to make the data.

Usage: python3 atlas/tests/rebundle_equivalence_site.py BASE_CHECKOUT HEAD_CHECKOUT BASE_SITE HEAD_SITE [--work DATA]

BASE_SITE was built from BASE_CHECKOUT (atlas/tests/build_equivalence_site.sh). HEAD_SITE is written as a copy of it in
which each changed file's text is replaced by the head's, exactly as build.py inlines it (safe_script for a script,
the text itself for a stylesheet). Exit status 0: HEAD_SITE is written. 4: the change needs a full build (a file the
build reads to make the data changed, the page's template or the website's site bar changed, a file was added or
removed, or a changed file's old text is not found exactly once in a page); nothing is written. 2: bad arguments.
1: a page made this way fails a check build.py makes of the pages it writes (a closing style tag in a stylesheet, an
unresolved build marker, an external script or stylesheet, a home directory's path, any of the last three more often
than in the base's page, which carries the site bar's external font link); nothing is written. A full build
would fail on it too, so this is a failure, not a reason to build.

--check BASE_CHECKOUT HEAD_CHECKOUT: only say whether the head's site can be made this way (exit status 0 or 4), before
any build, so that a base whose site will not be reused need not be built in full. A file it needs that cannot be read
(an older base whose scripts/derive.js or scripts/build.py is missing or different) means a full build: 4.

--work DATA: DATA is the base's build left in the data checkout (build_equivalence_site.sh with ATLAS_KEEP_BUILD=1).
Its pages get the same replacement and its src/ the head's files, so that it is what a build of the head would leave
there, for the Atlas's own browser suites.

Which files are inlined as they are is read from the base's scripts/build.py (its `assets` and `style_paths`), and
which of them the build also runs with Node to make the data from scripts/derive.js (`source('...')`, today
landmarks.js, presentation.js and references.js): a change to one of those needs a full build too.
"""
import filecmp
import re
import shutil
import sys
from pathlib import Path


def inlined_as_they_are(checkout):
    """The src/ files build.py puts into the page as they are, less those derive.js also runs at build time."""
    build = (checkout / 'atlas/scripts/build.py').read_text(encoding='utf-8')
    derive = (checkout / 'atlas/scripts/derive.js').read_text(encoding='utf-8')
    inlined = set(re.findall(r'"(src/[\w.-]+\.(?:js|css))"', build))
    run_by_derive = {'src/' + name for name in re.findall(r"['\"]([\w.-]+\.js)['\"]", derive)}
    if not inlined or 'src/graph.js' not in inlined or not run_by_derive:
        needs_build('scripts/build.py or scripts/derive.js no longer read as expected')
    return {f'atlas/{p}' for p in inlined - run_by_derive}
# What else in atlas/ the build reads: any change there needs a full build. (README, tests and the Atlas's own
# workflows are not read by the build.)
BUILD_INPUTS = ['src', 'scripts', 'vendor', 'NOTICE', 'LICENSE']
# The website's files that put the site bar above the pages (scripts/build_atlas.sh, atlas_nav.py), and the script
# that lays the built site out for this check: a change to any of them needs a full build too.
SITE_BAR = ['scripts/atlas_nav.py', 'scripts/build_site.py', 'src/header.html', 'static/sitebar.css', 'static/js/sitebar.js',
            'atlas/tests/build_equivalence_site.sh']
PAGES = ['atlas/index.html', 'atlas/tauceti/index.html']
WORK_PAGES = ['index.html', 'tauceti/index.html']


def safe_script(text):
    return re.sub(r"</script", r"<\\/script", text, flags=re.IGNORECASE)


def files(root):
    root = Path(root)
    if root.is_file():
        return {'': root}
    return {str(p.relative_to(root)): p for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}


def changes(base, head):
    """Paths (relative to the checkout) that differ between the two checkouts among the build's inputs, and whether
    any was added or removed."""
    changed, added_or_removed = [], []
    for part in [f'atlas/{p}' for p in BUILD_INPUTS] + SITE_BAR:
        a, b = files(base / part) if (base / part).exists() else {}, files(head / part) if (head / part).exists() else {}
        for rel in sorted(set(a) | set(b)):
            path = f'{part}/{rel}' if rel else part
            if rel not in a or rel not in b:
                added_or_removed.append(path)
            elif not filecmp.cmp(a[rel], b[rel], shallow=False):
                changed.append(path)
    return changed, added_or_removed


def needs_build(reason):
    print(f'rebundle: a full build is needed: {reason}')
    sys.exit(4)


# The checks scripts/build.py makes of what it writes (its expressions, copied): a page made here must pass them too.
# build.py checks its page before scripts/atlas_nav.py puts the site bar in (whose stylesheet link is external), and
# the base's page passed: so a page made here fails a check when it matches more often than the base's page did,
# which only the replaced text can make it do.
PAGE_CHECKS = [
    (r"/\*__[A-Z_]+__\*/", 0, 'an unresolved build marker remains in the page'),
    (r"<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['\"]https?://", re.IGNORECASE, 'an external runtime asset would prevent a self-contained build'),
    (r"/(?:Users|home)/[^/\s]+/", 0, 'an absolute home directory remains in the public atlas'),
]


def build_checks(page, text, before, styles):
    """What build.py would refuse in a page made here, or None. `before` is the base's page it was made from, `styles`
    the head's text of the changed stylesheets."""
    for path, css in styles.items():
        if re.search(r"</style", css, re.IGNORECASE):
            return f'{path}: stylesheets must not contain a closing HTML style tag'
    for pattern, flags, problem in PAGE_CHECKS:
        if len(re.findall(pattern, text, flags)) > len(re.findall(pattern, before, flags)):
            return f'{page}: {problem}'
    return None


def fails_build_check(reason):
    print(f'rebundle: the head\'s page fails a check of scripts/build.py: {reason}', file=sys.stderr)
    sys.exit(1)


def rebundled(text, page, base, head, changed):
    """The page's text with each changed file's inlined text replaced by the head's."""
    spans = []
    for path in changed:
        old, new = (base / path).read_text(encoding='utf-8'), (head / path).read_text(encoding='utf-8')
        if path.endswith('.js'):
            old, new = safe_script(old), safe_script(new)
        count = text.count(old)
        if count != 1:
            needs_build(f'the text of {path} is found {count} times in {page}, not once')
        at = text.index(old)
        spans.append((at, at + len(old), new))
    spans.sort()
    if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        needs_build(f'two changed files overlap in {page}')
    out, last = [], 0
    for start, end, new in spans:
        out += [text[last:start], new]; last = end
    return ''.join(out) + text[last:]


def main():
    args = sys.argv[1:]
    work = None
    if '--work' in args:
        i = args.index('--work'); work = Path(args[i + 1]).resolve(); del args[i:i + 2]
    if args[:1] == ['--check'] and len(args) == 3:
        base, head = (Path(a).resolve() for a in args[1:])
        try:
            changed, added_or_removed = changes(base, head)
            if added_or_removed:
                needs_build('added or removed: ' + ', '.join(added_or_removed))
            other = [p for p in changed if p not in inlined_as_they_are(base)]
        except OSError as e:
            needs_build(f'a file could not be read: {e}')
        if other:
            needs_build('changed: ' + ', '.join(other))
        print('rebundle: the head can be made from the base' + (': ' + ', '.join(changed) if changed else ' (no change)'))
        return 0
    if len(args) != 4:
        print(__doc__.split('\n\n')[1], file=sys.stderr)
        return 2
    base, head, base_site, head_site = (Path(a).resolve() for a in args)
    changed, added_or_removed = changes(base, head)
    if added_or_removed:
        needs_build('added or removed: ' + ', '.join(added_or_removed))
    inlined = inlined_as_they_are(base)
    other = [p for p in changed if p not in inlined]
    if other:
        needs_build('changed: ' + ', '.join(other))
    before = {page: (base_site / page).read_text(encoding='utf-8') for page in PAGES}
    work_before = {page: (work / page).read_text(encoding='utf-8') for page in WORK_PAGES} if work else {}
    pages = {page: rebundled(text, page, base, head, changed) for page, text in before.items()}
    work_pages = {page: rebundled(text, page, base, head, changed) for page, text in work_before.items()}
    styles = {path: (head / path).read_text(encoding='utf-8') for path in changed if path.endswith('.css')}
    made, was = {**pages, **work_pages}, {**before, **work_before}  # the site's page names and the work's differ
    for page, text in made.items():
        problem = build_checks(page, text, was[page], styles)
        if problem:
            fails_build_check(problem)
    # Everything checked: now write.
    tmp = head_site.with_name(head_site.name + '.tmp')
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(base_site, tmp)
    for page, text in pages.items():
        (tmp / page).write_text(text, encoding='utf-8')
    shutil.rmtree(head_site, ignore_errors=True)
    tmp.rename(head_site)
    for page, text in work_pages.items():
        (work / page).write_text(text, encoding='utf-8')
    if work:
        for path in changed:
            shutil.copyfile(head / path, work / path.removeprefix('atlas/'))
    print(f'rebundle: {head_site} = {base_site} with ' + (', '.join(changed) if changed else 'nothing') + ' replaced' + (f'; {work} likewise' if work else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
