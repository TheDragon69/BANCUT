#!/bin/sh
set -eu
cd "$(dirname "$0")"
dest="$HOME/.local/opt/bancut"
mkdir -p "$dest" "$HOME/.local/bin"
cp -R app scripts web requirements.txt BANCUT.command "$dest/"
chmod +x "$dest/BANCUT.command"
printf '%s\n' '#!/bin/sh' 'exec "$HOME/.local/opt/bancut/BANCUT.command" "$@"' > "$HOME/.local/bin/bancut"
chmod +x "$HOME/.local/bin/bancut"
echo 'Run ~/.local/bin/bancut to start the studio.'
