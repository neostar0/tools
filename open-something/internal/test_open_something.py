#!/usr/bin/env python3
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Regression tests for open-something.sh.

Run with:
    python3 internal/test_open_something.py
    python3 -m unittest discover . -v
"""

import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "open-something.sh"


class OpenSomethingTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ofm-test-"))
        self.tree = self.tmp / "tree"
        self.bin = self.tmp / "bin"
        self.tree.mkdir()
        self.bin.mkdir()
        self.log = self.tmp / "opened.log"
        self.log.write_text("")

        self._write_exec("xdg-open", """\
            #!/bin/sh
            printf '%s\\n' "$1" >> "$XDG_OPEN_LOG"
            """)
        self._write_exec("xdg-mime", """\
            #!/bin/sh
            case "$1" in
                query)
                    case "$2" in
                        filetype) echo text/markdown ;;
                    esac
                    ;;
            esac
            exit 0
            """)

        for name in ("a-report.md",
                     "dir/b-report.md",
                     "notes/report.txt",
                     "other.md",
                     ".git/report-hidden.md",
                     "node_modules/report-dep.md"):
            self.touch(name)

    def _write_exec(self, name, body):
        path = self.bin / name
        path.write_text(textwrap.dedent(body))
        path.chmod(0o755)
        return path

    def touch(self, rel):
        path = self.tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
        return path

    def run_tool(self, *args, cwd=None):
        env = os.environ.copy()
        env.update(
            XDG_OPEN_LOG=str(self.log),
            PATH=f"{self.bin}:/usr/bin:/bin",
        )
        return subprocess.run(
            [str(SCRIPT), *args],
            cwd=str(cwd or self.tree),
            env=env,
            capture_output=True,
            text=True,
        )

    def opened(self):
        return self.log.read_text().splitlines()

    def test_default_index_opens_first_and_lists_the_rest(self):
        result = self.run_tool("report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.opened(), ["./a-report.md"])
        self.assertIn("Found 3 matching file(s)", result.stderr)
        self.assertIn("->   1) ./a-report.md", result.stderr)
        self.assertIn("     2) ./dir/b-report.md", result.stderr)
        self.assertIn("     3) ./notes/report.txt", result.stderr)
        self.assertIn("INDEX 1..3", result.stderr)

    def test_second_index_opens_the_second_match(self):
        result = self.run_tool("report", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.opened(), ["./dir/b-report.md"])
        self.assertIn("Opened 2/3", result.stdout)

    def test_index_flag_is_equivalent_to_positional_index(self):
        result = self.run_tool("-n", "3", "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.opened(), ["./notes/report.txt"])

    def test_vcs_and_dependency_directories_are_pruned(self):
        result = self.run_tool("-l", "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(".git", result.stdout)
        self.assertNotIn("node_modules", result.stdout)

    def test_list_only_opens_nothing(self):
        result = self.run_tool("-l", "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "1\t./a-report.md",
            "2\t./dir/b-report.md",
            "3\t./notes/report.txt",
        ])
        self.assertEqual(self.opened(), [])

    def test_extension_filter(self):
        result = self.run_tool("-e", "md", "-l", "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "1\t./a-report.md",
            "2\t./dir/b-report.md",
        ])

    def test_extension_filter_with_dot_and_comma(self):
        result = self.run_tool("--ext", ".md,.txt", "-l", "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 3)

    def test_pattern_is_case_insensitive(self):
        result = self.run_tool("-l", "REPORT")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 3)

    def test_path_option_and_spaces_are_preserved(self):
        self.touch("with space/my report.md")
        result = self.run_tool("-p", "with space", "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.opened(), ["with space/my report.md"])

    def test_no_match_exits_1(self):
        result = self.run_tool("does-not-exist")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no file under . matches", result.stderr)
        self.assertEqual(self.opened(), [])

    def test_out_of_range_index_exits_2_and_lists_choices(self):
        result = self.run_tool("report", "99")
        self.assertEqual(result.returncode, 2)
        self.assertIn("only 3 match(es)", result.stderr)
        self.assertIn("INDEX 1..3", result.stderr)
        self.assertEqual(self.opened(), [])

    def test_bad_index_is_bad_usage(self):
        result = self.run_tool("report", "abc")
        self.assertEqual(result.returncode, 2)
        self.assertIn("INDEX must be a positive integer", result.stderr)

    def test_missing_pattern_is_bad_usage(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("missing PATTERN", result.stderr)


if __name__ == "__main__":
    unittest.main()
