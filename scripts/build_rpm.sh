#!/usr/bin/env bash
# Зібрати пакет RPM для Fedora з поточного коду.
#   scripts/build_rpm.sh            → dist/photonux-<версія>-1.x86_64.rpm
#   scripts/build_rpm.sh --reuse    → те саме, але без повторного PyInstaller,
#                                     якщо тека build/bundle/dist/photonux уже є
# Потрібно: python3 (3.11+), rpmbuild (на Fedora — пакет rpm-build), readelf (binutils).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BUNDLE="$ROOT/build/bundle/dist"
TOP="$ROOT/build/rpm"
SRC="$TOP/SOURCES"

# 1–2) Самодостатня тека Photonux (PyInstaller) — спільна для AppImage і RPM
if [ "${1:-}" != "--reuse" ] || [ ! -d "$BUNDLE/photonux" ]; then
  scripts/build_bundle.sh
fi
VERSION=$(cat "$BUNDLE/VERSION")
echo "Збираю RPM Photonux $VERSION"

# 3) Тека SOURCES: програма, ярлик, тип файлу, ескізи .pnx, опис, іконки, залежності
rm -rf "$TOP"
mkdir -p "$SRC/icons" "$TOP/RPMS"
cp -a "$BUNDLE/photonux" "$SRC/photonux"
cp packaging/appimage/photonux.desktop "$SRC/"
cp packaging/appimage/photonux-mime.xml "$SRC/"
cp packaging/rpm/photonux.metainfo.xml "$SRC/"
cp packaging/thumbnailer/photonux-thumbnailer packaging/thumbnailer/photonux.thumbnailer "$SRC/"
cp src/photonux/resources/icons/photonux.svg "$SRC/icons/"
build/bundle/venv/bin/python packaging/rpm/render_icons.py \
  src/photonux/resources/icons/photonux.svg "$SRC/icons"
python3 packaging/rpm/rpm_requires.py "$SRC/photonux" > "$SRC/requires.inc"
echo "Системні бібліотеки: $(grep -c '^Requires' "$SRC/requires.inc")"

# 4) rpmbuild
rpmbuild -bb --target x86_64 \
  --define "_topdir $TOP" \
  --define "pkg_version $VERSION" \
  packaging/rpm/photonux.spec
mkdir -p dist
cp "$TOP"/RPMS/x86_64/photonux-"$VERSION"-1.x86_64.rpm dist/
OUT="dist/photonux-$VERSION-1.x86_64.rpm"
echo "Готово: $OUT ($(du -h "$OUT" | cut -f1))"
