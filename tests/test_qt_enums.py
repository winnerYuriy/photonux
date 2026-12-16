"""Повні імена перелічень Qt (CODE-L8 аудиту).

PySide6 6.x ще дозволяє короткі імена на зразок Qt.LeftButton чи
QDialogButtonBox.Ok, але це «поблажливий» режим сумісності, який може
зникнути. Повні імена (Qt.MouseButton.LeftButton) працюють завжди й
зрозумілі перевірці типів.
"""

import ast
import enum
import importlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _pyside_names(tree: ast.Module) -> dict[str, object]:
    """Імена, імпортовані у файлі з PySide6: {"Qt": клас Qt, ...}."""
    names: dict[str, object] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("PySide6."):
            module = importlib.import_module(node.module)
            for alias in node.names:
                value = getattr(module, alias.name, None)
                if isinstance(value, type):
                    names[alias.asname or alias.name] = value
    return names


def _owner(node: ast.expr, names: dict[str, object]):
    """Клас Qt, на який указує вираз (Qt, QDialogButtonBox, QImage.Format…), або None."""
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.Attribute):
        outer = _owner(node.value, names)
        if outer is not None:
            value = getattr(outer, node.attr, None)
            if isinstance(value, type):
                return value
    return None


def short_enum_names(source: str) -> list[tuple[int, int, str, str]]:
    """Короткі імена перелічень: (рядок, стовпчик, як є, як має бути)."""
    tree = ast.parse(source)
    names = _pyside_names(tree)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        owner = _owner(node.value, names)
        if owner is None or isinstance(owner, enum.EnumMeta):
            continue
        value = getattr(owner, node.attr, None)
        if not isinstance(value, enum.Enum):
            continue
        kind = type(value).__name__
        if getattr(owner, kind, None) is not type(value):
            continue   # перелічення не вкладене в цей клас — повного імені тут немає
        base = ast.unparse(node.value)
        found.append((node.lineno, node.col_offset, f"{base}.{node.attr}",
                      f"{base}.{kind}.{node.attr}"))
    return found


def test_finds_short_names():
    code = ("from PySide6.QtCore import Qt\n"
            "from PySide6.QtWidgets import QDialogButtonBox\n"
            "a = Qt.LeftButton\n"
            "b = QDialogButtonBox.Ok | QDialogButtonBox.Cancel\n"
            "c = Qt.MouseButton.LeftButton\n")
    found = [(line, short, full) for line, _col, short, full in short_enum_names(code)]
    assert (3, "Qt.LeftButton", "Qt.MouseButton.LeftButton") in found
    assert (4, "QDialogButtonBox.Ok", "QDialogButtonBox.StandardButton.Ok") in found
    assert all(line != 5 for line, _s, _f in found)


def test_program_uses_full_enum_names():
    found = []
    for folder in ("src", "tests"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            for line, _col, short, full in short_enum_names(path.read_text(encoding="utf-8")):
                found.append(f"{path.relative_to(ROOT)}:{line}: {short} → {full}")
    assert not found, f"{len(found)} коротких імен, перші: " + "; ".join(found[:10])
