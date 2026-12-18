"""Параметри інструментів малювання (те, що на панелі параметрів).

Тут немає інтерфейсу — лише значення та правила зміни клавішами,
як у CS5: [ і ] — розмір пензля, Shift+[ і Shift+] — жорсткість,
цифри — непрозорість інструмента.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from photonux.core.brush import MAX_SIZE, BrushSettings
from photonux.core.clone import SAMPLE_CURRENT, CloneSources
from photonux.core.fill import FillSettings
from photonux.core.gradient_tool import GradientToolSettings
from photonux.core.heal import PATCH_SOURCE, PROXIMITY
from photonux.core.retouch import TOOLS as RETOUCH_TOOLS
from photonux.core.retouch import RetouchOptions
from photonux.core.select_color import WandSettings
from photonux.core.text import ANTIALIAS_SHARP, CharStyle, ParagraphStyle

# Кроки зміни розміру клавішами [ ] (до якого розміру — який крок)
SIZE_STEPS = [(10, 1), (100, 10), (200, 25), (300, 50), (MAX_SIZE, 100)]

BRUSH_TOOLS = ("brush", "pencil", "clone_stamp", "pattern_stamp", "eraser", "spot_healing",
               "healing_brush") + RETOUCH_TOOLS


def next_size(size: int, bigger: bool) -> int:
    """Наступний розмір пензля після натискання ] (bigger) або [."""
    if bigger:
        for limit, step in SIZE_STEPS:
            if size < limit:
                return min(MAX_SIZE, (size // step + 1) * step)
        return MAX_SIZE
    for limit, step in SIZE_STEPS:
        if size <= limit:
            return max(1, (size - 1) // step * step)
    return max(1, size - 100)


@dataclass
class ToolSettings:
    brush: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    pencil: BrushSettings = field(default_factory=lambda: BrushSettings(size=1, pencil=True))
    pencil_auto_erase: bool = False
    eraser: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    eraser_mode: str = "brush"          # "brush", "pencil" або "block"
    # Штамп: пензель, «Вирівн.», «Зразок», джерела й накладання палітри «Джерело клонування»
    clone_stamp: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    clone_aligned: bool = True
    clone_sample: str = SAMPLE_CURRENT
    clone_sources: CloneSources = field(default_factory=CloneSources, compare=False)
    clone_overlay: bool = True          # «Показати накладання»
    clone_overlay_opacity: float = 1.0
    clone_overlay_clipped: bool = True  # «Обрізано» — лише всередині пензля
    clone_overlay_auto_hide: bool = False
    clone_overlay_invert: bool = False
    clone_overlay_mode: str = "normal"  # "normal", "darken", "lighten", "difference"
    # «Візерунковий штамп» (етап 12б): пензель, візерунок, «Вирівн.», «Імпресіоніст»
    pattern_stamp: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    pattern_stamp_pattern: object = None    # core.pattern.Pattern; None — перший з набору
    pattern_stamp_aligned: bool = True
    pattern_stamp_impressionist: bool = False
    # Візерунок як джерело відновлювального пензля й «Латки»
    healing_source: str = "sampled"      # "sampled" — «Зразок», "pattern" — «Візерунок»
    healing_pattern: object = None
    patch_pattern: object = None
    # Група J (етап 9а), значення за замовчуванням — як у CS5
    spot_healing: BrushSettings = field(default_factory=lambda: BrushSettings(size=19))
    spot_type: str = PROXIMITY          # «Відповідність наближення»
    spot_sample_all: bool = False       # «Зразок з усіх шарів»
    healing_brush: BrushSettings = field(default_factory=lambda: BrushSettings(size=19))
    healing_aligned: bool = False
    healing_sample: str = SAMPLE_CURRENT
    patch_mode: str = PATCH_SOURCE      # «Джерело» / «Призначення»
    patch_transparent: bool = False
    red_eye_pupil: int = 50             # «Розмір зіниці», %
    red_eye_darken: int = 50            # «Ступінь затемнення», %
    # Групи розмиття й O (етап 13а): пензель і параметри кожного інструмента окремо,
    # як у CS5. Губка бере силу з «Натиску» пензля (50 %).
    blur: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    sharpen: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    smudge: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    dodge: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    burn: BrushSettings = field(default_factory=lambda: BrushSettings(size=13))
    sponge: BrushSettings = field(default_factory=lambda: BrushSettings(size=13, flow=0.5))
    blur_options: RetouchOptions = field(default_factory=RetouchOptions)
    sharpen_options: RetouchOptions = field(default_factory=RetouchOptions)
    smudge_options: RetouchOptions = field(default_factory=RetouchOptions)
    dodge_options: RetouchOptions = field(default_factory=RetouchOptions)
    burn_options: RetouchOptions = field(default_factory=RetouchOptions)
    sponge_options: RetouchOptions = field(default_factory=RetouchOptions)
    fill: FillSettings = field(default_factory=FillSettings)
    # «Градієнт» (етап 12а): градієнт, тип, режим, непрозорість, прапорці
    gradient: GradientToolSettings = field(default_factory=GradientToolSettings)
    # Чарівна паличка (етап 13б); її допуск беруть і «Розширити», «Подібні відтінки»
    wand: WandSettings = field(default_factory=WandSettings)
    sample_size: str = "point"
    sample_all_layers: bool = True
    # Виділення: спосіб поєднання ("new", "add", "subtract", "intersect"),
    # розтушовка (пікселі), згладжування, стиль прямокутника/овалу
    selection_op: str = "new"
    feather: float = 0.0
    anti_alias: bool = True
    marquee_style: str = "normal"   # "normal", "fixed_ratio", "fixed_size"
    style_width: float = 1.0
    style_height: float = 1.0
    auto_select_layer: bool = False  # «Автовибір шару» інструмента «Переміщення»
    auto_select_target: str = "layer"  # що вибирати: "layer" — шар, "group" — групу
    # «Рамка»: ширина й висота (0 — не задано), роздільна здатність, «екран» поза рамкою
    crop_width: int = 0
    crop_height: int = 0
    crop_resolution: float = 0.0
    crop_shield: bool = True
    crop_shield_color: tuple = (0, 0, 0)
    crop_shield_opacity: float = 0.75
    # «Параметри швидкої маски» (як у CS5: «Масковані області», червоний, 50 %)
    quick_mask_masked_areas: bool = True
    quick_mask_color: tuple = (255, 0, 0)
    quick_mask_opacity: float = 0.5
    # «Текст» (етап 14): стиль, яким друкуватиметься новий текст (панель параметрів,
    # палітра «Символ»), абзацу (палітра «Абзац») і згладжування — як у CS5
    type_style: CharStyle = field(default_factory=CharStyle)
    type_paragraph: ParagraphStyle = field(default_factory=ParagraphStyle)
    type_antialias: str = ANTIALIAS_SHARP

    def settings_for(self, tool_id: str) -> BrushSettings | None:
        """Збережені параметри пензля інструмента (ті, що змінюються на панелі)."""
        if tool_id in RETOUCH_TOOLS:
            return getattr(self, tool_id)
        return {"brush": self.brush, "pencil": self.pencil, "eraser": self.eraser,
                "clone_stamp": self.clone_stamp, "pattern_stamp": self.pattern_stamp,
                "spot_healing": self.spot_healing,
                "healing_brush": self.healing_brush}.get(tool_id)

    def retouch_options(self, tool_id: str) -> RetouchOptions:
        """Параметри освітлювача, губки, розмиття тощо (крім пензля)."""
        return getattr(self, f"{tool_id}_options")

    def brush_for(self, tool_id: str) -> BrushSettings:
        """Параметри для мазка з урахуванням режиму гумки."""
        settings = self.settings_for(tool_id)
        if tool_id == "eraser":
            if self.eraser_mode == "block":
                return replace(settings, block=True, pencil=False, size=16, flow=1.0,
                               airbrush=False)
            if self.eraser_mode == "pencil":
                return replace(settings, pencil=True, block=False, flow=1.0, airbrush=False)
            return replace(settings, pencil=False, block=False)
        return replace(settings)

    def change_size(self, tool_id: str, bigger: bool) -> bool:
        settings = self.settings_for(tool_id)
        if settings is None:
            return False
        settings.size = next_size(settings.size, bigger)
        return True

    def change_hardness(self, tool_id: str, harder: bool) -> bool:
        settings = self.settings_for(tool_id)
        if settings is None or settings.pencil:
            return False
        step = 0.25 if harder else -0.25
        settings.hardness = min(1.0, max(0.0, round(settings.hardness + step, 2)))
        return True

    def set_opacity(self, tool_id: str, value: float) -> bool:
        """Цифри 1–0 для малювальних інструментів. False — інструмент без непрозорості.

        Як у CS5, у освітлювача й затемнювача цифри задають «Експонування»,
        у губки — «Натиск», у розмиття, різкості й пальця — «Інтенсивність»."""
        if tool_id in ("dodge", "burn"):
            self.retouch_options(tool_id).exposure = value
            return True
        if tool_id == "sponge":
            self.sponge.flow = value
            return True
        if tool_id in ("blur", "sharpen", "smudge"):
            self.retouch_options(tool_id).strength = value
            return True
        settings = self.settings_for(tool_id)
        if settings is not None:
            settings.opacity = value
            return True
        if tool_id == "paint_bucket":
            self.fill.opacity = value
            return True
        if tool_id == "gradient":
            self.gradient.opacity = value
            return True
        return False
