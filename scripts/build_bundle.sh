#!/usr/bin/env bash
# Зібрати «самодостатню» теку Photonux (Python + Qt + бібліотеки) через PyInstaller.
# Цю теку потім пакують scripts/build_appimage.sh (AppImage) і scripts/build_rpm.sh (RPM).
#   scripts/build_bundle.sh   → build/bundle/dist/photonux/
# Потрібно: python3 (3.11+).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BUILD="$ROOT/build/bundle"
VENV="$BUILD/venv"

# 1) Окреме середовище для збірки
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi
# Лише закріплені версії з перевіркою хешів (requirements/build.txt, оновлює
# scripts/update_requirements.sh або Dependabot), потім сам Photonux без залежностей
"$VENV/bin/pip" install -q --require-hashes -r requirements/build.txt
"$VENV/bin/pip" install -q --no-deps --no-build-isolation .
# PyInstaller бере Photonux із src/, тож модулі на C збираються й там (потрібен gcc)
"$VENV/bin/python" -c "from setuptools import setup; setup()" -q build_ext --inplace

VERSION=$("$VENV/bin/python" -c "from photonux import __version__; print(__version__)")
echo "Збираю теку Photonux $VERSION"

# 2) PyInstaller: Photonux + Python + бібліотеки в одну теку
rm -rf "$BUILD/dist" "$BUILD/work"
"$VENV/bin/pyinstaller" --noconfirm --clean \
  --distpath "$BUILD/dist" --workpath "$BUILD/work" \
  packaging/photonux.spec
echo "$VERSION" > "$BUILD/dist/VERSION"
# Без модуля медіана працювала б, але в рази повільніше: такої теки не випускаємо
if ! find "$BUILD/dist/photonux" -name '_median*.so' | grep -q .; then
  echo "У теці немає photonux/core/_median*.so (модуль медіани на C)" >&2
  exit 1
fi
