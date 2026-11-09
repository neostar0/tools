Usage: push-screen-rtmp [-H HOST] [-p PORT] [-a APP] [-k KEY]
                        [--area X,Y,WIDTH,HEIGHT] [-f FPS] [-b KBPS]
                        [-w WIDTH] [--audio-device NAME] [--no-audio]
                        [--no-cursor] [--dry-run]

Stream the GNOME desktop to rtmp://HOST:PORT/APP/KEY without changing the
session: GNOME Shell captures the screen and a GStreamer pipeline encodes it
and publishes it. Ctrl-C stops the stream.

Options:
  -H, --host HOST       RTMP server host (default: 110.25.101.53)
  -p, --port PORT       RTMP server port (default: 1935)
  -a, --app APP         RTMP application name (default: live)
  -k, --key KEY         stream key (default: stream)
  --area X,Y,W,H        capture only this rectangle (default: primary monitor)
  -f, --framerate FPS   capture framerate (default: 30)
  -b, --bitrate KBPS    H.264 bitrate (default: 3000)
  -w, --width PX        scale the video to this width
  --audio-device NAME   PulseAudio source (default: default)
  --no-audio            do not capture audio
  --no-cursor           do not draw the mouse cursor
  --dry-run             print the GStreamer pipeline and exit
  -h, --help            print this help and exit

Exit codes: 0 = the stream ran until Ctrl-C, or --dry-run printed the pipeline;
            1 = the server is unreachable, GNOME Shell screencast is missing,
            another instance is already streaming, or the recording could not
            start; 2 = bad usage
