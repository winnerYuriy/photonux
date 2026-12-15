"""Номер версії в одному місці (VER-L2 аудиту)."""

import re
import tomllib
from pathlib import Path

from photonux._version import VERSION

ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_and_package_versions_match():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == VERSION


def test_readme_does_not_hardcode_version():
    # Значок версії в README бере номер з останнього випуску, а не з тексту
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert not re.search(r"img\.shields\.io/badge/[^\"]*-\d+\.\d+\.\d+-", readme)
