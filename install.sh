#!/usr/bin/env bash
# Put a launcher on PATH and an entry in the application menu, both pointing
# at this checkout. No copying, so git pull is all an update takes.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bindir="$HOME/.local/bin"
appdir="$HOME/.local/share/applications"
mkdir -p "$bindir" "$appdir"

cat > "$bindir/labelmaker" <<WRAPPER
#!/usr/bin/env bash
exec env PYTHONPATH="$repo\${PYTHONPATH:+:\$PYTHONPATH}" python3 -m labelmaker "\$@"
WRAPPER
chmod +x "$bindir/labelmaker"

sed "s|@EXEC@|$bindir/labelmaker|" "$repo/data/labelmaker.desktop.in" \
    > "$appdir/labelmaker.desktop"

# The icon has to be copied rather than linked to the checkout: the icon
# cache stores what it finds at build time, and a dangling link after the
# checkout moves leaves a blank entry in the menu with no error anywhere.
icondir="$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$icondir"
cp "$repo/data/icons/labelmaker.svg" "$icondir/labelmaker.svg"

# gtk-update-icon-cache refuses a theme directory with no index.theme.
themedir="$HOME/.local/share/icons/hicolor"
if [ ! -f "$themedir/index.theme" ] && [ -f /usr/share/icons/hicolor/index.theme ]; then
    cp /usr/share/icons/hicolor/index.theme "$themedir/index.theme"
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t "$themedir" 2>/dev/null || true
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$appdir" 2>/dev/null || true
fi

echo "installed:"
echo "  $bindir/labelmaker"
echo "  $appdir/labelmaker.desktop"
echo "  $icondir/labelmaker.svg"
case ":$PATH:" in
  *":$bindir:"*) ;;
  *) echo "note: $bindir is not on your PATH" ;;
esac
