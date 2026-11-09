# push-screen-rtmp

Stream the GNOME desktop to a remote RTMP server without switching to an Xorg
session and without running as root. GNOME Shell captures the real Wayland
desktop through its `org.gnome.Shell.Screencast` D-Bus API, a GStreamer
pipeline encodes the frames, and `rtmpsink` publishes them to
`rtmp://HOST:PORT/APP/KEY`.

This exists because `ffmpeg -f x11grab -i :0.0` cannot work on Wayland:
`:0` is XWayland, whose root window is black, so the stream connects but the
receiver shows a black picture. The Shell screencast API captures the actual
composited desktop instead.

## Command Line

```bash
./push-screen-rtmp/push-screen-rtmp.sh [options]
./push-screen-rtmp/push-screen-rtmp.sh --dry-run     # print the pipeline only
```

The defaults target `rtmp://110.25.101.53:1935/live/stream`; `-H`, `-p`, `-a`
and `-k` change each part of that URL. Ctrl-C stops the stream.

By default it captures the **primary monitor** (geometry read from
`xrandr --listmonitors`), not the whole multi-monitor virtual screen: a
3840x1319 buffer is both a poor stream shape and heavy to encode. Pass
`--area 0,0,3840,1319` (adjust to your layout) to capture everything.

## Examples

```bash
# Whole desktop to the phone running an RTMP server
./push-screen-rtmp/push-screen-rtmp.sh -H 192.168.50.19 -p 1935 -a live -k stream

# One monitor, scaled to 1280 wide, 20 fps
./push-screen-rtmp/push-screen-rtmp.sh -H 192.168.50.19 \
    --area 0,0,1920,1200 -w 1280 -f 20

# No audio, no cursor
./push-screen-rtmp/push-screen-rtmp.sh -H 192.168.50.19 --no-audio --no-cursor

# Show the GStreamer pipeline without connecting
./push-screen-rtmp/push-screen-rtmp.sh -H 192.168.50.19 --dry-run
```

## Output

```text
[push-screen-rtmp] checking 192.168.50.19:1935
[push-screen-rtmp] streaming the desktop to rtmp://192.168.50.19:1935/live/stream
[push-screen-rtmp] pipeline: videoconvert ! tee name=t t. ! queue ! video/x-raw,format=I420 ...
[push-screen-rtmp] recording started (Ctrl-C to stop)
^C[push-screen-rtmp] stopped
```

The full pipeline is printed on one line so it can be compared with what the
receiver reports, or pasted into `gst-launch-1.0` (after adding a `pipewiresrc`
and a sink) when debugging.

## Options

| Flag/arg            | Default         | Effect                                                |
| ------------------- | --------------- | ----------------------------------------------------- |
| `-H`, `--host`      | `110.25.101.53` | RTMP server host name or IP                           |
| `-p`, `--port`      | `1935`          | RTMP server port, `1-65535`                           |
| `-a`, `--app`       | `live`          | RTMP application name, `[A-Za-z0-9_.-]+`              |
| `-k`, `--key`       | `stream`        | Stream key, `[A-Za-z0-9_.-]+`                         |
| `--area`            | primary monitor | Capture rectangle `X,Y,WIDTH,HEIGHT`                  |
| `-f`, `--framerate` | `30`            | Capture framerate, `1-60`                             |
| `-b`, `--bitrate`   | `3000`          | H.264 bitrate in kbps, `100-50000`                    |
| `-w`, `--width`     | native          | Scale the video to this width                         |
| `--audio-device`    | `default`       | PulseAudio source; use a `.monitor` for desktop audio |
| `--no-audio`        | -               | Publish video only                                    |
| `--no-cursor`       | -               | Do not draw the mouse cursor                          |
| `--dry-run`         | -               | Print the pipeline and exit                           |
| `-h`, `--help`      | -               | Print the usage screen and exit                       |

The resulting URL is `rtmp://HOST:PORT/APP/KEY`.

## Exit codes

`0` — the stream ran until Ctrl-C, or `--dry-run` printed the pipeline;
`1` — the server port cannot be reached, GNOME Shell's screencast API is not
available, another instance is already streaming, or the recording could not
start; `2` — bad usage (unknown option, missing value, bad
host/port/app/key/area/framerate/bitrate/width/audio device).

## Test

`internal/test_push_screen_rtmp.py` is the unit suite. It never captures the
screen or contacts a server:

```bash
python3 push-screen-rtmp/internal/test_push_screen_rtmp.py
```

## Requirements

- A GNOME session (Wayland or Xorg) with `org.gnome.Shell.Screencast`
- Python 3 with PyGObject (`python3-gi`); the entry finds a working
  interpreter itself
- GStreamer 1.0 plugins: `pipewiresrc`, `videoconvert`, `videoscale`,
  `x264enc`, `h264parse`, `flvmux`, `rtmpsink`, `pulsesrc`, `avenc_aac`

All of these are present on a stock Ubuntu GNOME desktop; the tool installs
nothing and needs no portal, no root and no session change.

## Guarantees

- Captures the composited Wayland desktop, not the black XWayland root
- Encodes H.264 4:2:0 (yuv420p) with AAC audio, the profile Android RTMP
  receivers accept
- Video and audio are muxed into one FLV stream by `flvmux` and sent by
  `rtmpsink`
- The screen recording stops when the process exits or Ctrl-C is pressed, so
  no orphaned recorder is left in the Shell
- The pipeline is printed before recording starts, and `--dry-run` prints it
  without touching the screen
- The server port is checked before capture starts, so an unreachable address
  fails with one clear line
- A second instance refuses to start while one is streaming (`flock` on
  `internal/runtime/screencast.lock`), so two publishers cannot fight over the
  same stream key and make the receiver drop the stream
