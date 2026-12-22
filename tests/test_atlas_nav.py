"""scripts/atlas_nav.py puts the site's top bar on an Atlas, and replaces the one on an Atlas built earlier."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import atlas_nav  # noqa: E402

PAGE = "<!doctype html><html><head><title>Atlas</title></head><body>\n<header>its own</header><main></main></body></html>"


class AtlasNav(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.atlas = Path(tmp.name)
        (self.atlas / "tauceti").mkdir()
        self.pages = [self.atlas / "index.html", self.atlas / "tauceti" / "index.html"]
        for page in self.pages:
            page.write_text(PAGE)

    def test_an_old_bar_is_replaced(self):
        with mock.patch.object(atlas_nav, "site_header", return_value='  <header class="site-nav">\n<b>old</b>\n  </header>'):
            atlas_nav.atlas_nav(self.atlas)
        self.assertIn("<b>old</b>", self.pages[0].read_text())
        atlas_nav.atlas_nav(self.atlas)
        for page in self.pages:
            text = page.read_text()
            self.assertNotIn("<b>old</b>", text)
            self.assertIn("ecosystem.html", text)
            for once in ('class="site-nav"', "sitebar.css", "sitebar.js", "--sitebar:", "Chakra+Petch"):
                self.assertEqual(text.count(once), 1, once)
            for added in atlas_nav.ADDED:
                text = added.sub("", text)
            self.assertEqual(text, PAGE)

    def test_an_unknown_bar_stops_the_build(self):
        self.pages[0].write_text(PAGE.replace("<header>", '<header class="site-nav">'))
        with self.assertRaises(SystemExit):
            atlas_nav.atlas_nav(self.atlas)


if __name__ == "__main__":
    unittest.main()
