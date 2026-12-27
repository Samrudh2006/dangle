"""The CLI answers a bad input with the reason, not with a resolver error."""
import unittest

from dangle import cli


class HostnameTests(unittest.TestCase):
    def test_a_hostname_that_is_fine_has_no_problem(self):
        for host in ("blog.example.com", "a-b.example.co.uk", "1.2.3.4", "example.com"):
            self.assertIsNone(cli.hostname_problem(host), host)

    def test_the_things_a_stranger_types_are_named(self):
        cases = {
            "": "empty",
            "hello world": "cannot contain a space",
            "nodots": "needs a dot",
            "not..a..host": "two dots",
            "http://example.com/x": "letters, digits, dots and hyphens",
            "a" * 300 + ".com": "longer than 253",
        }
        for host, expected in cases.items():
            problem = cli.hostname_problem(host)
            self.assertIsNotNone(problem, host)
            self.assertIn(expected, problem, host)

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
