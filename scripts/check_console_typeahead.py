#!/usr/bin/env python3
"""A reader may type while the runtime starts, and no keystroke is lost.

The console takes about three seconds to start a Python runtime, and the field is the first thing a
reader reaches for. It is not disabled while the engine boots, so the honest question is whether what
they type survives: a field that accepts input and silently drops it is worse than a spinner, because
the reader believes they have been heard.

This asks the page: type into #host before the engine is ready, wait for it, and compare the value.
It also asserts the waiting state is visible - the status pill says what is happening and the run
button is disabled until the engine can answer - so a page that swallowed the keystrokes cannot pass
by looking calm.

    python3 scripts/check_console_typeahead.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../bench")
try:
    from console_inputs import Browser, free_port  # noqa: E402
except ModuleNotFoundError as exc:
    print("  COULD NOT CHECK this guard drives the built page in headless Chrome and cannot import "
          "%r; install websocket-client to run it" % exc.name)
    print("  COULD NOT CHECK this is not a verdict - nothing was measured")
    sys.exit(3)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_grid_display import instrument_available  # noqa: E402

# A hostname the page accepts, not a placeholder: the page disables the run button for input it
# cannot look up, so a guard that types nonsense and then demands an enabled button is testing
# its own nonsense. Measured 2027-01-02.
TYPED = "typed-while-the-engine-was-starting.example.com"

TYPING_JS = """(() => {
  const el = document.getElementById('host');
  const status = document.getElementById('status');
  const run = document.getElementById('run');
  const before = status ? status.textContent : '';
  if (!el) return {error: 'no #host field on the page'};
  el.value = "%s";
  el.dispatchEvent(new Event('input', {bubbles: true}));
  return {typed: el.value, status_before_ready: before, run_disabled_while_booting: !!run.disabled,
          field_disabled: !!el.disabled};
})()""" % TYPED

AFTER_JS = """(() => {
  const el = document.getElementById('host');
  const run = document.getElementById('run');
  return {value: el ? el.value : null, run_disabled: run ? !!run.disabled : null,
          status: (document.getElementById('status') || {}).textContent || ''};
})()"""


def problems(before: dict, after: dict) -> list:
    """What is wrong with the type-ahead, in sentences. Pure, so a case can hand it a lost keystroke."""
    before, after = before or {}, after or {}
    if before.get("error"):
        return [before["error"]]
    out = []
    if before.get("typed") != TYPED:
        out.append("the field did not take the text typed during boot: %r" % before.get("typed"))
    if before.get("field_disabled"):
        out.append("the field is disabled while the engine starts, so the reader cannot type during "
                   "the wait - which is most of the three seconds")
    if not before.get("run_disabled_while_booting"):
        out.append("the run button is enabled before the engine is ready, so a click during boot "
                   "would either fail silently or queue behind a runtime that is not there")
    if not (before.get("status_before_ready") or "").strip():
        out.append("the status pill says nothing while the engine starts, so a reader has no way to "
                   "know what they are waiting for")
    if after.get("value") != TYPED:
        out.append("the text typed during boot was lost when the engine became ready: %r"
                   % after.get("value"))
    if after.get("run_disabled"):
        out.append("the run button is still disabled after the engine reported ready")
    return out


def main() -> int:
    if not instrument_available():
        print("  COULD NOT CHECK headless Chrome is not on this box, so nothing was typed")
        print("  COULD NOT CHECK this is not a verdict - nothing was measured")
        return 3
    port = free_port()
    import subprocess
    import time
    server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--directory", os.path.join(ROOT, "docs")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    before = after = None
    why = None
    try:
        time.sleep(0.6)
        url = "http://127.0.0.1:%d/console.html" % port
        browser = None
        try:
            browser = Browser(1440, 900)
            browser.goto(url)
            before = browser.evaluate(TYPING_JS)
            deadline = time.time() + 60
            while time.time() < deadline:
                # "engine ready", not "ready": the pill's own boot sentence says "the button enables
                # when it is ready", so a substring test for "ready" matched the wait it was meant to
                # wait out. Measured 2027-01-02, on the copy change that added that sentence.
                now = browser.evaluate("(document.getElementById('status')||{}).textContent || ''")
                if "engine ready" in now:
                    break
                time.sleep(0.1)
            # The page flips the pill and enables the button in the same tick, but a guard that reads
            # the instant it sees "ready" can catch the interval between them and call a working page
            # broken. Measured 2027-01-02, on this guard's first run after the copy change. Two
            # seconds is far longer than the gap and far shorter than a hang.
            deadline = time.time() + 2.0
            after = browser.evaluate(AFTER_JS)
            while time.time() < deadline and after.get("run_disabled"):
                time.sleep(0.05)
                after = browser.evaluate(AFTER_JS)
        except Exception as exc:  # noqa: BLE001 - a page that never loads is a verdict
            why = "%s: %s" % (type(exc).__name__, str(exc)[:160])
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception:  # noqa: BLE001
                    pass
    finally:
        server.terminate()
    if before is None or after is None:
        print("  COULD NOT CHECK the page was never read: %s" % why)
        print("  COULD NOT CHECK this is not a verdict - nothing was measured")
        return 3
    print("  status while booting: %r" % (before.get("status_before_ready") or "")[:80])
    print("  typed during boot:    %r" % before.get("typed"))
    print("  value after ready:    %r" % after.get("value"))
    found = problems(before, after)
    for line in found:
        print("  FAIL " + line)
    if found:
        return 1
    print("  ok: a keystroke typed during boot survives it, and the wait says what it is")
    return 0


if __name__ == "__main__":
    sys.exit(main())
