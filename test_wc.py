import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from wc import count, top_words

HERE = os.path.dirname(os.path.abspath(__file__))
WC_PY = os.path.join(HERE, "wc.py")

CASES = {
    "empty": b"",
    "single line": b"hello world\n",
    "no final newline": b"one two\nthree",
    "mixed whitespace": b"  a\tb  \t c\n\n\x0bd\x0c e  \n",
    "crlf": b"first line\r\nsecond\r\n",
    "only whitespace": b" \t \n \n",
}


def run(args, stdin=b""):
    return subprocess.run(
        [sys.executable, WC_PY, *args], input=stdin, capture_output=True
    )


class CountTests(unittest.TestCase):
    def test_counts(self):
        expected = {
            "empty": (0, 0, 0),
            "single line": (1, 2, 12),
            "no final newline": (1, 3, 13),
            "mixed whitespace": (3, 5, 20),
            "crlf": (2, 3, 20),
            "only whitespace": (2, 0, 6),
        }
        for name, data in CASES.items():
            with self.subTest(name):
                self.assertEqual(count(data), expected[name])

    def test_multibyte_characters_are_counted_once(self):
        self.assertEqual(count("héllo wörld\n".encode("utf-8")), (1, 2, 12))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data):
        path = os.path.join(self.tmp.name, "input.txt")
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_file_prints_counts_and_name(self):
        path = self.write(b"one two\nthree four five\n")
        result = run([path])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), f"2 5 24 {path}\n")
        self.assertEqual(result.stderr, b"")

    def test_stdin_prints_three_counts(self):
        result = run([], stdin=b"one two\nthree four five\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), "2 5 24\n")

    def test_empty_stdin(self):
        result = run([], stdin=b"")
        self.assertEqual(result.stdout.decode(), "0 0 0\n")

    def test_missing_file(self):
        path = os.path.join(self.tmp.name, "does-not-exist.txt")
        result = run([path])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(path, result.stderr.decode())

    def test_json_file_matches_plain_counts(self):
        cases = {**CASES, "utf8 and invalid byte": "héllo\r\nWörld ".encode() + b"\xff"}
        for name, data in cases.items():
            with self.subTest(name):
                path = self.write(data)
                plain = run([path])
                lines, words, chars = map(int, plain.stdout.split()[:3])
                result = run(["--json", path])
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(json.loads(result.stdout), {
                    "lines": lines, "words": words, "chars": chars, "file": path,
                })
                self.assertEqual(len(result.stdout.splitlines()), 1)

    def test_json_stdin_has_null_file(self):
        result = run(["--json"], stdin="héllo\r\nWörld ".encode() + b"\xff")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(json.loads(result.stdout), {
            "lines": 1, "words": 3, "chars": 14, "file": None,
        })

    def test_json_empty_stdin(self):
        result = run(["--json"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {
            "lines": 0, "words": 0, "chars": 0, "file": None,
        })

    def test_json_top_stdin_sorts_and_limits(self):
        data = b"Banana apple banana cherry APPLE banana date\n"
        for args in (["--json", "--top", "3"], ["--top=3", "--json"]):
            with self.subTest(args=args):
                result = run(args, stdin=data)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(json.loads(result.stdout), {
                    "lines": 1, "words": 7, "chars": 45, "file": None,
                    "top": [["banana", 3], ["apple", 2], ["cherry", 1]],
                })

    def test_json_top_file_accepts_either_option_order(self):
        path = self.write(b"Pear apple PEAR APPLE plum\n")
        for args in (["--top", "9", "--json", path],
                     ["--json", path, "--top", "9"]):
            with self.subTest(args=args):
                result = run(args)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(json.loads(result.stdout), {
                    "lines": 1, "words": 5, "chars": 27, "file": path,
                    "top": [["apple", 2], ["pear", 2], ["plum", 1]],
                })

    def test_json_top_empty_input_has_empty_list(self):
        result = run(["--json", "--top", "3"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {
            "lines": 0, "words": 0, "chars": 0, "file": None, "top": [],
        })

    def test_json_missing_file_stays_an_error(self):
        path = os.path.join(self.tmp.name, "missing.txt")
        result = run(["--json", path])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(path, result.stderr.decode())

    def test_json_invalid_arguments_print_no_json(self):
        for args in (["--json", "--top", "0"], ["--json", "--top", "no"],
                     ["--json", "--top"], ["--json", "a", "b"]):
            with self.subTest(args=args):
                result = run(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"usage:", result.stderr)

    def test_invalid_option_usage_text_unchanged(self):
        for args in (["--top", "0"], ["--json", "a", "b"]):
            with self.subTest(args=args):
                result = run(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(
                    result.stderr.decode(),
                    "usage: python wc.py [--top N] [--json] [--min-length N] [FILE]\n",
                )

    @unittest.skipIf(shutil.which("wc") is None, "system wc not available")
    def test_matches_system_wc_for_ascii(self):
        for name, data in CASES.items():
            with self.subTest(name):
                path = self.write(data)
                ours = run([path]).stdout.decode().split()
                theirs = subprocess.run(
                    ["wc", "-l", "-w", "-c", path], capture_output=True
                ).stdout.decode().split()
                self.assertEqual(ours, theirs)
                ours_stdin = run([], stdin=data).stdout.decode().split()
                self.assertEqual(ours_stdin, theirs[:3])


class TopWordsTests(unittest.TestCase):
    def test_orders_by_count_then_alphabetically(self):
        data = b"b a c b a b d\n"
        self.assertEqual(top_words(data, 3), [("b", 3), ("a", 2), ("c", 1)])

    def test_case_insensitive(self):
        self.assertEqual(top_words(b"The the THE cat\n", 2), [("the", 3), ("cat", 1)])

    def test_n_larger_than_distinct_words(self):
        self.assertEqual(top_words(b"x y x", 10), [("x", 2), ("y", 1)])

    def test_empty_input(self):
        self.assertEqual(top_words(b"", 3), [])

    def test_utf8_words(self):
        self.assertEqual(top_words("Wörld wörld\n".encode("utf-8"), 1), [("wörld", 2)])


class TopCliTests(unittest.TestCase):
    TEXT = b"the cat and the dog\nThe Dog ran\nzebra apple\n"
    EXPECTED = "3 the\n2 dog\n1 and\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "input.txt")
        with open(self.path, "wb") as f:
            f.write(self.TEXT)

    def test_top_file(self):
        result = run(["--top", "3", self.path])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), self.EXPECTED)
        self.assertEqual(result.stderr, b"")

    def test_top_option_after_file_and_equals_form(self):
        self.assertEqual(run([self.path, "--top=3"]).stdout.decode(), self.EXPECTED)

    def test_top_stdin(self):
        result = run(["--top", "3"], stdin=self.TEXT)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), self.EXPECTED)

    def test_top_missing_file(self):
        missing = os.path.join(self.tmp.name, "nope.txt")
        result = run(["--top", "2", missing])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(missing, result.stderr.decode())

    def test_bad_top_values_are_usage_errors(self):
        for args in (["--top"], ["--top", "0"], ["--top", "-1"], ["--top", "x"],
                     ["--top", "1", "--top", "2"], ["--top", "1", "a", "b"]):
            with self.subTest(args):
                result = run(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"usage:"))


class LinesCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data):
        path = os.path.join(self.tmp.name, "input.txt")
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_file_prints_only_line_count(self):
        path = self.write(b"one two\nthree\nfour")
        for args in (["--lines", path], [path, "--lines"]):
            with self.subTest(args=args):
                result = run(args)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"2\n")
                self.assertEqual(result.stderr, b"")

    def test_stdin_prints_only_line_count(self):
        result = run(["--lines"], stdin=b"one\ntwo\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"2\n")
        self.assertEqual(result.stderr, b"")

    def test_empty_stdin_prints_zero(self):
        result = run(["--lines"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"0\n")
        self.assertEqual(result.stderr, b"")

    def test_missing_file(self):
        path = os.path.join(self.tmp.name, "does-not-exist.txt")
        result = run(["--lines", path])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(path, result.stderr.decode())

    def test_combinations_with_other_options_are_usage_errors(self):
        for args in (["--lines", "--json"], ["--json", "--lines"],
                     ["--lines", "--top", "3"], ["--top", "3", "--lines"]):
            with self.subTest(args=args):
                result = run(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(
                    result.stderr, b"usage: python wc.py [--lines] [FILE]\n"
                )

    def test_multiple_files_is_a_usage_error(self):
        result = run(["--lines", "a", "b"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"usage: python wc.py [--lines] [FILE]\n")


class VersionTests(unittest.TestCase):
    def test_version_output_and_exit_code(self):
        r = run(["--version"])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, b"wc.py 1.0\n")
        self.assertEqual(r.stderr, b"")

    def test_version_ignores_stdin(self):
        r = run(["--version"], stdin=b"some words here\n")
        self.assertEqual(r.stdout, b"wc.py 1.0\n")


class HelpTests(unittest.TestCase):
    def test_help_names_every_option_and_exits_zero(self):
        r = run(["--help"])
        self.assertEqual(r.returncode, 0)
        out = r.stdout.decode()
        for name in ("--top", "--json", "--bytes", "--min-length",
                     "--version", "--help", "FILE"):
            self.assertIn(name, out)


class BytesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_file_counts_bytes_not_characters(self):
        path = os.path.join(self.tmp.name, "f.txt")
        with open(path, "wb") as f:
            f.write("héllo wörld\n".encode("utf-8"))
        for args in (["--bytes", path], [path, "--bytes"]):
            result = run(args)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.decode(), "14\n")
            self.assertEqual(result.stderr, b"")

    def test_stdin(self):
        result = run(["--bytes"], stdin="é\r\n".encode("utf-8"))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), "4\n")

    def test_empty_input(self):
        self.assertEqual(run(["--bytes"]).stdout.decode(), "0\n")
        path = os.path.join(self.tmp.name, "empty.txt")
        open(path, "wb").close()
        self.assertEqual(run(["--bytes", path]).stdout.decode(), "0\n")

    def test_missing_file(self):
        path = os.path.join(self.tmp.name, "nope.txt")
        result = run(["--bytes", path])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(path, result.stderr.decode())

    def test_bad_arguments(self):
        for args in (["--bytes", "a", "b"], ["--bytes", "--bytes"],
                     ["--bytes", "--json"]):
            with self.subTest(args):
                result = run(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"usage:"))


class MinLengthTests(unittest.TestCase):
    TEXT = "a bb ccc dddd héé\nee ffff\n".encode("utf-8")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "f.txt")
        with open(self.path, "wb") as f:
            f.write(self.TEXT)

    def test_count_function(self):
        self.assertEqual(count(self.TEXT)[1], 7)
        self.assertEqual(count(self.TEXT, 3)[1], 4)
        self.assertEqual(count(self.TEXT, 3)[0], 2)
        self.assertEqual(count(self.TEXT, 3)[2], count(self.TEXT)[2])
        self.assertEqual(count(self.TEXT, 99)[1], 0)

    def test_file_plain(self):
        result = run(["--min-length", "3", self.path])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), f"2 4 {len(self.TEXT.decode())} {self.path}\n")

    def test_stdin_and_equals_form(self):
        result = run(["--min-length=4"], stdin=self.TEXT)
        self.assertEqual(result.stdout.decode().split(), ["2", "2", "26"])

    def test_multibyte_length_is_in_characters(self):
        self.assertEqual(count("éé ab\n".encode(), 2)[1], 2)
        self.assertEqual(count("éé ab\n".encode(), 3)[1], 0)

    def test_json(self):
        result = run(["--json", "--min-length", "4", self.path])
        self.assertEqual(json.loads(result.stdout)["words"], 2)

    def test_top(self):
        self.assertEqual(top_words(b"a bb bb ccc", 5, 2), [("bb", 2), ("ccc", 1)])
        result = run(["--top", "5", "--min-length", "4"], stdin=b"aa bbbb Bbbb cc\n")
        self.assertEqual(result.stdout.decode(), "2 bbbb\n")

    def test_invalid_values_are_usage_errors(self):
        for args in (["--min-length"], ["--min-length", "0"], ["--min-length", "x"],
                     ["--min-length", "-2"], ["--min-length", "1", "--min-length", "2"],
                     ["--min-length", "1", "a", "b"], ["--bytes", "--min-length", "2"]):
            with self.subTest(args):
                result = run(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"usage:"))


class LegacyArgumentTests(unittest.TestCase):
    def test_two_files_print_lines_and_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.txt")
            b = os.path.join(tmp, "b.txt")
            with open(a, "wb") as f:
                f.write(b"one two\n")
            with open(b, "wb") as f:
                f.write(b"three\nfour five six\n")
            result = run([a, b])
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.decode(),
                             f"1 2 8 {a}\n2 4 20 {b}\n3 6 28 total\n")
            self.assertEqual(result.stderr, b"")
            single = run([a]).stdout.decode()
            self.assertNotIn("total", single)

    def test_missing_file_among_several(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.txt")
            missing = os.path.join(tmp, "nope.txt")
            with open(a, "wb") as f:
                f.write(b"one two\n")
            result = run([missing, a])
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout.decode(),
                             f"1 2 8 {a}\n1 2 8 total\n")
            self.assertIn(missing, result.stderr.decode())

    def test_dash_prefixed_filename_is_still_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "-x"), "wb") as f:
                f.write(b"a b\n")
            result = subprocess.run(
                [sys.executable, WC_PY, "-x"], cwd=tmp, capture_output=True
            )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), "1 2 4 -x\n")


if __name__ == "__main__":
    unittest.main()
