"""Every command runs, with the network replaced by a fake.

This exists because a refactor deleted a helper and `dangle check <host>` raised
NameError for two pushed commits while the whole suite stayed green: no test ran a
command far enough to touch the deleted name, and CI has no network anyway. The
fix is not a test for that one helper - it is a test that every command the parser
offers can be reached and returns, offline, so a missing name fails here instead
of in a stranger's terminal.
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from dangle import cli, engine, enumerate as enum_mod

CLEAN = {"host": "blog.example.com", "verdict": "claimed", "reason": "the provider resolved the name",
         "provider": {"id": "github-pages", "service": "GitHub Pages"}, "dns": {"hops": [], "target": None},
         "http": {}, "evidence": {}, "checked_at": "2026-12-28T00:00:00Z"}


def fake_check_host(host, fpdb, **kw):
    return dict(CLEAN, host=host)


def fake_scan(hosts, fpdb, progress=None, **kw):
    results = []
    for host in hosts:
        record = dict(CLEAN, host=host)
        if progress:
            progress(record)
        results.append(record)
    return results


class EveryCommandRuns(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(engine, "check_host", fake_check_host),
                        mock.patch.object(engine, "scan", fake_scan),
                        mock.patch.object(enum_mod, "enumerate_domain",
                                          lambda domain, sources, timeout=None: {
                                              "hosts": ["a.example.com"], "sources": [{"source": "crt.sh", "ok": True}]})]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_check_with_a_host_on_the_command_line(self):
        # The point of this one: it reaches the code that normalises a host typed
        # on the command line, which is where a deleted helper went unnoticed.
        code, out, err = self.run_cli(["check", "blog.example.com", "--json"])
        self.assertEqual(code, 0, err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(json.loads(out)["results"][0]["host"], "blog.example.com")

    def test_check_with_a_url_reads_the_host(self):
        code, out, err = self.run_cli(["check", "https://blog.example.com/post"])
        self.assertEqual(code, 0, err)
        self.assertIn("read 'https://blog.example.com/post' as blog.example.com", err)

    def test_check_from_a_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write("blog.example.com\nhello world\n")
            path = fh.name
        try:
            code, out, err = self.run_cli(["check", "--from-file", path])
            self.assertEqual(code, 0, err)
            self.assertIn("1 input was not checked", out)
        finally:
            os.unlink(path)

    def test_a_domain_that_yields_no_names_says_so(self):
        # "give a domain" was the sentence even when one was given and the sources
        # answered nothing, which sends the reader to fix an input that was fine.
        with mock.patch.object(enum_mod, "enumerate_domain",
                               lambda domain, sources, timeout=None: {"hosts": [], "sources": []}):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["scan", "empty.example", "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("the certificate sources answered and returned no names for empty.example",
                      err.getvalue())
        self.assertNotIn("give a domain", err.getvalue())

    def test_every_source_refusing_is_undecided_and_says_which(self):
        # Zero names is two facts. A refusal says nothing about the domain, and the run has to say
        # so rather than report a domain with no certificates.
        refused = {"hosts": [], "sources": [{"source": "crt.sh", "ok": False, "status": 429},
                                           {"source": "certspotter", "ok": False,
                                            "error": "timeout"}]}
        with mock.patch.object(enum_mod, "enumerate_domain",
                               lambda domain, sources, timeout=None: refused):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["scan", "refused.example", "--quiet"])
        self.assertEqual(code, 3)
        self.assertIn("could not enumerate refused.example", err.getvalue())
        self.assertIn("crt.sh status 429", err.getvalue())
        self.assertIn("certspotter timeout", err.getvalue())

    def test_no_input_at_all_still_asks_for_one(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["scan", "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("give a domain", err.getvalue())

    def test_scan_a_domain(self):
        code, out, err = self.run_cli(["scan", "example.com", "--quiet", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual([r["host"] for r in json.loads(out)["results"]], ["a.example.com"])

    def test_explain(self):
        code, out, err = self.run_cli(["explain", "blog.example.com"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["results"][0]["host"], "blog.example.com")

    def test_probe(self):
        code, out, err = self.run_cli(["probe", "acme.herokuapp.com", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["results"][0]["host"], "acme.herokuapp.com")

    def test_an_unknown_only_name_is_refused(self):
        # It selected nothing, and verifying nothing printed "Every fingerprint
        # matched" - a typo producing a pass, in the command that proves the list.
        for argv in (["fingerprints", "--only", "no-such-provider"],
                     ["fingerprints", "--verify", "--only", "no-such-provider"]):
            code, out, err = self.run_cli(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("no such fingerprint", err)
            self.assertNotIn("Every fingerprint matched", out)

    def test_only_filters_the_list(self):
        code, out, err = self.run_cli(["fingerprints", "--only", "heroku"])
        self.assertEqual(code, 0, err)
        self.assertIn("heroku", out)
        self.assertNotIn("zoho-forms", out)

    def test_fingerprints_lists_without_network(self):
        code, out, err = self.run_cli(["fingerprints", "--json"])
        self.assertEqual(code, 0, err)
        self.assertIn("entries", out)

    def test_probe_refuses_an_input_that_was_never_a_hostname(self):
        # It answered "1 clean" about the string "hello world" before this.
        code, out, err = self.run_cli(["probe", "hello world"])
        self.assertEqual(code, 2)
        self.assertIn("cannot contain a space", err)
        self.assertNotIn("A clean run", out)

    def test_probe_still_checks_a_real_name(self):
        code, out, err = self.run_cli(["probe", "acme.herokuapp.com", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["results"][0]["host"], "acme.herokuapp.com")

    def test_check_json_carries_the_verdict(self):
        code, out, err = self.run_cli(["check", "blog.example.com", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["results"][0]["verdict"], "claimed")


class LimitTests(unittest.TestCase):
    """--limit stops a run, and the run says so."""

    def test_a_limited_run_does_not_read_as_the_whole_list(self):
        with mock.patch.object(engine, "scan", fake_scan), \
                mock.patch.object(enum_mod, "enumerate_domain",
                                  lambda domain, sources, timeout=None: {
                                      "hosts": ["a.example.com", "b.example.com", "c.example.com"],
                                      "sources": []}):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["scan", "example.com", "--limit", "2", "--quiet"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("--limit stopped this run at 2 of 3 hosts", out.getvalue())
        self.assertIn("nothing here is a statement about the other 1", out.getvalue())

    def test_a_run_under_the_limit_says_nothing_about_a_limit(self):
        with mock.patch.object(engine, "scan", fake_scan), \
                mock.patch.object(enum_mod, "enumerate_domain",
                                  lambda domain, sources, timeout=None: {
                                      "hosts": ["a.example.com"], "sources": []}):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                cli.main(["scan", "example.com", "--limit", "5", "--quiet"])
        self.assertNotIn("--limit stopped", out.getvalue())


class HelpTextTests(unittest.TestCase):
    """Every command and every flag explains itself.

    explain shipped with five flags and no descriptions, which is the command the
    landing page tells a visitor to use.
    """

    def test_every_subcommand_and_flag_has_help(self):
        import argparse
        parser = cli.build_parser()
        missing = []
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    if not sub.description:
                        missing.append("%s (description)" % name)
                    for opt in sub._actions:
                        if opt.dest in ("help",):
                            continue
                        if not opt.help:
                            missing.append("%s %s" % (name, opt.option_strings or opt.dest))
        self.assertEqual(missing, [], "flags with no help text: %s" % ", ".join(missing))


class ModuleEntryPointTests(unittest.TestCase):
    """The README starts with `python3 -m dangle`, so that has to work from a clone."""

    def test_python_dash_m_runs_the_same_entry_point(self):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        proc = subprocess.run([sys.executable, "-m", "dangle", "--version"], cwd=root,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("dangle", proc.stdout)

    def test_the_readme_first_command_is_the_one_that_works(self):
        readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "README.md"), encoding="utf-8").read()
        self.assertIn("python3 -m dangle check", readme)
        self.assertTrue(os.path.exists(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dangle", "__main__.py")))


class NumericFlagTests(unittest.TestCase):
    """A number that cannot mean anything is refused, not silently reinterpreted."""

    def _code(self, argv):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(argv)
        return ctx.exception.code

    def test_a_negative_timeout_is_refused(self):
        # It was accepted, and every host then came back unresolved - a typo
        # reported as a measurement of the hosts.
        self.assertEqual(self._code(["check", "blog.example.com", "--timeout", "-1"]), 2)

    def test_zero_concurrency_is_refused(self):
        self.assertEqual(self._code(["check", "blog.example.com", "--concurrency", "0"]), 2)

    def test_a_negative_limit_is_refused(self):
        self.assertEqual(self._code(["scan", "--hosts", "blog.example.com", "--limit", "-3"]), 2)


class ProgressTests(unittest.TestCase):
    """A long run says how far it has got instead of looking hung."""

    def _run(self, count, *extra):
        names = "\n".join("h%d.example.com" % i for i in range(count))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(engine, "scan", fake_scan), mock.patch("sys.stdin", io.StringIO(names)):
            with redirect_stdout(out), redirect_stderr(err):
                cli.main(["check", "--from-file", "-"] + list(extra))
        return out.getvalue(), err.getvalue()

    def test_a_long_run_reports_how_far_it_has_got(self):
        out, err = self._run(250)
        self.assertIn("checked 100 of 250", err)
        self.assertIn("checked 200 of 250", err)
        self.assertNotIn("checked 100 of", out)   # stdout stays a report

    def test_a_short_run_says_nothing_extra(self):
        _, err = self._run(5)
        self.assertEqual(err, "")

    def test_quiet_stays_quiet(self):
        _, err = self._run(250, "--quiet")
        self.assertEqual(err, "")


class FileAndStdinTests(unittest.TestCase):
    """A list can come from a file, from stdin, or from neither - and a report that
    cannot be written is a failure, not a quiet success."""

    def run_cli(self, argv, stdin_text=None):
        out, err = io.StringIO(), io.StringIO()
        stdin = io.StringIO(stdin_text) if stdin_text is not None else io.StringIO("")
        with mock.patch.object(engine, "scan", fake_scan), \
                mock.patch.object(engine, "check_host", fake_check_host), \
                mock.patch("sys.stdin", stdin):
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_dash_reads_standard_input(self):
        code, out, err = self.run_cli(["check", "--from-file", "-", "--quiet", "--json"],
                                      stdin_text="blog.example.com\n# a comment\n\n")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["host"] for r in json.loads(out)["results"]], ["blog.example.com"])

    def test_a_directory_named_as_a_file_is_a_read_error(self):
        code, out, err = self.run_cli(["check", "--from-file", os.path.dirname(os.path.abspath(__file__))])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_an_unwritable_report_path_says_write_and_fails(self):
        missing = os.path.join(mkcase(), "no-such-dir", "report.json")
        code, out, err = self.run_cli(["check", "blog.example.com", "--out", missing, "--format", "json"])
        self.assertEqual(code, 2)
        self.assertIn("cannot write %s" % missing, err)
        self.assertNotIn("cannot read", err)

    def test_out_writes_instead_of_printing_for_every_format(self):
        # It depended on the format before: text and csv printed as well, json did not.
        for fmt in ("text", "csv", "json"):
            path = os.path.join(mkcase(), "report.out")
            code, out, err = self.run_cli(["check", "blog.example.com", "--out", path,
                                           "--format", fmt, "--quiet"])
            self.assertEqual(code, 0, err)
            self.assertEqual(out.strip(), "", fmt)
            self.assertGreater(os.path.getsize(path), 0, fmt)

    def test_print_report_asks_for_both(self):
        for fmt in ("text", "json"):
            path = os.path.join(mkcase(), "report.out")
            code, out, err = self.run_cli(["check", "blog.example.com", "--out", path,
                                           "--format", fmt, "--print-report", "--quiet"])
            self.assertEqual(code, 0, err)
            self.assertGreater(len(out.strip()), 0, fmt)
            self.assertGreater(os.path.getsize(path), 0, fmt)

    def test_a_report_that_can_be_written_is_written(self):
        path = os.path.join(mkcase(), "report.json")
        code, out, err = self.run_cli(["check", "blog.example.com", "--out", path, "--format", "json", "--quiet"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.load(open(path))["results"][0]["host"], "blog.example.com")


class ExitCodeTests(unittest.TestCase):
    """A run that decided nothing must not exit like a clean one."""

    def _code(self, verdict, *extra):
        record = {"host": "a.example.com", "verdict": verdict, "reason": "x", "provider": {},
                  "dns": {"hops": [], "target": None}, "http": {}, "evidence": {}, "checked_at": "t"}
        with mock.patch.object(engine, "check_host", lambda h, f, **k: dict(record, host=h)):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                return cli.main(["check", "a.example.com"] + list(extra))

    def test_nothing_decided_is_its_own_exit_code(self):
        # CI would otherwise read a DNS outage as a clean bill of health.
        self.assertEqual(self._code("unresolved"), 3)

    def test_a_clean_run_is_zero(self):
        self.assertEqual(self._code("claimed"), 0)

    def test_fail_on_never_still_means_never(self):
        self.assertEqual(self._code("unresolved", "--fail-on", "never"), 0)

    def test_a_finding_is_one(self):
        self.assertEqual(self._code("dangling"), 1)


class InterruptTests(unittest.TestCase):
    """Ctrl-C is a stop, not a crash."""

    @unittest.skipIf(sys.platform == "win32",
                     "Windows has no SIGINT to deliver to a child process: Popen.send_signal(SIGINT) "
                     "raises there, so the behaviour cannot be observed this way and the test would "
                     "report a Windows defect that does not exist")
    def test_ctrl_c_says_it_stopped_and_exits_130(self):
        import signal
        import subprocess
        import time
        code = ("import sys\n"
                "from dangle import cli, engine\n"
                "def slow(hosts, fpdb, **kw):\n"
                "    import time; time.sleep(30)\n"
                "    return []\n"
                "engine.scan = slow\n"
                "sys.exit(cli.main(['check', 'a.example.com']))\n")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, cwd=root)
        try:
            time.sleep(1.0)
            proc.send_signal(signal.SIGINT)
            _, err = proc.communicate(timeout=30)
        finally:
            if proc.poll() is None:
                proc.kill()
        self.assertEqual(proc.returncode, 130, err)
        self.assertIn("interrupted", err)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
