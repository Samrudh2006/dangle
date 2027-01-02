"""The visual guard has to refuse a section that promises a visual and does not render one.

check_section_visuals.py is the guard on the claim "this section has a chart". It reads the built
page and counts visuals inside each section's own bounds. Nothing had ever made it fail, and the
census counted it as the last guard with no case.

The cases copy the real docs/index.html and break one thing in each copy, because a page written
here would prove the guard agrees with a page nobody ships. Each copy is built by string surgery
that asserts it matched, so a case cannot quietly become a copy of the real page and pass. The
first four break what the guard already refused: a section that lost its figure, a section the
page no longer has, a section renamed out of the map, and a page that is not there. The rest
break what it did not: a chart left inside an HTML comment, a chart figure whose bars were
emptied, a screenshot figure whose img lost its src, an svg with nothing between its tags, and a
page with no sections at all. Each of those counted as a present visual before, and each of them
reads to a person as a caption with nothing under it.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_section_visuals  # noqa: E402

PAGE = os.path.join(ROOT, "docs", "index.html")

# The surgery's own patterns. A mutation defined by the guard's regexes would be the guard checking
# its own reading of the page; these are written here so the case breaks the page, not the guard.
SECTION = re.compile(r"<section([^>]*)>(.*?)</section>", re.S)
FIGURE = re.compile(r'<figure class="(chart|shot)[^"]*"[^>]*>(.*?)</figure>', re.S)
# The src of whatever image the figure carries, named by its attribute rather than by the file it
# happens to point at: the asset pipeline renames images (PNG to WebP was the first rename), and a
# case pinned to a filename stops breaking the page and starts failing the build instead.
SRC_ATTR = re.compile(r'\bsrc="[^"]*"', re.I)
# The hero's visual is not a figure any more: it is the provider-space stage, an image with a
# canvas laid over it. The case that removes a section's visual has to remove the thing the page
# actually carries, or it proves nothing about the guard.
STAGE = re.compile(r'<div class="hero-stage">.*?</div>', re.S)
BAR = re.compile(r'<span class="bar')


def page_text() -> str:
    with open(PAGE, encoding="utf-8") as fh:
        return fh.read()


def section_spans(html: str):
    """(id, open start, body start, body end, close end) for every section, in page order."""
    out = []
    for match in SECTION.finditer(html):
        ids = re.search(r'id="([^"]+)"', match.group(1))
        out.append((ids.group(1) if ids else "", match.start(), match.start(2),
                    match.end(2), match.end()))
    return out


def span(html: str, name: str):
    """The section the guard calls by this name. The hero carries no id: the guard names it by
    position, so this helper does too."""
    for sid, open_start, body_start, body_end, close_end in section_spans(html):
        if sid == name or (name == "hero" and sid == ""):
            return open_start, body_start, body_end, close_end
    raise AssertionError("the shipped page has no section %r to break" % name)


def body_of(html: str, name: str) -> str:
    _, body_start, body_end, _ = span(html, name)
    return html[body_start:body_end]


def with_body(html: str, name: str, new_body: str) -> str:
    _, body_start, body_end, _ = span(html, name)
    return html[:body_start] + new_body + html[body_end:]


def replace_once(text: str, old: str, new: str) -> str:
    """A mutation that did not match is not a mutation: assert it landed."""
    assert old in text, "the surgery target is not on the page: %r" % old[:80]
    return text.replace(old, new, 1)


def break_page(changer) -> str:
    """The real page, written to a temp file with one thing changed."""
    text = changer(page_text())
    path = os.path.join(mkcase(), "index.html")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return path


def run(guard, page: str):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--page", page])
    return code, out.getvalue()


class SectionVisuals(unittest.TestCase):
    def test_the_real_page_is_accepted(self):
        code, printed = run(check_section_visuals, PAGE)
        self.assertEqual(code, 0, printed)

    def test_a_section_that_lost_its_visual_is_refused(self):
        def strip_hero(text):
            body = body_of(text, "hero")
            visual = FIGURE.search(body) or STAGE.search(body)
            assert visual, "the hero section carries no visual to remove"
            return with_body(text, "hero", body.replace(visual.group(0), "", 1))

        code, printed = run(check_section_visuals, break_page(strip_hero))
        self.assertNotEqual(code, 0, "a hero with no capture was accepted: %s" % printed)
        self.assertIn("MISSING section 'hero'", printed)

    def test_a_section_the_page_no_longer_has_is_refused(self):
        def drop_limits(text):
            open_start, _, _, close_end = span(text, "limits")
            return text[:open_start] + text[close_end:]

        code, printed = run(check_section_visuals, break_page(drop_limits))
        self.assertNotEqual(code, 0, "a page without the limits section was accepted: %s" % printed)
        self.assertIn("GONE section 'limits'", printed)

    def test_a_section_nested_inside_another_is_refused(self):
        """A flat map over nested tags reports sections the page does not have."""
        def nest(text):
            body = body_of(text, "fp")
            return with_body(text, "fp", body + '<section id="inner"><p>nested</p></section>')

        code, printed = run(check_section_visuals, break_page(nest))
        self.assertNotEqual(code, 0, "a page with nested sections was read as flat: %s" % printed)
        self.assertIn("NESTED", printed)

    def test_an_unclosed_section_is_refused(self):
        def unclose(text):
            open_start, _, _, close_end = span(text, "run")
            section = text[open_start:close_end]
            assert section.endswith("</section>")
            return text[:open_start] + section[:-len("</section>")] + text[close_end:]

        code, printed = run(check_section_visuals, break_page(unclose))
        self.assertNotEqual(code, 0, "a page with an unclosed section was accepted: %s" % printed)
        self.assertIn("UNBALANCED", printed)

    def test_a_section_renamed_out_of_the_map_is_refused(self):
        code, printed = run(check_section_visuals, break_page(lambda text: replace_once(
            text, '<section id="measured"', '<section id="measured-2027"')))
        self.assertNotEqual(code, 0, "an unmapped section id was accepted: %s" % printed)
        self.assertIn("UNNAMED", printed)
        self.assertIn("GONE section 'measured'", printed)

    def test_a_page_that_is_not_there_is_refused_with_a_sentence(self):
        code, printed = run(check_section_visuals, os.path.join(mkcase(), "absent.html"))
        self.assertNotEqual(code, 0, "a missing page was accepted: %s" % printed)
        self.assertIn("MISSING there is no page at", printed)

    def test_a_chart_left_in_a_comment_is_refused(self):
        """The bytes still name a chart; the reader sees nothing. This counted before."""
        def comment_out(text):
            body = body_of(text, "measured")
            figure = FIGURE.search(body)
            assert figure, "the measured section carries no figure to comment out"
            return with_body(text, "measured",
                             body.replace(figure.group(0), "<!--%s-->" % figure.group(0), 1))

        code, printed = run(check_section_visuals, break_page(comment_out))
        self.assertNotEqual(code, 0, "a commented-out chart was accepted as a visual: %s" % printed)
        self.assertIn("MISSING section 'measured'", printed)

    def test_a_chart_figure_emptied_of_its_bars_is_refused(self):
        """The figure is there and the caption is there; nothing is drawn under it."""
        def empty_chart(text):
            body = body_of(text, "fp")
            figure = FIGURE.search(body)
            assert figure, "the fp section carries no figure to empty"
            stripped = BAR.sub('<span class="taken-out"', figure.group(0))
            assert "class=\"bar" not in stripped, "the bars survived the surgery"
            return with_body(text, "fp", body.replace(figure.group(0), stripped, 1))

        code, printed = run(check_section_visuals, break_page(empty_chart))
        self.assertNotEqual(code, 0, "a chart figure with no bars was accepted: %s" % printed)
        self.assertIn("EMPTY section 'fp' carries a chart figure with no bar", printed)

    def test_a_screenshot_figure_with_no_source_is_refused(self):
        def lose_src(text):
            body = body_of(text, "run")
            figure = FIGURE.search(body)
            assert figure, "the run section carries no figure to break"
            broken, emptied = SRC_ATTR.subn('src=""', figure.group(0), count=1)
            assert emptied == 1, "the run section's figure carries no src attribute to empty"
            return with_body(text, "run", body.replace(figure.group(0), broken, 1))

        code, printed = run(check_section_visuals, break_page(lose_src))
        self.assertNotEqual(code, 0, "a capture with an empty src was accepted: %s" % printed)
        self.assertIn("no image source", printed)

    def test_an_svg_with_nothing_in_it_is_refused(self):
        """An empty svg is a tag, not a drawing, and it counted as one."""
        def empty_svg(text):
            body = body_of(text, "fp")
            figure = FIGURE.search(body)
            assert figure, "the fp section carries no figure to swap"
            return with_body(text, "fp", body.replace(figure.group(0), "<svg></svg>", 1))

        code, printed = run(check_section_visuals, break_page(empty_svg))
        self.assertNotEqual(code, 0, "an empty svg was accepted as the section's visual: %s" % printed)
        self.assertIn("EMPTY section 'fp' carries an svg with nothing between its tags", printed)

    def test_a_page_with_no_sections_is_refused(self):
        code, printed = run(check_section_visuals, break_page(lambda text: "<!doctype html><html></html>"))
        self.assertNotEqual(code, 0, "an empty page was accepted: %s" % printed)
        self.assertIn("GONE section 'hero'", printed)


if __name__ == "__main__":
    unittest.main()
