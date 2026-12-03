#!/usr/bin/env bash
# =============================================================================
# build-image-gst1.18.6.sh
#
# Build the QGroundControl Android builder image with GStreamer 1.18.6 and
# NDK 21.4.7075529.
#
# Usage:
#   ./build-image-gst1.18.6.sh [IMAGE_TAG]
#
# IMAGE_TAG defaults to qgc-android-builder:gst1.18.6.
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_TAG="qgc-android-builder:gst1.18.6"

case "${1:-}" in
    -h|--help)
        sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 0
        ;;
esac

IMAGE_TAG="${1:-$DEFAULT_TAG}"

docker_command=(docker build
    --tag "$IMAGE_TAG"
    --build-arg GST_VERSION=1.18.6
    --build-arg NDK_VERSION=21.4.7075529
    --file "$SCRIPT_DIR/Dockerfile"
    "$SCRIPT_DIR")

printf '[build-image-gst1.18.6] Docker command:'
printf ' %q' "${docker_command[@]}"
printf '\n'
"${docker_command[@]}"
