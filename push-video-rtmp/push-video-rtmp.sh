#!/bin/bash
# Publish a video file to an RTMP server: ffmpeg loops the file forever and
# pushes it to rtmp://HOST:PORT/APP/KEY in the background until --stop.
set -euo pipefail

SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
    DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    case "$SOURCE" in /*) ;; *) SOURCE="$DIR/$SOURCE" ;; esac
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"

RUNTIME="$SCRIPT_DIR/internal/runtime"
BIN_DIR="$SCRIPT_DIR/internal/bin"
FFMPEG_PIDFILE="$RUNTIME/ffmpeg.pid"
FFMPEG_LOG="$RUNTIME/ffmpeg.log"

HOST="192.168.50.19"
PORT="1935"
APP="live"
KEY="stream"
STOP=0
FILE=""

usage() { cat "$SCRIPT_DIR/internal/usage.md"; }
log() { echo "[push-video-rtmp] $*"; }
fail() { echo "[push-video-rtmp] ERROR: $*" >&2; exit 1; }
usage_error() {
    echo "[push-video-rtmp] ERROR: $*" >&2
    usage >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --stop) STOP=1 ;;
        -H|--host)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            HOST="$2"
            shift ;;
        -p|--port)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            PORT="$2"
            shift ;;
        -a|--app)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            APP="$2"
            shift ;;
        -k|--key)
            [ $# -ge 2 ] || usage_error "$1 needs a value"
            KEY="$2"
            shift ;;
        -*) usage_error "unknown option: $1" ;;
        *)
            [ -z "$FILE" ] || usage_error "only one video file may be given"
            FILE="$1" ;;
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

URL="rtmp://$HOST:$PORT/$APP/$KEY"

fetch() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 3 --connect-timeout 20 -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1"
    else
        fail "neither curl nor wget is available to download ffmpeg"
    fi
}

alive() { [ -n "$1" ] && kill -0 "$1" 2>/dev/null; }

read_pid() { cat "$1" 2>/dev/null || true; }

stop_publisher() {
    local pid
    [ -f "$FFMPEG_PIDFILE" ] || return 1
    pid="$(read_pid "$FFMPEG_PIDFILE")"
    rm -f "$FFMPEG_PIDFILE"
    alive "$pid" || return 1
    kill "$pid" 2>/dev/null || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        alive "$pid" || break
        sleep 0.5
    done
    kill -9 "$pid" 2>/dev/null || true
    log "stopped publisher (pid $pid)"
    return 0
}

server_reachable() {
    if command -v timeout >/dev/null 2>&1; then
        timeout 5 bash -c "exec 3<>/dev/tcp/$HOST/$PORT" 2>/dev/null
    else
        (exec 3<>"/dev/tcp/$HOST/$PORT") 2>/dev/null
    fi
}

install_ffmpeg() {
    local url tmp src
    [ "$(uname -s)" = "Linux" ] || fail "no bundled ffmpeg for $(uname -s) - install ffmpeg yourself and set FFMPEG_BIN=/path/to/ffmpeg"
    case "$(uname -m)" in
        x86_64|amd64)
            url="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz" ;;
        aarch64|arm64)
            url="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linuxarm64-gpl.tar.xz" ;;
        *)
            fail "no bundled ffmpeg for $(uname -m) - install ffmpeg yourself and set FFMPEG_BIN=/path/to/ffmpeg" ;;
    esac
    tmp="$(mktemp -d)"
    log "ffmpeg not found - downloading the static build once (~150 MB)"
    fetch "$url" "$tmp/ffmpeg.tar.xz" || { rm -rf "$tmp"; fail "download failed: $url"; }
    tar -xJf "$tmp/ffmpeg.tar.xz" -C "$tmp"
    src="$(find "$tmp" -maxdepth 3 -type f -name ffmpeg | head -n 1)"
    [ -n "$src" ] || { rm -rf "$tmp"; fail "the ffmpeg archive contains no ffmpeg binary"; }
    mkdir -p "$BIN_DIR"
    install -m 0755 "$src" "$BIN_DIR/ffmpeg"
    rm -rf "$tmp"
    FFMPEG="$BIN_DIR/ffmpeg"
}

FFMPEG=""
select_ffmpeg() {
    if [ -n "${FFMPEG_BIN:-}" ]; then
        FFMPEG="$FFMPEG_BIN"
    elif [ -x "$BIN_DIR/ffmpeg" ]; then
        FFMPEG="$BIN_DIR/ffmpeg"
    elif command -v ffmpeg >/dev/null 2>&1; then
        FFMPEG="$(command -v ffmpeg)"
    else
        install_ffmpeg
    fi
    "$FFMPEG" -version >/dev/null 2>&1 || fail "ffmpeg does not run: $FFMPEG"
}

STARTED=0
OK=0
on_exit() {
    if [ "$OK" -ne 1 ] && [ "$STARTED" -eq 1 ]; then
        stop_publisher >/dev/null 2>&1 || true
        log "cleaned up after a failed start"
    fi
}
trap on_exit EXIT

mkdir -p "$RUNTIME"

if [ "$STOP" -eq 1 ]; then
    [ -z "$FILE" ] || usage_error "--stop takes no video file"
    if stop_publisher; then
        log "stopped"
    else
        log "not running"
    fi
    exit 0
fi

[ -n "$FILE" ] || usage_error "a video file is required"
[ -f "$FILE" ] || fail "not a file: $FILE"
[ -r "$FILE" ] || fail "not readable: $FILE"
FILE="$(cd "$(dirname "$FILE")" && pwd)/$(basename "$FILE")"

if alive "$(read_pid "$FFMPEG_PIDFILE")"; then
    fail "already publishing - run 'push-video-rtmp --stop' first"
fi
rm -f "$FFMPEG_PIDFILE"

log "checking $HOST:$PORT"
server_reachable || fail "cannot reach $HOST:$PORT - check the server address and that it is up"

select_ffmpeg
log "using ffmpeg: $FFMPEG"

print_command() {
    local rendered
    printf -v rendered '%q ' "$FFMPEG" "$@"
    log "ffmpeg command (run it yourself to watch the errors live):"
    echo "    $rendered"
}

launch_ffmpeg() {
    local args=(-nostdin -hide_banner -loglevel warning -re -stream_loop -1 -i "$FILE" \
        "$@" -f flv "$URL")
    print_command "${args[@]}"
    "$FFMPEG" "${args[@]}" >"$FFMPEG_LOG" 2>&1 </dev/null &
    FFMPEG_PID=$!
    echo "$FFMPEG_PID" > "$FFMPEG_PIDFILE"
    STARTED=1
}

log "publishing $FILE to $URL (loops forever)"
launch_ffmpeg -c copy
sleep 2
if ! alive "$FFMPEG_PID"; then
    log "stream copy was rejected - retrying with an H.264/AAC transcode"
    launch_ffmpeg -c:v libx264 -preset veryfast -pix_fmt yuv420p -c:a aac
    sleep 3
    if ! alive "$FFMPEG_PID"; then
        log "ffmpeg could not publish $FILE - its log follows"
        tail -n 30 "$FFMPEG_LOG" >&2 || true
        exit 1
    fi
fi

OK=1

echo
log "RTMP publishing"
echo "    $URL"
echo "    video:  $FILE   (loops forever)"
echo "    logs:   $FFMPEG_LOG"
echo "    stop:   push-video-rtmp --stop"
