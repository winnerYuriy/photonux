"""Розрахунки розміщення зображення на аркуші для «Файл → Друк…» (без вікон)."""

import numpy as np
import pytest

from photonux.core import print_layout as pl
from photonux.core.document import Background, Document
from photonux.core.selection import Selection

# Друкована область A4 без полів, дюйми
A4 = (8.27, 11.69)


def test_physical_size_from_resolution():
    # 3000×2000 пікс. при 300 пікс./дюйм — 10×6,67 дюйма (25,4×16,9 см)
    w, h = pl.print_size(3000, 2000, 300, 100)
    assert w == pytest.approx(10.0)
    assert h == pytest.approx(2000 / 300)
    assert w * 2.54 == pytest.approx(25.4)


def test_scale_changes_size_and_print_resolution():
    w, h = pl.print_size(3000, 2000, 300, 50)
    assert w == pytest.approx(5.0)
    # Як у CS5: зменшення вдвічі подвоює роздільну здатність друку
    assert pl.print_resolution(300, 50) == pytest.approx(600)
    assert pl.print_resolution(72, 100) == pytest.approx(72)


def test_scale_from_width_and_height():
    # Ширина 5 дюймів для зображення 10 дюймів — масштаб 50 %
    assert pl.scale_for_width(3000, 300, 5.0) == pytest.approx(50)
    assert pl.scale_for_height(2000, 300, 2000 / 300 * 2) == pytest.approx(200)


def test_fit_media_portrait_and_landscape():
    # Широке фото на книжковому аркуші впирається в ширину
    s = pl.fit_scale(3000, 2000, 300, *A4)
    w, h = pl.print_size(3000, 2000, 300, s)
    assert w == pytest.approx(8.27)
    assert h < 11.69
    # Висока смуга на альбомному аркуші впирається у висоту
    s = pl.fit_scale(1000, 2000, 300, A4[1], A4[0])
    w, h = pl.print_size(1000, 2000, 300, s)
    assert h == pytest.approx(8.27)
    assert w < 11.69


def test_center_position():
    s = pl.PrintSettings()
    p = pl.layout(s, 3000, 2000, 300, *A4)
    assert p.left == pytest.approx((8.27 - 10) / 2)
    assert p.top == pytest.approx((11.69 - 2000 / 300) / 2)
    # 10 дюймів не вміщаються на 8,27 — буде обрізано (у CS5 — попередження)
    assert p.fits is False


def test_manual_position_and_fits():
    s = pl.PrintSettings(center=False, left=0.5, top=1.0, scale=50)
    p = pl.layout(s, 3000, 2000, 300, *A4)
    assert (p.left, p.top) == (0.5, 1.0)
    assert p.width == pytest.approx(5.0)
    assert p.fits is True
    # Зсув за край аркуша — не вміщається
    s.left = 4.0
    assert pl.layout(s, 3000, 2000, 300, *A4).fits is False


def test_fit_media_overrides_scale_and_centers():
    s = pl.PrintSettings(fit_media=True, center=False, left=3, top=3, scale=10)
    p = pl.layout(s, 3000, 2000, 300, *A4)
    assert p.width == pytest.approx(8.27)
    assert p.left == pytest.approx(0)
    assert p.fits is True
    assert p.scale == pytest.approx(pl.fit_scale(3000, 2000, 300, *A4))


def test_units_conversion():
    assert pl.to_unit(1.0, "cm") == pytest.approx(2.54)
    assert pl.to_unit(1.0, "mm") == pytest.approx(25.4)
    assert pl.to_unit(1.0, "pt") == pytest.approx(72)
    assert pl.to_unit(1.0, "pica") == pytest.approx(6)
    assert pl.from_unit(2.54, "cm") == pytest.approx(1.0)
    assert pl.from_unit(1.0, "in") == 1.0


def test_source_rect_whole_image_or_selection():
    doc = Document.new("A", 40, 30, Background.WHITE)
    assert pl.source_rect(doc, selected_area=False) == (0, 0, 40, 30)
    # Без виділення «Друкувати вибрану область» друкує все
    assert pl.source_rect(doc, selected_area=True) == (0, 0, 40, 30)
    doc.selection = Selection.rect(5, 6, 10, 8, 40, 30)
    assert pl.source_rect(doc, selected_area=True) == (5, 6, 10, 8)
    assert pl.source_rect(doc, selected_area=False) == (0, 0, 40, 30)


def test_print_pixels_flattened_on_white():
    # Прозорі місця друкуються білим, як у CS5
    doc = Document.new("A", 4, 3, Background.TRANSPARENT)
    doc.layers[0].pixels[0, 0] = (255, 0, 0, 255)
    doc.layers[0].pixels[0, 1] = (0, 0, 0, 128)
    rgb = pl.print_pixels(doc, (0, 0, 4, 3))
    assert rgb.shape == (3, 4, 3) and rgb.dtype == np.uint8
    assert tuple(rgb[0, 0]) == (255, 0, 0)
    assert tuple(rgb[2, 3]) == (255, 255, 255)
    assert 120 <= rgb[0, 1, 0] <= 135
    part = pl.print_pixels(doc, (0, 0, 2, 1))
    assert part.shape == (1, 2, 3)
