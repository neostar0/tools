#!/usr/bin/env bash
# =============================================================================
# build-image-gst1.26.9.sh
#
# Build the QGroundControl Android builder image with GStreamer 1.26.9 and
# NDK 25.2.9519653.
#
# Usage:
#   ./build-image-gst1.26.9.sh [IMAGE_TAG]
#
# IMAGE_TAG defaults to qgc-android-builder:latest.
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_TAG="qgc-android-builder:latest"

case "${1:-}" in
    -h|--help)
        sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 0
        ;;
esac

IMAGE_TAG="${1:-$DEFAULT_TAG}"

docker_command=(docker build
    --tag "$IMAGE_TAG"
    --build-arg GST_VERSION=1.26.9
    --build-arg NDK_VERSION=25.2.9519653
    --file "$SCRIPT_DIR/Dockerfile"
    "$SCRIPT_DIR")

printf '[build-image-gst1.26.9] Docker command:'
printf ' %q' "${docker_command[@]}"
printf '\n'
"${docker_command[@]}"
