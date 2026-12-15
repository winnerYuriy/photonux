"""Дрібні правила коду з аудиту (CODE-L7), які ruff у CI перевіряє далі."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ruff_checks_class_constants_and_hash():
    # RUF012: змінювані атрибути класу; PLW1641: __eq__ без __hash__
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    select = config["tool"]["ruff"]["lint"]["select"]
    assert "RUF012" in select and "PLW1641" in select


def test_no_assert_in_program_code():
    # assert зникає з python -O, тож перевірки в робочому коді — звичайними if
    import ast
    found = []
    for path in (ROOT / "src" / "photonux").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Assert):
                found.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert not found, found
