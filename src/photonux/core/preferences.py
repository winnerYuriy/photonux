"""Установки програми: «Редагування → Установки» (Ctrl+K), як у CS5.

Тут лише значення, їхні межі й ключі сховища, без вікон, тож усе
перевіряється тестами. Сховище — будь-який об'єкт із методами
value(key, default) і setValue(key, value) (у програмі це QSettings).

Розділи й параметри (частина CS5, лише те, що Photonux справді застосовує):
- «Основні»: інтерполяція зображення, Shift для перемикання інструментів,
  масштаб коліщатком миші;
- «Обробка файлів»: максимальна сумісність PSD, довжина списку останніх
  файлів, автозбереження інформації для відновлення (з'явилося в CS6);
- «Продуктивність»: кількість станів історії;
- «Друк і перегляд» (у CS5 такого розділу немає): з якими налаштуваннями
  вперше відкривається вікно «Друк» і чи вмикати «Перегляд» у вікнах
  корекцій, фільтрів і стилю шару.
"""

from __future__ import annotations

from dataclasses import dataclass

from photonux.core import print_layout as pl
from photonux.core import resize as rs
from photonux.core.history import DEFAULT_LIMIT

# «Максимальна сумісність файлів PSD»: ніколи / завжди / питати (як у CS5)
PSD_NEVER = "never"
PSD_ALWAYS = "always"
PSD_ASK = "ask"
PSD_CHOICES = (PSD_NEVER, PSD_ALWAYS, PSD_ASK)

# Межі полів, як у CS5
RECENT_RANGE = (0, 30)        # «Список останніх файлів містить»
HISTORY_RANGE = (1, 1000)     # «Стани історії»
# «Автоматично зберігати інформацію для відновлення кожні…» (CS6), хвилини
AUTOSAVE_CHOICES = (5, 10, 15, 30, 60)
INTERPOLATIONS = tuple(key for key, _name in rs.METHODS)
PRINT_UNITS = ("in", "cm", "mm", "pt", "pica")

# Ключі сховища. Ключі автозбереження й PSD уже використовували інші частини
# програми (ui/autosave.py, ui/psd_dialog.py), тому вони лишилися тими самими.
KEY_INTERPOLATION = "general/interpolation"
KEY_SHIFT_TOOL_SWITCH = "general/shift_tool_switch"
KEY_ZOOM_WITH_WHEEL = "general/zoom_with_wheel"
KEY_PSD_ASK = "psd/ask_maximize"
KEY_PSD_MAXIMIZE = "psd/maximize"
KEY_RECENT_FILES = "files/recent_count"
KEY_AUTOSAVE_MINUTES = "files/autosave_minutes"   # 0 — автозбереження вимкнено
KEY_HISTORY_STATES = "performance/history_states"
KEY_PRINT_PRINTER = "print/printer"
KEY_PRINT_UNITS = "print/units"
KEY_PRINT_LANDSCAPE = "print/landscape"
KEY_PRINT_CENTER = "print/center"
KEY_PRINT_FIT_MEDIA = "print/fit_media"
KEY_PRINT_BOUNDING_BOX = "print/bounding_box"
KEY_PREVIEW = "preview/on_open"


@dataclass
class Preferences:
    """Усі установки. Значення за замовчуванням — як у CS5 (або як було в Photonux)."""

    # --- Основні ---
    interpolation: str = rs.BICUBIC          # CS5: «Бікубічна»
    shift_tool_switch: bool = True           # CS5: увімкнено
    zoom_with_wheel: bool = False            # CS5: вимкнено (коліщатко прокручує)
    # --- Обробка файлів ---
    psd_compatibility: str = PSD_ASK         # CS5: «Питати»
    recent_files: int = 10                   # CS5: 10
    autosave: bool = True                    # Photonux і CS6: увімкнено
    autosave_minutes: int = 5                # Photonux: 5 (у CS6 — 10)
    # --- Продуктивність ---
    history_states: int = DEFAULT_LIMIT      # CS5: 20
    # --- Друк і перегляд ---
    print_printer: str = ""                  # "" — типовий принтер системи; PDF_PRINTER — у PDF
    print_units: str = "mm"
    print_landscape: bool = False
    print_center: bool = True                # CS5: «По центру» увімкнено
    print_fit_media: bool = False
    print_bounding_box: bool = False
    preview: bool = True                     # «Перегляд» у вікнах корекцій увімкнено

    def normalized(self) -> Preferences:
        """Копія, де кожне значення в допустимих межах (зіпсоване — типове)."""
        default = Preferences()
        result = Preferences(**vars(self))
        if result.interpolation not in INTERPOLATIONS:
            result.interpolation = default.interpolation
        if result.psd_compatibility not in PSD_CHOICES:
            result.psd_compatibility = default.psd_compatibility
        if result.print_units not in PRINT_UNITS:
            result.print_units = default.print_units
        if result.autosave_minutes not in AUTOSAVE_CHOICES:
            result.autosave_minutes = _nearest(result.autosave_minutes, AUTOSAVE_CHOICES)
        result.recent_files = _clamp(result.recent_files, RECENT_RANGE)
        result.history_states = _clamp(result.history_states, HISTORY_RANGE)
        return result

    def print_settings(self) -> pl.PrintSettings:
        """Налаштування, з якими документ уперше відкриває вікно «Друк»."""
        return pl.PrintSettings(center=self.print_center, fit_media=self.print_fit_media,
                                bounding_box=self.print_bounding_box, units=self.print_units,
                                landscape=self.print_landscape, printer=self.print_printer)


def _clamp(value: int, bounds: tuple[int, int]) -> int:
    low, high = bounds
    return max(low, min(high, int(value)))


def _nearest(value: int, choices: tuple[int, ...]) -> int:
    return min(choices, key=lambda c: abs(c - value))


def _as_bool(value, default: bool) -> bool:
    """Значення з INI-файлу QSettings приходить рядком ("true"/"false")."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.lower() in ("true", "1", "yes"):
            return True
        if value.lower() in ("false", "0", "no"):
            return False
    if isinstance(value, int):
        return bool(value)
    return default


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_str(value, default: str) -> str:
    return value if isinstance(value, str) else default


def load(store) -> Preferences:
    """Прочитати установки зі сховища; відсутні чи зіпсовані значення — типові."""
    d = Preferences()

    def get(key: str):
        return store.value(key, None)

    ask = _as_bool(get(KEY_PSD_ASK), True)
    maximize = _as_bool(get(KEY_PSD_MAXIMIZE), True)
    psd = PSD_ASK if ask else (PSD_ALWAYS if maximize else PSD_NEVER)
    minutes = _as_int(get(KEY_AUTOSAVE_MINUTES), d.autosave_minutes)
    prefs = Preferences(
        interpolation=_as_str(get(KEY_INTERPOLATION), d.interpolation),
        shift_tool_switch=_as_bool(get(KEY_SHIFT_TOOL_SWITCH), d.shift_tool_switch),
        zoom_with_wheel=_as_bool(get(KEY_ZOOM_WITH_WHEEL), d.zoom_with_wheel),
        psd_compatibility=psd,
        recent_files=_as_int(get(KEY_RECENT_FILES), d.recent_files),
        autosave=minutes > 0,
        autosave_minutes=minutes if minutes > 0 else d.autosave_minutes,
        history_states=_as_int(get(KEY_HISTORY_STATES), d.history_states),
        print_printer=_as_str(get(KEY_PRINT_PRINTER), d.print_printer),
        print_units=_as_str(get(KEY_PRINT_UNITS), d.print_units),
        print_landscape=_as_bool(get(KEY_PRINT_LANDSCAPE), d.print_landscape),
        print_center=_as_bool(get(KEY_PRINT_CENTER), d.print_center),
        print_fit_media=_as_bool(get(KEY_PRINT_FIT_MEDIA), d.print_fit_media),
        print_bounding_box=_as_bool(get(KEY_PRINT_BOUNDING_BOX), d.print_bounding_box),
        preview=_as_bool(get(KEY_PREVIEW), d.preview),
    )
    return prefs.normalized()


def save(prefs: Preferences, store) -> None:
    """Записати установки у сховище."""
    p = prefs.normalized()
    store.setValue(KEY_INTERPOLATION, p.interpolation)
    store.setValue(KEY_SHIFT_TOOL_SWITCH, p.shift_tool_switch)
    store.setValue(KEY_ZOOM_WITH_WHEEL, p.zoom_with_wheel)
    # «Питати» показує вікно під час збереження в PSD; «Завжди»/«Ніколи» — це те
    # саме, що «Більше не показувати» у вікні з відповідним вибором
    store.setValue(KEY_PSD_ASK, p.psd_compatibility == PSD_ASK)
    if p.psd_compatibility != PSD_ASK:
        store.setValue(KEY_PSD_MAXIMIZE, p.psd_compatibility == PSD_ALWAYS)
    store.setValue(KEY_RECENT_FILES, p.recent_files)
    store.setValue(KEY_AUTOSAVE_MINUTES, p.autosave_minutes if p.autosave else 0)
    store.setValue(KEY_HISTORY_STATES, p.history_states)
    store.setValue(KEY_PRINT_PRINTER, p.print_printer)
    store.setValue(KEY_PRINT_UNITS, p.print_units)
    store.setValue(KEY_PRINT_LANDSCAPE, p.print_landscape)
    store.setValue(KEY_PRINT_CENTER, p.print_center)
    store.setValue(KEY_PRINT_FIT_MEDIA, p.print_fit_media)
    store.setValue(KEY_PRINT_BOUNDING_BOX, p.print_bounding_box)
    store.setValue(KEY_PREVIEW, p.preview)
