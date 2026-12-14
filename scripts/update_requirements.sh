#!/usr/bin/env bash
# Оновити закріплені версії залежностей (requirements/*.txt) з хешами.
#   scripts/update_requirements.sh            → лише узгодити з pyproject.toml
#   scripts/update_requirements.sh --upgrade  → підняти все до найновіших версій
# Потрібен pip-tools (pip install pip-tools) і Python 3.13, як у CI.
# Зазвичай версії піднімає Dependabot, вручну скрипт потрібен після зміни pyproject.toml.
set -euo pipefail
cd "$(dirname "$0")/.."
ARGS=(--quiet --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url "$@")
pip-compile "${ARGS[@]}" -o requirements/build.txt pyproject.toml requirements/build.in
pip-compile "${ARGS[@]}" --extra dev -o requirements/dev.txt pyproject.toml
pip-compile "${ARGS[@]}" -o requirements/lint.txt requirements/lint.in
