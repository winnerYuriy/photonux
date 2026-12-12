#!/usr/bin/env bash
# Зібрати AppImage з поточного коду.
#   scripts/build_appimage.sh            → dist/Photonux-<версія>-x86_64.AppImage
# Потрібно: python3 (3.10+), інтернет (для завантаження appimagetool при першому запуску).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BUILD="$ROOT/build/appimage"
APPDIR="$BUILD/Photonux.AppDir"
VENV="$BUILD/venv"

# 1) Окреме середовище для збірки
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q . pyinstaller

VERSION=$("$VENV/bin/python" -c "from photonux import __version__; print(__version__)")
echo "Збираю Photonux $VERSION"

# 2) PyInstaller: Photonux + Python + бібліотеки в одну теку
rm -rf "$BUILD/pyinstaller" "$APPDIR"
"$VENV/bin/pyinstaller" --noconfirm --clean \
  --distpath "$BUILD/pyinstaller/dist" --workpath "$BUILD/pyinstaller/work" \
  packaging/photonux.spec

# 3) Тека AppDir у форматі AppImage
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/scalable/apps" "$APPDIR/usr/share/mime/packages"
cp -a "$BUILD/pyinstaller/dist/photonux" "$APPDIR/usr/lib/photonux"
cp packaging/appimage/AppRun "$APPDIR/AppRun"
cp packaging/appimage/photonux.desktop "$APPDIR/photonux.desktop"
cp packaging/appimage/photonux.desktop "$APPDIR/usr/share/applications/"
cp src/photonux/resources/icons/photonux.svg "$APPDIR/photonux.svg"
cp src/photonux/resources/icons/photonux.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/"
cp packaging/appimage/photonux-mime.xml "$APPDIR/usr/share/mime/packages/photonux.xml"
ln -sf photonux.svg "$APPDIR/.DirIcon"

# 4) appimagetool пакує AppDir в один файл (новий тип, без потреби у fuse2)
TOOL="$BUILD/appimagetool"
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$TOOL"
fi
mkdir -p dist
OUT="dist/Photonux-$VERSION-x86_64.AppImage"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUT"
echo "Готово: $OUT ($(du -h "$OUT" | cut -f1))"
