"""Тести історії: скасування, повтор, ліміт, перемикач Ctrl+Z, пам'ять."""

import numpy as np

from photonux.core.commands import FlipCommand, PatchCommand, RotateCommand
from photonux.core.document import Background, Document
from photonux.core.history import History


def make_doc(w=3, h=2):
    doc = Document.new("A", w, h, Background.WHITE)
    doc.layers[0].pixels[0, 0] = (255, 0, 0, 255)  # червоний кут зверху зліва
    return doc


def corner(doc):
    return tuple(doc.layers[0].pixels[0, 0])


RED = (255, 0, 0, 255)


def test_rotate_cw_and_undo():
    doc = make_doc()
    h = History(doc, "Відкрити")
    h.push(RotateCommand(90))
    assert doc.size() == (2, 3)
    assert tuple(doc.layers[0].pixels[0, 1]) == RED  # кут перейшов праворуч
    h.undo()
    assert doc.size() == (3, 2)
    assert corner(doc) == RED
    h.redo()
    assert doc.size() == (2, 3)


def test_rotate_180_and_flips():
    doc = make_doc()
    h = History(doc, "Новий")
    h.push(RotateCommand(180))
    assert tuple(doc.layers[0].pixels[1, 2]) == RED
    h.undo()
    h.push(FlipCommand(horizontal=True))
    assert tuple(doc.layers[0].pixels[0, 2]) == RED
    h.push(FlipCommand(horizontal=False))
    assert tuple(doc.layers[0].pixels[1, 2]) == RED


def test_new_action_drops_redo():
    doc = make_doc()
    h = History(doc, "Новий")
    h.push(RotateCommand(90))
    h.undo()
    h.push(FlipCommand(horizontal=True))
    assert h.names() == ["Новий", "Віддзеркалити по горизонталі"]
    assert not h.can_redo()


def test_limit_20_and_snapshot():
    doc = make_doc()
    h = History(doc, "Відкрити", limit=20)
    for _ in range(25):
        h.push(FlipCommand(horizontal=True))
    assert len(h.names()) == 21  # знімок + 20 кроків
    h.jump_to(0)
    assert corner(doc) == RED   # знімок — точний початковий стан
    h.jump_to(20)
    # 25 віддзеркалень = непарна кількість → кут праворуч
    assert tuple(doc.layers[0].pixels[0, 2]) == RED
    h.jump_to(19)
    assert corner(doc) == RED


def test_jump_to_middle():
    doc = make_doc()
    h = History(doc, "Відкрити")
    h.push(RotateCommand(90))
    h.push(RotateCommand(90))
    h.push(RotateCommand(90))
    h.jump_to(1)
    assert doc.size() == (2, 3)
    assert h.position == 1
    h.jump_to(3)
    assert doc.size() == (2, 3)
    assert tuple(doc.layers[0].pixels[2, 0]) == RED


def test_ctrl_z_toggles():
    doc = make_doc()
    h = History(doc, "Відкрити")
    h.push(RotateCommand(90))
    h.toggle_undo()
    assert h.position == 0
    h.toggle_undo()
    assert h.position == 1
    h.toggle_undo()
    assert h.position == 0


def test_dirty_flag():
    doc = make_doc()
    h = History(doc, "Відкрити")
    assert not h.dirty
    h.push(RotateCommand(90))
    assert h.dirty
    h.mark_saved()
    assert not h.dirty
    h.undo()
    assert h.dirty
    h.redo()
    assert not h.dirty


def test_listener_called():
    doc = make_doc()
    h = History(doc, "Відкрити")
    calls = []
    h.add_listener(lambda: calls.append(h.position))
    h.push(RotateCommand(90))
    h.undo()
    assert calls == [1, 0]


def test_patch_command_stores_only_changed_area():
    doc = Document.new("A", 6000, 4000, Background.WHITE)
    h = History(doc, "Новий")
    before = doc.layers[0].pixels[100:200, 100:300].copy()
    after = np.zeros_like(before)
    h.push(PatchCommand("Пензель", layer=0, x=100, y=100, before=before, after=after))
    assert (doc.layers[0].pixels[150, 150] == 0).all()
    h.undo()
    assert (doc.layers[0].pixels[150, 150] == 255).all()
    # крок займає лише 2 × 100×200×4 байти, а не 96 МБ усього фото
    assert h.steps_memory_bytes() == 2 * 100 * 200 * 4


def test_rotations_take_no_memory_on_big_photo():
    doc = Document.new("A", 6000, 4000, Background.WHITE)
    h = History(doc, "Новий")
    for _ in range(4):
        h.push(RotateCommand(90))
    assert h.steps_memory_bytes() == 0


def test_redo_from_snapshot_after_steps_dropped():
    doc = make_doc()
    h = History(doc, "Відкрити", limit=2)
    h.push(RotateCommand(90))     # буде відкинуто
    h.push(FlipCommand(horizontal=True))
    h.push(FlipCommand(horizontal=False))
    assert len(h.names()) == 3
    h.jump_to(0)
    assert doc.size() == (3, 2) and corner(doc) == RED
    h.redo()
    # рядок 1 = поворот + горизонтальне віддзеркалення
    expected = make_doc()
    RotateCommand(90).do(expected)
    FlipCommand(horizontal=True).do(expected)
    assert (doc.layers[0].pixels == expected.layers[0].pixels).all()
    h.undo()
    assert doc.size() == (3, 2) and corner(doc) == RED


def test_global_light_survives_dropped_steps():
    """Знахідка 6 аудиту: «база» історії пам'ятає глобальне освітлення."""
    from photonux.core.layer_commands import NewLayerCommand
    from photonux.core.style_commands import GlobalLightCommand
    doc = Document.new("z", 20, 20, "white", 72)
    history = History(doc, "Open", limit=2)
    history.push(GlobalLightCommand(30, 10))
    history.push(NewLayerCommand())
    history.push(NewLayerCommand())        # найстаріший крок (світло) відкинуто
    assert doc.global_angle == 30
    history.jump_to(0)
    history.jump_to(2)
    assert (doc.global_angle, doc.global_altitude) == (30, 10)
