#!/bin/bash
set -eu
umask 077
export HF_HUB_DISABLE_TELEMETRY=1
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
base="${XDG_DATA_HOME:-$HOME/.local/share}/bancut"
if [ "$(uname)" = Darwin ]; then base="$HOME/Library/Application Support/BANCUT"; fi
export BANCUT_DATA_DIR="${BANCUT_DATA_DIR:-${DUBCUT_DATA_DIR:-$base/data}}"
export HF_HOME="${HF_HOME:-$BANCUT_DATA_DIR/cache/huggingface}"
export HF_HUB_DOWNLOAD_TIMEOUT="${HF_HUB_DOWNLOAD_TIMEOUT:-120}"
export PYTHONDONTWRITEBYTECODE=1
for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || { echo "Install FFmpeg first (brew install ffmpeg or sudo apt install ffmpeg)."; exit 1; }
done
mkdir -p "$base"
chmod 700 "$base"
uv="$base/uv"
if command -v uv >/dev/null; then
  uv=$(command -v uv)
elif [ ! -x "$uv" ]; then
  case "$(uname)-$(uname -m)" in
    Darwin-x86_64) url=https://files.pythonhosted.org/packages/cc/44/25800c67dc2bfc113b878c51d46efb9de2db785315106197530caa393fdf/uv-0.14.0-py3-none-macosx_10_12_x86_64.whl
      sha=278b26679b8213678e50c675d44fe374086ae4451c10503021fba1745af1317f ;;
    Darwin-arm64) url=https://files.pythonhosted.org/packages/4f/b6/53273f03693939d28b735d44d37dadd578187efefab8f91e1b3fdfb5dbfe/uv-0.14.0-py3-none-macosx_11_0_arm64.whl
      sha=facb765f1064d5831935155ff350e181a691aeb57671edac3df03e4fc19c43ee ;;
    Linux-aarch64) url=https://files.pythonhosted.org/packages/c3/9c/539451da25a0501c0512317f41678d73a97601e29693ea0737a4b3967c24/uv-0.14.0-py3-none-manylinux2014_aarch64.manylinux_2_17_aarch64.musllinux_1_1_aarch64.whl
      sha=8e0f49f43a6b8dffa1101e53543e751f8ef2b89e2554b820dfd556bc4a4ae3c3 ;;
    Linux-x86_64) url=https://files.pythonhosted.org/packages/82/2e/71128f4d8235d7d82560f0c9ab305f26880a2122e4402f464dff7aae14f1/uv-0.14.0-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl
      sha=db600d1278ae358b79cad74f956e1e147a9d234303dbf67c2749bb9f0446bb66 ;;
    *) echo "Install uv for this architecture first."; exit 1 ;;
  esac
  tmp=$(mktemp -d "$base/setup.XXXXXXXX")
  curl -fsSL "$url" -o "$tmp/uv.whl"
  if command -v sha256sum >/dev/null; then
    actual=$(sha256sum "$tmp/uv.whl")
  else
    actual=$(shasum -a 256 "$tmp/uv.whl")
  fi
  [ "${actual%% *}" = "$sha" ] || { echo "uv checksum failed"; exit 1; }
  unzip -p "$tmp/uv.whl" '*/scripts/uv' > "$tmp/uv"
  chmod 755 "$tmp/uv"
  mv "$tmp/uv" "$uv"
  rm "$tmp/uv.whl"
  rmdir "$tmp"
fi
python="$base/venv/bin/python"
if [ ! -x "$python" ]; then
  "$uv" venv --managed-python --python 3.12 "$base/venv"
fi
"$uv" pip install --python "$python" --require-hashes -r requirements.txt
"$python" -c 'import tkinter, faster_whisper, app.main'
if [ "$(uname)" = Linux ] && [ -z "${BANCUT_NO_BROWSER:-}" ]; then
  export BANCUT_GTK_PYTHON="$base/gtk/bin/python"
  if [ ! -x "$BANCUT_GTK_PYTHON" ]; then
    "$uv" venv --system-site-packages --python /usr/bin/python3 "$base/gtk"
  fi
  "$uv" pip install --python "$BANCUT_GTK_PYTHON" --require-hashes -r scripts/requirements-gtk.txt
  "$BANCUT_GTK_PYTHON" -c 'import gi, webview; gi.require_version("Gtk", "3.0"); gi.require_version("WebKit2", "4.1"); from gi.repository import Gtk, WebKit2'
fi
if [ "${1:-}" = --setup-only ]; then exit 0; fi
exec "$python" -m scripts.launch
