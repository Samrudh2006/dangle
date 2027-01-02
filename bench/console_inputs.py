#!/usr/bin/env python3
"""Drive the console in a real browser with different hostnames and record what it says.

The console is the only part of dangle a visitor runs with their own input, so
the claim "the result is a function of the input" has to be measured the same way
every other claim here is: by running it and writing down what came back. This
script opens the page in headless Chrome over the DevTools protocol, types a
hostname, presses the button, waits for the verdict, and keeps the verdict, the
full console output and a screenshot for each input.

    python3 bench/console_inputs.py --url http://127.0.0.1:8765/console.html \
        --host dangle-nfott6n9oi1u.herokuapp.com --host dangle-ii37ciu8cpku.s3.amazonaws.com \
        --host example.com --out bench/data/console-inputs.json
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import signal
import os
import socket
import subprocess
import sys
import time
import urllib.request

import websocket  # websocket-client

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
# Running this as a script puts bench/ first on sys.path, and a module in this
# directory then shadows whatever it is named. The repository root is what this
# file needs, so it goes first.
sys.path.insert(0, ROOT)
CHROME = os.environ.get("CHROME", "google-chrome")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def group_pids(pgid: int) -> list[int]:
    """Every live pid in a process group, read from /proc rather than guessed."""
    out = []
    try:
        entries = os.listdir("/proc")
    except OSError:
        return out
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % entry, encoding="utf-8") as fh:
                fields = fh.read().rsplit(") ", 1)[-1].split()
            if int(fields[2]) == pgid:
                out.append(int(entry))
        except (OSError, IndexError, ValueError):
            continue
    return out


def kill_group(proc, grace: float = 10.0) -> int:
    """Kill the browser's whole process group, wait for it, and report how many it reaped.

    chrome is a tree: terminating the parent leaves its children running, and a child whose
    parent is gone is reparented here and never reaped, so each gate run left dozens of zombie
    PIDs for the next run to trip over. A negative pid signals the group, and waiting collects
    the exit status instead of leaving it to an init that does not reap.
    """
    try:
        pgid = os.getpgid(proc.pid)
    except OSError:
        pgid = None
    if pgid is not None and pgid in (os.getpgrp(), os.getpid()):
        # A browser that did not get its own session shares this process's group. Signalling that
        # group would kill the gate that is doing the measuring - which is exactly how a test
        # suite died with a KeyboardInterrupt mid-import. Kill the one process instead.
        pgid = None
    reaped = len(group_pids(pgid)) if pgid is not None else 0
    for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 5.0)):
        if pgid is not None:
            try:
                os.killpg(pgid, sig)
            except OSError:
                pass
        else:
            try:
                proc.kill() if sig == signal.SIGKILL else proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=wait)
            break
        except Exception:  # noqa: BLE001 - a process that will not die yet is not an error
            continue
    try:
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        pass
    if reaped > 1:
        print("reaped %d browser process(es) in group %s" % (reaped, pgid), file=sys.stderr)
    return reaped


class Browser:
    def __init__(self, width: int = 1440, height: int = 1100):
        self.port = free_port()
        self.proc = subprocess.Popen(
            [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
             "--remote-debugging-port=%d" % self.port, "--user-data-dir=/tmp/cdp-console-%d" % self.port,
             "--window-size=%d,%d" % (width, height), "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        for _ in range(120):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/json/version" % self.port, timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        req = urllib.request.Request("http://127.0.0.1:%d/json/new?about:blank" % self.port, method="PUT")
        target = json.loads(urllib.request.urlopen(req, timeout=5).read())
        self.ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=60)
        self.id = 0
        self.events = []
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Log.enable")
        self.send("Emulation.setDeviceMetricsOverride", width=width, height=height,
                  deviceScaleFactor=1, mobile=False)

    def send(self, method: str, **params):
        self.id += 1
        self.ws.send(json.dumps({"id": self.id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if "id" not in msg:
                # Page errors are evidence too: a console that renders a verdict
                # while throwing in the background is not working, it is working
                # by accident.
                if msg.get("method") in ("Runtime.exceptionThrown", "Log.entryAdded"):
                    self.events.append(msg)
                    if len(self.events) > 200:
                        del self.events[:100]
                continue
            if msg.get("id") == self.id:
                if "error" in msg:
                    raise RuntimeError("%s: %s" % (method, msg["error"]))
                return msg.get("result", {})

    def evaluate(self, expression: str):
        result = self.send("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        return result.get("result", {}).get("value")

    def goto(self, url: str, timeout: float = 60.0):
        self.send("Page.navigate", url=url)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.evaluate("document.readyState") == "complete":
                return
            time.sleep(0.2)
        raise TimeoutError("page did not finish loading: " + url)

    def screenshot(self, path: str):
        data = self.send("Page.captureScreenshot", format="png", captureBeyondViewport=True)
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(data["data"]))

    def phone_metrics(self, width: int = 390, height: int = 900):
        """Switch the page to a phone layout viewport, or back with clear_phone_metrics()."""
        self.send("Emulation.setDeviceMetricsOverride", width=width, height=height,
                  deviceScaleFactor=1, mobile=True)

    def clear_phone_metrics(self):
        self.send("Emulation.clearDeviceMetricsOverride")

    def close(self):
        try:
            self.ws.close()
        finally:
            kill_group(self.proc)


def shipped_engine(page_url: str) -> dict:
    """What the page actually serves as its engine, compared with the repository.

    A page that loads its code from anywhere other than beside itself can serve one
    version while the repository holds another. This asks the page's own origin for
    every shipped module and compares the bytes with docs/engine/.
    """
    base = page_url.split("/console.html")[0]
    shipped_dir = os.path.join(ROOT, "docs", "engine")
    rows, all_match = [], True
    for name in sorted(os.listdir(shipped_dir)):
        if name == "__pycache__":
            continue
        try:
            with urllib.request.urlopen("%s/engine/%s" % (base, name), timeout=20) as resp:
                served = resp.read()
        except Exception as exc:
            rows.append({"file": name, "served": None, "error": "%s: %s" % (type(exc).__name__, exc)})
            all_match = False
            continue
        with open(os.path.join(shipped_dir, name), "rb") as fh:
            local = fh.read()
        served_hash = hashlib.sha256(served).hexdigest()
        same = served_hash == hashlib.sha256(local).hexdigest()
        all_match = all_match and same
        rows.append({"file": name, "served_bytes": len(served), "identical": same,
                     "sha256": served_hash})
    return {"base": base + "/engine/", "files": rows, "all_match": all_match}


def wait_for(browser, expression, timeout, label):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = browser.evaluate(expression)
        if last:
            return last
        time.sleep(0.4)
    raise TimeoutError("timed out waiting for %s (last value %r)" % (label, last))


def _git_head():
    """The commit the record was taken on, so a record can be dated to a build."""
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True)
        return out.stdout.strip() or None
    except Exception:
        return None


def run_host(browser, host, shot_path, ready_timeout=180, run_timeout=120):
    browser.events = []
    started = time.time()
    browser.goto(browser.url)
    wait_for(browser, "document.getElementById('status').textContent.indexOf('engine ready') >= 0",
             ready_timeout, "the engine to load")
    boot_ms = int((time.time() - started) * 1000)
    browser.evaluate("(function(){var el=document.getElementById('host');"
                     "el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true}));})()"
                     % json.dumps(host))
    browser.evaluate("document.getElementById('run').click()")
    wait_for(browser, "document.getElementById('verdict').classList.contains('on')", run_timeout,
             "a verdict for " + host)
    output = browser.evaluate("document.getElementById('out').textContent")
    timing = browser.evaluate("document.getElementById('timing').textContent")
    browser.screenshot(shot_path)
    phone_path = shot_path[:-4] + "-390.png"
    try:
        # The same lookup again at a phone layout viewport: a capture taken at 1440 and
        # rendered 352 wide on a phone is text at a quarter size, which loads, passes every
        # check, and cannot be read.
        browser.phone_metrics()
        browser.goto(browser.url)
        wait_for(browser, "document.getElementById('status').textContent.indexOf('engine ready') >= 0",
                 ready_timeout, "the engine to load at phone width")
        browser.evaluate("(function(){var el=document.getElementById('host');"
                         "el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true}));})()"
                         % json.dumps(host))
        browser.evaluate("document.getElementById('run').click()")
        wait_for(browser, "document.getElementById('verdict').classList.contains('on')", run_timeout,
                 "a verdict for " + host + " at phone width")
        browser.screenshot(phone_path)
    finally:
        browser.clear_phone_metrics()

    def field(name):
        for line in (output or "").splitlines():
            if line.startswith(name):
                return line[len(name):].strip()
        return None

    return {"host": host, "verdict": field("verdict"), "chain_only": field("chainonly"),
            "zone": field("zone"), "provider": field("provider"), "reason": field("reason"),
            "timing": timing, "boot_ms": boot_ms, "screenshot": os.path.relpath(shot_path, ROOT),
            "page_errors": summarise_errors(browser.events),
            "console_output": output}


# Inputs the console must refuse at its own check, before any resolver is asked, with the exact
# words it must refuse them in. The two hyphen cases are the rule that arrived on 2026-12-28 and
# had been missing from the console; the expected message is here so a console that accepts one of
# these fails the record instead of being written down as a refusal.
#
# A unicode name is deliberately not in this list. The console turns one into punycode before it
# checks anything, so it asks a resolver about xn--mnchen-3ya.de where the command line refuses
# the typed name and tells you to write punycode yourself. That is the console being kinder to a
# person than a script, and it is recorded as an input, not as a refusal.
REFUSAL_INPUTS = (("-dash.com", "a hostname label cannot begin or end with a hyphen"),
                  ("dash-.com", "a hostname label cannot begin or end with a hyphen"),
                  ("not a host", "a hostname cannot contain a space"),
                  ("a..b", "a hostname cannot have two dots in a row"),
                  ("localhost", "a hostname needs a dot, like blog.example.com"),
                  ("_dmarc.example.com", "a hostname cannot contain an underscore, like "
                                         "_dmarc.example.com"),
                  ("a" * 64 + ".com", "a hostname label cannot be longer than 63 characters"),
                  ("127.0.0.1", "an IP address is not a hostname; dangle checks names, not addresses"))


def check_with_the_cli(hosts, no_http=False):
    """The same host through the command line, on the channel the console uses.

    The console has no cross-origin fetch, so it decides on DNS alone. The command line can be
    told to do the same with --no-http, and then the two surfaces are answering the same
    question with the same evidence. Recording both is the only way to know the page and the
    tool agree: until 2026-12-28 nothing compared them, and the console was a rule behind the
    validator for a day without it showing anywhere.
    """
    cmd = [sys.executable, "-m", "dangle", "check", "--json", "--from-file", "/dev/stdin"]
    if no_http:
        cmd.append("--no-http")
    out = subprocess.run(cmd, cwd=ROOT, input="\n".join(hosts), capture_output=True, text=True,
                         timeout=180)
    if out.returncode not in (0, 1):
        return {h: {"verdict": None, "decided_by": None, "error": out.stderr[-300:]} for h in hosts}
    doc = json.loads(out.stdout)
    return {r.get("host"): {"verdict": r.get("verdict"), "decided_by": r.get("decided_by")}
            for r in (doc.get("results") or [])}


def run_refusal(browser, text, shot_path=None, ready_timeout=180):
    """Type an input the console should refuse before it asks anybody, and read the refusal.

    The verdict path above waits for the verdict element to turn on. A refused input never gets
    there: the console stops at its own hostname check and says why. Recording that path is the
    only way to know the check in docs/console.html actually runs in a browser rather than
    merely appearing in the source, which is how the console came to be a rule behind the
    command line in the first place.
    """
    browser.events = []
    browser.goto(browser.url)
    wait_for(browser, "document.getElementById('status').textContent.indexOf('engine ready') >= 0",
             ready_timeout, "the engine to load")
    browser.evaluate("(function(){var el=document.getElementById('host');"
                     "el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true}));})()"
                     % json.dumps(text))
    browser.evaluate("document.getElementById('run').click()")
    # Not merely "something changed": pressing the button sets the status to "asking the
    # resolver..." on the way to a verdict, and a check that stopped there would record an
    # accepted input as a refusal.
    wait_for(browser, "(function(){var t=document.getElementById('status').textContent;"
                      "return t.indexOf('engine ready') < 0 && t.indexOf('asking the resolver') < 0;})()",
             30, "the console to refuse " + repr(text))
    refused_with = (browser.evaluate("document.getElementById('status').textContent") or "").strip()
    asked = browser.evaluate(
        "document.getElementById('verdict').classList.contains('on')")
    if shot_path:
        browser.screenshot(shot_path)
        try:
            # The refusal again at phone width: the same reason, in the size a phone draws it.
            browser.phone_metrics()
            browser.goto(browser.url)
            wait_for(browser, "document.getElementById('status').textContent.indexOf('engine ready') >= 0",
                     ready_timeout, "the engine to load at phone width")
            browser.evaluate("(function(){var el=document.getElementById('host');"
                             "el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true}));})()"
                             % json.dumps(text))
            browser.evaluate("document.getElementById('run').click()")
            wait_for(browser, "(function(){var t=document.getElementById('status').textContent;"
                              "return t.indexOf('engine ready') < 0 && t.indexOf('asking the resolver') < 0;})()",
                     30, "the console to refuse " + repr(text) + " at phone width")
            browser.screenshot(shot_path[:-4] + "-390.png")
        finally:
            browser.clear_phone_metrics()
    return {"input": text, "refused_with": refused_with, "asked_a_resolver": bool(asked),
            "page_errors": summarise_errors(browser.events)}


# Inputs the page says it normalizes - a pasted URL, a port, a trailing dot, a name in its own
# script. The page claims each of these works, and until 2026-12-29 nothing recorded that it did.
NORMALIZATION_INPUTS = [
    ("https://blog.example.com/path?q=1", "dropped the scheme", "blog.example.com"),
    ("blog.example.com:8443", "dropped the port", "blog.example.com"),
    ("  example.org.  ", "dropped the trailing dot", "example.org"),
    # Shapes a stranger actually pastes. A name copied out of a spreadsheet is often in capitals, a
    # link copied out of a browser often carries credentials and a path, and a name in its own script
    # has to be asked about in the form the DNS answers. Each one is a different way to answer a
    # question nobody asked, so each one is recorded with the note the page prints beside it.
    ("Example.COM", "lowercased", "example.com"),
    ("http://user:pw@blog.example.com:8443/x", "dropped the user", "blog.example.com"),
    ("\u4f8b\u5b50.com", "converted to punycode", "xn--fsqu00a.com"),
]


def run_normalization(browser, text, expected_host, ready_timeout=180, run_timeout=120):
    """Type something that is not a bare hostname and record how the page read it.

    The command the page prints beside the result is the record: it says both which name was asked
    and what was dropped on the way, which is the difference between normalizing an input and
    silently answering a different question.
    """
    browser.events = []
    browser.goto(browser.url)
    wait_for(browser, "document.getElementById('status').textContent.indexOf('engine ready') >= 0",
             ready_timeout, "the engine to load")
    browser.evaluate("(function(){var el=document.getElementById('host');"
                     "el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true}));})()"
                     % json.dumps(text))
    browser.evaluate("document.getElementById('run').click()")
    wait_for(browser, "document.getElementById('status').textContent.indexOf('lookup finished') >= 0",
             run_timeout, "the console to finish " + repr(text))
    command = (browser.evaluate("document.getElementById('cmd').textContent") or "").strip()
    output = (browser.evaluate("(document.querySelector('pre')||{}).textContent") or "")
    host = ""
    for line in output.splitlines():
        if line.strip().startswith("host "):
            host = line.split(None, 1)[1].strip()
            break
    return {"typed": text, "page_command": command, "asked_about": host,
            "as_expected": host == expected_host, "page_errors": summarise_errors(browser.events)}


def run_keyboard(browser, text, ready_timeout=180, run_timeout=120):
    """Type a hostname, press Enter with a real key event, and see whether the page answers.

    A click was the only way to run a lookup until 2026-12-29: the field ignored Enter, so a
    keyboard user typed a name and got nothing.
    """
    browser.events = []
    browser.goto(browser.url)
    wait_for(browser, "document.getElementById('status').textContent.indexOf('engine ready') >= 0",
             ready_timeout, "the engine to load")
    browser.evaluate("(function(){var el=document.getElementById('host'); el.focus();"
                     "el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true}));})()"
                     % json.dumps(text))
    for kind, extra in (("keyDown", {}), ("char", {"text": "\r"}), ("keyUp", {})):
        browser.send("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter",
                     windowsVirtualKeyCode=13, nativeVirtualKeyCode=13, **extra)
    try:
        wait_for(browser, "document.getElementById('verdict').classList.contains('on')", 30,
                 "the console to answer Enter")
        ran = True
    except Exception:
        ran = False
    return {"typed": text, "ran_on_enter": ran,
            "status": (browser.evaluate("document.getElementById('status').textContent") or "").strip(),
            "page_errors": summarise_errors(browser.events)}


def summarise_errors(events) -> list:
    """What the page threw or logged as an error while it was being driven."""
    out = []
    for event in events:
        if event.get("method") == "Runtime.exceptionThrown":
            detail = event.get("params", {}).get("exceptionDetails", {})
            out.append({"kind": "exception",
                        "text": (detail.get("exception") or {}).get("description")
                        or detail.get("text") or "exception"})
        else:
            entry = event.get("params", {}).get("entry", {})
            if entry.get("level") in ("error", "warning"):
                out.append({"kind": "log:" + str(entry.get("level")), "text": entry.get("text")})
    return out[:20]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://samrudh2006.github.io/dangle/console.html")
    ap.add_argument("--serve-local", action="store_true",
                    help="serve docs/ from this working tree on a free port and drive that "
                         "instead of the deployed page, so the record can be taken before the "
                         "engine change is pushed. The deploy identity is check_live's job: it "
                         "compares the served engine files with docs/engine/.")
    ap.add_argument("--host", action="append", default=[])
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "console-inputs.json"))
    ap.add_argument("--shot-dir", default=os.path.join(ROOT, "docs", "img"))
    args = ap.parse_args(argv)
    server = None
    if args.serve_local:
        port = free_port()
        server = subprocess.Popen([sys.executable, "-m", "http.server", str(port),
                                   "--bind", "127.0.0.1", "--directory",
                                   os.path.join(ROOT, "docs")],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.1)
        args.url = "http://127.0.0.1:%d/console.html" % port
    refusals = []
    hosts = args.host or ["dangle-nfott6n9oi1u.herokuapp.com",
                          "dangle-ii37ciu8cpku.s3.amazonaws.com", "example.com",
                          "m\u00fcnchen.de"]
    with open(os.path.join(ROOT, "docs", "console.html"), "rb") as fh:
        console_sha = hashlib.sha256(fh.read()).hexdigest()
    # One command-line run per channel for every input, before the browser: a subprocess per
    # host was most of this script's wall clock, and the browser part is what it is measuring.
    cli_full = check_with_the_cli(hosts)
    cli_dns = check_with_the_cli(hosts, no_http=True)
    browser = Browser()
    browser.url = args.url
    rows = []
    normalizations = []
    engine_check = {"all_match": None}
    try:
        for index, host in enumerate(hosts, start=1):
            shot = os.path.join(args.shot_dir, "console-input-%d.png" % index)
            row = run_host(browser, host, shot)
            # The command line answers under the name it read, which for a name typed in its own
            # script is the A-label, so the lookup has to use the same reading the page uses.
            from dangle.cli import normalize_host
            key = normalize_host(host)[0] or host
            row["cli"] = cli_full.get(key) or cli_full.get(host) or {}
            row["cli_no_http"] = cli_dns.get(key) or cli_dns.get(host) or {}
            row["agrees_on_dns_only"] = (row["verdict"] == row["cli_no_http"].get("verdict"))
            rows.append(row)
            print("  %-44s %-14s %s" % (host, row["verdict"], row["zone"]), flush=True)
        keyboard = run_keyboard(browser, "example.org")
        print("  Enter in the field: %s" % ("ran the lookup" if keyboard["ran_on_enter"] else "DID NOTHING"),
              flush=True)
        for text, expected_note, expected_host in NORMALIZATION_INPUTS:
            row = run_normalization(browser, text, expected_host)
            row["expected_note"] = expected_note
            row["note_present"] = expected_note in row["page_command"]
            normalizations.append(row)
            print("  read %-30r as %-24s %s" % (text, row["asked_about"],
                                                "ok" if row["as_expected"] else "MISMATCH"),
                  flush=True)
        for refusal_index, (text, expected) in enumerate(REFUSAL_INPUTS, start=1):
            shot = os.path.join(args.shot_dir, "console-refusal-%d.png" % refusal_index)
            row = run_refusal(browser, text, shot)
            row["expected"] = expected
            row["as_expected"] = row["refused_with"] == expected
            refusals.append(row)
            print("  refused %-24r %s" % (text, row["refused_with"]), flush=True)
        # Inside the try: with --serve-local the origin is this process's own server, and
        # asking it for the engine after terminating it is a connection refused, which
        # reads as "the page serves a different engine" - the wrong conclusion from the
        # right bytes.
        engine_check = shipped_engine(args.url) if args.url.startswith("http") else {"all_match": None}
    finally:
        browser.close()
        if server is not None:
            server.terminate()
            server.wait(timeout=10)
    verdicts = [r["verdict"] for r in rows]
    errors = sum(len(r.get("page_errors") or []) for r in rows)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "engine_commit": _git_head(),
        "shipped_engine": engine_check,
        "page": args.url,
        "served_from": "the working tree" if args.serve_local else "the deployed page",
        "console_sha256": console_sha,
        "verdict_note": ("the verdicts are what the provider zones answered at the time, not a "
                        "constant, and the console decides on DNS alone because it has no "
                        "cross-origin fetch. Three things moved the herokuapp input on 2026-12-28: "
                        "at 00:38 it read unverifiable because find_zone returned at the first "
                        "SOA-bearing ancestor instead of continuing the walk - this repository's "
                        "bug, fixed in 02f3a42; at 00:57 it read unverifiable again because the "
                        "provider's zone answers a name nobody registered, and the console replaced "
                        "the engine's candidate with unverifiable, which put the page one word away "
                        "from `dangle check --no-http` on the same evidence; and at 23:50 the console "
                        "keeps the engine's verdict and says the wildcard in the reason instead. "
                        "Every input now agrees with the command line on the DNS-only channel."),
        "method": "headless Chrome over the DevTools protocol: open the page, type the hostname into "
                  "the input, press the button, wait for the verdict element, read the console output "
                  "and the screenshot; a refusal is driven the same way and reads the status line instead of "
                  "the verdict, because a refused input never gets a verdict",
        "inputs": rows,
        "normalizations": normalizations,
        "keyboard": keyboard,
        "cli_agreement": {
            "inputs": len(rows),
            "agree_on_dns_only": sum(1 for r in rows if r["agrees_on_dns_only"]),
            "all_agree_on_dns_only": all(r["agrees_on_dns_only"] for r in rows),
            "note": ("the console decides on DNS alone because it has no cross-origin fetch, so it is "
                     "compared with `dangle check --no-http`, which decides on the same evidence. The "
                     "command line's full verdict is recorded beside it, and differs where the "
                     "provider's own HTTP reply is what separates a candidate from a finding."),
        },
        "refusals": refusals,
        "refusals_asked_nobody": all(not r["asked_a_resolver"] for r in refusals),
        "refusals_note": ("each refusal is recorded with the words it must use, and the record fails "
                          "if the console accepts the input instead. The last input is unicode: the "
                          "console converts it to punycode and resolves it, where the command line "
                          "refuses the typed name, so it is recorded as an input, not a refusal."),
        "distinct_verdicts": len(set(verdicts)),
        "verdicts": verdicts,
        "page_errors": errors,
        "boot_ms": sorted(r["boot_ms"] for r in rows),
        # The four samples in a run are not four of the same thing: the first boot fetches the
        # runtime cold, the rest hit the browser cache. Measured 2026-12-29: [1450, 1499, 1572, 2906]
        # in one run, a 100% spread, which is why a median taken across all four moved by 30-50 ms
        # between runs and looked like a regression. Cold and warm are recorded apart.
        "boot_ms_cold": rows[0]["boot_ms"] if rows else None,
        "boot_ms_warm": (sorted(r["boot_ms"] for r in rows[1:])[len(rows[1:]) // 2]
                         if len(rows) > 1 else None),
        "boot_ms_spread_pct": (round(100.0 * (max(r["boot_ms"] for r in rows)
                                              - min(r["boot_ms"] for r in rows))
                                     / max(1, min(r["boot_ms"] for r in rows)), 1) if rows else None),
        "boot_ms_note": ("boot_ms is the reader's wait, not the lookup: it runs from navigation to "
                         "the status pill saying 'engine ready', and the first verdict comes later. "
                         "The first boot is cold - the runtime is fetched from a CDN - and the rest "
                         "are warm; a median over all four mixes the two, and its movement between "
                         "runs is the spread, not the page. Measured 2027-01-02 by polling the pill: "
                         "about 3.2 s on a browser's first load and about 1.5 s on the next one in "
                         "the same browser."),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, doc, indent=1)
    print(json.dumps({k: v for k, v in doc.items() if k != "inputs"}, indent=1))
    if engine_check.get("all_match") is False:
        print("the page does not serve the engine in docs/engine/", file=sys.stderr)
    refusals_clean = (doc["refusals_asked_nobody"]
                      and all(r["as_expected"] for r in refusals)
                      and not any(r["page_errors"] for r in refusals))
    return 0 if doc["distinct_verdicts"] >= 2 and doc["page_errors"] == 0 and refusals_clean \
        and engine_check.get("all_match") is not False else 1


if __name__ == "__main__":
    sys.exit(main())
