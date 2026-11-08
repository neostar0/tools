#!/usr/bin/env bash
# Make .md files open in the default web browser (freedesktop/XDG systems).
set -u

PROG="$(basename "$0")"
DESKTOP_ID="md-in-browser.desktop"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS_DIR="$DATA_HOME/applications"
DESKTOP_PATH="$APPS_DIR/$DESKTOP_ID"
MIME_TYPES=(text/markdown text/x-markdown)

usage() {
    cat <<EOF
Usage: $PROG [--status]

Point .md files at the default web browser, without sudo and without
touching any other file type.

  (no option)   install/update the association
  --status      show the current handler and the desktop entry
  -h, --help    show this help

What it writes:
  $APPS_DIR/$DESKTOP_ID
  ~/.config/mimeapps.list  (Default Applications for text/markdown)

Exit codes: 0 success, 1 no web browser or xdg-mime failure, 2 bad usage.
EOF
}

die() {
    printf '%s: %s\n' "$PROG" "$*" >&2
    exit 1
}

# Directories that can contain .desktop files, highest priority first.
data_dirs=("$APPS_DIR")
IFS=':' read -r -a xdg_dirs <<< "${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
for dir in "${xdg_dirs[@]}"; do
    [ -n "$dir" ] && data_dirs+=("$dir/applications")
done
[ -d /var/lib/snapd/desktop/applications ] &&
    data_dirs+=(/var/lib/snapd/desktop/applications)
[ -d /var/lib/flatpak/exports/share/applications ] &&
    data_dirs+=(/var/lib/flatpak/exports/share/applications)

# Print the first Exec= line of a desktop entry, or nothing.
desktop_exec_for_id() {
    local id="$1" dir
    for dir in "${data_dirs[@]}"; do
        if [ -f "$dir/$id" ]; then
            awk '
                /^\[Desktop Entry\]/ { entry = 1; next }
                /^\[/                { entry = 0 }
                entry && /^Exec=/    { sub(/^Exec=/, ""); print; exit }
            ' "$dir/$id"
            return 0
        fi
    done
    return 1
}

clean_exec() {
    printf '%s' "$1" | sed -E 's/%[fFuUdDnNickvm]//g; s/[[:space:]]+$//'
}

# True when the executable in a desktop Exec value can be found.
browser_command_exists() {
    local cmd="$1" first
    if [[ $cmd == \"*\"* ]]; then
        first=${cmd#\"}
        first=${first%%\"*}
    else
        first=${cmd%% *}
    fi
    [ -n "$first" ] && command -v "$first" >/dev/null 2>&1
}

# Find the command that starts the default browser. Never returns xdg-open.
resolve_browser() {
    local candidate id exec

    if [ -n "${BROWSER:-}" ]; then
        candidate=$(clean_exec "$BROWSER")
        if browser_command_exists "$candidate"; then
            printf '%s\n' "$candidate"
            return 0
        fi
    fi

    if command -v xdg-settings >/dev/null 2>&1; then
        id=$(xdg-settings get default-web-browser 2>/dev/null || true)
        if [ -n "$id" ]; then
            exec=$(desktop_exec_for_id "$id" || true)
            exec=$(clean_exec "$exec")
            if [ -n "$exec" ] && browser_command_exists "$exec"; then
                printf '%s\n' "$exec"
                return 0
            fi
        fi
    fi

    if command -v xdg-mime >/dev/null 2>&1; then
        id=$(xdg-mime query default x-scheme-handler/https 2>/dev/null || true)
        if [ -n "$id" ] && [ "$id" != "$DESKTOP_ID" ]; then
            exec=$(desktop_exec_for_id "$id" || true)
            exec=$(clean_exec "$exec")
            if [ -n "$exec" ] && browser_command_exists "$exec"; then
                printf '%s\n' "$exec"
                return 0
            fi
        fi
    fi

    for candidate in x-www-browser firefox google-chrome google-chrome-stable \
                     chromium chromium-browser brave-browser microsoft-edge \
                     vivaldi epiphany falkon; do
        if command -v "$candidate" >/dev/null 2>&1; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done

    return 1
}

show_status() {
    local mime current
    printf 'desktop file: %s%s\n' "$DESKTOP_PATH" \
        "$([ -f "$DESKTOP_PATH" ] || printf ' (missing)')"
    for mime in "${MIME_TYPES[@]}"; do
        current=$(xdg-mime query default "$mime" 2>/dev/null || true)
        printf '%-15s -> %s\n' "$mime" "${current:-<none>}"
    done
    if command -v xdg-settings >/dev/null 2>&1; then
        printf '%-15s -> %s\n' 'web browser' \
            "$(xdg-settings get default-web-browser 2>/dev/null || true)"
    fi
}

(($# <= 1)) || { usage >&2; exit 2; }

case "${1:-}" in
    -h|--help)
        usage
        exit 0
        ;;
    --status)
        command -v xdg-mime >/dev/null 2>&1 ||
            die "xdg-mime not found; install xdg-utils"
        show_status
        exit 0
        ;;
    '')
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac

command -v xdg-mime >/dev/null 2>&1 ||
    die "xdg-mime not found; install xdg-utils"

browser=$(resolve_browser) ||
    die "cannot find a web browser; install one or set BROWSER"

mkdir -p "$APPS_DIR" || die "cannot create $APPS_DIR"
tmp=$(mktemp "$APPS_DIR/.$DESKTOP_ID.XXXXXX") || die "cannot write to $APPS_DIR"
trap 'rm -f "$tmp"' EXIT

cat > "$tmp" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Markdown in Web Browser
Comment=Open Markdown files in the default web browser
Exec=$browser %u
Terminal=false
NoDisplay=true
MimeType=text/markdown;text/x-markdown;
EOF
chmod 644 "$tmp"
mv -f "$tmp" "$DESKTOP_PATH" || die "cannot install $DESKTOP_PATH"
trap - EXIT

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

for mime in "${MIME_TYPES[@]}"; do
    xdg-mime default "$DESKTOP_ID" "$mime" ||
        die "xdg-mime failed to set the default for $mime"
    current=$(xdg-mime query default "$mime" 2>/dev/null || true)
    [ "$current" = "$DESKTOP_ID" ] ||
        die "the default for $mime is still '${current:-<none>}'"
done

printf '.md files will now open in the web browser: %s\n' "$browser"
printf 'desktop entry: %s\n' "$DESKTOP_PATH"
printf 'handled types: %s\n' "${MIME_TYPES[*]}"
printf 'check with: %s --status\n' "$PROG"
