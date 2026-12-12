"""Скласти список системних бібліотек, які потрібні Photonux із RPM.

Пакет RPM містить ту саму теку PyInstaller, що й AppImage. Бібліотеки зі
списку packaging/host_libs.py (XKB, X11, GLib, GTK, шрифти, OpenGL…) у теку
не кладуться — їх має дати система. Цей скрипт переглядає всі файли теки,
збирає імена бібліотек, від яких вони залежать (поле NEEDED), і лишає ті,
яких у самій теці немає. Для кожної пише рядок «Requires: …» у форматі,
за яким dnf сам знаходить потрібний пакет Fedora.

Запуск: python3 rpm_requires.py <тека PyInstaller> > requires.inc
Потрібна програма readelf (пакет binutils).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_NEEDED = re.compile(r"\(NEEDED\)\s+Shared library: \[(.+?)\]")
_SONAME = re.compile(r"\(SONAME\)\s+Library soname: \[(.+?)\]")


def system_sonames(needed: set[str], provided: set[str]) -> list[str]:
    """Бібліотеки, потрібні файлам теки, але відсутні в ній (за абеткою)."""
    return sorted(needed - provided)


def requires_lines(sonames: list[str]) -> list[str]:
    """Рядки для spec-файлу: «Requires: libfoo.so.1()(64bit)»."""
    return [f"Requires: {name}()(64bit)" for name in sonames]


def _is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as file:
            return file.read(4) == b"\x7fELF"
    except OSError:
        return False


def scan_bundle(bundle: Path) -> tuple[set[str], set[str]]:
    """Повернути (потрібні бібліотеки, бібліотеки, що є в теці)."""
    needed: set[str] = set()
    provided: set[str] = set()
    for path in bundle.rglob("*"):
        if path.is_symlink() or not path.is_file() or not _is_elf(path):
            continue
        provided.add(path.name)
        dynamic = subprocess.run(["readelf", "-d", str(path)], capture_output=True,
                                 text=True, check=False).stdout
        needed.update(_NEEDED.findall(dynamic))
        provided.update(_SONAME.findall(dynamic))
    return needed, provided


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    needed, provided = scan_bundle(Path(argv[1]))
    print("# Створено packaging/rpm/rpm_requires.py — не редагувати вручну")
    print("\n".join(requires_lines(system_sonames(needed, provided))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
