"""Стилі шару в PSD (етап 11б): читання й запис, як у CS5."""

import numpy as np
import pytest
from psd_tools import PSDImage
from psd_tools.constants import Tag

from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.core.layer_style import EFFECT_KEYS, LayerStyle
from photonux.io import psd as psdio
from photonux.io import psd_styles as ps


def shape_doc(style=None, fill=1.0):
    base = np.full((40, 50, 4), 255, np.uint8)
    doc = Document.from_pixels("a.psd", base)
    doc.layers[0].is_background = True
    pixels = np.zeros((40, 50, 4), np.uint8)
    pixels[10:30, 12:38] = (30, 90, 200, 255)
    layer = Layer("Фігура", pixels)
    layer.style = style
    layer.fill_opacity = fill
    doc.layers.append(layer)
    doc.select_layers([1])
    return doc


def every_effect():
    """Стиль з усіма ефектами Photonux і не стандартними значеннями."""
    style = LayerStyle()
    for key in EFFECT_KEYS:
        e = style.effects[key]
        e.enabled = e.present = True
    p = style.effects
    p["drop_shadow"].params.update(mode="multiply", color=(10, 20, 30), opacity=60, angle=45,
                                   use_global=False, distance=7, spread=10, size=9,
                                   noise=5, anti_alias=True, knockout=False,
                                   contour=[(0, 0), (128, 255), (255, 0)])
    p["inner_shadow"].params.update(mode="normal", color=(200, 0, 0), opacity=40, distance=3,
                                    choke=20, size=4)
    p["outer_glow"].params.update(mode="screen", color=(255, 255, 0), opacity=80,
                                  technique="precise", spread=15, size=6, range=40, jitter=3)
    p["inner_glow"].params.update(mode="color_dodge", color=(0, 255, 0), opacity=50,
                                  source="center", choke=5, size=8, range=60)
    p["bevel"].params.update(style="emboss", technique="chisel_hard", depth=250,
                             direction="down", size=6, soften=2, angle=-30, use_global=False,
                             altitude=45, highlight_mode="overlay",
                             highlight_color=(250, 240, 230), highlight_opacity=60,
                             shadow_mode="color_burn", shadow_color=(5, 6, 7),
                             shadow_opacity=55, contour_enabled=True, contour_range=70,
                             contour=[(0, 0), (128, 64), (255, 255)])
    p["satin"].params.update(mode="multiply", color=(1, 2, 3), opacity=45, angle=30,
                             distance=8, size=10, invert=False)
    p["color_overlay"].params.update(mode="hard_light", color=(9, 99, 199), opacity=70)
    p["stroke"].params.update(size=4, position="center", mode="normal", opacity=90,
                              color=(255, 255, 255))
    style.effects["satin"].enabled = False      # вимкнений ефект лишається в списку
    style.touch()
    return style


def round_trip(doc, tmp_path):
    path = tmp_path / "s.psd"
    psdio.save(doc, path)
    return psdio.load(path), path


def test_every_effect_round_trip(tmp_path):
    style = every_effect()
    again, _ = round_trip(shape_doc(style), tmp_path)
    got = again.layers[1].style
    assert got is not None
    for key in EFFECT_KEYS:
        a, b = style.effects[key], got.effects[key]
        assert (a.present, a.enabled) == (b.present, b.enabled), key
        if a.present:
            assert a.params == b.params, (key, a.params, b.params)
    assert "Layer styles are not shown." not in again.import_notes


def test_written_like_cs5(tmp_path):
    """psd-tools бачить ефекти там, де їх пише CS5: lfx2 і старий lrFX."""
    path = tmp_path / "s.psd"
    psdio.save(shape_doc(every_effect()), path)
    psd = PSDImage.open(path)
    layer = list(psd)[1]
    blocks = layer._record.tagged_blocks
    lfx2 = blocks.get_data(Tag.OBJECT_BASED_EFFECTS_LAYER_INFO)
    assert lfx2.version == 0 and lfx2.data_version == 16
    assert set(lfx2.keys()) >= {b"Scl ", b"masterFXSwitch", b"DrSh", b"IrSh", b"OrGl",
                                b"IrGl", b"ebbl", b"ChFX", b"SoFi", b"GrFl", b"FrFX"}
    assert b"patternFill" in lfx2       # етап 12б
    globals_ = psd._record.layer_and_mask_information.tagged_blocks
    assert globals_.get_data(Tag.PATTERNS1)  # візерунок ефекту — у блоці Patt
    legacy = blocks.get_data(Tag.EFFECTS_LAYER)
    assert legacy is not None and len(legacy) == 7      # cmnS + 6 старих ефектів
    names = [type(e).__name__ for e in layer.effects]
    assert "DropShadow" in names and "Stroke" in names
    assert psd.image_resources.get_data(1037) == 120
    assert psd.image_resources.get_data(1049) == 30


def test_global_light_round_trip(tmp_path):
    doc = shape_doc(every_effect())
    doc.global_angle, doc.global_altitude = 75, 40
    again, _ = round_trip(doc, tmp_path)
    assert (again.global_angle, again.global_altitude) == (75, 40)


def test_fill_opacity_and_blending_options(tmp_path):
    style = LayerStyle()
    style.knockout = "deep"
    style.channels = (True, False, True)
    style.blend_interior = True
    style.blend_clipped = False
    style.transparency_shapes = False
    style.mask_hides = True
    style.blend_if["gray"]["this"] = (10, 40, 200, 230)
    style.blend_if["red"]["under"] = (0, 0, 128, 128)
    style.touch()
    again, path = round_trip(shape_doc(style, fill=0.4), tmp_path)
    layer = again.layers[1]
    assert layer.fill_opacity == pytest.approx(0.4, abs=0.003)
    assert layer.opacity == 1.0                 # «Заливка» вже не множиться на непрозорість
    got = layer.style
    for name in ("knockout", "channels", "blend_interior", "blend_clipped",
                 "transparency_shapes", "mask_hides"):
        assert getattr(got, name) == getattr(style, name), name
    assert got.blend_if["gray"] == style.blend_if["gray"]
    assert got.blend_if["red"] == style.blend_if["red"]
    assert "Fill opacity" not in " ".join(again.import_notes)


def test_hidden_effects_master_switch(tmp_path):
    style = every_effect()
    style.visible = False
    again, _ = round_trip(shape_doc(style), tmp_path)
    assert again.layers[1].style.visible is False


def test_merged_image_has_effects(tmp_path):
    """Злите зображення у файлі (для «Максимальної сумісності») — з ефектами."""
    style = LayerStyle()
    e = style.effects["stroke"]
    e.enabled = e.present = True
    e.params.update(size=3, color=(255, 0, 0), position="outside")
    style.touch()
    _, path = round_trip(shape_doc(style), tmp_path)
    merged = np.asarray(PSDImage.open(path).topil().convert("RGB"))
    assert tuple(merged[8, 20]) == (255, 0, 0)        # обведення над фігурою


def test_group_style_round_trip(tmp_path):
    from photonux.core.groups import new_group
    doc = shape_doc()
    group = new_group("Група", 50, 40)
    group.style = every_effect()
    doc.layers[1].depth = 1
    doc.layers.append(group)
    again, _ = round_trip(doc, tmp_path)
    groups = [l for l in again.layers if l.is_group]
    assert groups and groups[0].style is not None
    assert groups[0].style.effects["stroke"].present


def test_unknown_pattern_effect_kept_raw(tmp_path):
    """Накладання візерунка з PSD (до етапу 12б) — параметри не губляться при збереженні."""
    from psd_tools.psd.descriptor import Bool, Descriptor, Enumerated, UnitFloat
    from psd_tools.terminology import Unit

    raw = Descriptor(classID=b"patternFill")
    raw[b"enab"] = Bool(True)
    raw[b"Md  "] = Enumerated(b"BlnM", b"Nrml")
    raw[b"Opct"] = UnitFloat(unit=Unit.Percent, value=80.0)
    raw[b"Angl"] = UnitFloat(unit=Unit.Angle, value=33.0)
    style = LayerStyle()
    effect = style.effects["pattern_overlay"]
    effect.enabled = effect.present = True
    effect.params["psd_raw"] = ps.descriptor_hex(raw)
    style.touch()
    again, path = round_trip(shape_doc(style), tmp_path)
    got = again.layers[1].style.effects["pattern_overlay"]
    assert got.present and got.enabled
    lfx2 = list(PSDImage.open(path))[1]._record.tagged_blocks.get_data(
        Tag.OBJECT_BASED_EFFECTS_LAYER_INFO)
    assert lfx2[b"patternFill"][b"Angl"].value == 33.0
    assert any("pattern" in n.lower() for n in again.import_notes)


def test_layer_without_style_has_no_effect_blocks(tmp_path):
    path = tmp_path / "p.psd"
    psdio.save(shape_doc(), path)
    blocks = list(PSDImage.open(path))[1]._record.tagged_blocks
    assert blocks.get_data(Tag.OBJECT_BASED_EFFECTS_LAYER_INFO) is None


def test_descriptor_class_names_like_photoshop(tmp_path):
    """Photoshop пише ім'я класу кожного дескриптора як один нульовий символ."""
    path = tmp_path / "names.psd"
    psdio.save(shape_doc(every_effect()), path)
    lfx2 = list(PSDImage.open(path))[1]._record.tagged_blocks.get_data(
        Tag.OBJECT_BASED_EFFECTS_LAYER_INFO)
    stack = [lfx2]
    while stack:
        desc = stack.pop()
        assert desc.name == "\x00", desc.classID
        for value in desc.values():
            items = value if isinstance(value, list) else [value]
            stack.extend(v for v in items if hasattr(v, "classID") and hasattr(v, "items"))
