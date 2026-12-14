"""Автозбереження і відновлення після збою (аудит, знахідка 3)."""

import json
import os
import subprocess
import sys
import textwrap

import numpy as np
import pytest
from PySide6.QtCore import QSettings

from photonux.core.document import Document
from photonux.io import pnx, recovery
from photonux.ui.new_dialog import NewDocumentParams


@pytest.fixture
def root(tmp_path):
    return tmp_path / "autosave"


def _doc(name="Ескіз", value=7):
    doc = Document.new(name, 16, 8)
    doc.layers[0].pixels[2:4, 3:5] = value
    return doc


# --- модуль recovery: файли сесії ------------------------------------------

def test_session_writes_document_and_description(root, tmp_path):
    session = recovery.RecoverySession(root)
    doc = _doc()
    session.write("a1", doc, tmp_path / "photo.jpg")
    saved = pnx.load(session.directory / "a1.pnx")
    assert np.array_equal(saved.layers[0].pixels, doc.layers[0].pixels)
    info = json.loads((session.directory / "a1.json").read_text("utf-8"))
    assert info["name"] == "Ескіз"
    assert info["path"] == str(tmp_path / "photo.jpg")
    session.close()


def test_session_remove_and_close_clean_up(root):
    session = recovery.RecoverySession(root)
    session.write("a1", _doc(), None)
    session.remove("a1")
    assert not (session.directory / "a1.pnx").exists()
    assert not (session.directory / "a1.json").exists()
    directory = session.directory
    session.close()
    assert not directory.exists()


def test_live_session_is_not_an_orphan(root):
    session = recovery.RecoverySession(root)
    session.write("a1", _doc(), None)
    assert recovery.find_orphans(root) == []
    session.close()


def test_session_of_crashed_process_is_found(root):
    # Інший процес пише автозбереження і «падає», не прибравши за собою
    script = textwrap.dedent(f"""
        import os, sys
        from pathlib import Path
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication(sys.argv)
        from photonux.core.document import Document
        from photonux.io import recovery
        doc = Document.new("Впало", 4, 4)
        session = recovery.RecoverySession(Path({str(root)!r}))
        session.write("x", doc, Path("/tmp/orig.pnx"))
        os._exit(0)
    """)
    subprocess.run([sys.executable, "-c", script], check=True,
                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    orphans = recovery.find_orphans(root)
    assert len(orphans) == 1
    found = orphans[0]
    assert found.name == "Впало"
    assert str(found.original_path) == "/tmp/orig.pnx"
    assert found.document_path.exists()
    recovery.discard(found.session_dir)
    assert not found.session_dir.exists()
    assert recovery.find_orphans(root) == []


def test_session_without_lock_is_an_orphan_and_empty_ones_are_removed(root):
    session = recovery.RecoverySession(root)
    session.write("a1", _doc(), None)
    session.release_lock_for_tests()
    empty = root / "session-empty"
    empty.mkdir()
    orphans = recovery.find_orphans(root)
    assert [o.name for o in orphans] == ["Ескіз"]
    assert not empty.exists()


def test_snapshot_does_not_follow_later_edits():
    doc = _doc(value=7)
    copy = recovery.snapshot(doc)
    doc.layers[0].pixels[:] = 99
    assert copy.layers[0].pixels[2, 3, 0] == 7
    assert copy.name == doc.name and copy.width == doc.width


# --- вікно: автозбереження ----------------------------------------------------

@pytest.fixture
def data_home(tmp_path, monkeypatch):
    home = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(home))
    return home


def _autosaved(window):
    directory = window.autosaver.session_directory()
    if directory is None or not directory.exists():
        return []
    return sorted(p.name for p in directory.glob("*.pnx"))


def _edit(window):
    window.new_layer()


def test_clean_document_is_not_autosaved(window, data_home):
    window.create_document(NewDocumentParams(width=20, height=10))
    window.autosaver.save_now(wait=True)
    assert _autosaved(window) == []


def test_changed_document_is_autosaved_in_background(window, data_home):
    window.create_document(NewDocumentParams(width=20, height=10))
    _edit(window)
    window.autosaver.save_now(wait=True)
    files = _autosaved(window)
    assert len(files) == 1
    doc = pnx.load(window.autosaver.session_directory() / files[0])
    assert len(doc.layers) == 2


def test_unchanged_since_last_autosave_is_not_written_again(window, data_home, monkeypatch):
    window.create_document(NewDocumentParams(width=20, height=10))
    _edit(window)
    window.autosaver.save_now(wait=True)
    writes = []
    monkeypatch.setattr(recovery.RecoverySession, "write",
                        lambda self, *a: writes.append(a))
    window.autosaver.save_now(wait=True)
    assert writes == []


def test_save_removes_autosave(window, data_home, tmp_path):
    window.create_document(NewDocumentParams(width=20, height=10))
    _edit(window)
    window.autosaver.save_now(wait=True)
    assert window.save_document_as(tmp_path / "a.pnx")
    assert _autosaved(window) == []


def test_closing_tab_removes_autosave(window, data_home):
    window.create_document(NewDocumentParams(width=20, height=10))
    _edit(window)
    window.autosaver.save_now(wait=True)
    window.close_document()
    assert _autosaved(window) == []


def test_no_autosave_while_busy(window, data_home):
    window.create_document(NewDocumentParams(width=20, height=10))
    _edit(window)
    window._busy = True
    try:
        window.autosaver.save_now(wait=True)
    finally:
        window._busy = False
    assert _autosaved(window) == []


def test_interval_comes_from_settings(window, data_home):
    QSettings().setValue("files/autosave_minutes", 2)
    window.autosaver.apply_settings()
    assert window.autosaver.timer.isActive()
    assert window.autosaver.timer.interval() == 2 * 60 * 1000
    QSettings().setValue("files/autosave_minutes", 0)
    window.autosaver.apply_settings()
    assert not window.autosaver.timer.isActive()


def test_quitting_removes_session(window, data_home):
    window.create_document(NewDocumentParams(width=20, height=10))
    _edit(window)
    window.autosaver.save_now(wait=True)
    directory = window.autosaver.session_directory()
    assert window.close()
    assert not directory.exists()


# --- вікно: відновлення ---------------------------------------------------------

def _crashed_session(data_home, tmp_path):
    root = recovery.default_root()
    session = recovery.RecoverySession(root)
    doc = _doc("Знімок")
    doc.layers[0].pixels[0, 0] = (1, 2, 3, 255)
    session.write("z", doc, tmp_path / "Знімок.pnx")
    session.release_lock_for_tests()
    return session.directory


def test_recovery_restores_documents_as_unsaved(window, data_home, tmp_path):
    directory = _crashed_session(data_home, tmp_path)
    asked = []
    window.ask_restore = lambda names: asked.append(names) or True
    window.offer_recovery()
    assert asked == [["Знімок"]]
    assert window.tabs.count() == 1
    canvas = window.current_canvas()
    assert canvas.document.name == "Знімок"
    assert canvas.document.path == tmp_path / "Знімок.pnx"
    assert tuple(canvas.document.layers[0].pixels[0, 0]) == (1, 2, 3, 255)
    assert canvas.history.dirty
    assert not directory.exists()


def test_recovery_declined_discards_files(window, data_home, tmp_path):
    directory = _crashed_session(data_home, tmp_path)
    window.ask_restore = lambda names: False
    window.offer_recovery()
    assert window.tabs.count() == 0
    assert not directory.exists()


def test_recovery_without_orphans_asks_nothing(window, data_home):
    window.ask_restore = lambda names: pytest.fail("не мало питати")
    window.offer_recovery()
    assert window.tabs.count() == 0
