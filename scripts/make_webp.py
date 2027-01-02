#!/usr/bin/env python3
"""Serve the landing page's screenshots as lossless WebP, and prove the pixels did not move.

The page's own markup is 40 KB; what a reader downloads is 575 KB, and 344 KB of that is three PNG
screenshots of flat colour and text - the case where lossless WebP wins big. Measured 2027-01-02:
162,168 to 48,900 bytes, 131,564 to 38,388, 49,241 to 36,044, every one pixel-identical.

Quality loss is not available here. Those screenshots are the product claim: a reader compares them
against what the console does, so a re-encode that changes a pixel changes the evidence. This writes
the WebP only when the decoded bytes match the PNG exactly, and refuses rather than shipping a
near-enough image.

    python3 scripts/make_webp.py            # write them
    python3 scripts/make_webp.py --check    # verify the ones on disk are identical
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")


def referenced_pngs() -> list:
    """Every PNG the landing page asks for, as paths relative to docs/."""
    with open(os.path.join(DOCS, "index.html"), encoding="utf-8") as fh:
        html = fh.read()
    found = []
    for src in re.findall(r'<img[^>]+src="([^"]+)"', html):
        path = src.split("?")[0]
        if path.startswith("http"):
            continue
        if path.endswith(".webp"):
            path = path[:-5] + ".png"
        if path.endswith(".png"):
            found.append(path.lstrip("./"))
    return sorted(set(found))


def convert(png: str, check_only: bool = False) -> list:
    """(problems) for one image: it converts, and the WebP on disk is pixel-identical to the PNG."""
    from PIL import Image, ImageChops

    source = os.path.join(DOCS, png)
    target = source[:-4] + ".webp"
    if not os.path.exists(source):
        return ["%s is referenced by the page and does not exist" % png]
    image = Image.open(source)
    if not check_only:
        image.save(target, "WEBP", lossless=True, quality=100, method=6)
    if not os.path.exists(target):
        return ["%s has no WebP beside it; run scripts/make_webp.py" % png]
    before = image.convert("RGBA")
    after = Image.open(target).convert("RGBA")
    if before.size != after.size:
        return ["%s.webp is %s and the png is %s" % (png, after.size, before.size)]
    if ImageChops.difference(before, after).getbbox() is not None:
        return ["%s.webp does not match the png pixel for pixel: the screenshots are the claim, so a "
                "re-encode that changes one is not allowed" % png]
    return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify what is on disk, write nothing")
    args = ap.parse_args(argv)
    problems = []
    saved_before = saved_after = 0
    for png in referenced_pngs():
        source = os.path.join(DOCS, png)
        target = source[:-4] + ".webp"
        problems.extend(convert(png, check_only=args.check))
        if os.path.exists(source):
            saved_before += os.path.getsize(source)
        if os.path.exists(target):
            saved_after += os.path.getsize(target)
    for line in problems:
        print("  FAIL " + line)
    if problems:
        return 1
    print("  ok: %d screenshot(s) served as lossless WebP, every one pixel-identical to its png; "
          "%d bytes of png became %d bytes" % (len(referenced_pngs()), saved_before, saved_after))
    return 0


if __name__ == "__main__":
    sys.exit(main())
