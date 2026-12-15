"""Зразки кольорів і бібліотеки кольорів (без вікон)."""

import pytest

from photonux.core.color_books import color_books
from photonux.core.swatches import Swatch, SwatchList, default_swatches, load_swatches, parse_swatches


def test_default_set():
    swatches = default_swatches()
    assert len(swatches) == 6 + 11 + 60
    assert swatches[0] == Swatch("RGB Red", (255, 0, 0))
    assert swatches[6].rgb == (255, 255, 255) and swatches[16].rgb == (0, 0, 0)
    assert len({s.name for s in swatches}) == len(swatches)


def test_add_rename_remove_reset():
    calls = []
    lst = SwatchList()
    lst.add_listener(lambda: calls.append(1))
    n = len(lst)
    lst.add("Мій", (1, 2, 3))
    assert len(lst) == n + 1 and lst[n] == Swatch("Мій", (1, 2, 3))
    lst.rename(n, "Інший")
    assert lst[n].name == "Інший"
    lst.remove(0)
    assert len(lst) == n
    lst.reset()
    assert len(lst) == n
    lst.reset(append=True)
    assert len(lst) == 2 * n
    assert len(calls) == 5


def test_next_number_counts():
    lst = SwatchList([])
    assert [lst.next_number(), lst.next_number()] == [1, 2]


def test_save_load(tmp_path):
    lst = SwatchList([Swatch("а", (10, 20, 30))])
    path = tmp_path / "s.json"
    lst.save(path)
    assert load_swatches(path) == [Swatch("а", (10, 20, 30))]
    lst.replace_all(load_swatches(path), append=True)
    assert len(lst) == 2


def test_parse_rejects_other_files():
    with pytest.raises(ValueError):
        parse_swatches("{}")
    with pytest.raises(ValueError):
        parse_swatches("not json")


def test_color_books():
    css, web, gray = color_books()
    assert len(css.colors) == 148
    assert len(web.colors) == 216
    assert len(gray.colors) == 101
    i = css.find_prefix("Tom")
    assert css.colors[i].name == "tomato" and css.colors[i].rgb == (255, 99, 71)
    assert css.find_prefix("zzz") is None
    assert gray.colors[gray.nearest((128, 128, 128))].name == "K 50%"


def test_save_failure_keeps_old_file(tmp_path, monkeypatch):
    # IO-L6 аудиту: файл зразків пишеться атомарно, збій не псує старий
    import photonux.io.atomic as atomic
    path = tmp_path / "s.json"
    path.write_text("old", encoding="utf-8")

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(atomic.os, "replace", broken_replace)
    with pytest.raises(OSError):
        SwatchList([Swatch("а", (1, 2, 3))]).save(path)
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["s.json"]
