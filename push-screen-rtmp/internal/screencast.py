#!/usr/bin/python3
"""Stream the GNOME desktop to RTMP through org.gnome.Shell.Screencast.

GNOME Shell exposes a screencast D-Bus API that captures the real desktop on
Wayland, where x11grab only sees the black XWayland root window. Its `pipeline`
option is inserted between the Shell's pipewiresrc and a filesink, so a
GStreamer chain that ends in rtmpsink publishes the screen with no portal, no
root and no session change. The filesink the Shell appends gets a tiny 16x16
gray branch, so almost nothing is written to /dev/null.

Direct:   python3 internal/screencast.py --url rtmp://host:1935/live/key
"""

import argparse
import signal
import sys
import time

DEST = "org.gnome.Shell.Screencast"
PATH = "/org/gnome/Shell/Screencast"
IFACE = "org.gnome.Shell.Screencast"
FILE_TEMPLATE = "/dev/null"


def build_pipeline(url, framerate=30, bitrate=3000, width=None,
                   audio_device="default"):
    """Build the GStreamer fragment the Shell inserts before its filesink.

    The fragment must end with an element that has a src pad, because the
    Shell appends `! filesink location="..."`. That last branch is a 16x16
    gray stream so the file sink stays almost free.
    """
    video = "t. ! queue"
    if width:
        video += " ! videoscale"
    caps = f"video/x-raw,format=I420,framerate={framerate}/1"
    if width:
        caps += f",width={width}"
    video += (
        f" ! videorate ! {caps}"
        + f" ! x264enc tune=zerolatency speed-preset=veryfast bitrate={bitrate}"
        + f" key-int-max={framerate * 2}"
        + " ! h264parse config-interval=-1"
        + f" ! flvmux name=m streamable=true ! rtmpsink location={url}"
    )

    audio = ""
    if audio_device is not None:
        source = ("pulsesrc" if audio_device in ("", "default")
                  else f'pulsesrc device="{audio_device}"')
        audio = (
            f" {source} ! queue ! audioconvert ! audioresample ! audiorate"
            + " ! audio/x-raw,rate=44100,channels=2"
            + " ! avenc_aac bitrate=128000 ! aacparse ! m."
        )

    sink_branch = (
        "t. ! queue ! videoscale ! videoconvert"
        + " ! video/x-raw,format=GRAY8,width=16,height=16"
    )
    return f"videoconvert ! tee name=t {video}{audio} {sink_branch}"


def parse_area(text):
    parts = text.split(",")
    if len(parts) != 4:
        raise ValueError("--area needs X,Y,WIDTH,HEIGHT")
    try:
        values = [int(p) for p in parts]
    except ValueError:
        raise ValueError("--area needs four integers")
    if values[0] < 0 or values[1] < 0 or values[2] < 1 or values[3] < 1:
        raise ValueError("--area needs x,y >= 0 and width,height >= 1")
    return tuple(values)


def _parse_args(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--area")
    parser.add_argument("--framerate", type=int, default=30)
    parser.add_argument("--bitrate", type=int, default=3000)
    parser.add_argument("--width", type=int)
    parser.add_argument("--audio-device", default="default")
    parser.add_argument("--no-audio", action="store_true")
    parser.add_argument("--no-cursor", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def _import_gi():
    import gi
    gi.require_version("Gio", "2.0")
    gi.require_version("GLib", "2.0")
    from gi.repository import Gio, GLib
    return Gio, GLib


def _call(bus, Gio, method, params, timeout_ms=-1):
    return bus.call_sync(DEST, PATH, IFACE, method, params, None,
                         Gio.DBusCallFlags.NONE, timeout_ms, None)


def _wait_for_service(bus, Gio, GLib, timeout=6.0):
    """Calling Introspect first activates the service and waits for its export.

    Calling Screencast as the activation trigger races with the service's
    object export and fails with "Object does not exist at path".
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            result = bus.call_sync(
                DEST, PATH, "org.freedesktop.DBus.Introspectable", "Introspect",
                None, None, Gio.DBusCallFlags.NONE, 3000, None)
            if IFACE in result.unpack()[0]:
                return True
        except GLib.Error:
            pass
        time.sleep(0.2)
    return False


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)

    try:
        area = parse_area(args.area) if args.area else None
    except ValueError as exc:
        print(f"[push-screen-rtmp] ERROR: {exc}", file=sys.stderr)
        return 2

    audio_device = None if args.no_audio else args.audio_device
    pipeline = build_pipeline(
        args.url,
        framerate=args.framerate,
        bitrate=args.bitrate,
        width=args.width,
        audio_device=audio_device,
    )

    if args.dry_run:
        print(pipeline)
        return 0

    Gio, GLib = _import_gi()

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    if not _wait_for_service(bus, Gio, GLib):
        print("[push-screen-rtmp] ERROR: GNOME Shell Screencast is not "
              "available - is this a GNOME session?", file=sys.stderr)
        return 1

    options = {
        "framerate": GLib.Variant("i", args.framerate),
        "draw-cursor": GLib.Variant("b", not args.no_cursor),
        "pipeline": GLib.Variant("s", pipeline),
    }
    if area:
        method = "ScreencastArea"
        params = GLib.Variant("(iiiisa{sv})",
                              (*area, FILE_TEMPLATE, options))
    else:
        method = "Screencast"
        params = GLib.Variant("(sa{sv})", (FILE_TEMPLATE, options))

    started = False
    last_error = None
    for _ in range(10):
        try:
            ok, _used = _call(bus, Gio, method, params, 10000).unpack()
            if ok:
                started = True
                break
            last_error = "the Shell refused to start the recording"
        except GLib.Error as exc:
            last_error = exc.message
        time.sleep(0.3)

    if not started:
        print(f"[push-screen-rtmp] ERROR: could not start the screencast: "
              f"{last_error}", file=sys.stderr)
        return 1

    print(f"[push-screen-rtmp] streaming the desktop to {args.url}")
    if area:
        print(f"[push-screen-rtmp] area: {area[0]},{area[1]} "
              f"{area[2]}x{area[3]}")
    print(f"[push-screen-rtmp] pipeline: {pipeline}")
    print("[push-screen-rtmp] recording started (Ctrl-C to stop)", flush=True)

    loop = GLib.MainLoop()

    def stop(*_):
        try:
            _call(bus, Gio, "StopScreencast", None, 3000)
        except Exception:
            pass
        loop.quit()
        return False

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    loop.run()
    print("[push-screen-rtmp] stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
