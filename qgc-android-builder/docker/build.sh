#!/usr/bin/env bash
# =============================================================================
# build.sh
#
# Build QGroundControl inside the qgc-android-builder container. This is the
# single build entry point: qgc-android-builder runs it for normal builds and
# mounts it into --shell sessions as /usr/local/bin/build.sh (with a `build`
# symlink).
#
# It works whether the build directory is empty (a clean build) or already
# configured by a previous run, because qmake is always regenerated first.
#
# Environment:
#   ANDROID_ABIS       ABI to build (required)
#   QGC_JOBS           Parallel make jobs (default: nproc)
#   QGC_DISABLE_VIDEO  1 disables video streaming (x86_64 UI builds)
#   QGC_SOURCE         Source tree (default: /project/source)
#   QGC_BUILD          Build directory (default: /project/build)
# =============================================================================

set -euo pipefail

source_dir="${QGC_SOURCE:-/project/source}"
build_dir="${QGC_BUILD:-/project/build}"
abi="${ANDROID_ABIS:?ANDROID_ABIS is not set}"

mkdir -p "$build_dir"
cd "$build_dir"

qmake_args=("CONFIG+=installer" "ANDROID_ABIS=$abi")
if [ "${QGC_DISABLE_VIDEO:-0}" = "1" ]; then
    qmake_args+=("CONFIG+=DISABLE_VIDEOSTREAMING")
fi

qmake "$source_dir" "${qmake_args[@]}"
make -j"${QGC_JOBS:-$(nproc)}"
