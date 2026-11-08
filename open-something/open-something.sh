#!/usr/bin/env bash
# Find a file by part of its name and open it with the desktop default app.
set -u

PROG="$(basename "$0")"
SELF="$0"
ROOT="."
PATTERN=""
INDEX=1
EXT=""
LIST_ONLY=0
NOTIFY=0
PREVIEW_LIMIT=20

usage() {
    cat <<EOF
Usage: $PROG [options] PATTERN [INDEX]

Find files under ROOT whose path contains PATTERN (case-insensitive glob)
and open the INDEX-th match with the desktop default application.
INDEX is 1-based and defaults to 1.

Options:
  -n, --index N    same as INDEX
  -e, --ext LIST   only these extensions, comma separated: md,txt
  -p, --path DIR   search under DIR (default: .)
  -l, --list       list every match, open nothing
      --notify     also send a desktop notification after opening
  -h, --help       show this help

Examples:
  $PROG report
  $PROG report 2
  $PROG -e md -p ~/notes 'week*'
  $PROG -l report

Every match is listed before one is opened, so you can see what else
matched and pass INDEX to open it.

Exit codes: 0 opened or listed, 1 nothing matched or opening failed,
2 bad usage or INDEX out of range.
EOF
}

die() {
    printf '%s: %s\n' "$PROG" "$*" >&2
    exit 1
}

usage_error() {
    printf '%s: %s\n' "$PROG" "$*" >&2
    usage >&2
    exit 2
}

while (($# > 0)); do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        -l|--list)
            LIST_ONLY=1
            shift
            ;;
        -n|--index)
            (($# >= 2)) || usage_error "$1 needs a value"
            INDEX="$2"
            shift 2
            ;;
        -e|--ext)
            (($# >= 2)) || usage_error "$1 needs a value"
            EXT="$2"
            shift 2
            ;;
        -p|--path)
            (($# >= 2)) || usage_error "$1 needs a value"
            ROOT="$2"
            shift 2
            ;;
        --notify)
            NOTIFY=1
            shift
            ;;
        --)
            shift
            break
            ;;
        -*)
            usage_error "unknown option: $1"
            ;;
        *)
            break
            ;;
    esac
done

(($# >= 1)) || usage_error "missing PATTERN"
PATTERN="$1"
shift
if (($# >= 1)); then
    INDEX="$1"
    shift
fi
(($# == 0)) || usage_error "unexpected extra argument: $1"

[ -n "$PATTERN" ] || usage_error "PATTERN must not be empty"
case "$INDEX" in
    ''|*[!0-9]*) usage_error "INDEX must be a positive integer" ;;
esac
# Normalise leading zeros so bash arithmetic does not read "08" as octal.
INDEX=$((10#$INDEX))
((INDEX >= 1)) || usage_error "INDEX must be a positive integer"
[ -d "$ROOT" ] || die "not a directory: $ROOT"

# Extension filter, as a find expression fragment.
ext_args=()
if [ -n "$EXT" ]; then
    IFS=',' read -r -a extensions <<< "$EXT"
    first=1
    for extension in "${extensions[@]}"; do
        extension="${extension#.}"
        [ -n "$extension" ] || continue
        ((first)) || ext_args+=(-o)
        ext_args+=(-iname "*.$extension")
        first=0
    done
    ((${#ext_args[@]} > 0)) || usage_error "empty --ext filter"
fi

# Build: find ROOT \( -name .git -o ... \) -prune -o -type f -ipath "*PATTERN*" ...
find_cmd=(find "$ROOT" "(")
prune_names=(.git .hg .svn node_modules __pycache__ .venv venv)
first=1
for name in "${prune_names[@]}"; do
    ((first)) || find_cmd+=(-o)
    find_cmd+=(-name "$name")
    first=0
done
find_cmd+=(")" -prune -o -type f -ipath "*${PATTERN}*")
if ((${#ext_args[@]} > 0)); then
    find_cmd+=("(" "${ext_args[@]}" ")")
fi
find_cmd+=(-print0)

# Null-delimited sort that also works on macOS (BSD sort has no -z).
sort_paths() {
    if sort -z </dev/null >/dev/null 2>&1; then
        LC_ALL=C sort -z
    elif command -v python3 >/dev/null 2>&1; then
        python3 -c 'import sys
data = [p for p in sys.stdin.buffer.read().split(b"\0") if p]
sys.stdout.buffer.write(b"\0".join(sorted(data)) + b"\0")'
    else
        cat
    fi
}

files=()
while IFS= read -r -d '' entry; do
    files+=("$entry")
done < <("${find_cmd[@]}" 2>/dev/null | sort_paths)

total=${#files[@]}
if ((total == 0)); then
    printf '%s: no file under %s matches "%s"' "$PROG" "$ROOT" "$PATTERN" >&2
    [ -n "$EXT" ] && printf ' with extension filter "%s"' "$EXT" >&2
    printf '\n' >&2
    exit 1
fi

print_preview() {
    local selected="$1" start=1 end="$total" i marker
    printf 'Found %d matching file(s) under %s:\n' "$total" "$ROOT" >&2
    if ((total > PREVIEW_LIMIT)); then
        start=$((selected - PREVIEW_LIMIT / 2))
        ((selected == 0)) && start=1
        ((start < 1)) && start=1
        end=$((start + PREVIEW_LIMIT - 1))
        if ((end > total)); then
            end=$total
            start=$((end - PREVIEW_LIMIT + 1))
            ((start < 1)) && start=1
        fi
    fi
    ((start > 1)) && printf '  ... %d earlier ...\n' $((start - 1)) >&2
    for ((i = start; i <= end; i++)); do
        marker='  '
        ((i == selected)) && marker='->'
        printf '%s %3d) %s\n' "$marker" "$i" "${files[i - 1]}" >&2
    done
    ((end < total)) && printf '  ... %d more ...\n' $((total - end)) >&2
}

print_hint() {
    local pattern_q root_q ext_q cmd
    pattern_q=$(printf '%q' "$PATTERN")
    cmd=$(printf '%q' "$SELF")
    if [ "$ROOT" != "." ]; then
        root_q=$(printf '%q' "$ROOT")
        cmd+=" -p $root_q"
    fi
    if [ -n "$EXT" ]; then
        ext_q=$(printf '%q' "$EXT")
        cmd+=" -e $ext_q"
    fi
    printf '  %s %s INDEX    # INDEX 1..%d\n' "$cmd" "$pattern_q" "$total" >&2
}

if ((LIST_ONLY)); then
    for ((i = 0; i < total; i++)); do
        printf '%d\t%s\n' $((i + 1)) "${files[i]}"
    done
    exit 0
fi

if ((INDEX > total)); then
    printf '%s: only %d match(es); INDEX %d is out of range\n' \
        "$PROG" "$total" "$INDEX" >&2
    print_preview 0
    printf 'Pick one with:\n' >&2
    print_hint
    exit 2
fi

warn_if_no_handler() {
    local file="$1" mime handler
    case "$(uname -s 2>/dev/null)" in
        Darwin) return 0 ;;
    esac
    command -v xdg-mime >/dev/null 2>&1 || return 0
    case "${file##*.}" in
        [mM][dD]) ;;
        *) return 0 ;;
    esac
    mime=$(xdg-mime query filetype "$file" 2>/dev/null || true)
    [ -n "$mime" ] || return 0
    handler=$(xdg-mime query default "$mime" 2>/dev/null || true)
    if [ -z "$handler" ]; then
        printf 'Warning: no default application is set for %s.\n' "$mime" >&2
        printf 'Run set-md-default-browser.sh to use the web browser for .md.\n' >&2
    fi
}

open_with_default() {
    local file="$1"
    case "$(uname -s 2>/dev/null)" in
        Darwin)
            command -v open >/dev/null 2>&1 || return 127
            open "$file"
            ;;
        *)
            command -v xdg-open >/dev/null 2>&1 || return 127
            xdg-open "$file"
            ;;
    esac
}

print_preview "$INDEX"
selected="${files[INDEX - 1]}"
warn_if_no_handler "$selected"

if ! open_with_default "$selected"; then
    printf '%s: failed to open %s\n' "$PROG" "$selected" >&2
    exit 1
fi

printf 'Opened %d/%d: %s\n' "$INDEX" "$total" "$selected"
if ((total > 1)); then
    printf 'Open another match with:\n' >&2
    print_hint
fi

if ((NOTIFY)) && command -v notify-send >/dev/null 2>&1 &&
    [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    notify-send "Opened match $INDEX/$total" "$selected" || true
fi

exit 0
