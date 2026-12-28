"""The CLI answers a bad input with the reason, not with a resolver error."""
import unittest

from dangle import cli


class CommandSurfaceTests(unittest.TestCase):
    def test_probe_reads_a_file_of_provider_names(self):
        """check and scan read --from-file; probe did not, so a list could only be probed one
        command line at a time - measured 2026-12-29 comparing the four commands' options."""
        from dangle import cli
        parser = cli.build_parser()
        args = parser.parse_args(["probe", "--from-file", "/tmp/providers.txt"])
        self.assertEqual(args.from_file, ["/tmp/providers.txt"])
        args = parser.parse_args(["probe", "herokuapp.com"])
        self.assertEqual(args.hosts, ["herokuapp.com"])

    def test_explain_accepts_the_json_flag_every_other_command_takes(self):
        """check, scan and probe take --json; explain printed JSON but refused the flag.

        A stranger who typed it out of habit got a usage error instead of an answer - measured
        2026-12-29 by running `dangle explain <host> --json`.
        """
        from dangle import cli
        parser = cli.build_parser() if hasattr(cli, "build_parser") else None
        if parser is None:
            self.skipTest("no parser factory to inspect")
        args = parser.parse_args(["explain", "example.com", "--json"])
        self.assertTrue(getattr(args, "json", False))


class HostnameTests(unittest.TestCase):
    def test_a_hostname_that_is_fine_has_no_problem(self):
        # 1.2.3.4 left this list on 2026-12-28: an address is not a name, and checking one
        # answered not_a_candidate, which reads as a judgement about a hostname. See
        # test_an_address_is_not_a_name below.
        for host in ("blog.example.com", "a-b.example.co.uk", "example.com"):
            self.assertIsNone(cli.hostname_problem(host), host)

    def test_an_address_is_not_a_name(self):
        for address in ("192.0.2.1", "10.0.0.1"):
            self.assertIn("an IP address is not a hostname", cli.hostname_problem(address) or "")

    def test_the_things_a_stranger_types_are_named(self):
        cases = {
            "": "empty",
            "hello world": "cannot contain a space",
            "nodots": "needs a dot",
            "not..a..host": "two dots",
            "exa$mple.com": "letters, digits, dots and hyphens",
            "a" * 300 + ".com": "longer than 253",
            "_dmarc.example.com": "cannot contain an underscore",
            "a" * 64 + ".com": "label cannot be longer than 63",
            "192.0.2.1": "an IP address is not a hostname",
        }
        for host, expected in cases.items():
            problem = cli.hostname_problem(host)
            self.assertIsNotNone(problem, host)
            self.assertIn(expected, problem, host)

    def test_a_pasted_url_is_read_as_its_host(self):
        cases = {
            "https://blog.example.com/post?id=2": ("blog.example.com",
                                                   ["dropped the scheme", "dropped the path"]),
            "http://user:pw@shop.example.co.uk:8443/x#top": ("shop.example.co.uk",
                                                             ["dropped the scheme", "dropped the path",
                                                              "dropped the user part", "dropped the port"]),
            "Example.COM": ("example.com", ["lowercased"]),
            "example.com.": ("example.com", ["dropped the trailing dot"]),
            "  blog.example.com  ": ("blog.example.com", []),
            "": ("", []),
        }
        for typed, (host, notes) in cases.items():
            got_host, got_notes = cli.normalize_host(typed)
            self.assertEqual(got_host, host, typed)
            self.assertEqual(got_notes, notes, typed)

    def test_a_name_in_its_own_script_is_sent_as_its_a_label(self):
        # Handing UTF-8 to the resolver came back "unresolved", which reads as the
        # name not existing when it does.
        self.assertEqual(cli.normalize_host("münchen.de"),
                         ("xn--mnchen-3ya.de", ["converted to punycode"]))
        host, notes = cli.normalize_host("https://München.DE/straße?q=1")
        self.assertEqual(host, "xn--mnchen-3ya.de")
        self.assertIn("converted to punycode", notes)
        self.assertIsNone(cli.hostname_problem(cli.normalize_host("münchen.de")[0]))

    def test_a_name_that_cannot_be_written_as_an_a_label_says_so(self):
        # Two dots in a row survive the idna codec, so the punycode attempt leaves
        # a non-ASCII string behind; the check has to name that rather than send it.
        problem = cli.hostname_problem("münchen..de")
        self.assertIsNotNone(problem)
        self.assertIn("ASCII on the wire", problem)

    def test_a_pasted_url_is_checked_rather_than_refused(self):
        # The whole point of reading the host out of a URL: it reaches the
        # resolver as a hostname instead of coming back as a bad input.
        self.assertIsNone(cli.hostname_problem(cli.normalize_host("https://a.b.example/x")[0]))
        self.assertIsNotNone(cli.hostname_problem(cli.normalize_host("https://nodots/x")[0]))

    def test_an_invalid_host_is_dropped_rather_than_checked(self):
        kept = cli._valid_hosts(["blog.example.com", "hello world", "nodots"], quiet=True)
        self.assertEqual(kept, ["blog.example.com"])


class FileInputTests(unittest.TestCase):
    def test_a_host_file_ignores_blanks_and_comments(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write("# hosts to check\n\nblog.example.com\n  api.example.com  \n")
            path = fh.name
        self.assertEqual(cli._read_hosts(path), ["blog.example.com", "api.example.com"])

    def test_check_with_no_input_at_all_exits_two(self):
        self.assertEqual(cli.main(["check"]), 2)


if __name__ == "__main__":
    unittest.main()
