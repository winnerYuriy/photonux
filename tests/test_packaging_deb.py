"""Тести пакета DEB: залежності від системних бібліотек, опис пакета, перелік файлів."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging" / "deb"))

from deb_depends import EXTRA, PACKAGES, UnknownLibrary, depends_line, packages_for  # noqa: E402

CONTROL = ROOT / "packaging" / "deb" / "control.in"
BUILD = ROOT / "scripts" / "build_deb.sh"
SPEC = ROOT / "packaging" / "rpm" / "photonux.spec"


def test_c_library_gets_minimum_glibc_version():
    # Без мінімальної версії apt поставив би пакет на стару систему, де він не запуститься
    line = depends_line(["libc.so.6", "libm.so.6", "libxkbcommon.so.0"], "2.35")
    assert line.startswith("libc6 (>= 2.35), ")
    assert line.count("libc6") == 1
    assert "libxkbcommon0" in line


def test_extra_packages_are_always_listed():
    # Драйвери OpenGL/EGL, іконки й python3 (ескізи .pnx) не видно з поля NEEDED
    line = depends_line(["libc.so.6"], "2.35")
    for name in EXTRA:
        assert name in line.split(", ")


def test_unknown_library_stops_the_build():
    # Нова бібліотека без пакета в таблиці — помилка, а не пакет без залежності
    with pytest.raises(UnknownLibrary, match="libnew.so.1"):
        packages_for(["libc.so.6", "libnew.so.1"])


def test_host_libraries_seen_in_bundle_are_mapped():
    # Бібліотеки, які вже бачили в теці збірки (див. rpm_requires.py), мають пакет
    for name in ("libxkbcommon-x11.so.0", "libgtk-3.so.0", "libxcb-cursor.so.0",
                 "libEGL.so.1", "libcups.so.2", "libwayland-egl.so.1", "libz.so.1"):
        assert name in PACKAGES, name


def test_package_names_follow_debian_rules():
    # Назва пакета Debian: малі літери, цифри, «+», «-», «.»
    for name in list(PACKAGES.values()) + EXTRA:
        assert re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name), name


def test_control_template_fields():
    text = CONTROL.read_text(encoding="utf-8")
    assert "Package: photonux\n" in text
    assert "Version: @VERSION@-1\n" in text
    assert "Architecture: amd64\n" in text
    assert "Maintainer: Photonux <photonux.free@gmail.com>\n" in text
    assert "Depends: @DEPENDS@\n" in text
    assert "Installed-Size: @INSTALLED_SIZE@\n" in text


def rpm_files() -> list[str]:
    """Шляхи з розділу %files у spec RPM з розгорнутими макросами."""
    macros = {"%{_bindir}": "/usr/bin", "%{_datadir}": "/usr/share",
              "%{_libexecdir}": "/usr/libexec", "%{_metainfodir}": "/usr/share/metainfo"}
    paths: list[str] = []
    inside = False
    for raw in SPEC.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("%") and line.split()[0] in {"%files", "%install", "%changelog"}:
            inside = line.split()[0] == "%files"
            continue
        if inside and line and not line.startswith("#"):
            for macro, value in macros.items():
                line = line.replace(macro, value)
            paths.append(line)
    return paths


def test_build_script_installs_same_paths_as_rpm():
    # DEB і RPM кладуть файли в ті самі місця (ярлик, MIME, ескізи, metainfo, іконки)
    script = BUILD.read_text(encoding="utf-8").replace('"$SHARE', '"$PKG/usr/share')
    for path in rpm_files():
        prefix = path.split("*")[0].rstrip("/")
        assert '$PKG' + prefix in script, path


@pytest.mark.skipif(shutil.which("dpkg-deb") is None, reason="немає dpkg-deb (пакет dpkg)")
def test_control_builds_package_with_dpkg_deb(tmp_path):
    # Справжній dpkg-deb на мінімальному дереві: ловить помилки в control ще до випуску
    pkg = tmp_path / "photonux"
    (pkg / "DEBIAN").mkdir(parents=True)
    (pkg / "opt" / "photonux").mkdir(parents=True)
    (pkg / "opt" / "photonux" / "photonux").write_text("#!/bin/sh\n")
    control = (CONTROL.read_text(encoding="utf-8")
               .replace("@VERSION@", "0.0.0").replace("@INSTALLED_SIZE@", "1")
               .replace("@DEPENDS@", depends_line(["libc.so.6"], "2.35")))
    (pkg / "DEBIAN" / "control").write_text(control, encoding="utf-8")
    out = tmp_path / "photonux_0.0.0-1_amd64.deb"
    result = subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(pkg), str(out)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    info = subprocess.run(["dpkg-deb", "--field", str(out), "Package", "Version", "Depends"],
                          capture_output=True, text=True, check=True).stdout
    assert "Package: photonux" in info
    assert "Version: 0.0.0-1" in info
    assert "libc6 (>= 2.35)" in info
