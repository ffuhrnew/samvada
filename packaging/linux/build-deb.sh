#!/usr/bin/env bash
# What: wrap the PyInstaller folder dist/samvada into a .deb (`apt install ./samvada_<version>_<arch>.deb`).
# Why:  the Linux way to install a program; `apt remove samvada` removes it again.
# How:  files go to /usr/lib/samvada-core, /usr/bin/samvada is a link to the program. No services, no config files.
# Usage: build-deb.sh <version> <deb arch: amd64|arm64>   (run from the repo root after pyinstaller)
set -euo pipefail
version="$1"; arch="$2"
root="build/deb/samvada_${version}_${arch}"
rm -rf "$root"; mkdir -p "$root/DEBIAN" "$root/usr/lib/samvada-core" "$root/usr/bin" "$root/usr/share/doc/samvada"
cp -a dist/samvada/. "$root/usr/lib/samvada-core/"
ln -s ../lib/samvada-core/samvada "$root/usr/bin/samvada"
cp LICENSE NOTICE "$root/usr/share/doc/samvada/"
install -D -m 755 packaging/service/install-service-linux.sh "$root/usr/share/samvada/install-service.sh"
size_kb=$(du -sk "$root/usr" | cut -f1)
cat > "$root/DEBIAN/control" <<CONTROL
Package: samvada
Version: ${version}
Section: net
Priority: optional
Architecture: ${arch}
Installed-Size: ${size_kb}
Maintainer: Friedrich Fuhr <noreply@users.noreply.github.com>
Homepage: https://github.com/ffuhrnew/samvada
Description: samvada core - Reticulum/LXMF client daemon with plugins
 Self-contained build (no Python needed). Run \`samvada --help\`; front ends (web, text, desktop) talk to it over HTTP.
CONTROL
mkdir -p dist-pkg
dpkg-deb --root-owner-group --build "$root" "dist-pkg/samvada_${version}_${arch}.deb"
