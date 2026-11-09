#!/usr/bin/env python3
"""Tests for the push-video-rtmp entry.

Every test runs a copy of the entry inside a temporary directory, with a fake
ffmpeg on FFMPEG_BIN and a local TCP listener standing in for the RTMP server,
so no real stream is ever published and nothing outside the temporary copy is
written.

Direct:   python3 internal/test_push_video_rtmp.py
Discover: python3 -m unittest discover push-video-rtmp/internal -v
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
ENTRY = os.path.join(TOOL, "push-video-rtmp.sh")
USAGE = os.path.join(HERE, "usage.md")

FAKE_FFMPEG = """\
#!/bin/bash
if [ "${1:-}" = "-version" ]; then
    echo "fake ffmpeg version 0.0"
    exit 0
fi
printf '%s\\n' "$@" > "$FAKE_FF_LOG"
exec sleep 60
"""


class ToolCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="push-video-rtmp-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

        self.tool_dir = os.path.join(self.tmp, "tool")
        os.makedirs(os.path.join(self.tool_dir, "internal"))
        shutil.copy(ENTRY, os.path.join(self.tool_dir, "push-video-rtmp.sh"))
        shutil.copy(USAGE, os.path.join(self.tool_dir, "internal", "usage.md"))
        self.entry = os.path.join(self.tool_dir, "push-video-rtmp.sh")
        os.chmod(self.entry, 0o755)

        self.ffmpeg = os.path.join(self.tmp, "ffmpeg")
        with open(self.ffmpeg, "w", encoding="utf-8") as fh:
            fh.write(FAKE_FFMPEG)
        os.chmod(self.ffmpeg, 0o755)
        self.ff_log = os.path.join(self.tmp, "ffmpeg.args")

        self.video = os.path.join(self.tmp, "clip.mp4")
        with open(self.video, "wb") as fh:
            fh.write(b"not really a video")

    def run_tool(self, *args):
        env = dict(os.environ)
        env["FFMPEG_BIN"] = self.ffmpeg
        env["FAKE_FF_LOG"] = self.ff_log
        return subprocess.run([self.entry] + list(args), env=env,
                              capture_output=True, text=True, timeout=60)

    def ffmpeg_args(self):
        with open(self.ff_log, encoding="utf-8") as fh:
            return fh.read().splitlines()


class Usage(ToolCase):

    def test_help_prints_usage(self):
        r = self.run_tool("--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Usage", r.stdout)

    def test_no_arguments_is_bad_usage(self):
        r = self.run_tool()
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("Usage", r.stderr)

    def test_two_files_is_bad_usage(self):
        r = self.run_tool(self.video, self.video)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_bad_values_are_bad_usage(self):
        for flag, value in (("-p", "0"), ("-p", "70000"), ("-p", "abc"),
                            ("-a", "a/b"), ("-k", "a b"), ("-H", "a b")):
            with self.subTest(flag=flag, value=value):
                r = self.run_tool(self.video, flag, value)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_unknown_option_is_bad_usage(self):
        r = self.run_tool(self.video, "--nope")
        self.assertEqual(r.returncode, 2, r.stderr)


class Failures(ToolCase):

    def test_missing_file(self):
        r = self.run_tool(os.path.join(self.tmp, "absent.mp4"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not a file", r.stderr)

    def test_unreachable_server(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        r = self.run_tool(self.video, "-H", "127.0.0.1", "-p", str(port))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("cannot reach", r.stderr)

    def test_stop_without_a_publisher(self):
        r = self.run_tool("--stop")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("not running", r.stdout)


class Publish(ToolCase):

    def start_server(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(5)
        self.addCleanup(srv.close)
        port = srv.getsockname()[1]

        def accept():
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                conn.close()

        threading.Thread(target=accept, daemon=True).start()
        return port

    def test_publishes_the_expected_url_and_stops(self):
        port = self.start_server()
        r = self.run_tool(self.video, "-H", "127.0.0.1", "-p", str(port),
                          "-a", "live", "-k", "key1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("rtmp://127.0.0.1:%d/live/key1" % port, r.stdout)
        self.assertIn("ffmpeg command", r.stdout)
        self.assertIn("-stream_loop -1", r.stdout)

        args = self.ffmpeg_args()
        self.assertIn("-stream_loop", args)
        self.assertIn("-1", args)
        self.assertIn("-re", args)
        self.assertIn("-f", args)
        self.assertIn("flv", args)
        self.assertEqual(args[-1], "rtmp://127.0.0.1:%d/live/key1" % port)
        self.assertEqual(args[args.index("-i") + 1], self.video)

        pidfile = os.path.join(self.tool_dir, "internal", "runtime", "ffmpeg.pid")
        with open(pidfile, encoding="utf-8") as fh:
            pid = int(fh.read().strip())

        r = self.run_tool("--stop")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("stopped publisher", r.stdout)
        self.assertFalse(os.path.exists(pidfile))
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail("the publisher was still running after --stop")

    def test_refuses_a_second_publisher(self):
        port = self.start_server()
        first = self.run_tool(self.video, "-H", "127.0.0.1", "-p", str(port))
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.addCleanup(self.run_tool, "--stop")
        second = self.run_tool(self.video, "-H", "127.0.0.1", "-p", str(port))
        self.assertEqual(second.returncode, 1, second.stdout + second.stderr)
        self.assertIn("already publishing", second.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
