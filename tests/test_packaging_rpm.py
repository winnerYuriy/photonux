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


def spec_section(name: str) -> list[str]:
    """Рядки розділу spec (%install, %files…) без коментарів і порожніх рядків."""
    lines: list[str] = []
    inside = False
    for raw in SPEC.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("%") and line.split()[0] in {
                "%prep", "%build", "%install", "%check", "%files", "%changelog",
                "%description", "%post", "%postun", "%pre", "%preun"}:
            inside = line.split()[0] == name
            continue
        if inside and line and not line.startswith("#"):
            lines.append(line)
    return lines


def test_install_section_has_no_bare_paths():
    # У %install кожен рядок — команда оболонки. Голий шлях на кшталт
    # %{_libexecdir}/photonux-thumbnailer rpmbuild спробує виконати й впаде
    # (так зламалася збірка випуску 0.1.8). Шляхам місце в %files.
    bare = [line for line in spec_section("%install")
            if line.startswith(("%{_", "/")) and " " not in line]
    assert bare == []


def test_every_packaged_path_is_installed():
    # Кожен шлях із %files має з'явитися в %{buildroot} у розділі %install
    install = "\n".join(spec_section("%install"))
    for path in spec_section("%files"):
        prefix = path.split("*")[0].rstrip("/")
        assert "%{buildroot}" + prefix in install, path


@pytest.mark.skipif(shutil.which("rpmbuild") is None,
                    reason="немає rpmbuild (пакет rpm)")
def test_spec_builds_with_stub_sources(tmp_path):
    # Справжній rpmbuild на заглушках замість теки PyInstaller: ловить помилки
    # у spec ще до випуску, а не на кроці «Збірка RPM» у release.yml
    src = tmp_path / "SOURCES"
    (src / "photonux").mkdir(parents=True)
    (src / "icons").mkdir()
    app = src / "photonux" / "photonux"
    app.write_text("#!/bin/sh\n")
    app.chmod(0o755)
    shutil.copy(DESKTOP, src)
    shutil.copy(ROOT / "packaging" / "appimage" / "photonux-mime.xml", src)
    shutil.copy(METAINFO, src)
    for name in ("photonux-thumbnailer", "photonux.thumbnailer"):
        shutil.copy(ROOT / "packaging" / "thumbnailer" / name, src)
    shutil.copy(ROOT / "src" / "photonux" / "resources" / "icons" / "photonux.svg",
                src / "icons")
    (src / "icons" / "64.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (src / "requires.inc").write_text("Requires: libc.so.6()(64bit)\n")
    result = subprocess.run(
        ["rpmbuild", "-bb", "--target", "x86_64",
         "--define", f"_topdir {tmp_path}", "--define", "pkg_version 0.0.0",
         str(SPEC)],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert (tmp_path / "RPMS" / "x86_64" / "photonux-0.0.0-1.x86_64.rpm").is_file()
