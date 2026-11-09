#!/usr/bin/env python3
"""Tests for push-screen-rtmp.

The suite never captures the screen and never contacts a server: it exercises
the pipeline builder and the entry's argument handling (including --dry-run,
which prints the pipeline and exits before any D-Bus or TCP work).

Direct:   python3 internal/test_push_screen_rtmp.py
Discover: python3 -m unittest discover push-screen-rtmp/internal -v
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
ENTRY = os.path.join(TOOL, "push-screen-rtmp.sh")

sys.path.insert(0, HERE)
import screencast  # noqa: E402

URL = "rtmp://192.0.2.10:1935/live/stream"


class Pipeline(unittest.TestCase):

    def test_publishes_to_the_rtmp_url(self):
        pipeline = screencast.build_pipeline(URL)
        self.assertIn("rtmpsink location=" + URL, pipeline)

    def test_video_is_h264_420(self):
        pipeline = screencast.build_pipeline(URL)
        self.assertIn("video/x-raw,format=I420", pipeline)
        self.assertIn("x264enc", pipeline)
        self.assertIn("h264parse", pipeline)
        self.assertIn("flvmux", pipeline)

    def test_video_is_constant_frame_rate(self):
        pipeline = screencast.build_pipeline(URL, framerate=30)
        self.assertIn("videorate", pipeline)
        self.assertIn("framerate=30/1", pipeline)

    def test_audio_is_rate_controlled(self):
        pipeline = screencast.build_pipeline(URL)
        self.assertIn("audiorate", pipeline)

    def test_ends_with_a_branch_for_the_shell_filesink(self):
        pipeline = screencast.build_pipeline(URL)
        self.assertTrue(
            pipeline.endswith("video/x-raw,format=GRAY8,width=16,height=16"),
            pipeline,
        )

    def test_audio_defaults_to_the_pulse_default_source(self):
        pipeline = screencast.build_pipeline(URL)
        self.assertIn("pulsesrc !", pipeline)
        self.assertIn("avenc_aac", pipeline)

    def test_no_audio_removes_the_audio_chain(self):
        pipeline = screencast.build_pipeline(URL, audio_device=None)
        self.assertNotIn("pulsesrc", pipeline)
        self.assertNotIn("avenc_aac", pipeline)

    def test_named_audio_device_is_quoted(self):
        pipeline = screencast.build_pipeline(
            URL, audio_device="alsa_output.pci-0000_00_1f.3.analog-stereo.monitor")
        self.assertIn(
            'pulsesrc device="alsa_output.pci-0000_00_1f.3.analog-stereo.monitor"',
            pipeline,
        )

    def test_width_adds_scaling(self):
        pipeline = screencast.build_pipeline(URL, width=1280)
        self.assertIn("videoscale", pipeline)
        self.assertIn("width=1280", pipeline)

    def test_bitrate_and_framerate_reach_x264(self):
        pipeline = screencast.build_pipeline(URL, framerate=15, bitrate=1500)
        self.assertIn("bitrate=1500", pipeline)
        self.assertIn("key-int-max=30", pipeline)


class Area(unittest.TestCase):

    def test_valid(self):
        self.assertEqual(screencast.parse_area("0,0,1920,1200"),
                         (0, 0, 1920, 1200))

    def test_invalid(self):
        for text in ("0,0,1920", "a,0,1,1", "0,0,0,1", "-1,0,1,1"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    screencast.parse_area(text)


class Entry(unittest.TestCase):

    def run_tool(self, *args):
        return subprocess.run([ENTRY] + list(args), capture_output=True,
                              text=True, timeout=60)

    def test_help_prints_usage(self):
        r = self.run_tool("--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Usage", r.stdout)

    def test_no_arguments_is_bad_usage(self):
        r = self.run_tool()
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("Usage", r.stderr)

    def test_unknown_option_is_bad_usage(self):
        r = self.run_tool("--nope")
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_bad_values_are_bad_usage(self):
        for args in (("-p", "0"), ("-p", "abc"), ("-a", "a/b"),
                     ("-k", "a b"), ("--area", "1,2,3"),
                     ("--area", "a,b,c,d"), ("-f", "0"), ("-f", "61"),
                     ("-b", "10"), ("-w", "8"),
                     ("--audio-device", "bad device")):
            with self.subTest(args=args):
                r = self.run_tool(*args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_dry_run_prints_the_pipeline_without_contacting_the_server(self):
        r = self.run_tool("--dry-run", "-H", "192.0.2.10", "-p", "1935",
                          "-a", "live", "-k", "stream")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("rtmpsink location=" + URL, r.stdout)

    def test_dry_run_no_audio(self):
        r = self.run_tool("--dry-run", "--no-audio")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("pulsesrc", r.stdout)

    def test_dry_run_width(self):
        r = self.run_tool("--dry-run", "-w", "1280")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("width=1280", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
