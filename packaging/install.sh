#!/bin/sh
set -eu
cd "$(dirname "$0")"
dest="$HOME/.local/opt/bancut"
mkdir -p "$dest" "$HOME/.local/bin"
cp -R app scripts web requirements.txt BANCUT.command "$dest/"
chmod +x "$dest/BANCUT.command"
printf '%s\n' '#!/bin/sh' 'exec "$HOME/.local/opt/bancut/BANCUT.command" "$@"' > "$HOME/.local/bin/bancut"
chmod +x "$HOME/.local/bin/bancut"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/bancut.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=BANCUT
Exec="$HOME/.local/bin/bancut"
Icon=$dest/scripts/bancut.ico
Terminal=false
Categories=AudioVideo;Video;
EOF
echo 'Run ~/.local/bin/bancut to start the studio.'
