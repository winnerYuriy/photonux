"""Маски шарів (меню «Шар → Маска шару», палітри «Шари» і «Маски»).

Маска — окремий канал 8 біт на шар: біле (255) показує шар, чорне (0)
приховує, сірі відтінки — частково. Пікселі шару маска не змінює, доки
її не «застосувати».

Інструменти (пензель, гумка, заливка, переміщення, трансформування)
працюють з маскою через «замісник»: тимчасовий шар «Фон» із сірими
пікселями маски. Так маска поводиться як у CS5 — як шар «Фон» у
відтінках сірого (гумка й Delete малюють фоновим кольором) — і не
потрібно мати окремий код для кожного інструмента.
"""

from __future__ import annotations

import weakref

import numpy as np
from PIL import Image, ImageFilter

from photonux.core import outside as offcanvas
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command, PatchCommand
from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.core.selection import Selection

# Як додати маску (пункти меню «Шар → Маска шару»)
REVEAL_ALL = "reveal_all"
HIDE_ALL = "hide_all"
REVEAL_SELECTION = "reveal_selection"
HIDE_SELECTION = "hide_selection"

ADD_MASK_NAME = QT_TRANSLATE_NOOP("Commands", "Add Layer Mask")
LOAD_SELECTION_NAME = QT_TRANSLATE_NOOP("Commands", "Load Selection")


# --- допоміжне -------------------------------------------------------------

def gray_value(rgb) -> int:
    """Яскравість кольору 0..255 — яким відтінком сірого він ляже на маску."""
    r, g, b = (float(c) for c in rgb[:3])
    return int(round(0.299 * r + 0.587 * g + 0.114 * b))


def gray_color(rgb) -> tuple[int, int, int]:
    """Колір, перетворений на сірий (як основний колір, коли вибрано маску)."""
    v = gray_value(rgb)
    return v, v, v


def rgba_to_gray(rgba: np.ndarray) -> np.ndarray:
    """Сірі пікселі «замісника» назад у маску (uint8, висота × ширина)."""
    rgb = rgba[..., :3].astype(np.float32)
    gray = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    return np.clip(np.rint(gray), 0, 255).astype(np.uint8)


def gray_to_rgba(mask: np.ndarray) -> np.ndarray:
    """Маска як непрозорі сірі пікселі RGBA."""
    h, w = mask.shape
    out = np.empty((h, w, 4), np.uint8)
    out[..., 0] = mask
    out[..., 1] = mask
    out[..., 2] = mask
    out[..., 3] = 255
    return out


def editing_mask(doc: Document, index: int | None = None) -> bool:
    """Чи малюємо зараз по масці шару index (за замовчуванням — вибраного)."""
    if not doc.layers:
        return False
    index = doc.active if index is None else index
    layer = doc.layers[index]
    return layer.mask is not None and layer.edit_mask


def current_mask(doc: Document):
    """По чому зараз малюють інструменти, якщо не по пікселях шару:
    «Швидка маска» (doc.quick_mask), маска вибраного шару або None."""
    quick = getattr(doc, "quick_mask", None)
    if quick is not None:
        return quick
    if editing_mask(doc):
        return doc.layers[doc.active]
    return None


def effective_mask(layer: Layer) -> np.ndarray | None:
    """Маска, як вона діє на зведення: зі «Щільністю» й «Розтушовкою».

    None — маски немає або її вимкнено. Розтушована маска кешується
    на шарі й перераховується лише після зміни маски чи параметрів.
    """
    if not layer.mask_active:
        return None
    if layer.mask_density >= 1.0 and layer.mask_feather <= 0:
        return layer.mask
    key = (layer.mask_revision, layer.mask_density, layer.mask_feather)
    cache = layer.__dict__.get("_effective_mask")
    if cache is not None and cache[0]() is layer.mask and cache[1] == key:
        return cache[2]
    mask = layer.mask
    if layer.mask_feather > 0:
        radius = float(layer.mask_feather)
        pad = int(np.ceil(radius * 3))
        # Край полотна продовжуємо крайніми пікселями, щоб біля краю не з'являлася смуга
        big = np.pad(mask, pad, mode="edge")
        blurred = np.asarray(Image.fromarray(big, "L").filter(ImageFilter.GaussianBlur(radius)))
        mask = blurred[pad:pad + mask.shape[0], pad:pad + mask.shape[1]]
    if layer.mask_density < 1.0:
        # Щільність d: чорне стає сірим 255·(1 − d), біле лишається білим
        hidden = (255 - mask.astype(np.float32)) * np.float32(layer.mask_density)
        mask = np.clip(np.rint(255.0 - hidden), 0, 255).astype(np.uint8)
    mask = np.ascontiguousarray(mask)
    layer.__dict__["_effective_mask"] = (weakref.ref(layer.mask), key, mask)
    return mask


def mask_key(layer: Layer) -> tuple:
    """Усе, від чого залежить дія маски на зведення (для кешів)."""
    if layer.mask is None:
        return (None,)
    return (id(layer.mask), layer.mask_revision, layer.mask_enabled, layer.mask_density,
            layer.mask_feather)


def apply_mask_to_pixels(pixels: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Нові пікселі: прозорість шару, помножена на маску."""
    out = pixels.copy()
    alpha = out[..., 3].astype(np.uint16) * mask
    out[..., 3] = ((alpha + 127) // 255).astype(np.uint8)
    return out


def selection_from_mask(mask: np.ndarray, width: int, height: int) -> Selection | None:
    """Маска як виділення (Ctrl+клік по мініатюрі маски)."""
    return Selection._finish(0, 0, np.array(mask, np.uint8), width, height)


def selection_mask(selection, width: int, height: int) -> np.ndarray:
    """Виділення як маска на весь документ (0, якщо нічого не виділено)."""
    if selection is None:
        return np.zeros((height, width), np.uint8)
    return selection.full_mask(width, height)


# --- дії --------------------------------------------------------------------

def can_add_mask(doc: Document, index: int | None = None) -> bool:
    index = doc.active if index is None else index
    layer = doc.layers[index]
    return layer.mask is None and not layer.is_background and not layer.lock_all


class AddMaskCommand(Command):
    """Додати маску шару: «Показати все», «Приховати все», «Показати/Приховати
    виділену область». Як у CS5, маска стає вибраною, а виділення знімається."""

    name = ADD_MASK_NAME

    def __init__(self, mode: str, index: int | None = None) -> None:
        self.mode = mode
        self.index = index

    def do(self, doc: Document) -> None:
        index = doc.active if self.index is None else self.index
        self.index = index
        layer = doc.layers[index]
        self.selection = doc.selection
        w, h = doc.width, doc.height
        if self.mode == REVEAL_ALL:
            mask, default = np.full((h, w), 255, np.uint8), 255
        elif self.mode == HIDE_ALL:
            mask, default = np.zeros((h, w), np.uint8), 0
        elif self.mode == REVEAL_SELECTION:
            mask, default = selection_mask(self.selection, w, h), 0
        elif self.mode == HIDE_SELECTION:
            mask, default = 255 - selection_mask(self.selection, w, h), 255
        else:
            raise ValueError(self.mode)
        self.before = (layer.mask, layer.mask_props(), layer.edit_mask, layer.mask_outside)
        layer.mask = mask
        layer.mask_outside = None
        layer.mask_enabled = True
        layer.mask_linked = True
        layer.mask_density = 1.0
        layer.mask_feather = 0.0
        layer.mask_default = default
        layer.edit_mask = True
        layer.touch_mask()
        if self.mode in (REVEAL_SELECTION, HIDE_SELECTION):
            doc.selection = None

    def undo(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        mask, props, edit, mask_outside = self.before
        layer.mask = mask
        layer.mask_outside = mask_outside
        for key, value in props.items():
            setattr(layer, key, value)
        layer.edit_mask = edit
        layer.touch_mask()
        doc.selection = self.selection

    def memory_bytes(self) -> int:
        return 0  # маску можна створити заново з режиму й виділення


class DeleteMaskCommand(Command):
    """«Шар → Маска шару → Видалити»: маска зникає, пікселі шару не змінюються."""

    name = QT_TRANSLATE_NOOP("Commands", "Delete Layer Mask")

    def __init__(self, index: int | None = None) -> None:
        self.index = index

    def do(self, doc: Document) -> None:
        index = doc.active if self.index is None else self.index
        self.index = index
        layer = doc.layers[index]
        self.before = (layer.mask, layer.mask_props(), layer.edit_mask, layer.mask_outside)
        layer.mask = None
        layer.mask_outside = None
        layer.edit_mask = False
        layer.touch_mask()

    def undo(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        mask, props, edit, mask_outside = self.before
        layer.mask = mask
        layer.mask_outside = mask_outside
        for key, value in props.items():
            setattr(layer, key, value)
        layer.edit_mask = edit
        layer.touch_mask()

    def memory_bytes(self) -> int:
        mask = getattr(self, "before", (None,))[0]
        return 0 if mask is None else mask.nbytes


class ApplyMaskCommand(Command):
    """«Шар → Маска шару → Застосувати»: приховане маскою стає прозорим, маска зникає."""

    name = QT_TRANSLATE_NOOP("Commands", "Apply Layer Mask")

    def __init__(self, index: int | None = None) -> None:
        self.index = index

    @staticmethod
    def allowed(doc: Document, index: int | None = None) -> bool:
        layer = doc.layers[doc.active if index is None else index]
        # У коригувального шару пікселів немає — маску застосувати нікуди (як у CS5)
        return (layer.mask is not None and not layer.lock_all
                and getattr(layer, "adjustment", None) is None
                and not getattr(layer, "is_group", False))

    def do(self, doc: Document) -> None:
        index = doc.active if self.index is None else self.index
        self.index = index
        layer = doc.layers[index]
        self.before = (layer.pixels, layer.mask, layer.mask_props(), layer.edit_mask,
                       layer.outside, layer.mask_outside)
        mask = effective_mask(layer)
        if mask is not None:  # вимкнена маска просто видаляється
            layer.outside = _apply_mask_outside(layer)
            layer.pixels = apply_mask_to_pixels(layer.pixels, mask)
        layer.mask = None
        layer.mask_outside = None
        layer.edit_mask = False
        layer.touch()

    def undo(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        pixels, mask, props, edit, outside, mask_outside = self.before
        layer.pixels = pixels
        layer.outside, layer.mask_outside = outside, mask_outside
        layer.mask = mask
        for key, value in props.items():
            setattr(layer, key, value)
        layer.edit_mask = edit
        layer.touch_mask()

    def memory_bytes(self) -> int:
        before = getattr(self, "before", None)
        if before is None:
            return 0
        return before[0].nbytes + before[1].nbytes


def _apply_mask_outside(layer: Layer):
    """Пікселі шару за полотном після застосування маски (без «Щільності» й
    «Розтушовки» — їх враховує лише ділянка полотна)."""
    if layer.outside is None:
        return None
    arr, x, y = offcanvas.layer_full(layer)
    h, w = layer.pixels.shape[:2]
    mask, mx, my = offcanvas.mask_full(layer)
    values = offcanvas.window(mask, mx, my, (x, y, arr.shape[1], arr.shape[0]),
                              layer.mask_default)
    alpha = arr[..., 3].astype(np.uint16) * values // 255
    arr = arr.copy()
    arr[..., 3] = alpha.astype(np.uint8)
    return offcanvas.split(arr, x, y, w, h)[1]


class MaskPropsCommand(Command):
    """Увімкнути/вимкнути, зв'язати/розв'язати маску, «Щільність», «Розтушовка».

    before — значення «до», якщо шар уже змінено для попереднього перегляду
    (поки тягнуть повзунок).
    """

    PROPS = ("mask_enabled", "mask_linked", "mask_density", "mask_feather")

    def __init__(self, index: int, before: dict | None = None, **props) -> None:
        unknown = set(props) - set(self.PROPS)
        if unknown:
            raise ValueError(unknown)
        self.index = index
        self.props = props
        self.before = before
        self.name = self._name(props)

    @staticmethod
    def _name(props: dict) -> str:
        if "mask_enabled" in props:
            return (QT_TRANSLATE_NOOP("Commands", "Enable Layer Mask") if props["mask_enabled"]
                    else QT_TRANSLATE_NOOP("Commands", "Disable Layer Mask"))
        if "mask_linked" in props:
            return (QT_TRANSLATE_NOOP("Commands", "Link Layer Mask") if props["mask_linked"]
                    else QT_TRANSLATE_NOOP("Commands", "Unlink Layer Mask"))
        if "mask_density" in props:
            return QT_TRANSLATE_NOOP("Commands", "Mask Density")
        return QT_TRANSLATE_NOOP("Commands", "Mask Feather")

    def do(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        if self.before is None:
            self.before = {key: getattr(layer, key) for key in self.props}
        for key, value in self.props.items():
            setattr(layer, key, value)
        layer.touch_mask()

    def undo(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        for key, value in self.before.items():
            setattr(layer, key, value)
        layer.touch_mask()


class InvertMaskCommand(Command):
    """Кнопка «Інвертувати» палітри «Маски» (і Ctrl+I, коли вибрано маску)."""

    name = QT_TRANSLATE_NOOP("Commands", "Invert")

    def __init__(self, index: int | None = None) -> None:
        self.index = index

    def do(self, doc: Document) -> None:
        index = doc.active if self.index is None else self.index
        self.index = index
        layer = doc.layers[index]
        np.subtract(255, layer.mask, out=layer.mask)
        layer.mask_default = 255 - layer.mask_default
        layer.touch_mask()

    undo = do  # інвертування скасовується ним самим


class MaskPatchCommand(PatchCommand):
    """Зміна маски в прямокутнику (мазок, заливка, переміщення по масці)."""

    def _put(self, doc: Document, data: np.ndarray) -> None:
        h, w = data.shape[:2]
        layer = doc.layers[self.layer]
        layer.mask[self.y:self.y + h, self.x:self.x + w] = data
        layer.touch_mask((self.x, self.y, w, h))


class QuickMaskPatchCommand(MaskPatchCommand):
    """Зміна «Швидкої маски» в прямокутнику."""

    def _put(self, doc: Document, data: np.ndarray) -> None:
        h, w = data.shape[:2]
        quick = doc.quick_mask
        quick.mask[self.y:self.y + h, self.x:self.x + w] = data
        quick.touch_mask((self.x, self.y, w, h))


def to_mask_patch(patch: PatchCommand | None, index: int,
                  quick: bool = False) -> MaskPatchCommand | None:
    """Крок «замісника» (сірий RGBA) як крок маски шару index (або «Швидкої маски»)."""
    if patch is None:
        return None
    command_class = QuickMaskPatchCommand if quick else MaskPatchCommand
    return command_class(patch.name, index, patch.x, patch.y,
                         rgba_to_gray(patch.before), rgba_to_gray(patch.after))


def proxy_for(doc: Document) -> Document:
    """«Замісник» для того, по чому зараз малюють (див. current_mask)."""
    return proxy_document(doc, target=current_mask(doc))


def patch_for(doc: Document, patch: PatchCommand | None) -> MaskPatchCommand | None:
    """Крок «замісника» як крок того, по чому зараз малюють."""
    return to_mask_patch(patch, doc.active, quick=getattr(doc, "quick_mask", None) is not None)


# --- «замісник» маски для інструментів ------------------------------------

def proxy_document(doc: Document, index: int | None = None, target=None) -> Document:
    """Тимчасовий документ з одним шаром «Фон» — сірими пікселями маски.

    Інструменти працюють із ним як зі звичайним документом (шар 0),
    а результат переноситься в маску (sync_proxy, to_mask_patch).
    target — що саме: шар із маскою (за замовчуванням шар index) або «Швидка маска».
    """
    if target is None:
        target = doc.layers[doc.active if index is None else index]
    proxy = Document(doc.name, doc.width, doc.height, resolution=doc.resolution)
    proxy.layers.append(Layer(target.name, gray_to_rgba(target.mask), is_background=True))
    proxy.selection = doc.selection
    return proxy


def sync_proxy(proxy: Document, layer: Layer, rect) -> None:
    """Перенести прямокутник rect (x, y, ш, в) із «замісника» в маску шару."""
    if rect is None:
        return
    x, y, w, h = rect
    if w <= 0 or h <= 0:
        return
    layer.mask[y:y + h, x:x + w] = rgba_to_gray(proxy.layers[0].pixels[y:y + h, x:x + w])
    layer.touch_mask((x, y, w, h))


class MaskStroke:
    """Мазок пензля чи гумки по масці: той самий Stroke, але на «замісникові»."""

    def __init__(self, doc: Document, layer_index: int, color, settings, erase: bool = False,
                 background_color=(0, 0, 0), selection=None, seed: int | None = None,
                 make_stroke=None) -> None:
        """make_stroke(proxy) — свій мазок на «замісникові» (штамп); None — пензель."""
        from photonux.core.brush import Stroke

        self.index = layer_index
        quick = getattr(doc, "quick_mask", None)
        self.quick = quick is not None
        # Малюємо по «Швидкій масці», якщо вона ввімкнена, інакше — по масці шару
        self.layer = quick if self.quick else doc.layers[layer_index]
        self.proxy = proxy_document(doc, target=self.layer)
        if make_stroke is not None:
            self.stroke = make_stroke(self.proxy)
            return
        # На масці малюємо лише відтінками сірого
        self.stroke = Stroke(self.proxy, 0, gray_color(color), settings, erase,
                             gray_color(background_color), selection, seed)

    @property
    def settings(self):
        return self.stroke.settings

    def _sync(self, rect):
        sync_proxy(self.proxy, self.layer, rect)
        return rect

    def dab_to(self, x: float, y: float):
        return self._sync(self.stroke.dab_to(x, y))

    def flush(self):
        return self._sync(self.stroke.flush())

    def airbrush_tick(self):
        return self._sync(self.stroke.airbrush_tick())

    def changed_rect(self):
        return self.stroke.changed_rect()

    def finish(self, name: str) -> MaskPatchCommand | None:
        self._sync(self.stroke.flush())
        patch = self.stroke.finish(name)
        self.proxy = None
        return to_mask_patch(patch, self.index, self.quick)


def paste_into_mask(doc: Document, rgba: np.ndarray, x: int, y: int, name: str):
    """Вставити картинку (у відтінках сірого) в маску вибраного шару.

    Як у CS5, вставлене стає виділеним. Повертає крок історії або None.
    """
    from photonux.core.move import MoveCommand

    layer = doc.layers[doc.active]
    h, w = rgba.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(doc.width, x + w), min(doc.height, y + h)
    if x1 <= x0 or y1 <= y0:
        return None
    part = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    before = layer.mask[y0:y1, x0:x1].copy()
    a = part[..., 3].astype(np.float32) / 255.0
    gray = rgba_to_gray(part).astype(np.float32)
    after = np.clip(np.rint(gray * a + before * (1 - a)), 0, 255).astype(np.uint8)
    patch = MaskPatchCommand(name, doc.active, x0, y0, before, after)
    selection = Selection.rect(x0, y0, x1 - x0, y1 - y0, doc.width, doc.height)
    return MoveCommand(patch, doc.selection, selection)
