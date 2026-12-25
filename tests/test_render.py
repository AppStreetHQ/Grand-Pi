import os
import tempfile
import unittest

try:
    import pygame  # noqa: F401
    HAVE_PYGAME = True
except ImportError:  # the sim doesn't need pygame; skip display tests without it
    HAVE_PYGAME = False


@unittest.skipUnless(HAVE_PYGAME, "pygame-ce not installed")
class RenderSmokeTests(unittest.TestCase):
    def test_headless_screenshots(self):
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        from formulazero.render import app
        with tempfile.TemporaryDirectory() as d:
            for tid in ("neon-strip", "grauwald-ring", "harbour", "boulevard", "airfield", "hills", "moon", "park", "oval", "sleigh"):
                paths = app.screenshots(tid, [-3, 30], d, laps=2, seed=1)
                self.assertEqual(len(paths), 2)
                for p in paths:
                    self.assertGreater(os.path.getsize(p), 10_000)

    def test_every_venue_style_bakes(self):
        """Scenery is normally loaded from the shipped background.png; bake it fresh to exercise the code."""
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        from formulazero.render.venue import H, W, _Baker
        from formulazero.sim.track import list_tracks, load_track
        for tid in list_tracks():
            surf = _Baker(load_track(tid)).bake()
            self.assertEqual(surf.get_size(), (W, H), tid)


if __name__ == "__main__":
    unittest.main()
