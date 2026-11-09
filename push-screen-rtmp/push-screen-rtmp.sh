#!/bin/bash
# Stream the GNOME desktop to an RTMP server without changing the session.
# GNOME Shell's screencast D-Bus API captures the real Wayland desktop and
# hands the frames to a GStreamer pipeline that ends in rtmpsink.
set -euo pipefail

SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
    DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    case "$SOURCE" in /*) ;; *) SOURCE="$DIR/$SOURCE" ;; esac
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
RUNTIME="$SCRIPT_DIR/internal/runtime"
LOCKFILE="$RUNTIME/screencast.lock"

HOST="110.25.101.53"
PORT="1935"
APP="live"
KEY="stream"
AREA=""
FRAMERATE="30"
BITRATE="3000"
WIDTH=""
AUDIO_DEVICE="default"
NO_AUDIO=0
NO_CURSOR=0
DRY_RUN=0

usage() { cat "$SCRIPT_DIR/internal/usage.md"; }
log() { echo "[push-screen-rtmp] $*"; }
fail() { echo "[push-screen-rtmp] ERROR: $*" >&2; exit 1; }
usage_error() {
    echo "[push-screen-rtmp] ERROR: $*" >&2
    usage >&2
    exit 2
}

if [ $# -eq 0 ]; then
    usage >&2
    exit 2
fi

while [ $# -gt 0 ]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        -H|--host)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            HOST="$2"; shift ;;
        -p|--port)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            PORT="$2"; shift ;;
        -a|--app)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            APP="$2"; shift ;;
        -k|--key)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            KEY="$2"; shift ;;
        --area)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            AREA="$2"; shift ;;
        -f|--framerate)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            FRAMERATE="$2"; shift ;;
        -b|--bitrate)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            BITRATE="$2"; shift ;;
        -w|--width)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            WIDTH="$2"; shift ;;
        --audio-device)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            AUDIO_DEVICE="$2"; shift ;;
        --no-audio) NO_AUDIO=1 ;;
        --no-cursor) NO_CURSOR=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -*) usage_error "unknown option: $1" ;;
        *) usage_error "unexpected argument: $1" ;;
    esac
    shift
done

case "$HOST" in
    ""|*[!A-Za-z0-9_.:-]*) usage_error "invalid host: '$HOST'" ;;
esac
case "$PORT" in
    ""|*[!0-9]*) usage_error "invalid port: '$PORT'" ;;
esac
if [ "$PORT" -lt 1 ] || [ "$PORT" -gt 65535 ]; then
    usage_error "invalid port: '$PORT' (1-65535)"
fi
case "$APP" in
    ""|*[!A-Za-z0-9_.-]*) usage_error "invalid RTMP application: '$APP' (letters, digits, . _ - only)" ;;
esac
case "$KEY" in
    ""|*[!A-Za-z0-9_.-]*) usage_error "invalid stream key: '$KEY' (letters, digits, . _ - only)" ;;
esac
if [ -n "$AREA" ]; then
    case "$AREA" in
        *[!0-9,]*) usage_error "invalid area: '$AREA' (X,Y,WIDTH,HEIGHT)" ;;
    esac
    if [ "$(awk -F, '{print NF}' <<<"$AREA")" -ne 4 ]; then
        usage_error "invalid area: '$AREA' (X,Y,WIDTH,HEIGHT)"
    fi
fi
case "$FRAMERATE" in
    ""|*[!0-9]*) usage_error "invalid framerate: '$FRAMERATE'" ;;
esac
if [ "$FRAMERATE" -lt 1 ] || [ "$FRAMERATE" -gt 60 ]; then
    usage_error "invalid framerate: '$FRAMERATE' (1-60)"
fi
case "$BITRATE" in
    ""|*[!0-9]*) usage_error "invalid bitrate: '$BITRATE'" ;;
esac
if [ "$BITRATE" -lt 100 ] || [ "$BITRATE" -gt 50000 ]; then
    usage_error "invalid bitrate: '$BITRATE' (100-50000 kbps)"
fi
if [ -n "$WIDTH" ]; then
    case "$WIDTH" in
        ""|*[!0-9]*) usage_error "invalid width: '$WIDTH'" ;;
    esac
    if [ "$WIDTH" -lt 16 ] || [ "$WIDTH" -gt 7680 ]; then
        usage_error "invalid width: '$WIDTH' (16-7680)"
    fi
fi
case "$AUDIO_DEVICE" in
    ""|*[!A-Za-z0-9_.:@-]*) usage_error "invalid audio device: '$AUDIO_DEVICE'" ;;
esac

# Default to the primary monitor instead of the whole virtual screen: a
# multi-monitor Wayland desktop is a single very wide buffer, which is both a
# poor stream shape and heavy to encode.
primary_area() {
    command -v xrandr >/dev/null 2>&1 || return 0
    xrandr --listmonitors 2>/dev/null | awk '
        /^ *[0-9]+: / {
            geom = ""
            for (i = 1; i <= NF; i++)
                if ($i ~ /^[0-9]+\/[0-9]+x[0-9]+\/[0-9]+\+[0-9]+\+[0-9]+$/)
                    geom = $i
            if (geom == "")
                next
            split(geom, a, /[\/x+]/)
            area = a[5] "," a[6] "," a[1] "," a[3]
            if ($0 ~ /\*/) { print area; found = 1; exit }
            if (first == "")
                first = area
        }
        END { if (!found && first != "") print first }
    '
}

if [ -z "$AREA" ]; then
    AREA="$(primary_area)"
    if [ -z "$AREA" ]; then
        log "xrandr gave no monitor geometry - capturing the whole screen"
    fi
fi

URL="rtmp://$HOST:$PORT/$APP/$KEY"

find_python() {
    local candidate
    for candidate in "${PYTHON:-}" /usr/bin/python3 python3; do
        [ -n "$candidate" ] || continue
        if "$candidate" -c 'import gi; gi.require_version("Gio", "2.0")' >/dev/null 2>&1; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

server_reachable() {
    if command -v timeout >/dev/null 2>&1; then
        timeout 5 bash -c "exec 3<>/dev/tcp/$HOST/$PORT" 2>/dev/null
    else
        (exec 3<>"/dev/tcp/$HOST/$PORT") 2>/dev/null
    fi
}

PY=""
if [ "$DRY_RUN" -eq 0 ]; then
    PY="$(find_python)" || fail "python3 with PyGObject is required (install python3-gi)"
fi

args=(--url "$URL"
      --framerate "$FRAMERATE"
      --bitrate "$BITRATE"
      --audio-device "$AUDIO_DEVICE")
if [ -n "$AREA" ]; then args+=(--area "$AREA"); fi
if [ -n "$WIDTH" ]; then args+=(--width "$WIDTH"); fi
if [ "$NO_AUDIO" -eq 1 ]; then args+=(--no-audio); fi
if [ "$NO_CURSOR" -eq 1 ]; then args+=(--no-cursor); fi
if [ "$DRY_RUN" -eq 1 ]; then args+=(--dry-run); fi

if [ "$DRY_RUN" -eq 1 ]; then
    PY="${PYTHON:-python3}"
    exec "$PY" "$SCRIPT_DIR/internal/screencast.py" "${args[@]}"
fi

mkdir -p "$RUNTIME"
if command -v flock >/dev/null 2>&1; then
    exec 9>"$LOCKFILE"
    if ! flock -n 9; then
        fail "already streaming - stop the running instance first"
    fi
fi

log "checking $HOST:$PORT"
server_reachable || fail "cannot reach $HOST:$PORT - check the server address and that it is up"

exec "$PY" "$SCRIPT_DIR/internal/screencast.py" "${args[@]}"
