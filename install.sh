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

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$appdir" 2>/dev/null || true
fi

echo "installed:"
echo "  $bindir/labelmaker"
echo "  $appdir/labelmaker.desktop"
case ":$PATH:" in
  *":$bindir:"*) ;;
  *) echo "note: $bindir is not on your PATH" ;;
esac
