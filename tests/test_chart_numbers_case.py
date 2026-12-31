"""A chart's numbers and its bar widths have to be the record's, and the guard has to say so.

check_chart_numbers.py exists because a guard on the figure is not a guard on the picture of the figure:
on 29 December the page's charts were hand-written HTML, every number in them was also a figure with a
source, the figures guard was green - and none of it read the chart. Changing a row's number from 2 to 3
left all thirty guards green.

The cases copy the real page, because that is where the charts are, and mutate the copy: the guard reads
the records from the repository and the page from the path it is given, so a copy is exactly the fault a
hand-edited row would be, without touching the page that ships.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_chart_numbers  # noqa: E402

PAGE = os.path.join(ROOT, "docs", "index.html")
ROW = re.compile(r'(<span class="n">)([\d,]+)(</span>)')


def copy_page():
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    handle = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8",
                                         newline="")
    handle.write(html)
    handle.close()
    return handle.name, html


class ChartNumbers(unittest.TestCase):
    def test_the_real_page_is_accepted(self):
        problems, charts, rows = check_chart_numbers.check(PAGE)
        self.assertEqual(problems, [])
        self.assertGreater(charts, 0, "no charts were read, so a pass would mean nothing")
        self.assertGreater(rows, 0, "no rows were read, so a pass would mean nothing")

    def test_a_number_that_does_not_match_its_record_is_refused(self):
        path, html = copy_page()
        match = ROW.search(html)
        self.assertIsNotNone(match, "the page has no chart row to mutate")
        was = match.group(2)
        bumped = str(int(was.replace(",", "")) + 1)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(html[:match.start(2)] + bumped + html[match.end(2):])
        problems, _charts, _rows = check_chart_numbers.check(path)
        self.assertTrue(problems, "a chart row whose number moved was accepted")
        self.assertTrue(any("NUMBER" in line or "number" in line.lower() for line in problems),
                        problems)
        self.assertIn(bumped, " ".join(problems), "the refusal does not name the number it read")
        os.unlink(path)

    def test_a_width_that_is_not_the_rows_share_is_refused(self):
        path, html = copy_page()
        # Inside a chart, not the first width on the page: the page has progress bars too, and a guard on
        # the charts is not a guard on those. Mutating the wrong one proves nothing.
        figure = check_chart_numbers.FIGURE.search(html)
        self.assertIsNotNone(figure, "the page has no chart to mutate")
        match = re.search(r'width:\s*([\d.]+)%', figure.group(2))
        self.assertIsNotNone(match, "the chart has no bar width to mutate")
        match = re.search(r'width:\s*([\d.]+)%', html[figure.start(2):])
        offset = figure.start(2)
        wider = "%.1f" % (float(match.group(1)) + 7.0)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(html[:offset + match.start(1)] + wider + html[offset + match.end(1):])
        problems, _charts, _rows = check_chart_numbers.check(path)
        self.assertTrue(problems, "a bar drawn at the wrong width was accepted")
        os.unlink(path)

    def test_a_chart_that_names_no_record_is_refused(self):
        path, html = copy_page()
        figure = check_chart_numbers.FIGURE.search(html)
        self.assertIsNotNone(figure, "the page has no chart to mutate")
        body = figure.group(2)
        caption = re.search(r"<figcaption>(.*?)</figcaption>", body, re.S)
        self.assertIsNotNone(caption, "the chart has no caption to mutate")
        start = figure.start(2) + caption.start(1)
        end = figure.start(2) + caption.end(1)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(html[:start] + "A chart of nothing in particular" + html[end:])
        problems, _charts, _rows = check_chart_numbers.check(path)
        self.assertTrue(problems, "a chart naming no record was accepted")
        os.unlink(path)


if __name__ == "__main__":
    unittest.main()
