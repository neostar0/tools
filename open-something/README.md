# Open a File by Part of Its Name (`open-something`)

Finds files whose path contains a case-insensitive pattern, then opens
the chosen match with the desktop default application — the same thing
as

```bash
find . -type f | grep -i 'report' | sed -n '1p' | xargs -r xdg-open
```

but deterministic, safe with spaces, and it always shows you the other
matches instead of silently picking one.

## Command Line

```bash
./open-something.sh PATTERN [INDEX]
./open-something.sh report          # open the first match
./open-something.sh report 2        # open the second match
./open-something.sh -e md report 2  # only .md files
./open-something.sh -p ~/notes report
./open-something.sh -l report       # list every match, open nothing
```

`PATTERN` is a case-insensitive glob matched against the **whole
relative path**, so `report`, `docs/report`, `report*.md` and `2026/*.md`
all work. Quote the pattern so your shell does not expand it.

`INDEX` is 1-based and defaults to `1`. Matches are sorted by path
(`LC_ALL=C`), so the first and second match are always the same files
for the same tree.

## Options

| Option           | Effect                                           |
| ---------------- | ------------------------------------------------ |
| `-n, --index N`  | same as the positional `INDEX`                   |
| `-e, --ext LIST` | only these extensions, comma separated: `md,txt` |
| `-p, --path DIR` | search under `DIR` instead of `.`                |
| `-l, --list`     | print every match as `INDEX<TAB>PATH`, open none |
| `--notify`       | also show a desktop notification after opening   |
| `-h, --help`     | usage                                            |

The search prunes `.git`, `.hg`, `.svn`, `node_modules`, `__pycache__`,
`.venv` and `venv`. Everything else is searched.

## Seeing the other matches

This is the point of the tool: before opening anything, it prints the
total and a numbered list, with an arrow on the match being opened:

```text
Found 3 matching file(s) under .:
->   1) ./a-report.md
     2) ./dir/b-report.md
     3) ./notes/report.txt
Opened 1/3: ./a-report.md
Open another match with:
  ./open-something.sh report INDEX    # INDEX 1..3
```

So you immediately know that two other files matched and exactly which
index opens each of them. If more than 20 files match, the list shows a
window around the selected index and says how many earlier/later matches
were hidden; use `--list` for the complete list. `--notify` repeats the
summary as a desktop notification, which is useful when the browser
window covers the terminal.

## Exit codes

`0` — opened the requested match, or listed the matches;
`1` — nothing matched, the opener is missing, or opening failed;
`2` — bad usage, or `INDEX` is larger than the number of matches.

When `INDEX` is out of range, no file is opened and the numbered list is
printed so you can choose a valid index.

## Requirements

- Linux with `xdg-open` (`xdg-utils`), or macOS with `open`
- `bash` 3.2 or newer and `find`
- GNU `sort` is used when present; on BSD/macOS a `python3` fallback
  sorts the same null-delimited list, and without either the results are
  simply unsorted

## Guarantees

- Matches the full relative path, case-insensitively, using `find
  -ipath`; it never runs `grep`, `sed`, `xargs` or `eval` on filenames
- Filenames with spaces, quotes and newlines are passed intact (the
  search is null-delimited end to end)
- Never modifies, moves or deletes a file; it only asks the desktop to
  open one
- A missing default application for a `.md` file is reported before the
  open request, with a pointer to `set-md-default-browser`
- `--list` writes stable `INDEX<TAB>PATH` lines suitable for scripts

## Tests

```bash
cd internal
python3 -m unittest discover . -v
```
