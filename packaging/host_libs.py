"""Які системні бібліотеки НЕ класти в AppImage, а брати з системи користувача.

PyInstaller забирає в образ усі бібліотеки, від яких залежить Qt, — зокрема
системні бібліотеки машини збірки (Ubuntu 22.04). На новіших дистрибутивах
(наприклад, Kali) це ламає програму: модулі Qt беруть частину бібліотек із
системи, а частину — з образу, і різні версії несумісні. Так, стара вкладена
libxkbcommon разом із новою системною libxkbcommon-x11 спричиняє аварійне
закриття (segmentation fault) при натисканні будь-якої клавіші.

Тому ці бібліотеки завжди беремо з системи. Список складено за
excludelist проєкту AppImage плюс XKB, GLib і GTK (вони є в кожному
настільному Linux і мають бути тієї ж версії, що й системні модулі).
"""

from __future__ import annotations

import re

# Ім'я бібліотеки без «.so…» (наприклад, «libglib-2.0» для «libglib-2.0.so.0»)
HOST_LIBRARIES = {
    # Клавіатура (XKB) — головна причина збою на Kali
    "libxkbcommon", "libxkbcommon-x11",
    # X11
    "libX11", "libX11-xcb",
    # GLib: системні модулі GIO (gvfs) мають працювати з системною GLib
    "libglib-2.0", "libgobject-2.0", "libgio-2.0", "libgmodule-2.0", "libgthread-2.0",
    # GTK і все, що тягне модуль теми Qt для GTK
    "libgtk-3", "libgdk-3", "libgdk_pixbuf-2.0", "libatk-1.0", "libatk-bridge-2.0",
    "libatspi", "libcairo", "libcairo-gobject", "libpango-1.0", "libpangocairo-1.0",
    "libpangoft2-1.0", "libepoxy",
    # З excludelist AppImage: шрифти, графіка, базові бібліотеки C/C++
    "libfontconfig", "libfreetype", "libharfbuzz", "libfribidi", "libgbm", "libdrm",
    "libGL", "libEGL", "libGLX", "libGLdispatch", "libOpenGL", "libwayland-client",
    "libstdc++", "libgcc_s", "libz", "libexpat", "libuuid", "libcom_err", "libgpg-error",
    # Друк (CUPS) і все, що тягне libcups: мають бути тієї ж версії, що й служба друку
    # системи. Якщо CUPS не встановлено, принтерів просто немає, а «Друк у PDF» працює.
    "libcups", "libgssapi_krb5", "libkrb5", "libk5crypto", "libkrb5support",
    "libavahi-common", "libavahi-client", "libgnutls", "libnettle", "libhogweed", "libgmp",
    "libp11-kit", "libtasn1", "libidn2", "libunistring", "libkeyutils",
}

# Приватні копії бібліотек усередині колес Python мають хеш в імені
# (наприклад, «libxcb-9065bb12.so.1.1.0» з Pillow) — їх лишаємо в образі.
_HASHED = re.compile(r"-[0-9a-f]{8}$")


def is_host_library(name: str) -> bool:
    """Чи брати бібліотеку з таким ім'ям файлу з системи, а не з образу."""
    stem = name.split(".so")[0]
    if _HASHED.search(stem):
        return False
    return stem in HOST_LIBRARIES or stem == "libxcb" or stem.startswith("libxcb-")


def without_host_libraries(binaries: list) -> list:
    """Прибрати системні бібліотеки зі списку PyInstaller (лише з кореня збірки).

    Записи — кортежі (шлях у збірці, джерело, тип). Бібліотеки всередині
    PySide6/… не чіпаємо: це частина самого Qt.
    """
    return [entry for entry in binaries
            if "/" in entry[0] or not is_host_library(entry[0])]
