#!/usr/bin/env python3
"""Build QGroundControl Android APKs for x86_64 and arm64-v8a."""

import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_ROOT = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(TOOL_ROOT)

DEFAULT_IMAGE = "qgc-android-builder:latest"
DEFAULT_JOBS = 4
DEFAULT_ABI = "arm64-v8a"
ABIS = ("x86_64", "arm64-v8a")
DEFAULT_IMAGE_SCRIPT = "build-image-gst1.26.9"
IMAGE_SCRIPTS = {
    "qgc-android-builder:latest": "build-image-gst1.26.9",
    "qgc-android-builder:gst1.26.9": "build-image-gst1.26.9",
    "qgc-android-builder:gst1.18.6": "build-image-gst1.18.6",
}
BUILD_SCRIPT = os.path.join(TOOL_ROOT, "docker", "build.sh")
CONTAINER_BUILD_SCRIPT = "/usr/local/bin/build.sh"
CONTAINER_BUILD_LINK = "/usr/local/bin/build"
CONTAINER_NAME_PREFIX = "qgc-android"
# Keep in sync with BuildWorkspace.directory_for(); unknown names are refused.
SAFE_BUILD_DIR_NAMES = ("build_android", "build_android_x86_64")
SIGNED_APK = os.path.join("android-build", "build", "outputs", "apk", "release",
                          "android-build-release-signed.apk")
UNSIGNED_APK = os.path.join("android-build", "build", "outputs", "apk", "release",
                            "android-build-release-unsigned.apk")


def log(message):
    print(f"[qgc-android-builder] {message}")


def warn(message):
    print(f"[qgc-android-builder] WARNING: {message}", file=sys.stderr)


def run_command(command, **kwargs):
    log(f"$ {command}")
    return subprocess.run(command, shell=True, text=True, check=False,
                          **kwargs)


def run_and_check(command):
    result = subprocess.run(command, shell=True, check=False,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    return result.returncode == 0


class QGroundControl:
    """A QGroundControl checkout and its local build settings."""

    def __init__(self, root):
        self.root = root

    @classmethod
    def find(cls, value=None):
        if value:
            candidates = [os.path.abspath(value)]
        else:
            candidates = []
            result = subprocess.run("git rev-parse --show-toplevel", shell=True,
                                    capture_output=True, text=True, check=False)
            if result.returncode == 0:
                candidates.append(result.stdout.strip())
            candidates.append(os.path.join(REPO_ROOT, "..", "qgc"))
        for candidate in candidates:
            candidate = os.path.abspath(candidate)
            if os.path.isfile(os.path.join(candidate, "qgroundcontrol.pro")):
                return cls(candidate)
        first = candidates[0] if candidates else "?"
        raise RuntimeError(f"{first} does not look like a QGroundControl "
                           "checkout (qgroundcontrol.pro missing)")

    def keystore_password(self):
        password = os.environ.get("ANDROID_KEYSTORE_PASSWORD")
        if password:
            return password
        # The checkout's own build script keeps the local development keystore
        # password. Read it without executing the script, and fall back to an
        # unsigned build when it is absent.
        script = os.path.join(self.root, "build-android.sh")
        try:
            with open(script, encoding="utf-8") as handle:
                match = re.search(r"ANDROID_KEYSTORE_PASSWORD=([^\s\"']+)",
                                  handle.read())
                if match:
                    return match.group(1)
        except OSError:
            pass
        return None


class DockerImage:
    """A builder image and the script that creates it."""

    def __init__(self, name, script):
        self.name = name
        self.script = script

    @classmethod
    def from_name(cls, name):
        stem = IMAGE_SCRIPTS.get(name, DEFAULT_IMAGE_SCRIPT)
        suffix = ".cmd" if os.name == "nt" else ".sh"
        return cls(name, os.path.join(TOOL_ROOT, "docker", stem + suffix))

    def exists(self):
        return run_and_check(f"docker image inspect {self.name}")

    def build(self, rebuild=False):
        if not rebuild and self.exists():
            log(f"Reusing Docker image {self.name}")
            return
        log(f"Building Docker image {self.name} with "
            f"{os.path.basename(self.script)}")
        runner = "call" if self.script.endswith(".cmd") else "bash"
        command = f'{runner} "{self.script}" "{self.name}"'
        if run_command(command).returncode:
            raise RuntimeError(f"could not build Docker image {self.name}")


class BuildWorkspace:
    """Per-ABI build directory, video setting, and x86 overlay mounts."""

    def __init__(self, root, abi, clean=False, x86_video=False):
        if abi not in ABIS:
            raise RuntimeError(f"unsupported ABI: {abi}")
        self.root = os.path.abspath(root)
        if not os.path.isdir(self.root):
            raise RuntimeError(f"QGroundControl checkout not found: {self.root}")
        if os.path.realpath(self.root) == os.path.realpath(os.sep):
            raise RuntimeError("refusing to use the filesystem root as checkout")
        if not os.path.isfile(os.path.join(self.root, "qgroundcontrol.pro")):
            raise RuntimeError(f"not a QGroundControl checkout: {self.root}")
        self.abi = abi
        self.video = abi == "arm64-v8a" or x86_video
        self.build_dir = self.directory_for(self.root, abi)
        self.patches_dir = os.path.join(self.build_dir, ".patches")
        self._prepare(clean)

    @staticmethod
    def directory_for(root, abi):
        if abi == "arm64-v8a":
            return os.path.join(root, "build_android")
        return os.path.join(root, f"build_android_{abi.replace('-', '_')}")

    def _prepare(self, clean):
        if clean and os.path.exists(self.build_dir):
            self._remove_build_dir()
        os.makedirs(self.build_dir, exist_ok=True)
        if self.abi == "x86_64" and not self.video:
            log("x86_64: video streaming is disabled "
                "(GStreamer x86_64 is not PIC)")
            self._write_overlays()

    def _remove_build_dir(self):
        """Remove only this workspace's own build directory.

        Keep destructive operations behind this method. Any new build
        directory must be a direct child of the checkout and listed in
        SAFE_BUILD_DIR_NAMES; symlinks and mount points are refused.
        """
        build_dir = os.path.abspath(self.build_dir)
        root = os.path.realpath(self.root)
        if os.path.islink(build_dir):
            raise RuntimeError(f"refusing to remove symlink: {build_dir}")
        real_build = os.path.realpath(build_dir)
        if os.path.dirname(real_build) != root:
            raise RuntimeError(f"refusing to remove outside {self.root}: "
                               f"{build_dir}")
        if os.path.basename(real_build) not in SAFE_BUILD_DIR_NAMES:
            raise RuntimeError(f"refusing to remove unexpected directory: "
                               f"{build_dir}")
        if os.path.ismount(build_dir):
            raise RuntimeError(f"refusing to remove mount point: {build_dir}")
        if not os.path.isdir(build_dir):
            raise RuntimeError(f"refusing to remove non-directory: {build_dir}")
        log(f"Removing {build_dir}")
        shutil.rmtree(build_dir)

    def overlay_mounts(self):
        if self.abi != "x86_64" or self.video:
            return ""
        return (
            f'-v "{self.patches_dir}/QGCCommon.pri:'
            f'/project/source/QGCCommon.pri:ro" '
            f'-v "{self.patches_dir}/JoystickManager.h:'
            f'/project/source/src/Joystick/JoystickManager.h:ro" '
            f'-v "{self.patches_dir}/JoystickManager.cc:'
            f'/project/source/src/Joystick/JoystickManager.cc:ro" '
        )

    @staticmethod
    def _replace(text, old, new, description):
        if old not in text:
            raise RuntimeError(f"could not patch {description}: "
                               "expected text not found")
        return text.replace(old, new, 1)

    @staticmethod
    def _write_if_changed(path, content):
        try:
            with open(path, encoding="utf-8") as handle:
                if handle.read() == content:
                    return
        except OSError:
            pass
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)

    def _write_overlays(self):
        """Create the files that make the x86_64 UI build work.

        The official GStreamer x86_64 static libraries are not PIC, so linking
        video into libQGroundControl fails and Android rejects the resulting
        text-relocated .so. The UI build disables video streaming and supplies
        no-op GStreamer entry points instead.
        """
        os.makedirs(self.patches_dir, exist_ok=True)
        self._write_qgc_common()
        self._write_joystick_header()
        self._write_joystick_source()
        self._write_gst_stub()

    def _write_qgc_common(self):
        common = os.path.join(self.root, "QGCCommon.pri")
        with open(common, encoding="utf-8") as handle:
            text = handle.read()
        text = self._replace(
            text,
            '        } else:equals(ANDROID_TARGET_ARCH, x86)  {\n'
            '            CONFIG += Androidx86Build\n'
            '            DEFINES += __androidx86__\n'
            '            message("Android x86 build")\n'
            '        } else {',
            '        } else:equals(ANDROID_TARGET_ARCH, x86)  {\n'
            '            CONFIG += Androidx86Build\n'
            '            DEFINES += __androidx86__\n'
            '            message("Android x86 build")\n'
            '        } else:equals(ANDROID_TARGET_ARCH, x86_64)  {\n'
            '            DEFINES += __androidx86_64__\n'
            '            message("Android x86_64 build")\n'
            '        } else {',
            "QGCCommon.pri Android architecture")
        text = self._replace(
            text,
            '    equals(ANDROID_TARGET_ARCH, arm64-v8a)  {\n'
            '        ANDROID_TRUE_BITNESS = 64\n'
            '        ANDROID_VERSION_BITNESS = 66\n'
            '    } else {',
            '    equals(ANDROID_TARGET_ARCH, arm64-v8a)'
            '|equals(ANDROID_TARGET_ARCH, x86_64)  {\n'
            '        ANDROID_TRUE_BITNESS = 64\n'
            '        ANDROID_VERSION_BITNESS = 66\n'
            '    } else {',
            "QGCCommon.pri Android bitness")
        text = "SOURCES += /project/build/.patches/gst_stub.cpp\n" + text
        self._write_if_changed(os.path.join(self.patches_dir, "QGCCommon.pri"),
                               text)

    def _write_joystick_header(self):
        header = os.path.join(self.root, "src", "Joystick", "JoystickManager.h")
        with open(header, encoding="utf-8") as handle:
            text = handle.read()
        text = self._replace(text, '#include "../VideoReceiver/GstVideoReceiver.h"',
                            'class GstVideoReceiver;',
                            "JoystickManager.h GStreamer include")
        self._write_if_changed(os.path.join(self.patches_dir, "JoystickManager.h"),
                               text)

    def _write_joystick_source(self):
        source = os.path.join(self.root, "src", "Joystick", "JoystickManager.cc")
        with open(source, encoding="utf-8") as handle:
            text = handle.read()
        text = self._replace(text, 'gst_rec = dynamic_cast<GstVideoReceiver*>(v_rec);',
                            'gst_rec = reinterpret_cast<GstVideoReceiver*>(v_rec);',
                            "JoystickManager.cc GStreamer cast")
        self._write_if_changed(os.path.join(self.patches_dir, "JoystickManager.cc"),
                               text)

    def _write_gst_stub(self):
        content = (
            '#include <jni.h>\n'
            '#include "VideoReceiver/GStreamer.h"\n\n'
            'void GStreamer::blacklist(VideoSettings::VideoDecoderOptions) {}\n'
            'void GStreamer::initialize(int, char**, int) {}\n'
            'void* GStreamer::createVideoSink(QObject*, QQuickItem*) { return nullptr; }\n'
            'void GStreamer::releaseVideoSink(void*) {}\n'
            'VideoReceiver* GStreamer::createVideoReceiver(QObject*) { return nullptr; }\n\n'
            'extern "C" void gst_amc_jni_set_java_vm(JavaVM*) {}\n'
        )
        self._write_if_changed(os.path.join(self.patches_dir, "gst_stub.cpp"),
                               content)


class DockerContainer:
    """One named Docker container and its complete command line."""

    def __init__(self, kind, workspace, image, jobs, password, command,
                 interactive=False):
        self.workspace = workspace
        self.name = self.name_for(workspace.abi, kind)
        self.image = image
        self.jobs = jobs
        self.password = password
        self.command = command
        self.interactive = interactive

    @staticmethod
    def name_for(abi, kind):
        # Keep the ABI in the name: it changes the environment, build
        # directory, and x86 overlay mounts, which cannot be changed after
        # the container is created.
        return f"{CONTAINER_NAME_PREFIX}-{kind}-{abi}"

    def command_line(self):
        interactive = "-it " if self.interactive else ""
        user = ""
        if os.name != "nt":
            user = f"--user {os.getuid()}:{os.getgid()} "
        disable_video = "" if self.workspace.video else "-e QGC_DISABLE_VIDEO=1 "
        keystore = ""
        if self.password:
            keystore = f'-e "ANDROID_KEYSTORE_PASSWORD={self.password}" '
        return (
            f'docker run {interactive}--name {self.name} {user}'
            f'-e ANDROID_ABIS={self.workspace.abi} '
            f'-e GRADLE_USER_HOME=/project/build/.gradle '
            f'-e QGC_JOBS={self.jobs} {disable_video}{keystore}'
            f'-v "{self.workspace.root}:/project/source" '
            f'-v "{self.workspace.build_dir}:/project/build" '
            f'-v "{BUILD_SCRIPT}:{CONTAINER_BUILD_SCRIPT}:ro" '
            f'{self.workspace.overlay_mounts()}'
            f'{self.image} {self.command}'
        )

    def exists(self):
        return run_and_check(f"docker container inspect {self.name}")

    def running(self):
        result = subprocess.run(
            f'docker ps -q --filter "name=^{self.name}$"',
            shell=True, capture_output=True, text=True, check=False)
        return bool(result.stdout.strip())

    def run(self):
        if not self.exists():
            return run_command(self.command_line())
        if self.running():
            if not self.interactive:
                raise RuntimeError(f"container {self.name} is already running; "
                                   "stop it first")
            log(f"Attaching to container {self.name}")
            return run_command(f"docker attach {self.name}")
        log(f"Reusing container {self.name}")
        return run_command(f"docker start -ai {self.name}")


class Builder:
    """Build APKs and open shells for one QGroundControl checkout."""

    def __init__(self, qgc, args, password):
        self.qgc = qgc
        self.root = qgc.root if qgc else None
        self.args = args
        self.password = password
        self.image = DockerImage.from_name(args.image)

    def run(self):
        self.image.build(self.args.rebuild_image)
        if self.args.build_image_only:
            return 0
        if self.args.shell:
            self.open_shell(self.args.abis[0])
            return 0
        return self.build_all()

    def build_all(self):
        outputs = []
        failures = []
        for abi in self.args.abis:
            try:
                outputs.append(self.build_abi(abi))
            except RuntimeError as error:
                failures.append(f"{abi}: {error}")
        for output in outputs:
            log(f"Built {output}")
        for failure in failures:
            print(f"[qgc-android-builder] FAILED {failure}", file=sys.stderr)
        return 1 if failures else 0

    def build_abi(self, abi):
        workspace = BuildWorkspace(self.root, abi, self.args.clean,
                                   self.args.x86_video)
        container = DockerContainer("build", workspace, self.image.name,
                                    self.args.jobs, self.password,
                                    CONTAINER_BUILD_LINK)
        log(f"Building {abi} into {workspace.build_dir} "
            f"(container {container.name})")
        if container.run().returncode:
            raise RuntimeError(f"{abi} build failed")
        return self._publish_apk(workspace)

    def open_shell(self, abi):
        workspace = BuildWorkspace(self.root, abi, self.args.clean,
                                   self.args.x86_video)
        container = DockerContainer("shell", workspace, self.image.name,
                                    self.args.jobs, self.password, "bash",
                                    interactive=True)
        log(f"Opening a shell for {abi} (container {container.name}, "
            f"build directory {workspace.build_dir})")
        log("The checkout is /project/source and the build directory is "
            "/project/build")
        log("Run build to rebuild; type exit to leave")
        result = container.run()
        if result.returncode:
            raise RuntimeError("interactive container exited with status "
                               f"{result.returncode}")

    def _publish_apk(self, workspace):
        signed = os.path.join(workspace.build_dir, SIGNED_APK)
        unsigned = os.path.join(workspace.build_dir, UNSIGNED_APK)
        apk = signed if os.path.isfile(signed) else unsigned
        if not os.path.isfile(apk):
            raise RuntimeError(f"{workspace.abi} build finished but no APK "
                               "was produced")
        log(f"APK: {apk}")
        if not os.path.isfile(signed):
            warn("no signed APK was produced; export ANDROID_KEYSTORE_PASSWORD "
                 "before installing it on a device")
        if not self.args.out:
            return apk
        suffix = "" if workspace.video else "-novideo"
        name = f"{self.args.name}-{workspace.abi}{suffix}.apk"
        os.makedirs(self.args.out, exist_ok=True)
        destination = os.path.join(self.args.out, name)
        shutil.copy2(apk, destination)
        log(f"Copied APK to {destination}")
        return destination


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", nargs="?",
                        help="QGroundControl checkout (same as --root)")
    parser.add_argument("--root",
                        help="QGroundControl checkout (default: current git root)")
    parser.add_argument("--abi", action="append", choices=ABIS + ("all",),
                        help="ABI to build; repeat or use all (default: arm64-v8a)")
    parser.add_argument("--out", help="also copy the APK into this directory")
    parser.add_argument("--name", default="QGroundControl",
                        help="APK base name (default: %(default)s)")
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS,
                        help="parallel make jobs (default: %(default)s)")
    parser.add_argument("--image", default=DEFAULT_IMAGE,
                        help="Docker image; selects the matching image build "
                             "script (default: %(default)s)")
    parser.add_argument("--rebuild-image", action="store_true",
                        help="rebuild the Docker image even when it exists")
    parser.add_argument("--build-image-only", action="store_true",
                        help="build or reuse the Docker image and exit")
    parser.add_argument("--clean", action="store_true",
                        help="remove each ABI's build directory first")
    parser.add_argument("--x86-video", action="store_true",
                        help="try to build x86_64 with video (needs PIC GStreamer)")
    parser.add_argument("--shell", action="store_true",
                        help="open an interactive shell in the build container "
                             "instead of building")
    args = parser.parse_args()
    if args.jobs <= 0:
        parser.error("--jobs must be positive")
    abis = args.abi or [DEFAULT_ABI]
    if "all" in abis:
        args.abis = list(ABIS)
    else:
        args.abis = [abi for abi in ABIS if abi in abis]
    args.out = os.path.abspath(args.out) if args.out else None
    if args.shell and args.build_image_only:
        parser.error("--shell cannot be combined with --build-image-only")
    if args.shell and len(args.abis) != 1:
        parser.error(f"--shell needs exactly one ABI ({", ".join(ABIS)})")
    return args


def main():
    args = parse_args()
    try:
        if not shutil.which("docker"):
            raise RuntimeError("docker not found; install Docker and retry")
        qgc = None
        password = None
        if not args.build_image_only:
            qgc = QGroundControl.find(args.root or args.checkout)
            password = qgc.keystore_password()
            if not password:
                warn("ANDROID_KEYSTORE_PASSWORD is not set and no local "
                     "development password was found; the APK will be unsigned")
        return Builder(qgc, args, password).run()
    except (OSError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
