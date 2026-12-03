# QGroundControl Android Builder

Build QGroundControl APKs for both Android ABIs from this tools repo, using its
own Dockerfile and image build scripts (no dependency on the QGC checkout's
Docker scripts). The `x86_64` build runs natively on x86_64 emulators; the
`arm64-v8a` build is the full device build with video streaming.

## Command Line

```bash
build-qgc-apk --abi all
build-qgc-apk --root ~/qgc --abi x86_64
build-qgc-apk --abi arm64-v8a --jobs 8
```

## Options

| Flag              | Default                      | Description                                 |
| ----------------- | ---------------------------- | ------------------------------------------- |
| `--root`          | current git root             | QGroundControl checkout                     |
| `--abi`           | `arm64-v8a`                  | `x86_64`, `arm64-v8a`, or `all`; repeatable |
| `--out`           | none                         | Also copy the APK into this directory       |
| `--name`          | `QGroundControl`             | APK base name                               |
| `--jobs`          | `4`                          | Parallel make jobs                          |
| `--image`         | `qgc-android-builder:latest` | Docker image; selects the image script      |
| `--rebuild-image` | off                          | Rebuild the Docker image                    |
| `--clean`         | off                          | Remove each ABI's build directory           |
| `--x86-video`     | off                          | Try x86_64 with video (needs PIC GStreamer) |
| `--shell`         | off                          | Open an interactive shell, do not build     |

## Images

One parameterized `docker/Dockerfile` builds both images. The image scripts
supply the GStreamer and NDK versions as Docker build arguments:

| Image                           | Script                          | GStreamer | NDK            |
| ------------------------------- | ------------------------------- | --------- | -------------- |
| `qgc-android-builder:latest`    | `build-image-gst1.26.9.sh/.cmd` | `1.26.9`  | `25.2.9519653` |
| `qgc-android-builder:gst1.18.6` | `build-image-gst1.18.6.sh/.cmd` | `1.18.6`  | `21.4.7075529` |

Builds use `latest` by default; pass `--image` to select another image. The
image choice does not change the build directory, so each checkout keeps the
same per-ABI directories. Use `--clean` when switching images in one checkout
to avoid mixing artifacts from the previous image. Any tag not listed above
uses the default (`gst1.26.9`) script.

The image is built automatically when it is missing; `--rebuild-image` forces
a rebuild. The wrapper prints the script command and the script prints the
exact `docker build` command it runs.

Build the images without the wrapper (the optional argument overrides the
default tag):

```bash
docker/build-image-gst1.26.9.sh
docker/build-image-gst1.18.6.sh
docker/build-image-gst1.18.6.sh my-registry/qgc-android-builder:gst1.18.6
```

On Windows use the `.cmd` equivalents. Build an APK with a specific image:

```bash
build-qgc-apk --abi arm64-v8a
build-qgc-apk --image qgc-android-builder:gst1.18.6 --abi arm64-v8a
```

Both images use the same Dockerfile and Qt installation, so building the second
image reuses those cached layers.

## Interactive Shell

`--shell` opens a bash shell in the same build container instead of building,
using the selected `--abi` build directory:

```bash
build-qgc-apk --shell
build-qgc-apk --root ~/qgc --shell --abi x86_64
```

The checkout is mounted at `/project/source` and the ABI build directory at
`/project/build`; the shell starts there. Run `build` at any time to compile
the current sources. `--clean` empties the build directory first, and `exit`
stops the container but keeps it. The next `--shell` run attaches to a running
container with `docker attach`, or starts a stopped one with
`docker start -ai`; the complete command is printed for reuse.

## Containers

Builds and `--shell` sessions use stable container names:

- `qgc-android-build-<abi>` for builds
- `qgc-android-shell-<abi>` for interactive shells

The ABI is part of the name because it changes the environment, build
directory, and x86 overlay mounts. Container settings are fixed when the
container is created, so one name cannot be reused for different ABIs.

The tool reuses an existing container with `docker start -ai` and creates it
once when it is missing. A running shell container is attached with
`docker attach`; build containers must not already be running. A reused
container keeps its original image, mounts, ABI, jobs, and environment, so
remove it before changing those settings:

```bash
docker rm -f qgc-android-build-arm64-v8a
```

`--clean` only clears the build directory, so the container is still reused.

Inspect a finished build with `docker logs qgc-android-build-arm64-v8a`;
restart it with `docker start -ai <name>`. Remove it with `docker rm -f <name>`
to force a fresh container. Anonymous containers left by older versions can be
cleaned up with `docker container prune`.

## Clean Safety

`--clean` only removes `build_android` or `build_android_x86_64` directly under
a checkout that contains `qgroundcontrol.pro`. The tool refuses to delete a
symlink, a mount point, an unexpected directory name, an unknown ABI path, or
anything outside the checkout.

## Layout

- `internal/build_android.py` — CLI plus `QGroundControl`, `DockerImage`,
  `BuildWorkspace`, `DockerContainer`, and `Builder`
- `docker/` — parameterized Dockerfile and image build scripts

## Container Build Script

`docker/build.sh` is the single build entry point. It keeps its `.sh` name in
the image as `/usr/local/bin/build.sh`, and `/usr/local/bin/build` is a symlink
to it. The image's default `CMD` runs `/usr/local/bin/build.sh` directly, the
script is also mounted at runtime, and `--shell` uses the `build` symlink, so
the image's default `CMD`, the tool's builds, and `--shell` sessions all run
the same file. Automated and manual rebuilds therefore use identical settings.
Images built before this layout are rebuilt automatically on the next run.

The script runs `qmake` followed by `make` in `/project/build`; the directory
is created when missing and reconfigured when it already exists, so a build
works whether the build directory was cleaned or left over from an earlier
run.

## Output

The canonical APK paths are the build directories:
- arm64-v8a — full build with video streaming.
- x86_64 — native UI build. Video streaming is disabled because the official
  GStreamer x86_64 static libraries are not position-independent and Android
  rejects the resulting text relocations.

Build directories:
- arm64-v8a: `<root>/build_android/android-build/build/outputs/apk/release/android-build-release-signed.apk`
- x86_64: `<root>/build_android_x86_64/android-build/build/outputs/apk/release/android-build-release-signed.apk`

These directories are used for every image, so different checkouts can use
different `--image` values without sharing build artifacts.

`--out DIR` optionally copies the APK as `<name>-<abi>[-novideo].apk`.

## Reusing the Docker commands

Every run prints the exact commands it executes, with absolute paths and shell
quoting, so they can be copied from the log and used again later without this
wrapper. When an image is built or rebuilt, the wrapper prints the image-script
command and the script prints its complete `docker build` command. Each ABI
prints the complete `docker run --name ...` command when a container is
created, or `docker start -ai <name>` when it is reused; the `docker run`
command includes all mounts and environment (including
`ANDROID_KEYSTORE_PASSWORD` when available).

The tool signs with the checkout's `android/android_release.keystore`. It reads
`ANDROID_KEYSTORE_PASSWORD` from the environment, then from the checkout's
`build-android.sh`; without either it produces an unsigned APK.

## Exit codes

`0` — all requested ABIs built, `1` — build failed, `2` — bad usage.

## Requirements

Docker. Builds create the selected `qgc-android-builder` image (Qt 5.15.2 for
Android plus its GStreamer/NDK pair) and can take a while; later builds reuse
it. Builds run in a container and write only under the checkout's
`build_android_<abi>` directory and the output directory.
