"""Атомарний запис файлів (знахідка 4 аудиту): збій посеред запису не псує старий файл."""

import os
import stat

import numpy as np
import pytest
from PIL import Image

from photonux.core.document import Document
from photonux.io import images, pnx, psd, save_file
from photonux.io.atomic import atomic_write


def _doc():
    doc = Document.new("a", 8, 6)
    doc.layers[0].pixels[:] = (10, 20, 30, 255)
    return doc


def test_atomic_write_replaces_on_success(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"old")
    with atomic_write(path) as tmp:
        tmp.write_bytes(b"new")
        assert path.read_bytes() == b"old"   # до кінця старий файл на місці
    assert path.read_bytes() == b"new"
    assert os.listdir(tmp_path) == ["a.bin"]


def test_atomic_write_keeps_old_file_on_error(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"old")
    with pytest.raises(RuntimeError), atomic_write(path) as tmp:
        tmp.write_bytes(b"half")
        raise RuntimeError("диск заповнено")
    assert path.read_bytes() == b"old"
    assert os.listdir(tmp_path) == ["a.bin"]   # тимчасовий файл прибрано


def test_atomic_write_keeps_permissions(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"old")
    path.chmod(0o640)
    with atomic_write(path) as tmp:
        tmp.write_bytes(b"new")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_atomic_write_new_file_uses_umask(tmp_path):
    path = tmp_path / "new.bin"
    old = os.umask(0o022)
    try:
        with atomic_write(path) as tmp:
            tmp.write_bytes(b"x")
    finally:
        os.umask(old)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


def _fail_midway(monkeypatch, target, name):
    """Підмінити функцію так, щоб вона почала писати й упала."""
    def broken(*args, **kwargs):
        raise OSError("No space left on device")
    monkeypatch.setattr(target, name, broken)


@pytest.mark.parametrize("ext", [".png", ".jpg"])
def test_image_save_error_keeps_original(tmp_path, monkeypatch, ext):
    path = tmp_path / ("orig" + ext)
    Image.new("RGB", (8, 6), (1, 2, 3)).save(path)
    before = path.read_bytes()
    real_save = Image.Image.save

    def half_save(self, fp, *args, **kwargs):
        with open(fp, "wb") as f:
            f.write(b"\x89PNG half")
        raise OSError("No space left on device")
    monkeypatch.setattr(Image.Image, "save", half_save)
    with pytest.raises(OSError):
        images.save(_doc(), path)
    monkeypatch.setattr(Image.Image, "save", real_save)
    assert path.read_bytes() == before
    assert os.listdir(tmp_path) == [path.name]


def test_pnx_save_error_leaves_no_tmp(tmp_path, monkeypatch):
    path = tmp_path / "a.pnx"
    pnx.save(_doc(), path)
    before = path.read_bytes()
    _fail_midway(monkeypatch, pnx.json, "dumps")
    with pytest.raises(OSError):
        pnx.save(_doc(), path)
    assert path.read_bytes() == before
    assert os.listdir(tmp_path) == ["a.pnx"]


def test_psd_save_error_leaves_no_tmp(tmp_path, monkeypatch):
    path = tmp_path / "a.psd"
    psd.save(_doc(), path)
    before = path.read_bytes()
    _fail_midway(monkeypatch, psd, "_merged")
    with pytest.raises(OSError):
        psd.save(_doc(), path)
    assert path.read_bytes() == before
    assert os.listdir(tmp_path) == ["a.psd"]


@pytest.mark.parametrize("name", ["a.png", "a.jpg", "a.pnx", "a.psd"])
def test_all_formats_still_save(tmp_path, name):
    path = tmp_path / name
    save_file(_doc(), path)
    assert path.stat().st_size > 0
    assert os.listdir(tmp_path) == [name]
