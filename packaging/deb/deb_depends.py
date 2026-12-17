"""Скласти поле Depends пакета DEB із самої теки PyInstaller.

Пакет DEB містить ту саму теку, що й AppImage і RPM. Бібліотеки зі списку
packaging/host_libs.py (XKB, X11, GLib, GTK, шрифти, OpenGL…) у теку не
кладуться — їх має дати система. Як і packaging/rpm/rpm_requires.py, скрипт
збирає імена бібліотек, потрібних файлам теки й відсутніх у ній, але RPM
шукає пакет за іменем бібліотеки сам, а apt — ні. Тому тут є таблиця
«бібліотека → пакет Debian/Ubuntu». Назви однакові в Debian 12+, Ubuntu 22.04+
і Kali: нові пакети з суфіксом t64 (Ubuntu 24.04, Debian 13) на amd64
оголошують і стару назву.

Якщо тека потребує бібліотеки, якої немає в таблиці, скрипт зупиняє збірку:
краще дописати рядок у таблицю, ніж випустити пакет без залежності.

Запуск: python3 deb_depends.py <тека PyInstaller> <мін. версія glibc>
Друкує один рядок для поля Depends. Потрібна програма readelf (binutils).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rpm"))

from rpm_requires import scan_bundle, system_sonames  # noqa: E402

# Ім'я бібліотеки (soname) → пакет Debian/Ubuntu
PACKAGES = {
    # Бібліотека C — окремо, з мінімальною версією (див. depends_line)
    "ld-linux-x86-64.so.2": "libc6", "libc.so.6": "libc6", "libdl.so.2": "libc6",
    "libm.so.6": "libc6", "libpthread.so.0": "libc6", "libresolv.so.2": "libc6",
    "librt.so.1": "libc6", "libutil.so.1": "libc6",
    "libgcc_s.so.1": "libgcc-s1", "libstdc++.so.6": "libstdc++6", "libz.so.1": "zlib1g",
    "libexpat.so.1": "libexpat1", "libuuid.so.1": "libuuid1",
    "libdbus-1.so.3": "libdbus-1-3",
    # OpenGL / EGL
    "libEGL.so.1": "libegl1", "libGL.so.1": "libgl1", "libGLX.so.0": "libglx0",
    "libGLdispatch.so.0": "libglvnd0", "libOpenGL.so.0": "libopengl0",
    "libgbm.so.1": "libgbm1", "libdrm.so.2": "libdrm2", "libepoxy.so.0": "libepoxy0",
    # X11 / xcb
    "libX11.so.6": "libx11-6", "libX11-xcb.so.1": "libx11-xcb1",
    "libSM.so.6": "libsm6", "libICE.so.6": "libice6",
    "libxcb.so.1": "libxcb1", "libxcb-cursor.so.0": "libxcb-cursor0",
    "libxcb-glx.so.0": "libxcb-glx0", "libxcb-icccm.so.4": "libxcb-icccm4",
    "libxcb-image.so.0": "libxcb-image0", "libxcb-keysyms.so.1": "libxcb-keysyms1",
    "libxcb-randr.so.0": "libxcb-randr0", "libxcb-render-util.so.0": "libxcb-render-util0",
    "libxcb-render.so.0": "libxcb-render0", "libxcb-shape.so.0": "libxcb-shape0",
    "libxcb-shm.so.0": "libxcb-shm0", "libxcb-sync.so.1": "libxcb-sync1",
    "libxcb-util.so.1": "libxcb-util1", "libxcb-xfixes.so.0": "libxcb-xfixes0",
    "libxcb-xinerama.so.0": "libxcb-xinerama0", "libxcb-xinput.so.0": "libxcb-xinput0",
    "libxcb-xkb.so.1": "libxcb-xkb1",
    "libxkbcommon.so.0": "libxkbcommon0", "libxkbcommon-x11.so.0": "libxkbcommon-x11-0",
    # Wayland
    "libwayland-client.so.0": "libwayland-client0",
    "libwayland-cursor.so.0": "libwayland-cursor0", "libwayland-egl.so.1": "libwayland-egl1",
    # Шрифти й текст
    "libfontconfig.so.1": "libfontconfig1", "libfreetype.so.6": "libfreetype6",
    "libharfbuzz.so.0": "libharfbuzz0b", "libfribidi.so.0": "libfribidi0",
    # GLib, GTK і модуль теми Qt для GTK
    "libglib-2.0.so.0": "libglib2.0-0", "libgobject-2.0.so.0": "libglib2.0-0",
    "libgio-2.0.so.0": "libglib2.0-0", "libgmodule-2.0.so.0": "libglib2.0-0",
    "libgthread-2.0.so.0": "libglib2.0-0",
    "libgtk-3.so.0": "libgtk-3-0", "libgdk-3.so.0": "libgtk-3-0",
    "libgdk_pixbuf-2.0.so.0": "libgdk-pixbuf-2.0-0",
    "libatk-1.0.so.0": "libatk1.0-0", "libatk-bridge-2.0.so.0": "libatk-bridge2.0-0",
    "libatspi.so.0": "libatspi2.0-0",
    "libcairo.so.2": "libcairo2", "libcairo-gobject.so.2": "libcairo-gobject2",
    "libpango-1.0.so.0": "libpango-1.0-0", "libpangocairo-1.0.so.0": "libpangocairo-1.0-0",
    "libpangoft2-1.0.so.0": "libpangoft2-1.0-0",
    # Друк (лише бібліотека CUPS; служба друку не обов'язкова)
    "libcups.so.2": "libcups2", "libgssapi_krb5.so.2": "libgssapi-krb5-2",
    "libkrb5.so.3": "libkrb5-3", "libgpg-error.so.0": "libgpg-error0",
}

# Потрібне, але не видне з поля NEEDED (так само, як у packaging/rpm/photonux.spec):
# драйвери OpenGL/EGL Qt завантажує сам під час роботи; іконки; python3 —
# для скрипта ескізів .pnx (сама програма має власний Python усередині).
EXTRA = ["libegl-mesa0", "libgl1-mesa-dri", "hicolor-icon-theme", "python3"]


class UnknownLibrary(Exception):
    """У таблиці PACKAGES немає пакета для бібліотеки, потрібної теці."""


def packages_for(sonames: list[str]) -> list[str]:
    """Пакети для бібліотек (без повторів, за абеткою)."""
    unknown = [name for name in sonames if name not in PACKAGES]
    if unknown:
        raise UnknownLibrary(", ".join(unknown))
    return sorted({PACKAGES[name] for name in sonames})


def depends_line(sonames: list[str], glibc: str) -> str:
    """Значення поля Depends: libc6 з мінімальною версією, решта — за абеткою."""
    names = [name for name in packages_for(sonames) if name != "libc6"]
    names += [name for name in EXTRA if name not in names]
    return ", ".join([f"libc6 (>= {glibc})"] + sorted(names))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    needed, provided = scan_bundle(Path(argv[1]))
    try:
        print(depends_line(system_sonames(needed, provided), argv[2]))
    except UnknownLibrary as error:
        print(f"Невідомий пакет Debian для бібліотек: {error}\n"
              "Допишіть їх у PACKAGES у packaging/deb/deb_depends.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
