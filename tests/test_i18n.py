"""Підстановка %1, %2… у перекладені рядки (UI-L3 аудиту)."""

import ast
import re
from pathlib import Path

from photonux.core.i18n import fill

SRC = Path(__file__).resolve().parents[1] / "src" / "photonux"


def test_fill_substitutes_in_one_pass():
    text = fill("Could not open “%1”:\n%2", "a %2 b.png", "disk full")
    assert text == "Could not open “a %2 b.png”:\ndisk full"


def test_fill_converts_values_to_text_and_keeps_unknown_markers():
    assert fill("%1 × %2 px", 640, 480) == "640 × 480 px"
    assert fill("100%1 %3", "x") == "100x %3"


def test_fill_handles_ten_and_more_arguments():
    args = [str(i) for i in range(1, 12)]
    assert fill("%1|%10|%11", *args) == "1|10|11"


_PLACEHOLDER = re.compile(r"%\d$")


def _is_placeholder_replace(node) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "replace" and bool(node.args)
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and bool(_PLACEHOLDER.fullmatch(node.args[0].value)))


def test_no_chained_placeholder_replace_left():
    # .replace("%1", a).replace("%2", b) підмінює «%2» усередині a — лише fill()
    found = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if _is_placeholder_replace(node) and _is_placeholder_replace(node.func.value):
                found.append(f"{path.relative_to(SRC)}:{node.lineno}")
    assert not found, found
