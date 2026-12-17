"""Файлові операції без вікна (ARCH-M9 аудиту): відкрити, зберегти, закрити.

Контролер не створює жодного віджета: питання до користувача йдуть через
простий об'єкт-заглушку, тож тут перевіряється лише логіка."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from photonux.core.document import Document
from photonux.core.history import History
from photonux.io import pnx
from photonux.ui.file_controller import FileController


class FakeUI:
    """Відповіді «користувача», заздалегідь задані в тесті, і журнал питань."""

    def __init__(self, **answers):
        self.answers = answers
        self.asked: list[tuple] = []
        self.errors: list[str] = []
        self.remembered: list[Path] = []
        self.tasks: list[str] = []

    def _answer(self, name, *args):
        self.asked.append((name, *args))
        value = self.answers.get(name)
        if callable(value):
            return value(*args)
        if isinstance(value, list):
            return value.pop(0)
        return value

    def run_task(self, label, func, *args):
        self.tasks.append(label)
        return func(*args)

    def ask_save_path(self, document):
        return self._answer("ask_save_path", document.name)

    def ask_jpeg_quality(self):
        return self._answer("ask_jpeg_quality")

    def ask_profile_mismatch(self, file, profile):
        if "ask_profile_mismatch" not in self.answers:
            return "convert"
        return self._answer("ask_profile_mismatch", file, profile)

    def ask_save_options(self, key):
        return self._answer("ask_save_options", key)

    def ask_maximize_compatibility(self):
        return self._answer("ask_maximize_compatibility")

    def confirm_lossy_save(self, name):
        return self._answer("confirm_lossy_save", name)

    def ask_save_changes(self, name):
        return self._answer("ask_save_changes", name)

    def ask_close_without_layers(self, name, file):
        return self._answer("ask_close_without_layers", name, file)

    def show_error(self, text):
        self.errors.append(text)

    def remember_file(self, path):
        self.remembered.append(Path(path))


def _doc(layers=1, name="Без назви-1"):
    doc = Document.new(name, 8, 6)
    for i in range(1, layers):
        doc.add_layer(f"Шар {i}", np.zeros((6, 8, 4), np.uint8))
    history = History(doc, "Новий")
    history.mark_unsaved()
    return doc, history


def _asked(ui):
    return [q[0] for q in ui.asked]


# --- відкрити ---------------------------------------------------------------

def test_open_returns_document_with_path(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGBA", (5, 4), (1, 2, 3, 255)).save(path)
    ui = FakeUI()
    doc = FileController(ui).open(path)
    assert doc.size() == (5, 4)
    assert doc.path == path.resolve()
    assert ui.remembered == [path.resolve()]
    assert ui.tasks and not ui.errors


def test_open_broken_file_reports_error_with_name_as_is(tmp_path):
    path = tmp_path / "звіт %2.png"
    path.write_bytes(b"not an image")
    ui = FakeUI()
    assert FileController(ui).open(path) is None
    assert len(ui.errors) == 1
    assert ui.errors[0].split("\n")[0].count("звіт %2.png") == 1
    assert ui.remembered == []


# --- зберегти ---------------------------------------------------------------

def test_save_without_path_asks_where(tmp_path):
    out = tmp_path / "a.pnx"
    doc, history = _doc()
    ui = FakeUI(ask_save_path=out)
    assert FileController(ui).save(doc, history)
    assert out.exists() and doc.path == out.resolve() and doc.name == "a.pnx"
    assert not history.dirty
    assert ui.remembered == [out]


def test_save_cancelled_in_dialog_changes_nothing():
    doc, history = _doc()
    ui = FakeUI(ask_save_path=None)
    assert not FileController(ui).save(doc, history)
    assert history.dirty and doc.path is None


def test_save_to_existing_pnx_does_not_ask(tmp_path):
    doc, history = _doc(layers=2)
    doc.path = (tmp_path / "a.pnx").resolve()
    ui = FakeUI()
    assert FileController(ui).save(doc, history)
    assert ui.asked == [] and not history.dirty
    assert len(pnx.load(doc.path).layers) == 2


def test_save_layered_png_asks_save_as(tmp_path):
    # Ctrl+S для PNG із шарами: не зводити мовчки, а спитати, куди зберегти
    doc, history = _doc(layers=2)
    doc.path = (tmp_path / "a.png").resolve()
    ui = FakeUI(ask_save_path=tmp_path / "a.pnx")
    assert FileController(ui).save(doc, history)
    assert _asked(ui) == ["ask_save_path"]
    assert doc.path == (tmp_path / "a.pnx").resolve()


def test_flat_copy_keeps_document_unsaved(tmp_path):
    doc, history = _doc(layers=2, name="робота")
    files = FileController(FakeUI())
    assert files.save_as(doc, history, tmp_path / "copy.png")
    assert (tmp_path / "copy.png").exists()
    assert history.dirty and doc.path is None and doc.name == "робота"
    assert files.flat_copy == tmp_path / "copy.png"


def test_jpeg_quality_cancel_cancels_save(tmp_path):
    doc, history = _doc()
    ui = FakeUI(ask_jpeg_quality=None)
    assert not FileController(ui).save_as(doc, history, tmp_path / "a.jpg")
    assert not (tmp_path / "a.jpg").exists()


def test_psd_maximize_question(tmp_path):
    doc, history = _doc()
    ui = FakeUI(ask_maximize_compatibility=False)
    assert FileController(ui).save_as(doc, history, tmp_path / "a.psd")
    assert _asked(ui) == ["ask_maximize_compatibility"]
    assert (tmp_path / "a.psd").exists()


def test_overwrite_of_changed_original_asks_first(tmp_path):
    doc, history = _doc()
    doc.path = (tmp_path / "a.pnx").resolve()
    doc.import_notes = ["Groups were merged"]
    ui = FakeUI(confirm_lossy_save=False)
    assert not FileController(ui).save(doc, history)
    assert not doc.path.exists()
    ui.answers["confirm_lossy_save"] = True
    assert FileController(ui).save(doc, history)
    assert doc.import_notes == []


def test_save_error_is_reported(tmp_path):
    doc, history = _doc()
    ui = FakeUI()
    assert not FileController(ui).save_as(doc, history, tmp_path / "missing" / "a %1.pnx")
    assert len(ui.errors) == 1 and "a %1.pnx" in ui.errors[0].split("\n")[0]
    assert history.dirty


# --- закрити ----------------------------------------------------------------

def test_close_clean_document_asks_nothing():
    doc, history = _doc()
    history.mark_saved()
    ui = FakeUI()
    assert FileController(ui).may_close(doc, history)
    assert ui.asked == []


@pytest.mark.parametrize("answer,closes", [("discard", True), ("cancel", False)])
def test_close_dirty_discard_or_cancel(answer, closes):
    doc, history = _doc()
    ui = FakeUI(ask_save_changes=answer)
    assert FileController(ui).may_close(doc, history) is closes


def test_close_with_save_to_png_warns_about_layers(tmp_path):
    # PNX-H1: «Зберегти» у PNG при закритті не губить шари мовчки
    doc, history = _doc(layers=2, name="робота")
    ui = FakeUI(ask_save_changes="save", ask_save_path=tmp_path / "out.png",
                ask_close_without_layers="cancel")
    assert not FileController(ui).may_close(doc, history)
    assert ui.asked[-1] == ("ask_close_without_layers", "робота", "out.png")
    assert history.dirty


def test_close_after_flat_copy_can_save_with_layers(tmp_path):
    doc, history = _doc(layers=2)
    ui = FakeUI(ask_save_changes="save",
                ask_save_path=[tmp_path / "out.png", tmp_path / "work.pnx"],
                ask_close_without_layers="save")
    assert FileController(ui).may_close(doc, history)
    assert (tmp_path / "work.pnx").exists() and not history.dirty
