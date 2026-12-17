#!/usr/bin/env bash
# Зібрати пакет DEB для Debian, Ubuntu і Kali з поточного коду.
#   scripts/build_deb.sh            → dist/photonux_<версія>-1_amd64.deb
#   scripts/build_deb.sh --reuse    → те саме, але без повторного PyInstaller,
#                                     якщо тека build/bundle/dist/photonux уже є
# Потрібно: python3 (3.11+), dpkg-deb (пакет dpkg), readelf (binutils).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BUNDLE="$ROOT/build/bundle/dist"
PKG="$ROOT/build/deb/photonux"

# 1–2) Самодостатня тека Photonux (PyInstaller) — спільна для AppImage, RPM і DEB
if [ "${1:-}" != "--reuse" ] || [ ! -d "$BUNDLE/photonux" ]; then
  scripts/build_bundle.sh
fi
VERSION=$(cat "$BUNDLE/VERSION")
echo "Збираю DEB Photonux $VERSION"

# 3) Дерево пакета: ті самі шляхи, що й у %install packaging/rpm/photonux.spec
rm -rf "$ROOT/build/deb"
SHARE="$PKG/usr/share"
mkdir -p "$PKG/DEBIAN" "$PKG/opt" "$PKG/usr/bin"
cp -a "$BUNDLE/photonux" "$PKG/opt/photonux"
ln -s /opt/photonux/photonux "$PKG/usr/bin/photonux"
install -Dm644 packaging/appimage/photonux.desktop "$SHARE/applications/photonux.desktop"
install -Dm644 packaging/appimage/photonux-mime.xml "$SHARE/mime/packages/photonux.xml"
# Ескізи .pnx у файлових менеджерах (Nautilus, Nemo, Thunar)
install -Dm755 packaging/thumbnailer/photonux-thumbnailer "$PKG/usr/libexec/photonux-thumbnailer"
install -Dm644 packaging/thumbnailer/photonux.thumbnailer "$SHARE/thumbnailers/photonux.thumbnailer"
install -Dm644 packaging/rpm/photonux.metainfo.xml \
  "$SHARE/metainfo/io.github.winneryuriy.photonux.metainfo.xml"
install -Dm644 src/photonux/resources/icons/photonux.svg \
  "$SHARE/icons/hicolor/scalable/apps/photonux.svg"
ICONS="$ROOT/build/deb/icons"
build/bundle/venv/bin/python packaging/rpm/render_icons.py \
  src/photonux/resources/icons/photonux.svg "$ICONS"
for png in "$ICONS"/*.png; do
  size=$(basename "$png" .png)
  install -Dm644 "$png" "$SHARE/icons/hicolor/${size}x${size}/apps/photonux.png"
done
# Ліцензія самого пакета — там, де її шукають у Debian
install -Dm644 LICENSE "$SHARE/doc/photonux/copyright"

# 4) Опис пакета: залежності з самої теки, мінімальна glibc — як на машині збірки
GLIBC=$(getconf GNU_LIBC_VERSION | awk '{print $2}')
DEPENDS=$(python3 packaging/deb/deb_depends.py "$PKG/opt/photonux" "$GLIBC")
SIZE=$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@INSTALLED_SIZE@/$SIZE/" -e "s/@DEPENDS@/$DEPENDS/" \
  packaging/deb/control.in > "$PKG/DEBIAN/control"
echo "Залежності: $DEPENDS"

# Кеш меню, іконок і типів файлів Debian оновлює сама (тригери dpkg),
# тож скриптів postinst/postrm не потрібно.

# 5) dpkg-deb; стиснення xz читають усі підтримувані системи
mkdir -p dist
OUT="dist/photonux_${VERSION}-1_amd64.deb"
dpkg-deb --root-owner-group -Zxz --build "$PKG" "$OUT"
echo "Готово: $OUT ($(du -h "$OUT" | cut -f1))"
