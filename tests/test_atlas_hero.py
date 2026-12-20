"""scripts/atlas_hero.py without a browser: the picture it makes fits the home page, and its checks refuse a picture
that the deploy must not take."""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("atlas_hero", ROOT / "scripts/atlas_hero.py")
atlas_hero = importlib.util.module_from_spec(spec)
spec.loader.exec_module(atlas_hero)

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


class AtlasHeroTests(unittest.TestCase):
    def test_size_is_the_one_the_home_page_states(self):
        page = (ROOT / "src/pages/index.html").read_text(encoding="utf-8")
        tag = re.search(r'<img\b[^>]*\bsrc="static/img/atlas-mathlib\.webp"[^>]*>', page)
        self.assertIsNotNone(tag)
        self.assertIn(f'width="{atlas_hero.WIDTH}"', tag[0])
        self.assertIn(f'height="{atlas_hero.HEIGHT}"', tag[0])

    def test_framing_is_inside_the_picture(self):
        x, y = atlas_hero.CENTRE
        self.assertTrue(0 < x < atlas_hero.WIDTH and 0 < y < atlas_hero.HEIGHT)
        self.assertTrue(0 < atlas_hero.DISK_RADIUS < min(atlas_hero.WIDTH, atlas_hero.HEIGHT))

    @unittest.skipIf(Image is None, "Pillow is not installed")
    def test_the_committed_picture_passes(self):
        with Image.open(ROOT / "static/img/atlas-mathlib.webp") as image:
            self.assertEqual(atlas_hero.check(image.convert("RGBA")), [])

    @unittest.skipIf(Image is None, "Pillow is not installed")
    def test_refuses_what_the_deploy_must_not_take(self):
        size = (atlas_hero.WIDTH, atlas_hero.HEIGHT)
        drawn = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(drawn).ellipse((300, 200, 700, 600), fill=(255, 200, 100, 255))
        self.assertEqual(atlas_hero.check(drawn), [])
        sparse = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(sparse).ellipse((300, 200, 380, 280), fill=(255, 200, 100, 255))
        self.assertTrue(any("drawn" in p for p in atlas_hero.check(sparse)))
        blank = Image.new("RGBA", size, (0, 0, 0, 0))
        self.assertTrue(any("drawn" in p for p in atlas_hero.check(blank)))
        backdrop = Image.new("RGBA", size, (11, 16, 22, 255))
        self.assertTrue(any("corner" in p for p in atlas_hero.check(backdrop)))
        self.assertTrue(any("560x420" in p for p in atlas_hero.check(drawn.resize((560, 420)))))
        self.assertTrue(any("transparency" in p for p in atlas_hero.check(drawn.convert("RGB"))))

    def test_the_counts_from_the_page_must_show_the_map(self):
        good = {"roadmaps": 1667, "stars": 10645, "diskItems": 8929, "roadmapsDrawn": 905, "diskItemsDrawn": 913,
                "liveDrawn": 861, "liveListed": 861, "diskOpen": True}
        self.assertEqual(atlas_hero.counts_problems(good), [])
        self.assertEqual(atlas_hero.counts_problems({**good, "liveDrawn": 0, "liveListed": 0}), [])
        for broken in ({"roadmapsDrawn": 100}, {"stars": 0}, {"diskItemsDrawn": 0}, {"liveDrawn": 0}, {"diskOpen": False}):
            self.assertNotEqual(atlas_hero.counts_problems({**good, **broken}), [], broken)


if __name__ == "__main__":
    unittest.main()
