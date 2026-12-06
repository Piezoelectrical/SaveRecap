#!/bin/sh
# Adds Save Recap to your Linux app menu (no root needed).
DIR="$(cd "$(dirname "$0")" && pwd)"
EXEC="$DIR/save-recap.sh"
[ -x "$DIR/save-recap" ] && EXEC="$DIR/save-recap"          # the ready-made build, if it's here
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/save-recap.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Save Recap
Comment=Pick up where you left off in your games
Exec="$EXEC"
Icon=$DIR/icon.png
Terminal=false
Categories=Game;Utility;
DESK
echo "Added Save Recap to your app menu."
