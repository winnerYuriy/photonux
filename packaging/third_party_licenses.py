"""Тексти ліцензій бібліотек, які PyInstaller кладе в теку Photonux.

Використовує packaging/photonux.spec: повертає список (файл, тека-призначення)
для `datas`. Усе потрапляє в `licenses/` усередині зібраної теки, тобто і в
AppImage, і в RPM, і в DEB. Перелік бібліотек і їхні ліцензії описано в THIRD_PARTY.md.
"""
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Пакети Python, які потрапляють у збірку (див. pyproject.toml і залежності psd-tools)
DISTRIBUTIONS = [
    "PySide6-Essentials",
    "shiboken6",
    "numpy",
    "pillow",
    "psd-tools",
    "attrs",
]

# Колеса PySide6 і shiboken6 не містять тексту ліцензії, тож кладемо свій.
# LGPL-3.0 доповнює GPL-3.0; текст GPL-3.0 лежить поруч як LICENSE Photonux.
VENDORED = {
    "PySide6-Essentials": [HERE / "licenses" / "LGPL-3.0.txt"],
    "shiboken6": [HERE / "licenses" / "LGPL-3.0.txt"],
}


def _dist_license_files(dist):
    """Файли ліцензій пакета з його .dist-info (з підтеками, як у колесі)."""
    found = []
    for f in dist.files or []:
        parts = Path(str(f)).parts
        if not parts or not parts[0].endswith(".dist-info"):
            continue
        if len(parts) > 2 and parts[1] == "licenses":
            found.append((Path(dist.locate_file(f)), Path(*parts[2:-1])))
        elif len(parts) == 2 and any(k in parts[1].upper() for k in ("LICEN", "COPYING", "NOTICE")):
            found.append((Path(dist.locate_file(f)), Path()))
    return found


def _python_license():
    """Ліцензія самого Python (PSF), якщо збірка Python її має."""
    candidates = [Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"]
    candidates += sorted(Path("/usr/share/licenses").glob("python3*/LICENSE"))
    for path in candidates:
        if path.is_file():
            return path
    return None


def license_datas():
    datas = []
    missing = []
    for name in DISTRIBUTIONS:
        dest_root = Path("licenses") / name
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
            continue
        files = _dist_license_files(dist)
        for src, sub in files:
            datas.append((str(src), str(dest_root / sub)))
        for src in VENDORED.get(name, []):
            datas.append((str(src), str(dest_root)))
        if not files and name not in VENDORED:
            missing.append(name)
    py = _python_license()
    if py:
        datas.append((str(py), "licenses/Python"))
    else:
        missing.append("Python")
    if missing:
        print("УВАГА: не знайдено ліцензій для: " + ", ".join(missing), file=sys.stderr)
    return datas
