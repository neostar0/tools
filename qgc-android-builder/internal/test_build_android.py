#!/usr/bin/env python3
"""Focused unit tests for the Android APK builder."""

import argparse
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SPEC = importlib.util.spec_from_file_location(
    "build_android", os.path.join(HERE, "build_android.py"))
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

COMMON_PRI = '''        } else:equals(ANDROID_TARGET_ARCH, x86)  {
            CONFIG += Androidx86Build
            DEFINES += __androidx86__
            message("Android x86 build")
        } else {
            error("Unsupported Android architecture: $${ANDROID_TARGET_ARCH}")
        }
    }

    equals(ANDROID_TARGET_ARCH, arm64-v8a)  {
        ANDROID_TRUE_BITNESS = 64
        ANDROID_VERSION_BITNESS = 66
    } else {
        ANDROID_TRUE_BITNESS = 32
        ANDROID_VERSION_BITNESS = 34
    }
'''

HEADER = '#include "../VideoReceiver/GstVideoReceiver.h"\nclass JoystickManager {};\n'
SOURCE = '    gst_rec = dynamic_cast<GstVideoReceiver*>(v_rec);\n'


def write_file(path, content, binary=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def read_file(path):
    return Path(path).read_text(encoding="utf-8")


def fake_checkout(root):
    write_file(os.path.join(root, "qgroundcontrol.pro"), "")
    write_file(os.path.join(root, "QGCCommon.pri"), COMMON_PRI)
    write_file(os.path.join(root, "src", "Joystick", "JoystickManager.h"), HEADER)
    write_file(os.path.join(root, "src", "Joystick", "JoystickManager.cc"), SOURCE)


def build_args(**overrides):
    values = {
        "jobs": 2,
        "image": "img",
        "name": "QGC",
        "out": None,
        "clean": False,
        "x86_video": False,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


@contextlib.contextmanager
def patched_subprocess(container_exists=False, container_running=False):
    with mock.patch.object(MODULE, "run_and_check", return_value=container_exists), \
            mock.patch.object(MODULE.DockerContainer, "running",
                              return_value=container_running), \
            mock.patch.object(MODULE.subprocess, "run",
                              return_value=mock.Mock(returncode=0)) as run:
        yield run


class BuilderTests(unittest.TestCase):
    def test_replace_reports_missing_anchor(self):
        with self.assertRaises(RuntimeError):
            MODULE.BuildWorkspace._replace("abc", "zzz", "x", "test")

    def test_x86_overlays_disable_gstreamer_dependency(self):
        with tempfile.TemporaryDirectory() as root:
            fake_checkout(root)
            workspace = MODULE.BuildWorkspace(root, "x86_64")
            common = read_file(os.path.join(workspace.patches_dir, "QGCCommon.pri"))
            header = read_file(os.path.join(workspace.patches_dir,
                                            "JoystickManager.h"))
            source = read_file(os.path.join(workspace.patches_dir,
                                            "JoystickManager.cc"))
            stub = read_file(os.path.join(workspace.patches_dir, "gst_stub.cpp"))
        self.assertIn("x86_64 build", common)
        self.assertIn("arm64-v8a)|equals(ANDROID_TARGET_ARCH, x86_64)", common)
        self.assertIn("SOURCES += /project/build/.patches/gst_stub.cpp", common)
        self.assertIn("class GstVideoReceiver;", header)
        self.assertIn("reinterpret_cast<GstVideoReceiver*>", source)
        self.assertIn("gst_amc_jni_set_java_vm", stub)

    def test_workspace_sets_video_and_overlay_mounts(self):
        with tempfile.TemporaryDirectory() as root:
            fake_checkout(root)
            arm64 = MODULE.BuildWorkspace(root, "arm64-v8a")
            x86 = MODULE.BuildWorkspace(root, "x86_64")
        self.assertTrue(arm64.video)
        self.assertEqual(arm64.overlay_mounts(), "")
        self.assertFalse(x86.video)
        self.assertIn("QGCCommon.pri", x86.overlay_mounts())

    def test_build_dir_depends_only_on_abi(self):
        self.assertEqual(MODULE.BuildWorkspace.directory_for("/qgc", "arm64-v8a"),
                         "/qgc/build_android")
        self.assertEqual(MODULE.BuildWorkspace.directory_for("/qgc", "x86_64"),
                         "/qgc/build_android_x86_64")

    def test_clean_refuses_non_qgc_root(self):
        with tempfile.TemporaryDirectory() as root:
            keep = os.path.join(root, "keep.txt")
            write_file(keep, "keep")
            with self.assertRaises(RuntimeError):
                MODULE.BuildWorkspace(root, "arm64-v8a", clean=True)
            self.assertTrue(os.path.isfile(keep))

    def test_clean_refuses_unknown_abi(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            with self.assertRaises(RuntimeError):
                MODULE.BuildWorkspace(root, "../../outside", clean=True)
            self.assertTrue(os.path.isdir(root))

    def test_clean_refuses_symlink_build_dir(self):
        with tempfile.TemporaryDirectory() as root, \
                tempfile.TemporaryDirectory() as target:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            keep = os.path.join(target, "keep.txt")
            write_file(keep, "keep")
            try:
                os.symlink(target, os.path.join(root, "build_android"))
            except OSError:
                self.skipTest("symlinks are not available")
            with self.assertRaises(RuntimeError):
                MODULE.BuildWorkspace(root, "arm64-v8a", clean=True)
            self.assertTrue(os.path.isfile(keep))

    def test_clean_removes_only_expected_build_dir(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            keep = os.path.join(root, "keep.txt")
            old = os.path.join(root, "build_android", "old.txt")
            write_file(keep, "keep")
            write_file(old, "old")
            workspace = MODULE.BuildWorkspace(root, "arm64-v8a", clean=True)
            self.assertFalse(os.path.exists(old))
            self.assertTrue(os.path.isfile(keep))
            self.assertTrue(os.path.isdir(workspace.build_dir))

    def test_keystore_password_prefers_environment(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "build-android.sh"),
                       "docker run -e ANDROID_KEYSTORE_PASSWORD=localpw image\n")
            qgc = MODULE.QGroundControl(root)
            with mock.patch.dict(os.environ, {"ANDROID_KEYSTORE_PASSWORD": "envpw"}):
                self.assertEqual(qgc.keystore_password(), "envpw")
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(qgc.keystore_password(), "localpw")

    def test_qgc_find_uses_checkout_with_project_file(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            self.assertEqual(MODULE.QGroundControl.find(root).root, root)
            with self.assertRaises(RuntimeError):
                MODULE.QGroundControl.find(os.path.join(root, "missing"))

    def test_arm64_command_keeps_video(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as out:
            fake_checkout(root)
            apk = os.path.join(root, "build_android", MODULE.SIGNED_APK)
            write_file(apk, b"apk", binary=True)
            builder = MODULE.Builder(MODULE.QGroundControl(root),
                                     build_args(out=out), "pw")
            with patched_subprocess() as run:
                builder.build_abi("arm64-v8a")
                command = run.call_args.args[0]
                self.assertIn("docker run --name qgc-android-build-arm64-v8a",
                              command)
                self.assertIn("ANDROID_ABIS=arm64-v8a", command)
                self.assertNotIn("QGC_DISABLE_VIDEO", command)
                self.assertIn(f"{MODULE.BUILD_SCRIPT}:"
                              f"{MODULE.CONTAINER_BUILD_SCRIPT}:ro", command)
                self.assertTrue(os.path.isfile(os.path.join(out,
                                                            "QGC-arm64-v8a.apk")))

    def test_prints_full_docker_run_command(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as out:
            fake_checkout(root)
            apk = os.path.join(root, "build_android", MODULE.SIGNED_APK)
            write_file(apk, b"apk", binary=True)
            builder = MODULE.Builder(MODULE.QGroundControl(root),
                                     build_args(out=out), "pw")
            output = io.StringIO()
            with patched_subprocess(), contextlib.redirect_stdout(output):
                builder.build_abi("arm64-v8a")
        text = output.getvalue()
        self.assertIn("[qgc-android-builder] $ docker run", text)
        self.assertIn("--name qgc-android-build-arm64-v8a", text)
        self.assertNotIn("--rm", text)
        self.assertIn(f'-v "{root}:/project/source"', text)
        self.assertIn(f"img {MODULE.CONTAINER_BUILD_LINK}", text)

    def test_shell_opens_interactive_container(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            builder = MODULE.Builder(MODULE.QGroundControl(root), build_args(),
                                     "pw")
            output = io.StringIO()
            with patched_subprocess() as run, \
                    contextlib.redirect_stdout(output):
                builder.open_shell("arm64-v8a")
            command = run.call_args.args[0]
        self.assertTrue(command.startswith("docker run -it --name "
                                           "qgc-android-shell-arm64-v8a"))
        self.assertTrue(command.endswith("img bash"))
        self.assertIn(f'-v "{root}:/project/source"', command)
        self.assertIn("Run build to rebuild", output.getvalue())

    def test_x86_command_disables_video_and_mounts_overlays(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as out:
            fake_checkout(root)
            apk = os.path.join(root, "build_android_x86_64", MODULE.SIGNED_APK)
            write_file(apk, b"apk", binary=True)
            builder = MODULE.Builder(MODULE.QGroundControl(root),
                                     build_args(out=out), "pw")
            with patched_subprocess() as run:
                builder.build_abi("x86_64")
                command = run.call_args.args[0]
                self.assertIn("QGC_DISABLE_VIDEO=1", command)
                self.assertIn("ANDROID_ABIS=x86_64", command)
                self.assertIn(".patches/QGCCommon.pri", command)
                self.assertTrue(os.path.isfile(os.path.join(
                    out, "QGC-x86_64-novideo.apk")))


class ImageTests(unittest.TestCase):
    def test_image_build_uses_image_script(self):
        script = os.path.join(MODULE.TOOL_ROOT, "docker",
                              "build-image-gst1.18.6.sh")
        image = MODULE.DockerImage("img", script)
        output = io.StringIO()
        with patched_subprocess(), contextlib.redirect_stdout(output):
            image.build()
        text = output.getvalue()
        self.assertIn(f'[qgc-android-builder] $ bash "{script}" "img"', text)
        self.assertNotIn("--format", text)

    def test_image_reuse_skips_build(self):
        script = os.path.join(MODULE.TOOL_ROOT, "docker",
                              "build-image-gst1.18.6.sh")
        image = MODULE.DockerImage("img", script)
        with patched_subprocess(container_exists=True) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            image.build()
        run.assert_not_called()

    def test_image_selects_matching_build_script(self):
        cases = (
            ("qgc-android-builder:latest", "build-image-gst1.26.9"),
            ("qgc-android-builder:gst1.26.9", "build-image-gst1.26.9"),
            ("qgc-android-builder:gst1.18.6", "build-image-gst1.18.6"),
            ("custom/image:tag", "build-image-gst1.26.9"),
        )
        for name, stem in cases:
            with self.subTest(image=name):
                image = MODULE.DockerImage.from_name(name)
                self.assertEqual(image.script,
                                 os.path.join(MODULE.TOOL_ROOT, "docker",
                                              stem + ".sh"))

    def test_windows_uses_cmd_image_script(self):
        with mock.patch.object(MODULE.os, "name", "nt"):
            image = MODULE.DockerImage.from_name(
                "qgc-android-builder:gst1.18.6")
            self.assertTrue(image.script.endswith(
                "build-image-gst1.18.6.cmd"))

    def test_image_scripts_print_docker_build_and_accept_tag(self):
        cases = (
            ("build-image-gst1.18.6.sh", "1.18.6", "21.4.7075529",
             "qgc-android-builder:gst1.18.6"),
            ("build-image-gst1.26.9.sh", "1.26.9", "25.2.9519653",
             "qgc-android-builder:latest"),
        )
        with tempfile.TemporaryDirectory() as work:
            bin_dir = os.path.join(work, "bin")
            os.makedirs(bin_dir)
            log = os.path.join(work, "docker.log")
            docker = os.path.join(bin_dir, "docker")
            write_file(docker, f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\n')
            os.chmod(docker, 0o755)
            env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"])
            for name, gst, ndk, default_tag in cases:
                script = os.path.join(MODULE.TOOL_ROOT, "docker", name)
                for arguments, tag in (([], default_tag),
                                       (["custom/image:tag"], "custom/image:tag")):
                    with self.subTest(script=name, tag=tag):
                        if os.path.exists(log):
                            os.remove(log)
                        result = subprocess.run(
                            ["bash", script] + arguments, env=env, check=True,
                            capture_output=True, text=True)
                        command = read_file(log)
                        self.assertIn("Docker command: docker build",
                                      result.stdout)
                        self.assertIn(f"--tag {tag}", command)
                        self.assertIn(f"--build-arg GST_VERSION={gst}", command)
                        self.assertIn(f"--build-arg NDK_VERSION={ndk}", command)
                        self.assertIn(f"--file {os.path.join(MODULE.TOOL_ROOT, 'docker', 'Dockerfile')}",
                                      command)

    def test_image_scripts_exist_for_both_platforms(self):
        for stem in ("build-image-gst1.18.6", "build-image-gst1.26.9"):
            for extension in (".sh", ".cmd"):
                with self.subTest(script=stem + extension):
                    self.assertTrue(os.path.isfile(os.path.join(
                        MODULE.TOOL_ROOT, "docker", stem + extension)))
            data = Path(os.path.join(MODULE.TOOL_ROOT, "docker",
                                     stem + ".cmd")).read_bytes()
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
            self.assertIn(b"%~1", data)


class ContainerTests(unittest.TestCase):
    def test_container_names_are_stable(self):
        self.assertEqual(MODULE.DockerContainer.name_for("arm64-v8a", "build"),
                         "qgc-android-build-arm64-v8a")
        self.assertEqual(MODULE.DockerContainer.name_for("x86_64", "shell"),
                         "qgc-android-shell-x86_64")

    def test_reuses_named_container(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            workspace = MODULE.BuildWorkspace(root, "arm64-v8a")
            container = MODULE.DockerContainer(
                "build", workspace, "img", 2, None, MODULE.CONTAINER_BUILD_LINK)
            output = io.StringIO()
            with patched_subprocess(container_exists=True) as run, \
                    contextlib.redirect_stdout(output):
                container.run()
        self.assertEqual(run.call_args.args[0],
                         f"docker start -ai {container.name}")
        self.assertIn(f"Reusing container {container.name}", output.getvalue())

    def test_attaches_to_running_shell_container(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            workspace = MODULE.BuildWorkspace(root, "arm64-v8a")
            container = MODULE.DockerContainer(
                "shell", workspace, "img", 2, None, "bash", interactive=True)
            output = io.StringIO()
            with patched_subprocess(container_exists=True,
                                    container_running=True) as run, \
                    contextlib.redirect_stdout(output):
                container.run()
        self.assertEqual(run.call_args.args[0],
                         f"docker attach {container.name}")
        self.assertIn(f"Attaching to container {container.name}",
                      output.getvalue())

    def test_refuses_running_build_container(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            workspace = MODULE.BuildWorkspace(root, "arm64-v8a")
            container = MODULE.DockerContainer(
                "build", workspace, "img", 2, None, MODULE.CONTAINER_BUILD_LINK)
            with patched_subprocess(container_exists=True,
                                    container_running=True) as run:
                with self.assertRaises(RuntimeError):
                    container.run()
        run.assert_not_called()

    def test_creates_named_container_when_missing(self):
        with tempfile.TemporaryDirectory() as root:
            write_file(os.path.join(root, "qgroundcontrol.pro"), "")
            workspace = MODULE.BuildWorkspace(root, "arm64-v8a")
            container = MODULE.DockerContainer(
                "build", workspace, "img", 2, None, MODULE.CONTAINER_BUILD_LINK)
            output = io.StringIO()
            with patched_subprocess(container_exists=False) as run, \
                    contextlib.redirect_stdout(output):
                container.run()
        command = run.call_args.args[0]
        self.assertTrue(command.startswith(
            "docker run --name qgc-android-build-arm64-v8a"))
        self.assertIn(f"img {MODULE.CONTAINER_BUILD_LINK}", command)
        self.assertIn(f"[qgc-android-builder] $ {command}", output.getvalue())


class RepositoryTests(unittest.TestCase):
    def test_single_parameterized_dockerfile(self):
        path = os.path.join(MODULE.TOOL_ROOT, "docker", "Dockerfile")
        text = read_file(path)
        self.assertIn("ARG QT_VERSION=5.15.2", text)
        self.assertIn("ARG GST_VERSION=1.26.9", text)
        self.assertIn("ARG NDK_VERSION=25.2.9519653", text)
        self.assertIn("ENV ANDROID_NDK_ROOT=${ANDROID_SDK_ROOT}/ndk/${NDK_VERSION}",
                      text)
        self.assertIn('"ndk;${NDK_VERSION}"', text)
        self.assertIn(f"COPY build.sh {MODULE.CONTAINER_BUILD_SCRIPT}", text)
        self.assertIn(f"ln -s {MODULE.CONTAINER_BUILD_SCRIPT} "
                      f"{MODULE.CONTAINER_BUILD_LINK}", text)
        self.assertIn(f'CMD ["{MODULE.CONTAINER_BUILD_SCRIPT}"]', text)
        self.assertNotIn("qmake /project/source", text)
        self.assertNotIn("make -j", text)
        self.assertFalse(os.path.exists(os.path.join(
            MODULE.TOOL_ROOT, "docker", "Dockerfile.gst1.18.6")))

    def test_production_uses_native_command_strings(self):
        text = read_file(os.path.join(HERE, "build_android.py"))
        self.assertNotIn("--format", text)
        self.assertNotIn("powershell", text.lower())
        self.assertNotIn('docker("image", "inspect"', text)
        self.assertNotIn("line += ", text)

    def test_build_script_handles_clean_directory_and_options(self):
        with tempfile.TemporaryDirectory() as work:
            bin_dir = os.path.join(work, "bin")
            os.makedirs(bin_dir)
            log = os.path.join(work, "commands.log")
            for name in ("qmake", "make"):
                path = os.path.join(bin_dir, name)
                write_file(path, f'#!/bin/sh\necho "{name} $*" >> "{log}"\n')
                os.chmod(path, 0o755)
            source = os.path.join(work, "source")
            build = os.path.join(work, "build")
            os.makedirs(source)
            self.assertFalse(os.path.isdir(build))
            env = dict(os.environ,
                       PATH=bin_dir + os.pathsep + os.environ["PATH"],
                       ANDROID_ABIS="x86_64", QGC_JOBS="3",
                       QGC_DISABLE_VIDEO="1", QGC_SOURCE=source,
                       QGC_BUILD=build)
            subprocess.run(["bash", MODULE.BUILD_SCRIPT], env=env, check=True,
                           stdout=subprocess.DEVNULL)
            commands = read_file(log)
            self.assertTrue(os.path.isdir(build))
        self.assertIn(f"qmake {source} CONFIG+=installer ANDROID_ABIS=x86_64 "
                      "CONFIG+=DISABLE_VIDEOSTREAMING", commands)
        self.assertIn("make -j3", commands)


if __name__ == "__main__":
    unittest.main(verbosity=2)
