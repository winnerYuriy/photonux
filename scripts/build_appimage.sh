#!/usr/bin/env bash
# Зібрати AppImage з поточного коду.
#   scripts/build_appimage.sh            → dist/Photonux-<версія>-x86_64.AppImage
#   scripts/build_appimage.sh --reuse    → те саме, але без повторного PyInstaller,
#                                          якщо тека build/bundle/dist/photonux уже є
# Потрібно: python3 (3.11+), інтернет (для завантаження appimagetool при першому запуску).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BUILD="$ROOT/build/appimage"
APPDIR="$BUILD/Photonux.AppDir"
BUNDLE="$ROOT/build/bundle/dist"

# 1–2) Самодостатня тека Photonux (PyInstaller) — спільна для AppImage і RPM
if [ "${1:-}" != "--reuse" ] || [ ! -d "$BUNDLE/photonux" ]; then
  scripts/build_bundle.sh
fi
VERSION=$(cat "$BUNDLE/VERSION")
echo "Збираю AppImage Photonux $VERSION"

# 3) Тека AppDir у форматі AppImage
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/scalable/apps" "$APPDIR/usr/share/mime/packages"
cp -a "$BUNDLE/photonux" "$APPDIR/usr/lib/photonux"
cp packaging/appimage/AppRun "$APPDIR/AppRun"
cp packaging/appimage/photonux.desktop "$APPDIR/photonux.desktop"
cp packaging/appimage/photonux.desktop "$APPDIR/usr/share/applications/"
cp src/photonux/resources/icons/photonux.svg "$APPDIR/photonux.svg"
cp src/photonux/resources/icons/photonux.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/"
cp packaging/appimage/photonux-mime.xml "$APPDIR/usr/share/mime/packages/photonux.xml"
ln -sf photonux.svg "$APPDIR/.DirIcon"

# 4) appimagetool пакує AppDir в один файл (новий тип, без потреби у fuse2)
mkdir -p "$BUILD"
#    Конкретний випуск із перевіркою контрольної суми: інакше збірка залежала б від
#    того, що лежить у «continuous» саме сьогодні. Нова версія — змінити обидва рядки
#    (сума — у списку файлів випуску на GitHub).
APPIMAGETOOL_VERSION=1.9.1
APPIMAGETOOL_SHA256=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
TOOL="$BUILD/appimagetool-$APPIMAGETOOL_VERSION"
if ! echo "$APPIMAGETOOL_SHA256  $TOOL" | sha256sum -c --status 2>/dev/null; then
  curl -fsSL -o "$TOOL.part" \
    "https://github.com/AppImage/appimagetool/releases/download/$APPIMAGETOOL_VERSION/appimagetool-x86_64.AppImage"
  echo "$APPIMAGETOOL_SHA256  $TOOL.part" | sha256sum -c -
  mv "$TOOL.part" "$TOOL"
  chmod +x "$TOOL"
fi
mkdir -p dist
OUT="dist/Photonux-$VERSION-x86_64.AppImage"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUT"
echo "Готово: $OUT ($(du -h "$OUT" | cut -f1))"
