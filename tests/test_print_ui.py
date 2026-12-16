"""«Файл → Друк…» і «Друк однієї копії»: вікно «Друк» і друк у PDF-файл."""

import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QDialog

from photonux.core import print_layout as pl
from photonux.ui import print_dialog as pd


@pytest.fixture
def photo(tmp_path):
    # 600×400 пікс. при 120 пікс./дюйм — 5×3,33 дюйма (12,7×8,47 см)
    path = tmp_path / "photo.jpg"
    Image.new("RGB", (600, 400), (200, 40, 40)).save(path, quality=95, dpi=(120, 120))
    return path


def pdf_settings(**values):
    return pl.PrintSettings(printer=pl.PDF_PRINTER, **values)


def rendered_page(pdf, tmp_path):
    """Сторінка PDF як масив пікселів при 72 точках на дюйм (1 точка = 1/72 дюйма)."""
    if shutil.which("pdftoppm") is None:
        pytest.skip("немає pdftoppm (poppler-utils)")
    out = tmp_path / "page"
    subprocess.run(["pdftoppm", "-r", "72", "-png", "-singlefile", str(pdf), str(out)],
                   check=True)
    return np.asarray(Image.open(str(out) + ".png").convert("RGB"))


def red_box(page):
    ys, xs = np.nonzero((page[..., 0] > 150) & (page[..., 1] < 100))
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def test_menu_items_and_shortcuts(window):
    actions = window.menu_actions
    assert actions["print_document"].text() == "&Друк..."
    assert actions["print_document"].shortcut().toString() == "Ctrl+P"
    assert actions["print_one_copy"].shortcut().toString() == "Ctrl+Alt+Shift+P"
    # Без документа — сірі, як у CS5
    assert not actions["print_document"].isEnabled()
    assert not actions["print_one_copy"].isEnabled()


def test_enabled_with_document(window, photo):
    window.open_path(photo)
    assert window.menu_actions["print_document"].isEnabled()
    assert window.menu_actions["print_one_copy"].isEnabled()


def test_dialog_shows_size_in_mm_and_resolution(window, photo):
    window.open_path(photo)
    doc = window.current_canvas().document
    dialog = pd.PrintDialog(doc, pdf_settings())
    # Одиниці за замовчуванням — мм (вибір користувача)
    assert dialog.units.currentData() == "mm"
    assert dialog.width_spin.value() == pytest.approx(127.0, abs=0.1)
    assert dialog.height_spin.value() == pytest.approx(84.7, abs=0.1)
    assert dialog.scale.value() == pytest.approx(100)
    assert "120" in dialog.resolution_label.text()
    # По центру: поля положення сірі
    assert not dialog.top.isEnabled() and not dialog.left.isEnabled()


def test_dialog_linked_fields(window, photo):
    window.open_path(photo)
    dialog = pd.PrintDialog(window.current_canvas().document, pdf_settings())
    dialog.scale.setValue(50)
    assert dialog.width_spin.value() == pytest.approx(63.5, abs=0.1)
    assert "240" in dialog.resolution_label.text()
    dialog.width_spin.setValue(254)
    assert dialog.scale.value() == pytest.approx(200, abs=0.1)
    dialog.units.setCurrentIndex(dialog.units.findData("in"))
    assert dialog.width_spin.value() == pytest.approx(10.0, abs=0.001)


def test_dialog_fit_media_and_landscape(window, photo):
    window.open_path(photo)
    dialog = pd.PrintDialog(window.current_canvas().document, pdf_settings())
    _paper, area = pd.paper_geometry(dialog.printer())
    dialog.fit_media.setChecked(True)
    assert not dialog.scale.isEnabled()
    assert pl.from_unit(dialog.width_spin.value(), "mm") == pytest.approx(area.width(), abs=0.01)
    dialog.landscape.setChecked(True)
    assert dialog.settings.landscape
    _paper, area = pd.paper_geometry(dialog.printer())
    assert area.width() > area.height()
    # Широке фото на альбомному аркуші впирається в ширину
    assert pl.from_unit(dialog.width_spin.value(), "mm") == pytest.approx(area.width(), abs=0.01)
    assert pl.from_unit(dialog.height_spin.value(), "mm") < area.height()


def test_cancel_keeps_settings_done_remembers(window, photo, monkeypatch):
    window.open_path(photo)
    doc = window.current_canvas().document

    def run(action):
        def fake_exec(self):
            self.scale.setValue(50)
            if action == "cancel":
                return QDialog.DialogCode.Rejected
            self.action = action
            return QDialog.DialogCode.Accepted
        monkeypatch.setattr(pd.PrintDialog, "exec", fake_exec)
        window.print_document()

    run("cancel")
    assert pd.settings_for(doc).scale == 100
    run("done")
    assert pd.settings_for(doc).scale == pytest.approx(50)


def test_print_to_pdf_centered_on_a4(window, photo, tmp_path, monkeypatch):
    window.open_path(photo)
    doc = window.current_canvas().document
    doc.print_settings = pdf_settings()
    pdf = tmp_path / "out.pdf"
    window._ask_pdf_path = lambda document: pdf
    window.print_one_copy()
    assert pdf.exists()
    page = rendered_page(pdf, tmp_path)
    # A4 при 72 точках на дюйм — 595×842
    assert page.shape[:2] == (842, 595)
    x0, y0, x1, y1 = red_box(page)
    # Зображення 5×3,33 дюйма = 360×240 точок, по центру друкованої області
    assert x1 - x0 == pytest.approx(360, abs=2)
    assert y1 - y0 == pytest.approx(240, abs=2)
    assert (x0 + x1) / 2 == pytest.approx(595 / 2, abs=2)
    assert (y0 + y1) / 2 == pytest.approx(842 / 2, abs=2)


def test_print_selected_area_and_position(window, photo, tmp_path):
    from photonux.core.selection import Selection

    window.open_path(photo)
    doc = window.current_canvas().document
    doc.selection = Selection.rect(0, 0, 120, 120, 600, 400)  # 1×1 дюйм
    # 1 дюйм від кута друкованої області (поля PDF — 6,35 мм = 18 точок)
    doc.print_settings = pdf_settings(selected_area=True, center=False, left=1.0, top=1.0)
    pdf = tmp_path / "part.pdf"
    window._ask_pdf_path = lambda document: pdf
    window.print_one_copy()
    x0, y0, x1, y1 = red_box(rendered_page(pdf, tmp_path))
    assert (x1 - x0, y1 - y0) == (pytest.approx(72, abs=2), pytest.approx(72, abs=2))
    assert (x0, y0) == (pytest.approx(18 + 72, abs=2), pytest.approx(18 + 72, abs=2))


def test_clipping_warning_can_cancel(window, photo, tmp_path, monkeypatch):
    window.open_path(photo)
    doc = window.current_canvas().document
    doc.print_settings = pdf_settings(scale=400)  # 20 дюймів — більше за A4
    pdf = tmp_path / "big.pdf"
    window._ask_pdf_path = lambda document: pdf
    asked = []
    monkeypatch.setattr("photonux.ui.window_files.clipping_warning",
                        lambda parent: asked.append(1) or False)
    window.print_one_copy()
    assert asked and not pdf.exists()


def test_print_one_copy_uses_one_copy(window, photo, tmp_path, monkeypatch):
    window.open_path(photo)
    doc = window.current_canvas().document
    doc.print_settings = pdf_settings(copies=5)
    seen = []
    monkeypatch.setattr("photonux.ui.window_files.render",
                        lambda printer, document, settings: seen.append(
                            (printer.copyCount(), settings.copies)) or True)
    window._ask_pdf_path = lambda document: tmp_path / "x.pdf"
    window.print_one_copy()
    assert seen == [(1, 1)]
    # Налаштування документа не змінюються
    assert doc.print_settings.copies == 5


def test_preview_drag_turns_off_center(window, photo):
    window.open_path(photo)
    dialog = pd.PrintDialog(window.current_canvas().document, pdf_settings())
    dialog.preview.moved.emit(0.5, 0.25)
    assert not dialog.center.isChecked()
    assert dialog.top.isEnabled()
    assert dialog.left.value() == pytest.approx(12.7, abs=0.1)
    assert dialog.top.value() == pytest.approx(6.35, abs=0.1)
