#!/usr/bin/env bash
# What: wrap the PyInstaller folder dist/samvada into a .pkg installer and put that into a .dmg.
# Why:  a command line program is not "dragged" into Applications; the .pkg installs it and links /usr/local/bin/samvada.
# How:  pkgbuild takes a payload folder (a /usr/local tree with a symlink), hdiutil makes the disk image around the .pkg.
# Usage: build-pkg.sh <version> <arch: arm64|x86_64>   (run from the repo root after pyinstaller)
set -euo pipefail
version="$1"; arch="$2"
payload="build/macos-payload"
rm -rf "$payload"; mkdir -p "$payload/usr/local/lib/samvada-core" "$payload/usr/local/bin" "$payload/usr/local/share/samvada" dist-pkg
cp -a dist/samvada/. "$payload/usr/local/lib/samvada-core/"
ln -s ../lib/samvada-core/samvada "$payload/usr/local/bin/samvada"
install -m 755 packaging/service/install-service-macos.sh "$payload/usr/local/share/samvada/install-service.sh"
pkgbuild --root "$payload" --identifier io.github.ffuhrnew.samvada-core --version "$version" \
  --install-location / "build/samvada-core-${version}-${arch}.pkg"
dmgdir="build/dmg"; rm -rf "$dmgdir"; mkdir -p "$dmgdir"
cp "build/samvada-core-${version}-${arch}.pkg" "$dmgdir/"
cp LICENSE NOTICE "$dmgdir/"
hdiutil create -volname "samvada core ${version}" -srcfolder "$dmgdir" -ov -format UDZO "dist-pkg/samvada-core-${version}-macos-${arch}.dmg"
