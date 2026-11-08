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

"""Regression tests for set-md-default-browser.sh.

Run with:
    python3 internal/test_set_md_default_browser.py
    python3 -m unittest discover . -v
"""

import os
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "set-md-default-browser.sh"
DESKTOP_ID = "md-in-browser.desktop"


class SetMdDefaultBrowserTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="smd-test-"))
        self.home = self.tmp / "home"
        self.apps = self.home / ".local" / "share" / "applications"
        self.share = self.tmp / "share" / "applications"
        self.bin = self.tmp / "bin"
        self.state = self.tmp / "state"
        for directory in (self.apps, self.share, self.bin, self.state):
            directory.mkdir(parents=True, exist_ok=True)

        self.browser = self.bin / "fakebrowser"
        self.browser.write_text("#!/bin/sh\nexit 0\n")
        self.browser.chmod(0o755)

        (self.share / "fakebrowser.desktop").write_text(textwrap.dedent("""\
            [Desktop Entry]
            Type=Application
            Name=Fake Browser
            Exec=fakebrowser %u
            MimeType=x-scheme-handler/https;
            """))

        self._write_exec("xdg-settings", """\
            #!/bin/sh
            if [ "$1" = get ] && [ "$2" = default-web-browser ]; then
                echo fakebrowser.desktop
            fi
            """)
        self._write_exec("xdg-mime", """\
            #!/bin/sh
            state="${FAKE_MIME_STATE:?}"
            key=$(printf '%s' "$3" | tr '/' '_')
            case "$1" in
                default) printf '%s\\n' "$2" > "$state.$key" ;;
                query)
                    case "$2" in
                        default) cat "$state.$key" 2>/dev/null ;;
                        filetype) echo text/markdown ;;
                    esac
                    ;;
            esac
            """)

    def _write_exec(self, name, body):
        path = self.bin / name
        path.write_text(textwrap.dedent(body))
        path.chmod(0o755)
        return path

    def run_tool(self, *args, extra_env=None, path=None):
        env = os.environ.copy()
        env.update(
            HOME=str(self.home),
            XDG_DATA_HOME=str(self.home / ".local" / "share"),
            XDG_DATA_DIRS=str(self.share.parent),
            FAKE_MIME_STATE=str(self.state / "mime"),
            PATH=f"{self.bin}:{path or '/usr/bin:/bin'}",
        )
        env.pop("BROWSER", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [str(SCRIPT), *args], env=env, capture_output=True, text=True)

    def default_for(self, mime):
        return (self.state / ("mime." + mime.replace("/", "_"))).read_text().strip()

    def test_installs_desktop_entry_and_sets_both_mime_types(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)

        desktop = self.apps / DESKTOP_ID
        self.assertTrue(desktop.is_file())
        text = desktop.read_text()
        self.assertIn("Exec=fakebrowser %u", text)
        self.assertIn("MimeType=text/markdown;text/x-markdown;", text)
        self.assertEqual(self.default_for("text/markdown"), DESKTOP_ID)
        self.assertEqual(self.default_for("text/x-markdown"), DESKTOP_ID)
        self.assertIn("fakebrowser", result.stdout)

    def test_running_twice_is_idempotent(self):
        self.assertEqual(self.run_tool().returncode, 0)
        first = (self.apps / DESKTOP_ID).read_text()
        self.assertEqual(self.run_tool().returncode, 0)
        self.assertEqual((self.apps / DESKTOP_ID).read_text(), first)
        self.assertEqual(self.default_for("text/markdown"), DESKTOP_ID)

    def test_status_reports_the_association(self):
        self.assertEqual(self.run_tool().returncode, 0)
        result = self.run_tool("--status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("text/markdown", result.stdout)
        self.assertIn(DESKTOP_ID, result.stdout)
        self.assertIn("web browser", result.stdout)

    def test_browser_env_var_wins(self):
        result = self.run_tool(extra_env={"BROWSER": "fakebrowser --new-window"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "Exec=fakebrowser --new-window %u",
            (self.apps / DESKTOP_ID).read_text())

    def test_unknown_option_is_bad_usage(self):
        result = self.run_tool("--bogus")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)

    def test_desktop_id_is_used_not_xdg_open(self):
        self.assertEqual(self.run_tool().returncode, 0)
        text = (self.apps / DESKTOP_ID).read_text()
        self.assertNotIn("xdg-open", text)


if __name__ == "__main__":
    unittest.main()
