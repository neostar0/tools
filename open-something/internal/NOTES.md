# Notes

## Why `-ipath` and not `-iname`?

The original pipeline (`find | grep`) matched the whole path, so
`docs/report` and `report-2026` both worked. `find -iname` only matches
the basename; `find -ipath` keeps the path behaviour. The pattern is
wrapped in `*...*`, so a plain word is a substring match while `*`, `?`
and `[...]` still act as globs.

## Orders and indexes

Matches are sorted with `LC_ALL=C` because "first" and "second" must mean
the same thing on every run. GNU `sort -z` keeps the null-delimited
stream intact. BSD `sort` has no `-z`, so the script probes for it and
falls back to a four-line `python3` sort over the same null-delimited
bytes. If neither is available the list is unsorted, but still safe for
odd filenames.

The index is validated before opening. An out-of-range index is exit 2
and prints the list, because guessing a nearby file would be worse than
doing nothing.

## Filenames

No filename is ever placed into a command string. `find -print0` and
`read -d ''` keep spaces, quotes and newlines intact; `xdg-open`/`open`
receive the path as a single argv element. This is why the tool does not
shell out to `xargs`.

## Preview

The list is informational output, so it goes to stderr; `--list` output
goes to stdout and is stable for scripts. The preview is capped at 20
lines around the selection to keep a search in a large tree readable;
the complete list is always available with `--list`.

## macOS / bash 3.2

The entry point avoids `mapfile`, `${var,,}` and other bash 4 features so
it also runs under the `/bin/bash` 3.2 that ships with macOS. The only
macOS-specific code is the `open` call; the search and preview logic are
shared.
