"""Напрямні, сітка й прив'язка без інтерфейсу (core/guides.py), їх збереження й історія."""

import pytest

from photonux.core import guides as gd
from photonux.core import preferences as pf
from photonux.core.document import Document
from photonux.core.history import History
from photonux.io import pnx, psd


def doc_with(*guides, width=100, height=80, resolution=72.0):
    doc = Document.new("t", width, height, resolution=resolution)
    doc.guides = list(guides)
    return doc


# --- одиниці й лінійка ---------------------------------------------------------------


def test_units_convert_by_resolution_and_document_size():
    assert gd.unit_pixels("px", 300, 100) == 1
    assert gd.unit_pixels("in", 300, 100) == 300
    assert gd.unit_pixels("cm", 254, 100) == pytest.approx(100)
    assert gd.unit_pixels("mm", 254, 100) == pytest.approx(10)
    assert gd.unit_pixels("pt", 72, 100) == pytest.approx(1)
    assert gd.unit_pixels("pica", 72, 100) == pytest.approx(12)
    # Відсотки — від ширини чи висоти документа
    assert gd.unit_pixels("percent", 72, 400) == 4
    assert gd.to_pixels(2.5, "cm", 254, 0) == pytest.approx(250)
    assert gd.from_pixels(250, "cm", 254, 0) == pytest.approx(2.5)


def test_ruler_steps_keep_labels_apart():
    # 100% у пікселях: підписи не густіше 60 екранних пікселів
    step, parts = gd.ruler_steps(1, 1.0)
    assert step == 100 and parts == 10
    # Збільшено в 10 разів — підписи частіші
    step, _parts = gd.ruler_steps(1, 10.0)
    assert step == 10
    # Сантиметри при 72 пікс./дюйм: ~28 пікс. на см, отже крок 2,5 або 5
    step, _parts = gd.ruler_steps(72 / 2.54, 1.0)
    assert step * 72 / 2.54 >= 60
    # Дрібні поділки не густіше 4 екранних пікселів
    step, parts = gd.ruler_steps(1, 0.05)
    assert step * 0.05 / parts >= 4


# --- сітка, прив'язка, пошук ---------------------------------------------------------


def test_grid_lines_and_neighbours():
    assert gd.grid_lines(10, 2.5) == [0, 2.5, 5, 7.5, 10]
    assert gd.grid_lines(10, 0) == []
    assert gd.grid_neighbours(7, 5) == [5, 10]


def test_snap_picks_the_nearest_within_tolerance():
    assert gd.snap(12, [0, 10, 15], 3) == 10
    assert gd.snap(13, [0, 10, 15], 3) == 15
    assert gd.snap(50, [0, 10], 3) is None


def test_guide_at_and_inside():
    doc = doc_with(gd.Guide(gd.HORIZONTAL, 20), gd.Guide(gd.VERTICAL, 30))
    assert gd.guide_at(doc, 5, 21, 2) == 0
    assert gd.guide_at(doc, 31, 70, 2) == 1
    assert gd.guide_at(doc, 50, 50, 2) is None
    assert gd.inside(doc, gd.Guide(gd.HORIZONTAL, 80))
    assert not gd.inside(doc, gd.Guide(gd.HORIZONTAL, 81))
    assert not gd.inside(doc, gd.Guide(gd.VERTICAL, -1))


# --- кроки історії -------------------------------------------------------------------


def test_guide_commands_undo_and_redo():
    doc = doc_with()
    history = History(doc, "Open")
    history.push(gd.add_guide(doc, gd.Guide(gd.VERTICAL, 10)))
    history.push(gd.move_guide(doc, 0, 40))
    assert doc.guides == [gd.Guide(gd.VERTICAL, 40)]
    assert history.steps[-1].name == gd.GuidesCommand.MOVE
    history.undo()
    assert doc.guides == [gd.Guide(gd.VERTICAL, 10)]
    history.redo()
    history.push(gd.clear_guides(doc))
    assert doc.guides == []
    history.undo()
    assert doc.guides == [gd.Guide(gd.VERTICAL, 40)]


def test_moving_a_guide_off_the_document_deletes_it():
    doc = doc_with(gd.Guide(gd.HORIZONTAL, 10), gd.Guide(gd.VERTICAL, 10))
    command = gd.move_guide(doc, 0, -1)
    command.do(doc)
    assert command.name == gd.GuidesCommand.DELETE
    assert doc.guides == [gd.Guide(gd.VERTICAL, 10)]


def test_history_keeps_guides_when_old_steps_are_dropped():
    doc = doc_with()
    history = History(doc, "Open", limit=2)
    for pos in (10, 20, 30, 40):
        history.push(gd.add_guide(doc, gd.Guide(gd.VERTICAL, pos)))
    # Найстаріші кроки злито в «базу»: на початку історії — знімок без напрямних,
    # а перший крок уперед повертає й напрямні з відкинутих кроків
    while history.position > 0:
        history.undo()
    assert doc.guides == []
    history.redo()
    assert [g.position for g in doc.guides] == [10, 20, 30]
    history.redo()
    assert len(doc.guides) == 4


# --- збереження ----------------------------------------------------------------------


GUIDES = [gd.Guide(gd.HORIZONTAL, 10.5), gd.Guide(gd.VERTICAL, 33.0)]


def test_pnx_keeps_guides(tmp_path):
    path = tmp_path / "a.pnx"
    pnx.save(doc_with(*GUIDES), path)
    assert pnx.load(path).guides == GUIDES


def test_psd_keeps_guides(tmp_path):
    path = tmp_path / "a.psd"
    psd.save(doc_with(*GUIDES), path)
    assert psd.load(path).guides == GUIDES


def test_psd_guides_resource_round_trip():
    data = psd.guides_resource(GUIDES)
    assert psd.read_guides(data) == GUIDES


def test_bad_guides_in_pnx_are_reported(tmp_path):
    with pytest.raises(pnx.FormatError):
        pnx._read_guides([["x", 5]])


# --- налаштування --------------------------------------------------------------------


def test_new_preferences_have_cs5_defaults_and_are_validated():
    p = pf.Preferences()
    assert p.ruler_units == "cm" and p.grid_units == "cm"
    assert p.grid_every == 2.5 and p.grid_subdivisions == 4
    assert p.guide_style == "lines" and p.grid_style == "lines"
    bad = pf.Preferences(ruler_units="furlong", guide_color="nope", grid_style="wavy",
                         grid_every=-3, grid_subdivisions=1000).normalized()
    assert bad.ruler_units == p.ruler_units
    assert bad.guide_color == p.guide_color
    assert bad.grid_style == p.grid_style
    assert pf.GRID_EVERY_RANGE[0] <= bad.grid_every
    assert bad.grid_subdivisions == pf.GRID_SUBDIVISIONS_RANGE[1]
    assert pf.preset_of(pf.COLOR_PRESETS["cyan"]) == "cyan"
    assert pf.preset_of("#123456") is None
