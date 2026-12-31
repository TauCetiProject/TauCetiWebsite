import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import build_site, sync_docs


class DocsCompatibilityTests(unittest.TestCase):
    def bundle(self, source='a' * 40):
        return gzip.compress(json.dumps({'schema_version': 1, 'source_commit': source,
                                         'modules': {'TauCeti.Example': {}}}).encode())

    def test_mirror_preserves_exact_bundle_and_derives_its_marker(self):
        raw = self.bundle()
        with tempfile.TemporaryDirectory() as directory, patch.object(
                sync_docs.urllib.request, 'urlopen', return_value=io.BytesIO(raw)) as fetch:
            out = Path(directory)
            sync_docs.sync(out / 'data/docs')
            self.assertEqual(fetch.call_count, 1)
            build_site.compatibility_pages(out / 'site', out / 'data')
            self.assertEqual((out / 'site/docs/facts.json.gz').read_bytes(), raw)
            self.assertEqual((out / 'site/docs/SOURCE_SHA').read_text(), 'a' * 40 + '\n')
            for name in ['Statistics', 'statistics', 'docs']:
                page = (out / 'site' / name / 'index.html').read_text()
                self.assertIn('location.search + location.hash', page)
                self.assertIn('http-equiv="refresh"', page)
            self.assertIn('../growth.html', (out / 'site/Statistics/index.html').read_text())

    def test_invalid_download_keeps_previous_bundle_and_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / 'facts.json.gz').write_bytes(b'previous')
            (out / 'SOURCE_SHA').write_text('previous source')
            for raw in [b'not gzip', self.bundle('invalid')]:
                with patch.object(sync_docs.urllib.request, 'urlopen', return_value=io.BytesIO(raw)):
                    with self.assertRaises((ValueError, OSError)):
                        sync_docs.sync(out)
                self.assertEqual((out / 'facts.json.gz').read_bytes(), b'previous')
                self.assertEqual((out / 'SOURCE_SHA').read_text(), 'previous source')

    def test_bounded_compressed_and_expanded_downloads(self):
        for limit in ['COMPRESSED_LIMIT', 'EXPANDED_LIMIT']:
            with tempfile.TemporaryDirectory() as directory, patch.object(sync_docs, limit, 8), patch.object(
                    sync_docs.urllib.request, 'urlopen', side_effect=lambda *a, **k: io.BytesIO(self.bundle())):
                with self.assertRaisesRegex(ValueError, 'size limit'):
                    sync_docs.sync(Path(directory))
                self.assertFalse((Path(directory) / 'facts.json.gz').exists())

    def urlopen(self, published):
        """TauCeti's Pages site is down; this site serves `published`."""
        def answer(request, timeout):
            if request.full_url.startswith(sync_docs.PUBLISHED) and published:
                return io.BytesIO(published)
            raise OSError('unreachable')
        return patch.object(sync_docs.urllib.request, 'urlopen', side_effect=answer)

    def test_empty_cache_recovers_the_published_bundle(self):
        raw = self.bundle('b' * 40)
        with tempfile.TemporaryDirectory() as directory, self.urlopen(raw):
            out = Path(directory) / 'docs'
            sync_docs.sync(out)
            self.assertEqual((out / 'facts.json.gz').read_bytes(), raw)
            self.assertEqual((out / 'SOURCE_SHA').read_text(), 'b' * 40 + '\n')

    def test_interrupted_update_is_not_kept_or_published(self):
        old, new = self.bundle('a' * 40), self.bundle('b' * 40)
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / 'data'
            out = data / 'docs'
            with patch.object(sync_docs.urllib.request, 'urlopen', return_value=io.BytesIO(old)):
                sync_docs.sync(out)
            replace = Path.replace

            def fail_on_marker(path, target):
                if target.name == 'SOURCE_SHA':
                    raise OSError('rename failed')
                return replace(path, target)
            with patch.object(sync_docs.urllib.request, 'urlopen', return_value=io.BytesIO(new)), patch.object(
                    Path, 'replace', fail_on_marker), self.assertRaisesRegex(OSError, 'rename failed'):
                sync_docs.sync(out)
            build_site.compatibility_pages(Path(directory) / 'site', data)
            self.assertEqual([p.name for p in (Path(directory) / 'site/docs').iterdir()], ['index.html'])
            with self.urlopen(old):
                sync_docs.sync(out)
            self.assertEqual((out / 'facts.json.gz').read_bytes(), old)
            self.assertEqual((out / 'SOURCE_SHA').read_text(), 'a' * 40 + '\n')

    def test_failed_write_keeps_the_previous_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            with patch.object(sync_docs.urllib.request, 'urlopen', return_value=io.BytesIO(self.bundle())):
                sync_docs.sync(out)
            before = {name: (out / name).read_bytes() for name in sync_docs.FILES}
            write = Path.write_bytes

            def disk_full(path, data):
                if path.name == 'SOURCE_SHA.tmp':
                    raise OSError('disk full')
                return write(path, data)
            with patch.object(sync_docs.urllib.request, 'urlopen', return_value=io.BytesIO(self.bundle('b' * 40))), \
                    patch.object(Path, 'write_bytes', disk_full), self.assertRaisesRegex(OSError, 'disk full'):
                sync_docs.sync(out)
            self.assertEqual({name: (out / name).read_bytes() for name in sync_docs.FILES}, before)
