"""Групи шарів і обтравлювальні маски (етап 10) — без інтерфейсу.

Список шарів документа простий, знизу вгору (як у PSD). Група — «шар»
без пікселів (Layer.is_group), а її вміст — шари одразу під нею з
більшим depth. Наприклад (знизу вгору, у дужках depth):

    0 «Фон» (0)
    1 «Шар 1» (1)      ┐
    2 «Шар 2» (2)  ┐   │ вміст «Групи 1»
    3 «Група 2» (1)┘   │
    4 «Група 1» (0)    ┘

Правило, що завжди виконується: depth зростає лише одразу під групою і
лише на 1 (див. is_valid). Звідси: вміст групи — суцільний проміжок
під нею, а батько шару — найближчий вищий шар з меншим depth.

Обтравлювальна маска (Alt+Ctrl+G): шар із clipped=True показується лише
там, де непрозорий найближчий звичайний шар під ним на тому самому рівні
(«основа»). Як у CS5, основою не буває група чи коригувальний шар, а сама
група не обтравлюється.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.layer import Layer, empty_pixels

GROUP_NAME = QT_TRANSLATE_NOOP("Layers", "Group %1")

# Режим нової групи, як у CS5
PASS_THROUGH = "pass_through"

# Найбільша глибина вкладення груп (у CS5 — 10 рівнів груп одна в одній)
MAX_DEPTH = 10


def group_name(number: int) -> str:
    """«Група N» мовою інтерфейсу."""
    return QCoreApplication.translate("Layers", GROUP_NAME).replace("%1", str(number))


def next_group_number(layers: list[Layer]) -> int:
    """Наступний номер для «Група N» (на одиницю більший за найбільший наявний)."""
    pattern = re.compile("^" + re.escape(group_name(0)).replace("0", r"(\d+)", 1) + "$")
    numbers = [int(m.group(1)) for layer in layers
               if layer.is_group and (m := pattern.match(layer.name))]
    return max(numbers, default=0) + 1


def new_group(name: str, width: int, height: int, mode: str = PASS_THROUGH,
              opacity: float = 1.0, depth: int = 0) -> Layer:
    """Порожня група (без пікселів)."""
    return Layer(name, empty_pixels(width, height), opacity=opacity, blend_mode=mode,
                 is_group=True, depth=depth)


# --- будова дерева ---------------------------------------------------------

def is_valid(layers: list[Layer]) -> bool:
    """Чи правильна будова: верхній шар на рівні 0, depth зростає лише під групою на 1."""
    if not layers:
        return True
    if layers[-1].depth != 0:
        return False
    for i in range(len(layers) - 1):
        above = layers[i + 1]
        limit = above.depth + (1 if above.is_group else 0)
        if layers[i].depth < 0 or layers[i].depth > limit:
            return False
    return True


def subtree_start(layers: list[Layer], index: int) -> int:
    """Нижній номер піддерева: для групи — її найнижчий нащадок, для шару — він сам."""
    layer = layers[index]
    start = index
    if layer.is_group:
        while start > 0 and layers[start - 1].depth > layer.depth:
            start -= 1
    return start


def subtree(layers: list[Layer], index: int) -> range:
    """Номери шару з усім його вмістом (для групи — з нащадками), знизу вгору."""
    return range(subtree_start(layers, index), index + 1)


def parent_index(layers: list[Layer], index: int) -> int | None:
    """Номер групи, у якій лежить шар (None — верхній рівень)."""
    depth = layers[index].depth
    if depth == 0:
        return None
    for j in range(index + 1, len(layers)):
        if layers[j].depth < depth:
            return j
    return None


def ancestors(layers: list[Layer], index: int) -> list[int]:
    """Групи, у яких лежить шар: від найближчої до верхньої."""
    out = []
    parent = parent_index(layers, index)
    while parent is not None:
        out.append(parent)
        parent = parent_index(layers, parent)
    return out


def children(layers: list[Layer], group: int) -> list[int]:
    """Безпосередній вміст групи, знизу вгору."""
    depth = layers[group].depth + 1
    return [i for i in range(subtree_start(layers, group), group) if layers[i].depth == depth]


def is_inside(layers: list[Layer], index: int, group: int) -> bool:
    """Шар index лежить у групі group (на будь-якій глибині)."""
    return layers[group].is_group and subtree_start(layers, group) <= index < group


def is_shown(layers: list[Layer], index: int) -> bool:
    """Шар видно: увімкнене «око» в нього й у всіх груп над ним."""
    return layers[index].visible and all(layers[g].visible for g in ancestors(layers, index))


def is_locked(layers: list[Layer], index: int) -> bool:
    """Шар не можна змінювати: замок «усе» в нього чи в групи над ним (як у CS5)."""
    return layers[index].lock_all or any(layers[g].lock_all for g in ancestors(layers, index))


def is_row_visible(layers: list[Layer], index: int) -> bool:
    """Рядок шару видно в палітрі: усі групи над ним розгорнуті."""
    return all(layers[g].expanded for g in ancestors(layers, index))


def top_items(layers: list[Layer], lo: int = 0, hi: int | None = None) -> list[int]:
    """Верхні елементи проміжку [lo, hi): шари, у яких немає батька в цьому проміжку.

    Для всього документа це шари й групи рівня 0. Проміжок може бути й
    довільним шматком (наприклад, [шар, шар над ним] для «Об'єднати з нижнім»).
    """
    if hi is None:
        hi = len(layers)
    out = []
    lowest_above = None
    for i in range(hi - 1, lo - 1, -1):
        depth = layers[i].depth
        if lowest_above is None or depth <= lowest_above:
            out.append(i)
            lowest_above = depth if lowest_above is None else min(lowest_above, depth)
    out.reverse()
    return out


def _can_be_base(layer: Layer) -> bool:
    return not layer.is_group and not layer.is_adjustment


def clip_base(layers: list[Layer], index: int) -> int | None:
    """Основа обтравлювальної маски для шару index (None — шар не обтравлено)."""
    layer = layers[index]
    if not layer.clipped or layer.is_group:
        return None
    siblings = _siblings(layers, index)
    pos = siblings.index(index)
    for j in reversed(siblings[:pos]):
        other = layers[j]
        if other.clipped and not other.is_group:
            continue
        return j if _can_be_base(other) else None
    return None


def clipped_above(layers: list[Layer], base: int) -> list[int]:
    """Шари, обтравлені до основи base, знизу вгору."""
    siblings = _siblings(layers, base)
    out = []
    for j in siblings[siblings.index(base) + 1:]:
        if layers[j].clipped and not layers[j].is_group:
            out.append(j)
        else:
            break
    return out if _can_be_base(layers[base]) and not layers[base].clipped else []


def _siblings(layers: list[Layer], index: int) -> list[int]:
    """Шари того самого рівня в тій самій групі, знизу вгору."""
    parent = parent_index(layers, index)
    if parent is None:
        return top_items(layers)
    return children(layers, parent)


def cache_split(layers: list[Layer], active: int) -> int:
    """Номер, нижче якого шари можна звести заздалегідь і кешувати.

    Це початок верхнього елемента, що містить вибраний шар (групи з усім
    вмістом, обтравлювальної маски з основою). Усе під ним — цілі елементи,
    які не змінюються, поки працюють з вибраним шаром.
    """
    if not layers:
        return 0
    active = max(0, min(active, len(layers) - 1))
    chain = ancestors(layers, active)
    top = chain[-1] if chain else active
    start = subtree_start(layers, top)
    base = clip_base(layers, top)
    return min(start, base) if base is not None else start


def build_sources(layers: list[Layer], leaf, group_mask, lo: int = 0, hi: int | None = None,
                  wrap_group=None, noise=None):
    """Список джерел для core.blend.blend_stack з урахуванням груп і обтравлювання.

    leaf(layer)       — кортеж джерела для звичайного чи коригувального шару
                        (пікселі або корекція, непрозорість, режим, маска) або
                        StyledSource для шару зі стилем (етап 11);
    group_mask(layer) — шматок маски групи або None;
    wrap_group(index, source) — група зі стилем: обгорнути GroupSource у StyledSource;
    noise(layer)      — шум «Розчинення» для групи в цьому режимі (або None).
    Сховані шари й групи (і обтравлені до схованої основи) пропускаються.
    """
    from photonux.core.blend import ClipSource, GroupSource, StyledSource

    if hi is None:
        hi = len(layers)
    items = top_items(layers, lo, hi)
    out = []
    k = 0
    while k < len(items):
        i = items[k]
        layer = layers[i]
        k += 1
        if layer.is_group:
            if layer.visible and layer.opacity > 0:
                inner = build_sources(layers, leaf, group_mask, subtree_start(layers, i), i,
                                      wrap_group, noise)
                source = GroupSource(inner, layer.opacity, layer.blend_mode,
                                     group_mask(layer),
                                     noise(layer) if noise is not None else None)
                if wrap_group is not None:
                    source = wrap_group(i, source)
                out.append(source)
            continue
        # Обтравлені шари над цим (якщо він може бути основою)
        clipped = []
        if _can_be_base(layer) and not layer.clipped:
            while k < len(items) and layers[items[k]].clipped \
                    and not layers[items[k]].is_group:
                clipped.append(layers[items[k]])
                k += 1
        if not (layer.visible and layer.opacity > 0):
            continue  # схована основа ховає й обтравлені до неї шари (як у CS5)
        shown = [leaf(c) for c in clipped if c.visible and c.opacity > 0]
        base = leaf(layer)
        if shown and isinstance(base, StyledSource):
            base.clipped = shown    # обтравлені шари лягають на вміст основи під її обведенням
            out.append(base)
        elif shown:
            out.append(ClipSource(base, shown))
        else:
            out.append(base)
    return out


def insert_position(layers: list[Layer], active: int) -> tuple[int, int]:
    """Куди вставити новий шар, як у CS5: над вибраним на його рівні, а якщо
    вибрано групу — у неї вгору. Повертає (номер, depth)."""
    if not layers:
        return 0, 0
    layer = layers[active]
    if layer.is_group and layer.depth + 1 <= MAX_DEPTH:
        return active, layer.depth + 1
    return active + 1, layer.depth


def clipped_on_insert(layers: list[Layer], position: int, depth: int) -> bool:
    """Як у CS5: шар, вставлений усередину обтравлювальної маски, теж обтравлюється."""
    if position <= 0 or position > len(layers):
        return False
    below = layers[position - 1]
    if below.depth != depth or below.is_group:
        return False
    if below.clipped:
        return clip_base(layers, position - 1) is not None
    if position < len(layers):
        above = layers[position]
        return above.depth == depth and above.clipped and not above.is_group
    return False


def selected_items(layers: list[Layer], indices) -> list[int]:
    """Вибрані «верхні» елементи: без шарів, що лежать у вже вибраних групах."""
    chosen = sorted(set(indices))
    out = []
    for i in chosen:
        if not any(j != i and is_inside(layers, i, j) for j in chosen):
            out.append(i)
    return out


def move_targets(layers: list[Layer], indices) -> list[int]:
    """Шари, що рухаються й трансформуються разом із вибраними: групи — з усім
    умістом; лише ті, у кого є пікселі або маска."""
    out = set()
    for item in selected_items(layers, indices):
        for i in subtree(layers, item):
            if layers[i].has_pixels or layers[i].is_text or layers[i].mask is not None:
                out.add(i)
    return sorted(out)


def place_new_layer(doc, layer: Layer) -> int:
    """Вставити новий шар, як у CS5: над вибраним на його рівні (у вибрану групу —
    угору), усередині обтравлювальної маски — теж обтравленим. Новий шар стає
    вибраним. Повертає його номер."""
    position, depth = insert_position(doc.layers, doc.active)
    layer.depth = depth
    layer.clipped = layer.clipped or (not layer.is_group
                                      and clipped_on_insert(doc.layers, position, depth))
    doc.layers.insert(position, layer)
    doc.active = position
    doc.picked = []
    return position


def has_structure(layers: list[Layer]) -> bool:
    """У документі є групи чи обтравлювальні маски."""
    return any(layer.is_group or layer.clipped for layer in layers)
