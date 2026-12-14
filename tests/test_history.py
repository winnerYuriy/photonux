"""Тести історії: скасування, повтор, ліміт, перемикач Ctrl+Z, пам'ять."""

import os

import numpy as np
import pytest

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


# --- Знахідка 2 аудиту: економний знімок «Історії» ---

def _rss() -> int:
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * 4096


def _big_doc_with_small_layers(size=4000, count=10):
    doc = Document.new("big", size, size, Background.TRANSPARENT)
    for i in range(count):
        doc.add_layer(f"L{i}", np.zeros((size, size, 4), np.uint8))
        doc.layers[-1].pixels[100 + i:140 + i, 200:260] = (255, 0, 0, 255)
    return doc


def test_sparse_copy_is_exact():
    from photonux.core.layer import sparse_copy
    rng = np.random.default_rng(1)
    pixels = np.zeros((50, 70, 4), np.uint8)
    pixels[10:20, 30:45] = rng.integers(0, 255, (10, 15, 4))
    pixels[5, 3] = (7, 8, 9, 0)          # колір під нульовою прозорістю теж зберігаємо
    for source in (pixels, np.zeros_like(pixels), np.full_like(pixels, 9),
                   pixels[::2, ::2]):    # і несуцільний масив
        copy = sparse_copy(source)
        assert copy.shape == source.shape and copy.dtype == source.dtype
        assert np.array_equal(copy, source)
        assert copy.flags.writeable and not np.shares_memory(copy, source)


@pytest.mark.skipif(not os.path.exists("/proc/self/statm"), reason="лише Linux")
def test_snapshot_of_small_layers_takes_little_memory():
    doc = _big_doc_with_small_layers()        # 10 шарів по 64 МБ на полотні 4000×4000
    before = _rss()
    history = History(doc, "Open")
    grown = _rss() - before
    assert grown < 64 * 2**20, f"знімок забрав {grown // 2**20} МБ"
    assert history is not None


def test_snapshot_restores_small_layers_exactly():
    doc = _big_doc_with_small_layers(size=300, count=3)
    expected = [layer.pixels.copy() for layer in doc.layers]
    history = History(doc, "Open")
    history.push(FlipCommand(True))
    history.jump_to(0)
    assert all(np.array_equal(layer.pixels, want)
               for layer, want in zip(doc.layers, expected, strict=True))
    doc.layers[1].pixels[0, 0] = (1, 2, 3, 4)  # шар після повернення — звичайний, його можна змінювати
    history.jump_to(1)
    history.jump_to(0)
    assert np.array_equal(doc.layers[1].pixels, expected[1])


# --- HIST-H3 і HIST-M2 повного аудиту: бюджет пам'яті й швидке відкидання кроків ---

def _layered_doc(size=64, count=5):
    doc = Document.new("m", size, size, Background.WHITE)
    for i in range(count - 1):
        doc.add_layer(f"L{i}", np.zeros((size, size, 4), np.uint8))
    return doc


def _filter(doc, layer, value):
    """Як фільтр на весь шар: повні «до» і «після»."""
    before = doc.layers[layer].pixels.copy()
    after = np.full_like(before, value)
    return PatchCommand("Filter", layer, 0, 0, before, after)


def test_history_keeps_within_memory_budget():
    """T-30: після багатьох фільтрів кроки історії не займають більше бюджету."""
    doc = _layered_doc()
    one = 2 * doc.layers[0].pixels.nbytes          # «до» і «після» одного фільтра
    history = History(doc, "Open", memory_limit=5 * one)
    for i in range(25):
        history.push(_filter(doc, i % 5, i + 1))
    assert history.steps_memory_bytes() <= 5 * one
    assert len(history.steps) == 5
    assert history.memory_limit == 5 * one


def test_memory_budget_keeps_last_step_even_if_bigger():
    doc = _layered_doc()
    history = History(doc, "Open", memory_limit=10)
    history.push(_filter(doc, 0, 7))
    history.push(_filter(doc, 1, 8))
    assert len(history.steps) == 1
    history.undo()
    assert (doc.layers[1].pixels == 0).all()


def test_states_stay_exact_after_budget_drops_steps():
    """Відкинуті кроки переходять у «базу»: усі рядки історії дають правильний стан."""
    doc = _layered_doc()
    reference = []
    one = 2 * doc.layers[0].pixels.nbytes
    history = History(doc, "Open", memory_limit=3 * one)
    for i in range(10):
        history.push(_filter(doc, i % 5, 10 * (i + 1)))
        reference.append([layer.pixels.copy() for layer in doc.layers])
    assert len(history.steps) == 3
    for position in (3, 1, 2, 0, 3):
        history.jump_to(position)
        if position == 0:
            assert all((layer.pixels[..., :3] == 255).all() if n == 0 else (layer.pixels == 0).all()
                       for n, layer in enumerate(doc.layers))
        else:
            expected = reference[10 - 3 + position - 1]
            assert all((a.pixels == b).all() for a, b in zip(doc.layers, expected, strict=True))


def test_default_memory_limit_is_reasonable():
    from photonux.core.history import default_memory_limit
    limit = default_memory_limit()
    assert 256 * 2**20 <= limit <= 4 * 2**30


def test_dropping_oldest_step_copies_only_what_changes(monkeypatch):
    """T-31: після межі кроків push не копіює всі шари документа щоразу."""
    from photonux.core import layer as layer_module
    doc = _layered_doc(count=5)
    history = History(doc, "Open", limit=3, memory_limit=2**40)
    for i in range(5):                       # межу вже перейдено, база створена
        history.push(_filter(doc, 0, i + 1))
    copies = []
    original = layer_module.Layer.copy
    monkeypatch.setattr(layer_module.Layer, "copy",
                        lambda self, *a, **k: copies.append(self) or original(self, *a, **k))
    for i in range(5):
        history.push(_filter(doc, 0, 50 + i))
    assert copies == []
    history.jump_to(0)
    assert (doc.layers[0].pixels[..., :3] == 255).all()


def test_dropped_steps_do_not_share_layers_with_document():
    """База історії тримає власні копії: зміна шару документа не зачіпає її."""
    from photonux.core.layer_commands import NewLayerCommand
    doc = _layered_doc(count=1)
    history = History(doc, "Open", limit=2, memory_limit=2**40)
    history.push(NewLayerCommand())
    history.push(_filter(doc, 1, 9))
    history.push(_filter(doc, 1, 77))        # NewLayer відкинуто в базу
    history.push(_filter(doc, 0, 5))         # фільтр 9 теж у базі
    base_layers = history._base[0]
    assert not {id(layer) for layer in base_layers} & {id(layer) for layer in doc.layers}
    doc.layers[1].pixels[:] = 123            # зміна документа поза історією
    history.jump_to(0)
    history.jump_to(1)
    assert (doc.layers[1].pixels == 77).all()


@pytest.mark.slow
def test_push_after_limit_is_not_much_slower_on_4k():
    """T-31 як бенчмарк: 4K × 5 шарів, push після межі не повільніший у 3 рази."""
    import time
    doc = _layered_doc(size=4096, count=5)
    history = History(doc, "Open", memory_limit=2**40)

    def timed(value):
        command = PatchCommand("Brush", 1, 0, 0, np.zeros((64, 64, 4), np.uint8),
                               np.full((64, 64, 4), value, np.uint8))
        start = time.perf_counter()
        history.push(command)
        return time.perf_counter() - start

    before = sorted(timed(i) for i in range(1, 20))[9]
    after = sorted(timed(i) for i in range(20, 40))[10]
    assert after <= 3 * before + 0.005
