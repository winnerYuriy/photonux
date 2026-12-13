"""Набір палітри «Стилі»: власні стилі, збереження між сеансами."""

from photonux.core.layer_style import LayerStyle
from photonux.core.style_library import StyleLibrary


def test_default_set_round_trips_json():
    library = StyleLibrary()
    assert len(library.styles) == 12
    again = StyleLibrary.from_json(library.to_json())
    assert [p.name for p in again.styles] == [p.name for p in library.styles]
    assert [p.style for p in again.styles] == [p.style for p in library.styles]


def test_add_rename_remove_reset_notify():
    library = StyleLibrary()
    calls = []
    library.add_listener(lambda: calls.append(1))
    style = LayerStyle()
    style.effects["stroke"].enabled = style.effects["stroke"].present = True
    library.add("Мій", style, {"opacity": 0.5, "blend_mode": "normal", "fill_opacity": 1.0})
    assert library.styles[-1].name == "Мій" and library.styles[-1].style == style
    library.rename(len(library.styles) - 1, "Мій 2")
    assert library.styles[-1].name == "Мій 2"
    library.remove(len(library.styles) - 1)
    assert len(library.styles) == 12
    library.remove(0)
    library.reset()
    assert len(library.styles) == 12
    assert len(calls) == 5
