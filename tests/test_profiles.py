"""Колірні профілі: перетворення в sRGB при відкритті, вікно «Невідповідність
вбудованого профілю», налаштування і вбудований sRGB при збереженні."""

import io
import struct

import numpy as np
import pytest
from PIL import Image, ImageCms

from photonux.core import preferences as pf
from photonux.core.document import Document
from photonux.io import images, open_file
from photonux.ui.file_controller import FileController

COLOR = (200, 30, 40)


def _s15(value: float) -> bytes:
    return struct.pack(">i", round(value * 65536))


def _xyz(x: float, y: float, z: float) -> bytes:
    return b"XYZ " + b"\0" * 4 + _s15(x) + _s15(y) + _s15(z)


def _desc(text: str) -> bytes:
    ascii_text = text.encode("ascii") + b"\0"
    return (b"desc" + b"\0" * 4 + struct.pack(">I", len(ascii_text)) + ascii_text
            + b"\0" * 8 + b"\0" * 3 + b"\0" * 67)


def wide_rgb_profile(name: str = "Wide Test RGB") -> bytes:
    """Простий профіль ICC v2 з основними кольорами, як в Adobe RGB (1998), і гамою 2,2.

    Складений тут, щоб не класти в репозиторій чужі файли профілів.
    """
    gamma = b"curv" + b"\0" * 4 + struct.pack(">IH", 1, 563) + b"\0\0"   # 563/256 ≈ 2,2
    tags = [
        (b"desc", _desc(name)),
        (b"wtpt", _xyz(0.9642, 1.0, 0.8249)),
        (b"rXYZ", _xyz(0.6097, 0.3111, 0.0195)),
        (b"gXYZ", _xyz(0.2053, 0.6257, 0.0609)),
        (b"bXYZ", _xyz(0.1492, 0.0632, 0.7446)),
        (b"rTRC", gamma), (b"gTRC", gamma), (b"bTRC", gamma),
        (b"cprt", b"text" + b"\0" * 4 + b"none\0\0\0\0"),
    ]
    offset = 128 + 4 + 12 * len(tags)
    table, data = b"", b""
    for signature, body in tags:
        while (offset + len(data)) % 4:
            data += b"\0"
        table += signature + struct.pack(">II", offset + len(data), len(body))
        data += body
    body = struct.pack(">I", len(tags)) + table + data
    header = (b"lcms" + struct.pack(">I", 0x02100000) + b"mntrRGB XYZ " + b"\0" * 12
              + b"acsp" + b"\0" * 24 + struct.pack(">I", 0) + _s15(0.9642) + _s15(1.0)
              + _s15(0.8249) + b"\0" * 48)
    size = 4 + len(header) + len(body)
    return struct.pack(">I", size) + header + body


def _photo(path, profile=None, alpha=None):
    mode = "RGBA" if alpha is not None else "RGB"
    color = COLOR + ((alpha,) if alpha is not None else ())
    extra = {"icc_profile": profile} if profile else {}
    Image.new(mode, (8, 6), color).save(path, **extra)
    return path


def test_test_profile_is_valid():
    profile = ImageCms.ImageCmsProfile(io.BytesIO(wide_rgb_profile()))
    assert ImageCms.getProfileDescription(profile).strip() == "Wide Test RGB"


def test_wide_profile_is_converted_to_srgb(tmp_path):
    path = _photo(tmp_path / "wide.png", wide_rgb_profile())
    doc = images.load(path)
    pixel = doc.composite()[2, 2]
    assert doc.import_notes == []
    # Червоний з ширшого простору в sRGB яскравіший: R росте, G і B падають
    assert pixel[0] > COLOR[0] + 15 and pixel[1] < COLOR[1] and pixel[3] == 255


def test_discard_keeps_numbers(tmp_path):
    path = _photo(tmp_path / "wide.png", wide_rgb_profile())
    doc = images.load(path, images.PROFILE_DISCARD)
    assert tuple(doc.composite()[2, 2]) == COLOR + (255,)
    assert doc.import_notes == []


def test_conversion_keeps_transparency(tmp_path):
    path = _photo(tmp_path / "wide.png", wide_rgb_profile(), alpha=90)
    assert images.load(path).composite()[2, 2, 3] == 90


def test_jpeg_with_profile_is_converted(tmp_path):
    path = _photo(tmp_path / "wide.jpg", wide_rgb_profile())
    assert open_file(path).composite()[2, 2, 0] > COLOR[0] + 10


def test_srgb_and_no_profile_unchanged(tmp_path):
    srgb = images.SRGB_PROFILE
    for name, profile in (("srgb.png", srgb), ("none.png", None)):
        path = _photo(tmp_path / name, profile)
        assert tuple(images.load(path).composite()[2, 2]) == COLOR + (255,)
        assert images.foreign_profile_name(path) is None


def test_foreign_profile_name(tmp_path):
    path = _photo(tmp_path / "wide.tif", wide_rgb_profile("Camera RGB"))
    assert images.foreign_profile_name(path) == "Camera RGB"
    assert images.foreign_profile_name(tmp_path / "missing.png") is None


# --- збереження ------------------------------------------------------------------

@pytest.mark.parametrize("ext", [".jpg", ".png", ".tif", ".webp"])
def test_saved_files_embed_srgb(tmp_path, ext):
    doc = Document.from_pixels("Тест", np.full((6, 8, 4), 255, np.uint8))
    path = tmp_path / f"out{ext}"
    images.save(doc, path)
    with Image.open(path) as image:
        profile = image.info.get("icc_profile")
    description = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(profile)))
    assert "sRGB" in description


# --- контролер, налаштування і вікно -------------------------------------------------

class _UI:
    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def ask_profile_mismatch(self, file, profile):
        self.asked.append((file, profile))
        return self.answer

    def run_task(self, label, func, *args):
        return func(*args)

    def show_error(self, text):
        raise AssertionError(text)

    def remember_file(self, path):
        pass


@pytest.mark.parametrize("answer, red", [("convert", True), ("discard", False)])
def test_controller_asks_and_applies_choice(tmp_path, answer, red):
    path = _photo(tmp_path / "wide.png", wide_rgb_profile())
    ui = _UI(answer)
    doc = FileController(ui).open(path)
    assert ui.asked == [("wide.png", "Wide Test RGB")]
    assert (doc.composite()[2, 2, 0] > COLOR[0] + 15) == red


def test_controller_cancel_does_not_open(tmp_path):
    path = _photo(tmp_path / "wide.png", wide_rgb_profile())
    assert FileController(_UI(None)).open(path) is None


def test_controller_does_not_ask_for_srgb(tmp_path):
    ui = _UI(None)
    assert FileController(ui).open(_photo(tmp_path / "plain.png")) is not None
    assert ui.asked == []


def test_preference_like_cs5():
    assert pf.Preferences().ask_profile_mismatch is False    # CS5: «Питати» вимкнено

    class Store(dict):
        def value(self, key, default=None):
            return self.get(key, default)

        def setValue(self, key, value):  # noqa: N802
            self[key] = value

    store = Store()
    pf.save(pf.Preferences(ask_profile_mismatch=True), store)
    assert pf.load(store).ask_profile_mismatch is True


def test_window_converts_silently_by_default(window, tmp_path, monkeypatch):
    from photonux.ui import profile_dialog
    monkeypatch.setattr(profile_dialog.ProfileMismatchDialog, "exec",
                        lambda self: pytest.fail("вікно не мало з'явитися"))
    window.open_path(_photo(tmp_path / "wide.png", wide_rgb_profile()))
    assert window.current_canvas().document.composite()[2, 2, 0] > COLOR[0] + 15


def test_window_asks_when_enabled(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from photonux.ui import app_preferences, profile_dialog
    app_preferences.store(pf.Preferences(ask_profile_mismatch=True))
    shown = []

    def discard(dialog):
        shown.append(dialog.windowTitle())
        buttons = dialog.group.buttons()
        assert not buttons[0].isEnabled()           # «Використати вбудований» — сірий
        assert dialog.choice() == "convert"         # за замовчуванням — перетворити
        buttons[2].setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(profile_dialog.ProfileMismatchDialog, "exec", discard)
    window.open_path(_photo(tmp_path / "wide.png", wide_rgb_profile()))
    assert shown == ["Невідповідність вбудованого профілю"]
    assert tuple(window.current_canvas().document.composite()[2, 2]) == COLOR + (255,)
