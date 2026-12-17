# Сторонній код у Photonux

Photonux поширюється за ліцензією GPL-3.0 або новішою (файл [LICENSE](LICENSE)).
Нижче — сторонні бібліотеки й код, які входять у програму, та їхні ліцензії.

## Бібліотеки, вкладені в AppImage, RPM і DEB

AppImage, RPM і DEB містять готову теку з Python і бібліотеками (див. `scripts/build_bundle.sh`).
Повні тексти ліцензій лежать у цій теці поруч із програмою: `LICENSE`, `THIRD_PARTY.md`
і тека `licenses/` (для RPM і DEB — `/opt/photonux/_internal/`). Їх збирає `packaging/third_party_licenses.py`.

| Бібліотека | Ліцензія | Звідки текст у `licenses/` |
|---|---|---|
| [Qt 6](https://www.qt.io/) через [PySide6](https://doc.qt.io/qtforpython-6/) і Shiboken6 | LGPL-3.0 (на вибір також GPL-2.0 або GPL-3.0) | `packaging/licenses/LGPL-3.0.txt`, текст GPL-3.0 — у `LICENSE` |
| [NumPy](https://numpy.org/) разом із вкладеним OpenBLAS | BSD-3-Clause та інші дозвільні (0BSD, MIT, Zlib, CC0-1.0) | з пакета numpy |
| [Pillow](https://python-pillow.github.io/) разом із вкладеними libjpeg-turbo, libpng, libtiff, libwebp, FreeType, LittleCMS, HarfBuzz та іншими | MIT-CMU; вкладені бібліотеки — власні дозвільні ліцензії, усі в одному файлі | з пакета pillow |
| [psd-tools](https://github.com/psd-tools/psd-tools) | MIT | з пакета psd-tools |
| [attrs](https://www.attrs.org/) | MIT | з пакета attrs |
| [Python](https://www.python.org/) | PSF-2.0 | зі збірки Python |

**Qt і LGPL.** Photonux не змінює Qt і PySide6, а використовує їх як окремі динамічні бібліотеки
(`.so` у теці програми). Їх можна замінити власною збіркою тієї самої версії: розпакуйте AppImage
(`--appimage-extract`) або замініть файли в `/opt/photonux/_internal/PySide6/` після встановлення RPM чи DEB.
Вихідний код Qt і Qt for Python тієї версії, що вказана в `pyproject.toml`, доступний на
[download.qt.io](https://download.qt.io/official_releases/) і [code.qt.io](https://code.qt.io/).

## psd-tools

Формули «Яскравість/контраст» (`src/photonux/core/adjust.py`, звичайний і старий алгоритм)
та «Відтінок/насиченість» (`src/photonux/core/hue_sat.py`, зокрема таблиця `SATURATION_GRID`)
перенесено з `psd_tools/composite/adjustments.py` бібліотеки
[psd-tools](https://github.com/psd-tools/psd-tools) (коміт 62d8a13) і переписано без SciPy.

Підсилення м'якого краю перед «Розмахом» тіні й світіння (`SPREAD_GAIN = 128` у
`src/photonux/core/effects.py`) взято з `psd_tools/composite/effects.py` (psd-tools 1.28,
стала `_SPREAD_GAIN`, підібрана там за файлами Photoshop).

```
Copyright (c) 2019 Kota Yamaguchi

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Imagine і PhotoCraft

Формули освітлювача, затемнювача, губки, розмиття, різкості й пальця
(`src/photonux/core/retouch.py`, етап 13а) перенесено з `src/core/retouch.cpp` редактора
[Imagine](https://github.com/Antidote1911/imagine) (коміт cd05fa3) і переписано на NumPy.
Imagine, у свою чергу, переніс ці правила з [PhotoCraft](https://github.com/storytold/photocraft)
(`crates/algo/src/retouch.rs`, `crates/engine-paint/src/cmd/retouch_cmds/dab.rs`).
Обидва проєкти поширюються за ліцензією MIT або Apache-2.0 на вибір; Photonux користується MIT.

Етап 12а (градієнти) — з Imagine коміт 55e2a54, переписано на NumPy:
- «Гладкість» градієнта (лише «Класичний» метод) — `src/core/gradientbake.cpp` →
  `src/photonux/core/gradient.py`;
- розміщення градієнта в шарах-заливках і «Накладанні градієнта» (рамка, кут, масштаб,
  зсув) — `src/core/filllayer.cpp` → `gradient.frame_positions`;
- шум «Дизерингу» — `fillDither` (з PhotoCraft) → `gradient.dither_noise`;
- «Карта градієнта» (яскравість, дизеринг Баєра) — `src/core/adjust.cpp` →
  `src/photonux/core/gradient_map.py`;
- світіння й обведення градієнтом, таблиці «Розриву форми» (виміряні в PhotoCraft) —
  `src/core/effects.cpp` → `src/photonux/core/effects.py`.

Значення середньої точки в дескрипторах градієнта звірено з Krita
(`kis_asl_xml_writer.cpp`, GPL) — лише як довідку, код Krita не перенесено.

Етап 12б (візерунки) — з Imagine коміт 55e2a54 (`src/core/pattern.cpp`), переписано на NumPy:
- вибірка візерунка (плитка від початку, білінійна вибірка з передмноженням, кілька
  відліків і розмиття при зменшенні) → `src/photonux/core/pattern.py`;
- сірий візерунок на масках (`patternGray`), початок плитки для мазка без «Вирівн.»
  (`patternStrokeOrigin`, виміряно в PhotoCraft) і псевдовипадкове `hash01` для власних
  візерунків → там само.

Ключі дескрипторів «Текстури» тиснення (`textureDepth `, `InvT`) звірено з Krita
(GPL) — лише як довідку. Будову файлу .pat і блоку `Patt` взято з опису формату
(документація selapa, ag-psd) — код не перенесено; читає й пише записи візерунків
psd-tools (MIT, див. вище).

```
Copyright (c) 2026 Antidote1911 et les contributeurs d'Imagine
Copyright (c) 2026 ArtCraft Team and the PhotoCraft contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Іконки

Іконки інструментів — [Tabler Icons](https://tabler.io/icons), ліцензія MIT
(текст ліцензії — `src/photonux/resources/icons/TABLER-LICENSE.txt`).
Винятки — `move.svg` (інструмент «Переміщення») і `open_file.svg` (Файл → Відкрити):
ці іконки надав автор Photonux, вони не з Tabler Icons.
