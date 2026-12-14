"""Закріплені версії залежностей і перевірені завантаження (аудит, знахідка 8)."""

import re
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
LOCKS = ["build", "dev", "dev-py311", "lint"]
PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)")


def _pins(name: str) -> dict[str, str]:
    """Пакет → закріплена версія з requirements/<name>.txt."""
    pins = {}
    for line in (ROOT / "requirements" / f"{name}.txt").read_text("utf-8").splitlines():
        match = PIN.match(line)
        if match:
            pins[canonicalize_name(match[1])] = match[2]
    return pins


@pytest.mark.parametrize("name", LOCKS)
def test_every_pin_has_hashes(name):
    text = (ROOT / "requirements" / f"{name}.txt").read_text("utf-8")
    blocks = re.split(r"\n(?=[A-Za-z0-9])", text)
    pinned = [b for b in blocks if PIN.match(b)]
    assert pinned
    for block in pinned:
        assert "--hash=sha256:" in block, block.splitlines()[0]


@pytest.mark.parametrize("name", ["build", "dev", "dev-py311"])
def test_locks_match_pyproject(name):
    """Закріплені версії задовольняють обмеження з pyproject.toml (файли не розійшлися)."""
    pins = _pins(name)
    wanted = list(PYPROJECT["project"]["dependencies"])
    if name.startswith("dev"):
        wanted += PYPROJECT["project"]["optional-dependencies"]["dev"]
    for text in wanted:
        requirement = Requirement(text)
        key = canonicalize_name(requirement.name)
        assert key in pins, f"{requirement.name} немає в requirements/{name}.txt"
        assert requirement.specifier.contains(pins[key], prereleases=True), \
            f"{requirement.name}=={pins[key]} не відповідає {requirement.specifier}"


def test_build_and_dev_use_same_runtime_versions():
    build, dev = _pins("build"), _pins("dev")
    for text in PYPROJECT["project"]["dependencies"]:
        key = canonicalize_name(Requirement(text).name)
        assert build[key] == dev[key], key


def test_py311_lock_differs_only_where_311_needs_it():
    """Окремий файл для 3.11 лише тому, що нові numpy потребують 3.12+."""
    dev, old = _pins("dev"), _pins("dev-py311")
    assert dev.keys() == old.keys()
    differ = {key for key in dev if dev[key] != old[key]}
    assert differ <= {"numpy"}


def test_ci_tests_every_supported_python():
    """CI-L9: тести йдуть на кожній версії Python, яку обіцяє pyproject."""
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text("utf-8")
    spec = SpecifierSet(PYPROJECT["project"]["requires-python"])
    matrix = re.search(r"python-version:\s*\[([^\]]*)\]", workflow)
    assert matrix, "у tests.yml немає матриці python-version"
    versions = [v.strip().strip('"') for v in matrix[1].split(",")]
    assert versions == ["3.11", "3.12", "3.13"]
    assert all(spec.contains(v) for v in versions)
    assert not spec.contains("3.10")
    assert "requirements/dev-py311.txt" in workflow


def test_build_lock_has_pyinstaller():
    assert "pyinstaller" in _pins("build")


def test_requires_python_matches_dependencies():
    # psd-tools 1.28 потребує Python 3.11+, тож обіцяти 3.10 не можна
    spec = SpecifierSet(PYPROJECT["project"]["requires-python"])
    assert not spec.contains("3.10")
    assert spec.contains("3.11") and spec.contains("3.13")


def test_appimagetool_is_pinned_and_checked():
    script = (ROOT / "scripts" / "build_appimage.sh").read_text("utf-8")
    assert "/continuous/" not in script
    assert re.search(r"APPIMAGETOOL_SHA256=[0-9a-f]{64}", script)
    assert "sha256sum -c" in script


def test_bundle_installs_from_lock():
    script = (ROOT / "scripts" / "build_bundle.sh").read_text("utf-8")
    assert "--require-hashes -r requirements/build.txt" in script
    assert "pip\" install -q . pyinstaller" not in script


def test_ci_installs_from_locks_and_runs_checks():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text("utf-8")
    assert '--require-hashes -r "$LOCK"' in workflow
    assert "'requirements/dev.txt'" in workflow and "'requirements/dev-py311.txt'" in workflow
    assert "ruff check" in workflow
    assert "pip-audit" in workflow


def test_dependabot_watches_requirements_and_actions():
    config = (ROOT / ".github" / "dependabot.yml").read_text("utf-8")
    assert "package-ecosystem: \"pip\"" in config
    assert "package-ecosystem: \"github-actions\"" in config


def test_mypy_runs_in_ci_on_listed_modules():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert any(d.startswith("mypy") for d in pyproject["project"]["optional-dependencies"]["dev"])
    files = pyproject["tool"]["mypy"]["files"]
    assert files and all((ROOT / f).is_file() for f in files)
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text("utf-8")
    assert "run: mypy" in workflow


WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_actions_are_pinned_by_commit(workflow):
    """Дії GitHub закріплені за SHA коміту, а не тегом, який можна пересунути (CI-M7)."""
    uses = re.findall(r"uses:\s*(\S+)(.*)", workflow.read_text("utf-8"))
    assert uses
    for action, comment in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", action), action
        assert re.search(r"#\s*v\d+\.\d+\.\d+", comment), action


def _jobs(text):
    """Завдання робочого процесу: назва → текст (без PyYAML, якого немає в залежностях)."""
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_release_token_can_write_only_when_publishing():
    """Збірка (сторонній код: pip, appimagetool) працює з токеном лише для читання (CI-H2)."""
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8")
    header = text.split("\njobs:\n", 1)[0]
    assert re.search(r"^permissions:\n  contents: read$", header, flags=re.M)
    jobs = _jobs(text)
    writers = [name for name, job in jobs.items() if "contents: write" in job]
    assert writers == ["publish"]
    assert "pip " not in jobs["publish"]
    assert [name for name, job in jobs.items() if "gh release upload" in job] == ["publish"]
