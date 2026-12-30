#!/usr/bin/env python3
"""Write a file that a page reads without ever leaving half of it behind.

A writer that opens its target and is killed between the truncate and the fill leaves a prefix of the
new text: a 60%-written page that still draws its header and has lost its footer and its script, which
is worse than an empty file because it looks like a page. beaconhunter measured the class on 2026-12-30:
a plain open(path, "w") killed mid-write left a prefix in 5 of 5 rounds, and a write to a temporary file
beside the target followed by os.replace left the target intact in 5 of 5.

So every tracked file this repository writes goes through here: the text lands in a temporary file in
the same directory, is flushed and fsynced, and is moved onto the target with os.replace, which is
atomic on one filesystem. A reader sees either the old file or the new one, never a prefix.

    from atomic_io import write_text, write_json
"""
from __future__ import annotations

import json
import os
import tempfile


def write_text(path: str, text: str, encoding: str = "utf-8") -> None:
    """Replace path with text atomically: a full temporary file, then one rename."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=directory, prefix=".atomic-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding=encoding) as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
    except BaseException:
        # Nothing partial is left beside the target, and the target is untouched.
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    # The rename is durable only once the directory entry is: fsync the directory too, so a crash
    # after the rename cannot leave the old name pointing at a file that is gone.
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


class open_text:
    """A file-like target that replaces path atomically when the block exits cleanly.

    For a writer that builds its output in pieces - a header, then a row per record, then a footer -
    rewriting the body would be a change to the measurement, not to how it is saved. This keeps the
    body and moves only where the bytes land: the block writes to a temporary file beside the target,
    and os.replace makes it the target in one step, or leaves the target untouched if the block raises.
    """

    def __init__(self, path: str, encoding: str = "utf-8"):
        self.path = path
        self.encoding = encoding

    def __enter__(self):
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        os.makedirs(directory, exist_ok=True)
        handle, self.temporary = tempfile.mkstemp(dir=directory, prefix=".atomic-", suffix=".tmp")
        self.fh = os.fdopen(handle, "w", encoding=self.encoding)
        return self.fh

    def __exit__(self, kind, value, traceback):
        try:
            if kind is None:
                self.fh.flush()
                os.fsync(self.fh.fileno())
        finally:
            self.fh.close()
        if kind is not None:
            try:
                os.unlink(self.temporary)
            except OSError:
                pass
            return False
        os.replace(self.temporary, self.path)
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        try:
            fd = os.open(directory, os.O_RDONLY)
        except OSError:
            return False
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)
        return False


def write_json(path: str, data, indent: int = 1, sort_keys: bool = False) -> None:
    """Replace path with data as JSON, newline-terminated, atomically."""
    write_text(path, json.dumps(data, indent=indent, sort_keys=sort_keys) + "\n")
