"""Налаштування (Ctrl+K): значення, межі й сховище — без вікон."""

from photonux.core import preferences as pf
from photonux.core import print_layout as pl
from photonux.core import resize as rs
from photonux.core.tools import ToolBox


class FakeStore:
    """Сховище, як QSettings з INI-файлом: усе повертає рядками."""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):  # noqa: N802 — назва як у QSettings
        self.values[key] = str(value).lower() if isinstance(value, bool) else str(value)


def test_defaults_are_cs5():
    p = pf.load(FakeStore())
    assert p.interpolation == rs.BICUBIC
    assert p.shift_tool_switch is True
    assert p.zoom_with_wheel is False
    assert p.psd_compatibility == pf.PSD_ASK
    assert p.recent_files == 10
    assert p.history_states == 20
    assert p.autosave and p.autosave_minutes == 5
    assert p.print_center and not p.print_fit_media and p.print_printer == ""
    assert p.preview is True


def test_save_and_load_round_trip():
    prefs = pf.Preferences(interpolation=rs.NEAREST, shift_tool_switch=False,
                           zoom_with_wheel=True, psd_compatibility=pf.PSD_NEVER,
                           recent_files=3, autosave=True, autosave_minutes=30,
                           history_states=150, print_printer=pl.PDF_PRINTER,
                           print_units="cm", print_landscape=True, print_center=False,
                           print_fit_media=True, print_bounding_box=True, preview=False)
    store = FakeStore()
    pf.save(prefs, store)
    assert pf.load(store) == prefs


def test_autosave_off_is_zero_minutes():
    # ui/autosave.py читає той самий ключ: 0 — вимкнено
    store = FakeStore()
    pf.save(pf.Preferences(autosave=False, autosave_minutes=15), store)
    assert store.values[pf.KEY_AUTOSAVE_MINUTES] == "0"
    loaded = pf.load(store)
    assert loaded.autosave is False
    assert loaded.autosave_minutes == 5   # поле інтервалу повертається до типового


def test_psd_choice_uses_existing_dialog_keys():
    # Ключі ті самі, що в «Більше не показувати» вікна «Максимальна сумісність»
    store = FakeStore()
    pf.save(pf.Preferences(psd_compatibility=pf.PSD_ALWAYS), store)
    assert store.values["psd/ask_maximize"] == "false"
    assert store.values["psd/maximize"] == "true"
    pf.save(pf.Preferences(psd_compatibility=pf.PSD_NEVER), store)
    assert store.values["psd/maximize"] == "false"
    assert pf.load(store).psd_compatibility == pf.PSD_NEVER
    pf.save(pf.Preferences(psd_compatibility=pf.PSD_ASK), store)
    assert store.values["psd/ask_maximize"] == "true"
    # Вибір «Ask» не стирає останню відповідь у вікні
    assert store.values["psd/maximize"] == "false"


def test_dont_show_again_in_psd_dialog_reads_as_always_or_never():
    store = FakeStore({"psd/ask_maximize": "false", "psd/maximize": "true"})
    assert pf.load(store).psd_compatibility == pf.PSD_ALWAYS


def test_broken_values_fall_back_to_defaults_or_limits():
    store = FakeStore({
        pf.KEY_INTERPOLATION: "magic", pf.KEY_RECENT_FILES: "500",
        pf.KEY_HISTORY_STATES: "0", pf.KEY_AUTOSAVE_MINUTES: "7",
        pf.KEY_PRINT_UNITS: "furlong", pf.KEY_ZOOM_WITH_WHEEL: "maybe",
        pf.KEY_SHIFT_TOOL_SWITCH: "abc",
    })
    p = pf.load(store)
    assert p.interpolation == rs.BICUBIC
    assert p.recent_files == pf.RECENT_RANGE[1]
    assert p.history_states == pf.HISTORY_RANGE[0]
    assert p.autosave_minutes == 5   # найближчий із 5, 10, 15, 30, 60
    assert p.print_units == "mm"
    assert p.zoom_with_wheel is False and p.shift_tool_switch is True


def test_print_settings_from_preferences():
    prefs = pf.Preferences(print_printer=pl.PDF_PRINTER, print_units="in",
                           print_landscape=True, print_center=False, print_fit_media=True,
                           print_bounding_box=True)
    s = prefs.print_settings()
    assert (s.printer, s.units, s.landscape, s.center, s.fit_media, s.bounding_box) == (
        pl.PDF_PRINTER, "in", True, False, True, True)
    assert s.scale == 100.0 and s.copies == 1


def test_shift_tool_switch_off_cycles_with_plain_key():
    box = ToolBox()
    box.handle_key("M")
    assert box.current.id == "rect_marquee"
    box.handle_key("M")
    assert box.current.id == "rect_marquee"       # з Shift-перемиканням — без змін
    box.shift_switch = False
    box.handle_key("M")
    assert box.current.id == "elliptical_marquee"  # як у CS5 без «Shift для перемикання»
    box.handle_key("L")
    assert box.current.id == "lasso"               # інша група — лише вибір групи
