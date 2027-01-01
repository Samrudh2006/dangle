"""The hero's first frame, held to the case where no canvas can draw.

The standard's rule is that the static SVG is the first frame and the canvas only appears after a frame
has drawn. The fault it guards against is the opposite: a canvas laid over the image at full opacity
with nothing painted on it, which hides the hero behind an empty layer. This box has no WebGL context,
so that is the live state here and the verdict has to refuse it.

The measurements are dicts, so these cases hand the verdict the shapes it will meet rather than driving
a browser: a static frame that loaded, a canvas hidden where nothing can draw, and the three ways it can
be wrong.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_hero_frame  # noqa: E402


def measured(**kw):
    base = {"has_img": True, "has_canvas": True, "img_complete": True, "img_width": 940,
            "img_box": [1064, 702], "canvas_opacity": "0", "canvas_attr": [940, 620],
            "data_gl": None, "webgl_available": False, "reduced": False}
    base.update(kw)
    return base


class HeroFrame(unittest.TestCase):
    def test_the_static_frame_with_no_context_and_a_hidden_canvas_is_accepted(self):
        self.assertEqual(check_hero_frame.hero_problems(measured()), [])

    def test_a_canvas_visible_where_nothing_can_draw_is_refused(self):
        problems = check_hero_frame.hero_problems(measured(canvas_opacity="1"))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("would cover the static frame", problems[0])

    def test_a_context_that_never_drew_is_refused(self):
        problems = check_hero_frame.hero_problems(
            measured(webgl_available=True, canvas_opacity="0", data_gl=None))
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(any("recorded no dimensions" in p for p in problems), problems)

    def test_a_context_that_drew_and_faded_in_is_accepted(self):
        self.assertEqual(check_hero_frame.hero_problems(
            measured(webgl_available=True, canvas_opacity="1", data_gl="940x620")), [])

    def test_a_page_with_no_static_image_is_refused(self):
        problems = check_hero_frame.hero_problems(measured(has_img=False))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("no static hero image", problems[0])

    def test_an_image_that_did_not_load_is_refused(self):
        problems = check_hero_frame.hero_problems(measured(img_complete=False, img_width=0))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("did not load", problems[0])


if __name__ == "__main__":
    unittest.main()
