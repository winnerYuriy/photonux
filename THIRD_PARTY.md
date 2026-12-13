# Сторонній код у Photonux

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
