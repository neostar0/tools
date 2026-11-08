# Notes

## Why a custom desktop entry?

`xdg-mime default BROWSER.desktop text/markdown` only helps if that
browser's desktop entry already lists `text/markdown` in `MimeType=`.
Most browsers do not, and some desktop IDs (e.g. snap's
`firefox_firefox.desktop`) live in a directory that is not always on the
usual search path.

A tiny `md-in-browser.desktop` with the browser's own `Exec=` line makes
the association explicit and independent of what the browser claims. It
also avoids the obvious trap: `Exec=xdg-open %u` would send the file
back through the MIME lookup that selected this entry, i.e. an infinite
loop. The `Exec=` line always names the browser binary.

## Browser resolution

`$BROWSER` is honoured first because it is the user's explicit choice.
The fallback chain then reads the XDG web-browser setting and the
`https` handler, so the browser used for links is the browser used for
Markdown. Snap and Flatpak export directories are added manually because
`XDG_DATA_DIRS` does not always include them.

Desktop `Exec=` values are unquoted and stripped of field codes
(`%f`, `%u`, `%U`, ...) before being written into the new entry, where a
single `%u` is appended. The first executable token is checked with
`command -v`; a stale desktop file is skipped rather than installed.

## Verification

`xdg-mime default` can exit 0 without changing what a later query
returns (for example when the desktop cache is stale). The script
therefore queries both MIME types again and exits 1 on a mismatch. The
desktop entry is written to a temporary file in the same directory and
renamed, so a failed run cannot leave a half-written entry.

## Scope

Only `text/markdown` and `text/x-markdown` are changed. `text/plain` is
deliberately left alone: pointing it at a browser would change every
extensionless text file on the system.
