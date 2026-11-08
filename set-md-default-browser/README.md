# Open Markdown Files in the Web Browser

Points `.md` files at your default web browser on a Linux desktop that
follows the freedesktop/XDG conventions. Use when `.md` files currently
open in an editor and you would rather read them in the browser, or
after installing a browser that did not claim Markdown. The change is
per-user only; it never needs `sudo` and never touches another file
type.

## Command Line

Run from this folder:

```bash
./set-md-default-browser.sh            # install or update the association
./set-md-default-browser.sh --status   # show the current handler
./set-md-default-browser.sh --help
```

A successful run prints the browser it found and the desktop entry it
installed:

```text
.md files will now open in the web browser: /snap/bin/firefox
desktop entry: /home/you/.local/share/applications/md-in-browser.desktop
handled types: text/markdown text/x-markdown
check with: set-md-default-browser.sh --status
```

`--status` is read-only:

```text
desktop file: /home/you/.local/share/applications/md-in-browser.desktop
text/markdown   -> md-in-browser.desktop
text/x-markdown -> md-in-browser.desktop
web browser     -> firefox_firefox.desktop
```

## What it changes

1. Creates `~/.local/share/applications/md-in-browser.desktop` whose
   `Exec=` line starts the browser **directly** (it never calls
   `xdg-open`, so there is no recursion).
2. Sets that entry as the default for `text/markdown` and
   `text/x-markdown` through `xdg-mime default`, which writes
   `~/.config/mimeapps.list`.
3. Reads the defaults back and fails if they did not stick.

The browser is resolved in this order:

1. `$BROWSER`, if it names a runnable command
2. the `xdg-settings get default-web-browser` desktop entry
3. the handler for `x-scheme-handler/https`
4. a known browser binary (`firefox`, `google-chrome`, `chromium`,
   `brave-browser`, `microsoft-edge`, `vivaldi`, `epiphany`, ...)

Snap and Flatpak application directories are searched as well.

## Exit codes

`0` — the association is installed and verified (or `--status` printed);
`1` — no web browser was found, `xdg-mime` is missing, or the setting did
not stick; `2` — an unknown option.

## Requirements

- Linux with `xdg-utils` (`xdg-mime`, `xdg-settings`)
- `shared-mime-info`, so `.md` is detected as `text/markdown`

Check detection with:

```bash
xdg-mime query filetype README.md    # should print text/markdown
```

If it prints `text/plain`, the file type itself is wrong for this
association; update `shared-mime-info` first.

## Guarantees

- Only `text/markdown` and `text/x-markdown` are redirected; `text/plain`,
  `text/html`, code files and everything else keep their handlers
- `Exec=` points at the browser directly, so opening a `.md` file can
  never loop back through `xdg-open`
- User-level only: no `sudo`, no system files, no MIME database edits
- Idempotent: running it again rewrites the same two files with the same
  content and re-verifies the defaults
- `--status` writes nothing

## Notes

- Browsers do not render Markdown natively; Firefox and Chrome show it as
  plain text (some builds may download it instead). This tool changes the
  association, not the rendering.
- To undo, point `text/markdown` at another application, e.g.
  `xdg-mime default org.gnome.TextEditor.desktop text/markdown`, and
  delete `~/.local/share/applications/md-in-browser.desktop`.
- Pair with `open-something` to find a `.md` file by part of its name and
  open it in the browser.

## Tests

```bash
cd internal
python3 -m unittest discover . -v
```
