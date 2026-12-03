Usage: build-qgc-apk [QGC_ROOT] [options]

Build QGroundControl Android APKs with this repo's own Docker image.

Options:
    --root DIR            QGroundControl checkout (default: current git root)
    --abi ABI             x86_64, arm64-v8a, or all. Repeatable.
                          Default: arm64-v8a (full build, original
                          build_android output). Use all for both.
    --out DIR             Also copy the APK into this directory
    --name NAME           APK base name (default: QGroundControl)
    --jobs N              Parallel make jobs (default: 4)
    --image NAME          Docker image (default: qgc-android-builder:latest);
                          selects the matching build-image-gst*.sh/.cmd
    --rebuild-image       Rebuild the Docker image first
    --clean               Remove each ABI's build directory first
    --x86-video           Try to build x86_64 with video streaming. This needs
                          GStreamer x86_64 libraries built with -fPIC; the
                          bundled official static libraries are not PIC.
    --shell               Open a bash shell in the build container instead of
                          building. Uses --abi (default arm64-v8a); needs
                          exactly one ABI. --clean empties the build directory
                          first.
    -h, --help            Show this message and exit

Build directories (the same for every image):
    arm64-v8a   <QGC_ROOT>/build_android
    x86_64      <QGC_ROOT>/build_android_x86_64

Output:
    arm64-v8a:
        build_android/android-build/build/outputs/apk/release/android-build-release-signed.apk
    x86_64:
        build_android_x86_64/android-build/build/outputs/apk/release/android-build-release-signed.apk

With --out DIR the APK is also copied as <name>-<abi>[-novideo].apk.

The default image uses docker/build-image-gst1.26.9.sh; the gst1.18.6 image
uses docker/build-image-gst1.18.6.sh. Select an image with --image. Both
scripts build docker/Dockerfile with GStreamer/NDK build arguments and can be
run directly with an optional tag:

    docker/build-image-gst1.26.9.sh [TAG]
    docker/build-image-gst1.18.6.sh [TAG]

Every run prints the script command and the complete docker build/run/start
command so it can be reused directly without this wrapper.

Inside --shell, run build to compile the current sources. The image CMD,
normal builds, and --shell all use the same build script. It works with an
empty or existing build directory.

Build and --shell sessions use named containers:
    qgc-android-build-<abi>   automated builds
    qgc-android-shell-<abi>   interactive shells

An existing container is reused with docker start -ai and keeps its original
image, mounts, ABI, jobs, and environment. A running shell container is
attached with docker attach; run --shell again to enter it. Remove a container
with docker rm -f <name> before changing those settings; --clean only clears
the build directory.

Exit codes:
    0  all requested ABIs built
    1  build failed (Docker, qmake, make, signing, or copy)
    2  bad usage
