---
name: qgc-android-builder
description: Build QGroundControl Android APKs for x86_64 and arm64-v8a with this repo's own Docker image. Use when an emulator needs a native x86_64 APK, when the arm64 device APK must be rebuilt, or when both ABIs are required.
---

## Commands

```bash
build-qgc-apk --abi all
build-qgc-apk --root ~/qgc --abi x86_64
build-qgc-apk --abi arm64-v8a --jobs 8
build-qgc-apk --image qgc-android-builder:gst1.18.6 --abi arm64-v8a
build-qgc-apk --shell
docker/build-image-gst1.26.9.sh
docker/build-image-gst1.18.6.sh my-registry/qgc:gst1.18.6
```

## Options

| Flag              | Default                      | Description                             |
| ----------------- | ---------------------------- | --------------------------------------- |
| `--abi`           | `arm64-v8a`                  | `x86_64`, `arm64-v8a`, or `all`         |
| `--out`           | `<root>/dist`                | Output directory                        |
| `--jobs`          | `4`                          | Parallel make jobs                      |
| `--image`         | `qgc-android-builder:latest` | Docker image; selects image script      |
| `--rebuild-image` | off                          | Rebuild the Docker image                |
| `--clean`         | off                          | Remove the ABI build directory          |
| `--x86-video`     | off                          | x86_64 with video (needs PIC GStreamer) |
| `--shell`         | off                          | Interactive shell, no build             |

## Exit codes

`0` — all requested ABIs built, `1` — build failed, `2` — bad usage.

## Guarantees

- Owns one parameterized `docker/Dockerfile` and its `docker/build-image-gst*.sh/.cmd` scripts
- `latest` (GStreamer 1.26.9/NDK 25.2.9519653) and `gst1.18.6` (1.18.6/21.4.7075529)
- `--image` selects the matching image script; scripts also run standalone
  with an optional tag
- One `docker/build.sh` serves the image CMD, normal builds, and `--shell`
- Build directories depend only on ABI, never on the selected image
- Reuses named `qgc-android-build-<abi>` / `qgc-android-shell-<abi>`
  containers; remove one with `docker rm -f <name>` before changing its
  image, mounts, ABI, jobs, or environment
- Prints the image-script, `docker build`, and `docker run`/`docker start`
  commands for reuse
- Reuses the Docker image and per-ABI build directories between runs
- x86_64 defaults to a UI build because the bundled GStreamer x86_64 static
  libraries are not PIC; arm64-v8a keeps video streaming
- arm64-v8a builds in `<root>/build_android`; x86_64 uses
  `<root>/build_android_x86_64`
- Leaves the signed APK in the original build directory; `--out` also
  copies it to `<out>/<name>-<abi>[-novideo].apk`
