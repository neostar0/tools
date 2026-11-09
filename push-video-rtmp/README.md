# push-video-rtmp

Publish a video file to a remote RTMP server. ffmpeg reads the file in real
time, loops it forever, and pushes it to `rtmp://HOST:PORT/APP/KEY` in the
background, so the command returns as soon as the stream is up. Use it when an
RTMP ingest server (nginx-rtmp, SRS, a cloud live service, a media server on a
drone network) needs a camera-like source built from a file: a test clip, a
recorded flight, a synthetic pattern.

The defaults target `rtmp://110.25.101.53:1935/live/stream`; `-H`, `-p`, `-a`
and `-k` change each part of that URL.

## Command Line

```cmd
push-video-rtmp.cmd <video-file> [-H HOST] [-p PORT] [-a APP] [-k KEY]   REM Windows
push-video-rtmp.cmd --stop                                             REM Windows
```

```bash
./push-video-rtmp/push-video-rtmp.sh <video-file> [-H HOST] [-p PORT] [-a APP] [-k KEY]
./push-video-rtmp/push-video-rtmp.sh --stop
```

Run an entry with no arguments (or `--help`) for the full usage screen.

## Output

```text
[push-video-rtmp] checking 110.25.101.53:1935
[push-video-rtmp] using ffmpeg: /usr/bin/ffmpeg
[push-video-rtmp] publishing /videos/demo.mp4 to rtmp://110.25.101.53:1935/live/stream (loops forever)
[push-video-rtmp] ffmpeg command (run it yourself to watch the errors live):
    /usr/bin/ffmpeg -nostdin -hide_banner -loglevel warning -re -stream_loop -1 -i /videos/demo.mp4 -c copy -f flv rtmp://110.25.101.53:1935/live/stream

[push-video-rtmp] RTMP publishing
    rtmp://110.25.101.53:1935/live/stream
    video:  /videos/demo.mp4   (loops forever)
    logs:   .../internal/runtime/ffmpeg.log
    stop:   push-video-rtmp --stop
```

The printed ffmpeg line is shell-quoted, so it can be copied and run as-is
when you want to watch the connection errors in the terminal instead of the
log file.

## Options

| Flag/arg       | Default        | Effect                                          |
| -------------- | -------------- | ----------------------------------------------- |
| `<video-file>` | -              | File to publish; must exist and be readable     |
| `-H`, `--host` | `110.25.101.53`| RTMP server host name or IP                     |
| `-p`, `--port` | `1935`         | RTMP server port, `1-65535`                     |
| `-a`, `--app`  | `live`         | RTMP application name, `[A-Za-z0-9_.-]+`        |
| `-k`, `--key`  | `stream`       | Stream key, `[A-Za-z0-9_.-]+`                   |
| `--stop`       | -              | Stop the publisher this tool started            |
| `-h`, `--help` | -              | Print the usage screen and exit                 |

The resulting URL is `rtmp://HOST:PORT/APP/KEY`. `FFMPEG_BIN` overrides which
ffmpeg binary is used.

## Exit codes

`0` — the publisher is up, it was stopped cleanly, or it was already stopped;
`1` — the file is missing or unreadable, the server port cannot be reached, a
publisher is already running, ffmpeg could not be obtained, or the stream died
during startup (the failing log is printed); `2` — bad usage (unknown option,
missing value, bad host/port/app/key, two files).

## Test

`internal/test_push_video_rtmp.py` is the unit suite (Linux/macOS). It uses a
fake ffmpeg and a local TCP listener, so it never contacts the real server:

```bash
python3 push-video-rtmp/internal/test_push_video_rtmp.py
```

## Requirements

Bash on Linux/macOS, or `cmd` with Windows PowerShell 5.1 on Windows. Network
access to the RTMP server, and on the first run (only when the machine has no
`ffmpeg` on `PATH` and none in `internal/bin`) to download one static ffmpeg
build. Unix downloads use `curl` or `wget`; Windows uses `Invoke-WebRequest`.
The file must hold a codec FLV can carry (H.264/AAC and friends); when stream
copy is rejected the publisher retries once with an H.264/AAC transcode, and
reports ffmpeg's log if that fails too.

## Guarantees

- The file loops forever (`-stream_loop -1` at the file's native rate) and is
  paced with `-re`, so a three second clip keeps publishing until `--stop`
- The server port is checked before ffmpeg starts, so an unreachable address
  fails with one clear line instead of a retry loop in the log
- The exact ffmpeg command is printed before publishing starts, shell-quoted
  and copy-pasteable, so connection errors can be watched live
- Nothing is written outside this folder: binaries in `internal/bin`, the pid
  file and logs in `internal/runtime`
- `--stop` kills exactly the pid file this tool wrote and reports `not running`
  (exit `0`) when there is nothing to stop
- User input never reaches a child process as command text on Windows: the
  file path, URL and codec flags travel as environment variables into
  `internal/start-process.ps1`
