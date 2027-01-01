#!/usr/bin/env python3
"""The hero's first frame is the static SVG, and the canvas only appears once it has drawn.

The design standard asks for a hero whose first frame is content rather than a blank canvas: one mark
per data instance painted first as SVG, a WebGL canvas laid over it that fades in only after a frame has
actually drawn, and a refused context or a reduced-motion preference leaving the static frame in place.
This measures that on the built page.

What this box can and cannot measure, stated rather than implied: the headless Chrome here reports no
WebGL context at all (`getContext('webgl')` returns null), so the animated path cannot be exercised
here. What is measured is the path a reader on this box actually gets - the SVG paints, the canvas stays
hidden - plus the reduced-motion path, which is reachable by emulation. The animated path is measured on
any runner whose Chrome has a context: the guard then requires the canvas to record its dimensions in
data-gl, which is the evidence that a frame drew.

    python3 scripts/check_hero_frame.py
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../bench")
try:
    from console_inputs import Browser, free_port  # noqa: E402
except ModuleNotFoundError as exc:
    print("  COULD NOT CHECK this guard drives the built page in headless Chrome and cannot import %r; "
          "install websocket-client to run it" % exc.name)
    print("  COULD NOT CHECK this is not a hero verdict - nothing was measured")
    sys.exit(3)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")

READ = """(() => {
  const img = document.getElementById('hero-svg'), c = document.getElementById('hero-c');
  const out = {has_img: !!img, has_canvas: !!c};
  if (img) {
    const r = img.getBoundingClientRect();
    out.img_complete = !!img.complete;
    out.img_width = img.naturalWidth || 0;
    out.img_box = [Math.round(r.width), Math.round(r.height)];
  }
  if (c) {
    out.canvas_opacity = getComputedStyle(c).opacity;
    out.canvas_attr = [c.width, c.height];
    out.data_gl = c.getAttribute('data-gl');
  }
  let gl = null;
  try { const probe = document.createElement('canvas'); gl = probe.getContext('webgl'); } catch (e) { gl = null; }
  out.webgl_available = !!gl;
  out.reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  return out;
})()"""


def hero_problems(out: dict) -> list:
    """What is wrong with the hero's first frame, in sentences.

    Pure, so a case can hand it a canvas with no SVG behind it without driving a browser: the decision
    is what has to be proved, and the browser is only how the numbers arrive.
    """
    out = out or {}
    problems = []
    if not out.get("has_img"):
        return ["the page has no static hero image, so a reader with no WebGL gets nothing"]
    if not out.get("img_complete") or not out.get("img_width"):
        problems.append("the static hero image did not load (complete=%r, naturalWidth=%r)"
                        % (out.get("img_complete"), out.get("img_width")))
    box = out.get("img_box") or [0, 0]
    if box[0] < 100 or box[1] < 100:
        problems.append("the static hero image has no visible box (%dx%d)" % (box[0], box[1]))
    if not out.get("has_canvas"):
        problems.append("the page has no canvas, so the hero can never move")
        return problems
    opacity = str(out.get("canvas_opacity"))
    if out.get("webgl_available") and not out.get("reduced"):
        # A context exists and motion is allowed, so the canvas must have drawn and shown itself.
        if not out.get("data_gl"):
            problems.append("a WebGL context exists but the canvas recorded no dimensions, so no frame "
                            "was drawn and the hero never fades in")
        if opacity != "1":
            problems.append("a WebGL context exists and the canvas is still at opacity %s" % opacity)
    else:
        # No context, or reduced motion: the static frame is the hero, and the canvas must stay hidden.
        if opacity != "0":
            problems.append("the canvas is at opacity %s where no frame can draw - it would cover the "
                            "static frame with an empty layer" % opacity)
    return problems


def measure(url, width, height, prepare=None):
    b = None
    try:
        b = Browser(width, height)
        if prepare is not None:
            prepare(b)
        b.goto(url)
        time.sleep(1.6)
        # the page reveals on scroll; a hero measured before a scroll pass is measured on a page a
        # reader never sees
        for y in range(0, 2400, 600):
            b.evaluate("window.scrollTo(0, %d)" % y)
            time.sleep(0.15)
        b.evaluate("window.scrollTo(0, 0)")
        time.sleep(0.4)
        return b.evaluate(READ), None
    except Exception as exc:  # noqa: BLE001 - any failure here is a verdict, not a crash
        return None, "%s: %s" % (type(exc).__name__, str(exc).replace("\n", " ")[:160])
    finally:
        if b is not None:
            try:
                b.close()
            except Exception:  # noqa: BLE001
                pass


def main() -> int:
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                            "--directory", DOCS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3)
            break
        except OSError:
            time.sleep(0.1)
    url = "http://127.0.0.1:%d/index.html" % port
    problems = []

    def reduced(b):
        b.send("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion",
                                                        "value": "reduce"}])

    plain, why = measure(url, 1440, 900)
    srv.terminate()
    if why:
        print("  COULD NOT CHECK the browser never read the page on port %d: %s" % (port, why))
        print("  COULD NOT CHECK this is not a hero verdict - nothing was measured")
        return 3
    problems.extend(hero_problems(plain))

    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                            "--directory", DOCS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3)
            break
        except OSError:
            time.sleep(0.1)
    still, why = measure("http://127.0.0.1:%d/index.html" % port, 1440, 900, prepare=reduced)
    srv.terminate()
    if why:
        print("  COULD NOT CHECK the browser never read the page with reduced motion: %s" % why)
        return 3
    if str((still or {}).get("canvas_opacity")) != "0":
        problems.append("with prefers-reduced-motion the canvas is at opacity %s, so a reader who asked "
                        "for less motion gets an animated layer anyway"
                        % (still or {}).get("canvas_opacity"))
    if not (still or {}).get("img_complete"):
        problems.append("with prefers-reduced-motion the static hero image did not load")

    box = (plain or {}).get("img_box") or [0, 0]
    print("hero: static frame %dx%d loaded, canvas opacity %s, webgl %s, reduced-motion canvas %s"
          % (box[0], box[1], (plain or {}).get("canvas_opacity"),
             (plain or {}).get("webgl_available"), (still or {}).get("canvas_opacity")))
    for problem in problems:
        print("  FAIL " + problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
