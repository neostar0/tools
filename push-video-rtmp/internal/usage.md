Usage: push-video-rtmp <video-file> [-H HOST] [-p PORT] [-a APP] [-k KEY]
       push-video-rtmp --stop

Publish <video-file> to an RTMP server with ffmpeg. The file loops forever and
is sent to rtmp://HOST:PORT/APP/KEY in the background; --stop ends it.

Options:
  -H, --host HOST   RTMP server host (default: 110.25.101.53)
  -p, --port PORT   RTMP server port (default: 1935)
  -a, --app APP     RTMP application name (default: live)
  -k, --key KEY     stream key (default: stream)
  --stop            stop the publisher this tool started
  -h, --help        print this help and exit

Exit codes: 0 = publishing, already stopped or help; 1 = a missing or
            unreadable file, an unreachable server, an already running
            publisher, or a stream that died; 2 = bad usage
