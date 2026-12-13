"""Тести збірки AppImage: які бібліотеки не можна класти всередину образу."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))

from host_libs import is_host_library, without_host_libraries  # noqa: E402


def test_xkbcommon_is_taken_from_system():
    # Головна причина збою на Kali: вкладена стара libxkbcommon + системна libxkbcommon-x11
    assert is_host_library("libxkbcommon.so.0")
    assert is_host_library("libxkbcommon-x11.so.0")


def test_glib_gtk_and_x11_are_taken_from_system():
    for name in ("libglib-2.0.so.0", "libgio-2.0.so.0", "libgobject-2.0.so.0",
                 "libgtk-3.so.0", "libgdk-3.so.0", "libpango-1.0.so.0", "libcairo.so.2",
                 "libX11.so.6", "libX11-xcb.so.1", "libxcb-randr.so.0",
                 "libfontconfig.so.1", "libfreetype.so.6", "libstdc++.so.6"):
        assert is_host_library(name), name


def test_printing_libraries_are_taken_from_system():
    # Друк: libcups і її залежності — системні, щоб збігатися зі службою CUPS
    for name in ("libcups.so.2", "libgnutls.so.30", "libgssapi_krb5.so.2",
                 "libavahi-client.so.3", "libnettle.so.8"):
        assert is_host_library(name), name


def test_own_and_private_libraries_stay_in_bundle():
    # Qt, Python і приватні копії бібліотек з колес (ім'я з хешем) лишаються в образі
    for name in ("libQt6Core.so.6", "libpython3.12.so.1.0", "libpyside6.abi3.so.6.12",
                 "libxcb-9065bb12.so.1.1.0", "libfreetype-57f805ba.so.6.20.6",
                 "libicuuc.so.73", "libXrandr.so.2", "libdbus-1.so.3"):
        assert not is_host_library(name), name


def test_only_top_level_entries_are_filtered():
    binaries = [
        ("libxkbcommon.so.0", "/usr/lib/libxkbcommon.so.0", "BINARY"),
        ("libQt6Core.so.6", "/x/libQt6Core.so.6", "BINARY"),
        ("PySide6/Qt/lib/libglib-2.0.so.0", "/x/libglib-2.0.so.0", "BINARY"),
    ]
    kept = [entry[0] for entry in without_host_libraries(binaries)]
    assert kept == ["libQt6Core.so.6", "PySide6/Qt/lib/libglib-2.0.so.0"]


def test_third_party_licenses_go_into_bundle():
    """THIRD_PARTY.md (ліцензії psd-tools, Imagine, PhotoCraft) кладеться в AppImage і RPM:
    обидва збираються з однієї теки PyInstaller за packaging/photonux.spec."""
    root = Path(__file__).resolve().parents[1]
    spec = (root / "packaging" / "photonux.spec").read_text(encoding="utf-8")
    assert '"THIRD_PARTY.md"' in spec
    text = (root / "THIRD_PARTY.md").read_text(encoding="utf-8")
    for name in ("Kota Yamaguchi", "Antidote1911", "ArtCraft Team", "Tabler"):
        assert name in text, name
