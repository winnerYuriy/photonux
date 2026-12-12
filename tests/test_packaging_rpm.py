"""Тести пакета RPM: залежності від системних бібліотек, ярлик, опис для Discover."""

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging" / "rpm"))

from rpm_requires import requires_lines, system_sonames  # noqa: E402

DESKTOP = ROOT / "packaging" / "appimage" / "photonux.desktop"
METAINFO = ROOT / "packaging" / "rpm" / "photonux.metainfo.xml"
SPEC = ROOT / "packaging" / "rpm" / "photonux.spec"


def test_system_sonames_skip_libraries_inside_bundle():
    # Що потрібне бібліотекам, але не лежить у теці, — береться з системи
    needed = {"libQt6Core.so.6", "libxkbcommon.so.0", "libc.so.6", "libgtk-3.so.0"}
    provided = {"libQt6Core.so.6", "libpython3.12.so.1.0"}
    assert system_sonames(needed, provided) == ["libc.so.6", "libgtk-3.so.0",
                                                "libxkbcommon.so.0"]


def test_requires_lines_use_rpm_soname_format():
    # Формат, який розуміє dnf: він сам знайде пакет Fedora з цією бібліотекою
    assert requires_lines(["libc.so.6", "libxkbcommon-x11.so.0"]) == [
        "Requires: libc.so.6()(64bit)",
        "Requires: libxkbcommon-x11.so.0()(64bit)",
    ]


def test_spec_takes_version_from_build():
    text = SPEC.read_text(encoding="utf-8")
    assert "Version:        %{pkg_version}" in text
    assert "AutoReqProv:    no" in text
    assert "/opt/photonux" in text


def test_desktop_file_opens_psd_and_pnx():
    text = DESKTOP.read_text(encoding="utf-8")
    assert "Icon=photonux" in text
    assert "image/vnd.adobe.photoshop;" in text
    assert "application/x-photonux;" in text


@pytest.mark.skipif(shutil.which("desktop-file-validate") is None,
                    reason="немає desktop-file-validate (desktop-file-utils)")
def test_desktop_file_is_valid():
    result = subprocess.run(["desktop-file-validate", str(DESKTOP)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_metainfo_points_to_desktop_file():
    root = ET.parse(METAINFO).getroot()
    assert root.get("type") == "desktop-application"
    assert root.findtext("id") == "io.github.winneryuriy.photonux"
    assert root.findtext("launchable") == "photonux.desktop"
    langs = {el.get("{http://www.w3.org/XML/1998/namespace}lang")
             for el in root.findall("summary")}
    assert langs == {None, "uk"}


@pytest.mark.skipif(shutil.which("appstreamcli") is None,
                    reason="немає appstreamcli (appstream)")
def test_metainfo_is_valid():
    result = subprocess.run(["appstreamcli", "validate", "--no-net", str(METAINFO)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
