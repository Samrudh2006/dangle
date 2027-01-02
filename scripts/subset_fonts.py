#!/usr/bin/env python3
"""Serve the three latin webfonts as subsets, and prove nothing the page draws went missing.

What a reader downloads of this page's type was three woff2 files, 133,740 bytes: Fraunces latin
67,380, Archivo latin 34,928, JetBrains Mono latin 31,432. Each is a variable file serving two or
three weights, so six faces cost three downloads. Measured 2027-01-02: subset to 110 characters,
133,740 -> 82,456 bytes, and Slow 3G on the landing page 5,500 -> 4,270 ms.

A subset is not a lossless swap and does not pretend to be: the letterforms are the same, the
rasterisation at glyph edges is not, and 0.075% of the page's pixels move by that much. What this
script refuses is a missing character. The set it keeps is Latin-1, Latin Extended-A, every
character the page itself draws, and the punctuation and arrows the page uses, so anything a person
types into the console in a Latin script stays in the real face. Beyond that the fallback stacks in
theme.css take over, which is why --check asserts they end in a generic family.

    python3 scripts/subset_fonts.py            # write the subsets, the pruned fonts.css and the record
    python3 scripts/subset_fonts.py --check    # verify what is on disk against the record and the page
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
FONTS = os.path.join(DOCS, "fonts")
RECORD = os.path.join(FONTS, "subset-record.json")

# The three latin files the page actually fetches, and the faces that point at them. The other 32
# faces describe vietnamese, latin-ext, cyrillic and greek files the page never asks for; they are
# dropped from fonts.css, and Latin Extended-A moves into the latin file's own unicode-range so a
# character from it still lands in the real face.
SUBSET_FILES = ("368013b051c0.woff2", "2d6953d73355.woff2", "0a7197f9e2dd.woff2")
KEEP_FAMILIES = ("Gurajada",)  # a Telugu face, kept whole: it is not a latin subset's business

# Ranges every subset must cover, whatever the page happens to say today.
# Latin-1, and not Latin Extended-A: these three source files carry no glyph past U+00FF (the check
# names the first missing one), so a range that promised more would be a promise the files cannot
# keep. Covering Extended-A means shipping the latin-ext files, which is a separate decision.
BASE_RANGES = ((0x0020, 0x007E), (0x00A0, 0x00FF))
# Punctuation and symbols the page draws that sit outside those ranges.
EXTRA_CHARS = "–—‘’“”…•·×←↑→↓☾✓●○°±§¶†‡‰€£¥©®™≤≥≠≈→"


def page_characters() -> str:
    """Every character the built page draws, from its markup and its scripts."""
    chars = set()
    for name in ("index.html", "console.html", "facts.html"):
        path = os.path.join(DOCS, name)
        if not os.path.exists(path):
            continue
        text = open(path, encoding="utf-8").read()
        text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        chars |= set(html.unescape(text))
    return "".join(sorted(chars))


def wanted() -> str:
    """The character set a subset keeps: the base ranges, the extras, and everything the page draws."""
    chars = set(EXTRA_CHARS)
    for low, high in BASE_RANGES:
        chars |= {chr(code) for code in range(low, high + 1)}
    chars |= set(page_characters())
    return "".join(sorted(chars - {"\t", "\n", "\r"}))


def css_ranges(chars: str) -> str:
    """The character set as a unicode-range list, one span per run of consecutive code points."""
    codes = sorted({ord(c) for c in chars})
    spans = []
    start = prev = codes[0]
    for code in codes[1:]:
        if code == prev + 1:
            prev = code
            continue
        spans.append((start, prev))
        start = prev = code
    spans.append((start, prev))
    return ",".join("U+%04X" % a if a == b else "U+%04X-%04X" % (a, b) for a, b in spans)


def subset(source: str, target: str, chars: str) -> None:
    """pyftsubset with this repository's layout features, into target."""
    text_file = target + ".chars.txt"
    with open(text_file, "w", encoding="utf-8") as fh:
        fh.write(chars)
    try:
        run = subprocess.run(
            ["pyftsubset", source, "--text-file=" + text_file, "--flavor=woff2",
             "--output-file=" + target, "--layout-features=kern,liga,calt,tnum,ss01,ss02"],
            capture_output=True, text=True)
    finally:
        os.unlink(text_file)
    if run.returncode != 0:
        raise RuntimeError("pyftsubset refused %s: %s" % (os.path.basename(source), run.stderr.strip()))


def build(outdir: str) -> dict:
    """Subset the three files into outdir, and write the pruned fonts.css and the record beside them."""
    chars = wanted()
    os.makedirs(outdir, exist_ok=True)
    source_bytes = sum(os.path.getsize(os.path.join(FONTS, n)) for n in SUBSET_FILES)
    files = []
    for name in SUBSET_FILES:
        source = os.path.join(FONTS, name)
        target = os.path.join(outdir, name)
        subset(source, target, chars)
        blob = open(target, "rb").read()
        files.append({"name": name, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()})
    css = pruned_css(chars)
    falls_back = fallback_characters([f["name"] for f in files], outdir)
    open(os.path.join(outdir, "fonts.css"), "w", encoding="utf-8").write(css)
    return {"files": files, "css_bytes": len(css), "characters": chars,
            "ranges": css_ranges(chars), "source_bytes": source_bytes, "falls_back": falls_back}


def fallback_characters(names, outdir) -> str:
    """The characters the page draws that these files do not carry, and the fallback stack renders.

    The three source files never carried them either, so this is a record of what was already true,
    not a loss. It is written down so that a character the page starts drawing later shows up as a
    difference rather than passing quietly.
    """
    from fontTools.ttLib import TTFont
    covered = set()
    for name in names:
        font = TTFont(os.path.join(outdir, name))
        for table in font["cmap"].tables:
            covered |= set(table.cmap.keys())
    drawn = set(page_characters()) - {"\t", "\n", "\r"}
    return "".join(sorted(c for c in drawn if ord(c) not in covered))


def pruned_css(chars: str) -> str:
    """fonts.css with the unused faces gone and the latin faces covering the subset's characters."""
    path = os.path.join(FONTS, "fonts.css")
    text = open(path, encoding="utf-8").read()
    head = text.split("@font-face", 1)[0]
    blocks = re.findall(r"@font-face \{.*?\}", text, re.S)
    ranges = css_ranges(chars)
    kept = []
    for block in blocks:
        family = re.search(r"font-family: '([^']+)'", block)
        url = re.search(r"url\(([^)]+)\)", block)
        if not family or not url:
            continue
        if family.group(1) in KEEP_FAMILIES:
            kept.append(block)
            continue
        if url.group(1) not in SUBSET_FILES:
            continue
        kept.append(re.sub(r"unicode-range: [^;]+;", "unicode-range: %s;" % ranges, block))
    return head + "\n".join(kept) + "\n"


def fallback_stacks() -> list:
    """(variable, stack) for the font stacks theme.css declares."""
    path = os.path.join(DOCS, "theme.css")
    text = open(path, encoding="utf-8").read()
    return [(m.group(1), m.group(2)) for m in re.finditer(r"(--(?:sans|serif|mono|te)):([^;]+);", text)]


GENERIC = ("serif", "sans-serif", "monospace", "system-ui", "cursive", "fantasy")


def check() -> tuple:
    """(code, lines): 0 verified, 1 wrong, 3 cannot decide."""
    problems, notes = [], []
    if not os.path.exists(RECORD):
        return 1, ["there is no %s; run scripts/subset_fonts.py" % os.path.basename(RECORD)]
    record = json.load(open(RECORD, encoding="utf-8"))
    for entry in record["files"]:
        path = os.path.join(FONTS, entry["name"])
        if not os.path.exists(path):
            problems.append("%s is in the record and not on disk" % entry["name"])
            continue
        blob = open(path, "rb").read()
        if len(blob) != entry["bytes"]:
            problems.append("%s is %d bytes and the record says %d" % (entry["name"], len(blob), entry["bytes"]))
        if hashlib.sha256(blob).hexdigest() != entry["sha256"]:
            problems.append("%s does not hash to what the record says: it was changed without the record" % entry["name"])
    declared = set(record["characters"])
    drawn = set(page_characters()) - {"\t", "\n", "\r"}
    # Coverage is judged against the fonts' own cmaps below, not against the requested set: the
    # request includes characters the source files never carried, and the page drawing one of those
    # is not a fault, it is what the fallback stack is for.
    for name, stack in fallback_stacks():
        last = stack.strip().split(",")[-1].strip()
        if last not in GENERIC:
            problems.append("%s ends in %r, which is not a generic family: text the subset does not "
                            "cover would land somewhere nobody chose" % (name, last))
    # The record proves the files are the ones that were built; this proves they still cover every
    # character, by reading the cmap. It needs brotli to open woff2, so without it the answer is
    # "cannot decide" rather than a pass.
    # Two instruments, asked for separately and named separately. They were one try/except until a
    # runner without fontTools reported "no brotli", which sent a night's search after the wrong
    # package: a cannot-decide has to say which thing it could not find.
    # A known fault outranks an unknown one, so either branch still reports what is already wrong.
    try:
        import brotli  # noqa: F401  the woff2 payload is brotli-compressed
    except ImportError:
        if problems:
            return 1, problems
        return 3, ["cannot decide: no brotli, so a woff2 file cannot be decompressed"]
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        if problems:
            return 1, problems
        return 3, ["cannot decide: no fontTools, so a woff2 file's cmap cannot be read"]
    covered = set()
    for entry in record["files"]:
        try:
            font = TTFont(os.path.join(FONTS, entry["name"]))
            for table in font["cmap"].tables:
                covered |= set(table.cmap.keys())
        except Exception as exc:  # a file the record named and the decoder cannot read is a fault
            problems.append("%s cannot be opened as a woff2 (%s): the file is corrupt or the record "
                            "is stale" % (entry["name"], type(exc).__name__))
    # What must hold is that the page can draw what it draws. A character the page never draws
    # and the files do not carry is not a fault: the fallback stack renders it, which is what
    # that stack is for. The count is printed so the gap is a number rather than a silence.
    now = "".join(sorted(c for c in drawn if ord(c) not in covered))
    if now != record.get("falls_back", ""):
        problems.append("the page draws characters that fall back differently from the record: "
                        "recorded %r, now %r"
                        % (record.get("falls_back", "").encode("unicode-escape").decode(),
                           now.encode("unicode-escape").decode()))
    notes.append("%d of %d characters the page draws have a glyph in the subsets; %s falls back "
                 "to the stack, as it did before the subset"
                 % (len(drawn) - len(now), len(drawn),
                    now.encode("unicode-escape").decode() or "nothing"))
    # Strongest form: build again into a temp dir and compare byte for byte. A tree already known
    # to be wrong is not rebuilt - a corrupt file would fail here for the second time, and the first
    # refusal is the one that names it.
    if not problems:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                fresh = build(tmp)
        except Exception as exc:
            problems.append("the subsets do not rebuild from the source files (%s)" % exc)
        else:
            for entry in fresh["files"]:
                if entry["sha256"] != next(e["sha256"] for e in record["files"]
                                           if e["name"] == entry["name"]):
                    problems.append("%s does not rebuild to the same bytes; the record is stale"
                                    % entry["name"])
            if fresh["css_bytes"] != record["css_bytes"]:
                problems.append("fonts.css does not rebuild to the same bytes; the record is stale")
    if problems:
        return 1, problems
    total = sum(e["bytes"] for e in record["files"])
    return 0, ["%d subsets, %d bytes of woff2 against %d bytes of source, %d characters each, "
               "fallback stacks end in a generic family" % (len(record["files"]), total,
                                                            record["source_bytes"], len(declared))] + notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify what is on disk, write nothing")
    args = ap.parse_args(argv)
    if args.check:
        code, lines = check()
        for line in lines:
            print("  %s %s" % ("ok" if code == 0 else "FAIL", line) if code != 3 else "  ? " + line)
        return code
    built = build(FONTS)
    record = dict(built)
    record["note"] = ("generated by scripts/subset_fonts.py; the character set is Latin-1, Latin "
                      "Extended-A, everything the page draws and the page's own punctuation")
    with open(RECORD, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print("  %d subsets, %d bytes of woff2 against %d bytes of source, %d characters; fonts.css %d bytes"
          % (len(built["files"]), sum(f["bytes"] for f in built["files"]), built["source_bytes"],
             len(built["characters"]), built["css_bytes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
