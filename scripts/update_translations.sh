#!/usr/bin/env bash
# Оновити файли перекладів після зміни текстів у коді.
#   1) pyside6-lupdate знаходить у коді всі тексти для перекладу й додає нові в .ts;
#   2) перекладіть нові рядки в Qt Linguist (pyside6-linguist) або в будь-якому редакторі;
#   3) pyside6-lrelease збирає .qm, який завантажує програма.
# Нова мова: додайте її код у LANGUAGES і запустіть скрипт.
set -euo pipefail
cd "$(dirname "$0")/.."
LANGUAGES="uk"
SOURCES=$(find src/photonux -name '*.py' | sort)
for lang in $LANGUAGES; do
  ts="src/photonux/i18n/photonux_${lang}.ts"
  pyside6-lupdate $SOURCES -ts "$ts" -no-obsolete
  pyside6-lrelease "$ts" -qm "src/photonux/i18n/photonux_${lang}.qm"
done
