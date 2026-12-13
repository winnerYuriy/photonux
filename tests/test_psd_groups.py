"""Етап 10б: групи, обтравлювальні маски й колір шару в PSD."""

import numpy as np
import pytest
from psd_tools import PSDImage
from psd_tools.api.layers import Group
from psd_tools.constants import BlendMode, SectionDivider, Tag

from photonux.core import groups as gr
from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.io import open_file, save_file
from photonux.io import psd as psdio

from test_psd import add, rgba, save as save_tools


def solid(color, box=None, size=(16, 12)):
    w, h = size
    pixels = np.zeros((h, w, 4), np.uint8)
    x0, y0, x1, y1 = box or (0, 0, w, h)
    pixels[y0:y1, x0:x1] = color
    return pixels


def doc_with_groups():
    """Фон, група «Небо» (80 %, «Пропускати», згорнута, червона) з шаром і вкладеною
    групою «Хмари» («Множення», з маскою), обтравлений шар і верхній шар."""
    doc = Document.new("g", 16, 12)
    inner_layer = Layer("Хмара", solid((200, 200, 255, 255), (2, 2, 10, 8)), depth=2)
    inner = gr.new_group("Хмари", 16, 12, "multiply", depth=1)
    inner.mask = np.full((12, 16), 255, np.uint8)
    inner.mask[:, 8:] = 0
    sky = Layer("Небо фото", solid((40, 90, 200, 255), (0, 0, 16, 6)), depth=1, color="blue")
    group = gr.new_group("Небо", 16, 12, depth=0, opacity=0.8)
    group.expanded, group.color = False, "red"
    base = Layer("Основа", solid((10, 200, 10, 255), (4, 4, 12, 10)))
    clipped = Layer("Тінь", solid((0, 0, 0, 255)), opacity=0.5, clipped=True)
    top = Layer("Верх", solid((255, 0, 0, 255), (0, 10, 4, 12)), visible=False)
    doc.layers += [sky, inner_layer, inner, group, base, clipped, top]
    # Порядок: Фон, Небо фото, Хмара, Хмари, Небо, Основа, Тінь, Верх
    doc.layers = [doc.layers[0], inner_layer, inner, sky, group, base, clipped, top]
    assert gr.is_valid(doc.layers)
    doc.active = 2
    return doc


def test_records_order_puts_dividers_below_contents():
    doc = doc_with_groups()
    order = psdio.records_order(doc.layers)
    assert order == [("layer", 0), ("divider", 4), ("divider", 2), ("layer", 1),
                     ("layer", 2), ("layer", 3), ("layer", 4), ("layer", 5), ("layer", 6),
                     ("layer", 7)]


def test_written_like_cs5(tmp_path):
    """Записи груп як у файлі з CS5: «кінець групи» з lsct=3, група з lsct=1/2 і
    режимом у lsct, у записі — «norm», прапорці 0x18, чотири порожні канали."""
    path = tmp_path / "g.psd"
    save_file(doc_with_groups(), path)
    psd = PSDImage.open(path)
    records = psd._record.layer_and_mask_information.layer_info.layer_records
    assert len(records) == 10
    divider = records[1]
    assert divider.name == psdio.DIVIDER_NAME
    assert divider.tagged_blocks.get_data(Tag.SECTION_DIVIDER_SETTING).kind \
        == SectionDivider.BOUNDING_SECTION_DIVIDER
    sky = records[6]
    setting = sky.tagged_blocks.get_data(Tag.SECTION_DIVIDER_SETTING)
    assert setting.kind == SectionDivider.CLOSED_FOLDER
    assert setting.blend_mode == BlendMode.PASS_THROUGH
    assert sky.blend_mode == BlendMode.NORMAL
    for record in (divider, sky):
        assert [c.id for c in record.channel_info][:4] == [-1, 0, 1, 2]
        assert all(c.length == 2 for c in record.channel_info[:4])
        assert (record.top, record.left, record.bottom, record.right) == (0, 0, 0, 0)
    assert int(sky.tagged_blocks.get_data(Tag.SHEET_COLOR_SETTING)) == 1
    clouds = records[4]
    setting = clouds.tagged_blocks.get_data(Tag.SECTION_DIVIDER_SETTING)
    assert setting.kind == SectionDivider.OPEN_FOLDER
    assert setting.blend_mode == BlendMode.MULTIPLY and clouds.blend_mode == BlendMode.MULTIPLY
    assert records[8].clipping == 1 and records[7].clipping == 0


def test_psd_tools_sees_tree(tmp_path):
    path = tmp_path / "g.psd"
    save_file(doc_with_groups(), path)
    psd = PSDImage.open(path)
    assert [layer.name for layer in psd] == ["Фон", "Небо", "Основа", "Тінь", "Верх"]
    sky = psd[1]
    assert sky.is_group() and sky.opacity == 204
    assert [layer.name for layer in sky] == ["Хмари", "Небо фото"]
    assert [layer.name for layer in sky[0]] == ["Хмара"]
    assert sky[0].has_mask()
    assert psd[3].clipping and psd[2].clip_layers[0].name == "Тінь"


def test_round_trip_keeps_structure(tmp_path):
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    back = open_file(path)
    assert back.import_notes == []
    fields = ("name", "is_group", "depth", "clipped", "color", "visible", "blend_mode")
    for a, b in zip(doc.layers, back.layers, strict=True):
        assert [getattr(a, f) for f in fields] == [getattr(b, f) for f in fields]
        assert b.opacity == pytest.approx(a.opacity, abs=1 / 255)
    assert back.layers[4].expanded is False and back.layers[2].expanded is True
    assert back.layers[2].mask is not None and (back.layers[2].mask == doc.layers[2].mask).all()
    assert back.layers[0].is_background
    assert back.active == 2
    # Зведення збігається з тим, що бачить Photonux
    diff = np.abs(back.composite().astype(int) - doc.composite().astype(int))
    assert diff.max() <= 1


def test_merged_image_matches_composite(tmp_path):
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    merged = np.asarray(PSDImage.open(path).topil().convert("RGB")).astype(int)
    assert np.abs(merged - doc.composite()[..., :3].astype(int)).max() <= 1


def test_multi_selection_round_trip(tmp_path):
    doc = doc_with_groups()
    doc.select_layers([5, 7], active=5)
    path = tmp_path / "g.psd"
    save_file(doc, path)
    back = open_file(path)
    assert back.active == 5
    assert [back.layers.index(layer) for layer in back.picked] == [5, 7]


def test_group_lock_and_hidden(tmp_path):
    doc = doc_with_groups()
    doc.layers[4].visible = False
    doc.layers[4].lock_all = True
    path = tmp_path / "g.psd"
    save_file(doc, path)
    back = open_file(path)
    assert not back.layers[4].visible and back.layers[4].lock_all


def test_empty_group(tmp_path):
    doc = Document.new("e", 8, 8)
    doc.layers.append(gr.new_group("Порожня", 8, 8))
    doc.active = 1
    path = tmp_path / "e.psd"
    save_file(doc, path)
    assert [layer.name for layer in PSDImage.open(path)] == ["Фон", "Порожня"]
    back = open_file(path)
    assert back.layers[1].is_group and back.layers[1].name == "Порожня"


def test_open_group_made_by_psd_tools(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (9, 9, 9, 255)), "Низ")
    group = Group.new(psd, "g")
    group.name = "Група"
    add(psd, rgba(2, 2, (0, 255, 0, 255)), "У групі", parent=group)
    group.opacity = 100
    group.visible = False
    add(psd, rgba(2, 2, (255, 0, 0, 255)), "Верх")
    doc = open_file(save_tools(psd, tmp_path))
    assert [layer.name for layer in doc.layers] == ["Низ", "У групі", "Група", "Верх"]
    assert [layer.depth for layer in doc.layers] == [0, 1, 0, 0]
    assert doc.layers[2].is_group and not doc.layers[2].visible
    assert doc.layers[2].opacity == pytest.approx(100 / 255)
    assert doc.layers[1].visible                    # видимість шару — своя, група — окремо
    assert doc.import_notes == []


def test_clipping_to_group_is_reported(tmp_path):
    """Основа-група: CS5 так уміє, Photonux поки ні — прапорець лишаємо, повідомляємо."""
    doc = Document.new("c", 8, 8)
    group = gr.new_group("Група", 8, 8)
    inside = Layer("У групі", solid((0, 255, 0, 255), size=(8, 8)), depth=1)
    over = Layer("Над", solid((255, 0, 0, 255), size=(8, 8)), clipped=True)
    doc.layers += [inside, group, over]
    path = tmp_path / "c.psd"
    save_file(doc, path)
    back = open_file(path)
    assert back.layers[3].clipped
    assert psdio.NOTE_CLIPPING in back.import_notes
