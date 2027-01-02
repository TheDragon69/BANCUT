#!/bin/bash
# Run in a clean Actions checkout after staging the shared files in BANCUT/.
set -euo pipefail
version=$(python3 -B -c 'from app import __version__; print(__version__)')
revision="$version-1"
install -m 644 scripts/{linux_window.py,start-linux.sh,requirements-gtk.txt} BANCUT/scripts/
bash -n BANCUT/scripts/start-linux.sh
for arch in amd64 arm64; do
  case "$arch" in
    amd64) cc=gcc; suffix=Linux; machine=X86-64 ;;
    arm64) cc=aarch64-linux-gnu-gcc; suffix=Linux-arm64; machine=AArch64 ;;
  esac
  root="stage/$arch"
  deb="$root/deb"
  app="$deb/opt/BANCUT"
  mkdir -p "$deb"/{DEBIAN,opt,usr/bin,usr/share/applications}
  cp -R BANCUT "$app"
  "$cc" -Wall -Wextra -Werror -O2 -no-pie -s packaging/linux.c -o "$app/BANCUT"
  python3 -B -m scripts.release_guard --folder "$app" --platform linux
  readelf -h "$app/BANCUT" | grep -i "$machine"
  ln -s /opt/BANCUT/BANCUT "$deb/usr/bin/bancut"
  install -m 644 packaging/bancut.desktop "$deb/usr/share/applications/"
  cat > "$deb/DEBIAN/control" <<EOF
Package: bancut
Version: $revision
Architecture: $arch
Maintainer: BANCUT <TheDragon69@users.noreply.github.com>
Depends: libc6 (>= 2.34), bash, curl, unzip, ca-certificates, ffmpeg (>= 6), libgomp1, libx11-6, python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, gstreamer1.0-libav, gstreamer1.0-plugins-good, gstreamer1.0-plugins-bad
Description: Local Russian and English video speech cleanup studio
EOF
  package="out/bancut_${revision}_$arch.deb"
  archive="$PWD/out/BANCUT-$version-$suffix"
  dpkg-deb --root-owner-group -b "$deb" "$package"
  (cd "$deb/opt" && zip -qr "$archive.zip" BANCUT)
  tar czf "$archive.tar.gz" -C "$deb/opt" BANCUT

  # Verify the actual downloads independently of the staging tree.
  dpkg-deb -x "$package" "$root/installed"
  unzip -q "$archive.zip" -d "$root/zip check"
  mkdir "$root/tar"
  tar xzf "$archive.tar.gz" -C "$root/tar"
  for dir in "$root/zip check" "$root/tar"; do
    diff -qr "$root/installed/opt" "$dir"
    test -x "$dir/BANCUT/BANCUT"
    test ! -e "$dir/BANCUT/BANCUT.command"
    test ! -e "$dir/BANCUT/install.sh"
  done
done
