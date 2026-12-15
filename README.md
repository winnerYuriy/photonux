<p align="center">
  <img src="docs/banner/banner.png" alt="Photonux — ретуш фото на Linux у знайомому інтерфейсі. Значок-діафрагма й об'ємний веселковий напис на тлі космічної туманності зі світловими хвилями" width="100%">
</p>

<p align="center">
  <b>Ретуш фото на Linux у знайомому інтерфейсі.</b><br>
  Растровий редактор із розкладкою, меню й гарячими клавішами класичного редактора зразка CS5:<br>
  криві, маски, штамп і відновлювальні пензлі, коригувальні шари та PSD.
</p>

<p align="center">
  <a href="https://github.com/winnerYuriy/photonux/releases/latest"><img alt="Остання версія" src="https://img.shields.io/github/v/release/winnerYuriy/photonux?label=%D0%B2%D0%B5%D1%80%D1%81%D1%96%D1%8F&color=2f7bf5&style=flat-square"></a>
  <img alt="Linux · Fedora KDE" src="https://img.shields.io/badge/Linux-Fedora%20KDE-51a2da?style=flat-square">
  <img alt="Python · PySide6" src="https://img.shields.io/badge/Python%20%C2%B7%20PySide6-41cd52?style=flat-square">
  <img alt="Інтерфейс: українська" src="https://img.shields.io/badge/%D1%96%D0%BD%D1%82%D0%B5%D1%80%D1%84%D0%B5%D0%B9%D1%81-%D1%83%D0%BA%D1%80%D0%B0%D1%97%D0%BD%D1%81%D1%8C%D0%BA%D0%B0-ffd500?style=flat-square">
  <a href="LICENSE"><img alt="Ліцензія GPL-3.0" src="https://img.shields.io/badge/%D0%BB%D1%96%D1%86%D0%B5%D0%BD%D0%B7%D1%96%D1%8F-GPL--3.0-blue?style=flat-square"></a>
  <br>
  <a href="https://github.com/winnerYuriy/photonux/actions/workflows/tests.yml"><img alt="Тести" src="https://github.com/winnerYuriy/photonux/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/winnerYuriy/photonux/actions/workflows/release.yml"><img alt="Збірка випуску" src="https://github.com/winnerYuriy/photonux/actions/workflows/release.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://github.com/winnerYuriy/photonux/releases/latest"><b>Завантажити для Fedora (RPM)</b></a> ·
  <a href="https://github.com/winnerYuriy/photonux/releases/latest"><b>Завантажити для інших дистрибутивів (AppImage)</b></a><br>
  <sub>Linux x86_64. Розробляється й перевіряється на Fedora KDE Plasma.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/stage-10a-window.png" alt="Вікно Photonux: інструменти ліворуч, полотно з пейзажем у центрі, праворуч палітри «Колір», «Пензель», «Маски» і «Шари» з групою «Небо»" width="100%">
  <br>
  <sub>Темний інтерфейс: інструменти ліворуч, параметри вгорі, палітри праворуч. У палітрі «Шари» — група «Небо».</sub>
</p>

<p align="center">
  <a href="#можливості">Можливості</a> ·
  <a href="#усе-в-комплекті">Усе в комплекті</a> ·
  <a href="#psd">PSD</a> ·
  <a href="#встановлення">Встановлення</a> ·
  <a href="#для-розробки">Для розробки</a> ·
  <a href="#документація">Документація</a> ·
  <a href="#подяки">Подяки</a> ·
  <a href="#ліцензія">Ліцензія</a>
</p>

<br>

<table>
  <tr>
    <td width="25%" valign="top">
      <h3>⌨️ Знайомий інтерфейс</h3>
      Меню, порядок інструментів і гарячі клавіші — як у класичному редакторі зразка CS5. Сірі пункти меню сірі тоді ж, коли й там.
    </td>
    <td width="25%" valign="top">
      <h3>🩹 Ретуш насамперед</h3>
      Криві й рівні, маски шарів, штамп, точковий і звичайний відновлювальний пензель, латка, заливка з урахуванням вмісту.
    </td>
    <td width="25%" valign="top">
      <h3>📂 PSD і власний формат</h3>
      PSD відкривається й зберігається з шарами, масками та коригувальними шарами. Власний формат <code>.pnx</code> зберігає все, що вміє Photonux.
    </td>
    <td width="25%" valign="top">
      <h3>🐧 Свій на Linux</h3>
      RPM для Fedora або один файл AppImage. Без облікового запису й без хмари. Інтерфейс українською, інші мови можна додати.
    </td>
  </tr>
</table>

<br>

## Можливості

Усі знімки — справжнє вікно Photonux.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-6a-curves-dialog.png" alt="Діалог «Криві»: гістограма, крива з двома точками, піпетки й кнопка «Авто»" width="100%">
      <br>
      <sub>«Зображення → Корекція → Криві» (Ctrl+M) з гістограмою й піпетками.</sub>
      <h3>Криві, рівні та інші корекції</h3>
      «Криві», «Рівні», «Яскравість/контраст», «Відтінок/насиченість», «Інверсія», «Знебарвити», «Автотон», «Автоконтраст» і «Автоколір». Діалоги з переглядом, наборами й піпетками.
      <br><br>
      «Розмір зображення» й «Розмір полотна», поворот і віддзеркалення.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-8b-psd-open.png" alt="Документ із коригувальним шаром «Криві 1» з маскою; палітра «Коригування» показує криву" width="100%">
      <br>
      <sub>Коригувальний шар «Криві» з маскою, відкритий у палітрі «Коригування».</sub>
      <h3>Корекція без втрат</h3>
      «Шар → Новий коригувальний шар» і палітра «Коригування»: ті самі п'ять корекцій окремим шаром з маскою. Пікселі під ним не змінюються, параметри можна змінити будь-коли.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-9a-spot-healing.png" alt="Точковий відновлювальний пензель над фото шкіри; у палітрі «Історія» три мазки" width="100%">
      <br>
      <sub>Точковий відновлювальний пензель: кожен мазок — крок в «Історії».</sub>
      <h3>Штамп і відновлювальні пензлі</h3>
      Штамп (S) з джерелом через Alt+клік, режимом «Вирівняно» й палітрою «Джерело клонування». Група J: точковий відновлювальний пензель, відновлювальний пензель, латка, червоні очі.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-9c-after.png" alt="Фото двору після заливки з урахуванням вмісту; у «Історії» кроки «Прямокутне виділення» і «Заливка з урахуванням вмісту»" width="100%">
      <br>
      <sub>Виділена ділянка заповнена з урахуванням вмісту.</sub>
      <h3>З урахуванням вмісту</h3>
      «Редагування → Виконати заливку…» (Shift+F5) з варіантом «З урахуванням вмісту» і такий самий тип у точкового відновлювального пензля.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-5a-mask.png" alt="Шар із маскою та палітра «Маски»" width="100%">
      <br>
      <sub>Шар із маскою та палітра «Маски».</sub>
      <h3>Маски</h3>
      Маски шарів: малювати по масці, вимкнути, застосувати, видалити. Швидка маска (Q) і палітра «Маски».
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-9b-gaussian.png" alt="Вікно «Розмиття за Гаусом» з переглядом і радіусом 6 пікселів" width="100%">
      <br>
      <sub>«Фільтр → Розмиття → Розмиття за Гаусом…» з переглядом на полотні.</sub>
      <h3>Фільтри</h3>
      Розмиття, різкість («Контурна різкість…» теж) і шум («Пил і подряпини…», «Медіана…», «Додати шум…»). Повтор останнього фільтра (Ctrl+F) і «Ослабити».
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/stage-10a-layers-panel.png" alt="Палітра «Шари» з групою, обтравлювальною маскою й кольорами шарів" width="100%">
      <br>
      <sub>Палітра «Шари»: групи, обтравлювальні маски, кольори рядків.</sub>
      <h3>Шари й групи</h3>
      12 режимів накладання, непрозорість, об'єднання та зведення. Групи шарів (Ctrl+G) з режимом «Пропускати», обтравлювальні маски (Alt+Ctrl+G), вибір кількох шарів, колір шару.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/print-dialog.png" alt="Вікно «Друк» з переглядом аркуша, вибором принтера й положенням зображення" width="100%">
      <br>
      <sub>«Файл → Друк…» (Ctrl+P).</sub>
      <h3>Друк</h3>
      Вікно «Друк» з переглядом аркуша, положенням і розміром зображення. «Друк у PDF» — у списку принтерів. «Друк однієї копії» — Alt+Shift+Ctrl+P.
    </td>
  </tr>
</table>

<br>

## Усе в комплекті

<table>
  <tr>
    <td width="33%" valign="top">
      <h4>🪟 Вікно</h4>
      Меню, інструменти ліворуч, параметри інструмента вгорі, палітри праворуч, що відкріплюються й перетягуються (розкладка зберігається). Вкладки документів, масштаб і прокрутка.
    </td>
    <td width="33%" valign="top">
      <h4>🖌️ Малювання</h4>
      Пензель, олівець, гумка, заливка, піпетка. «Вибір кольору» з «Бібліотеками кольорів», палітри «Колір», «Зразки», «Пензель» (F5) і «Набори пензлів».
    </td>
    <td width="33%" valign="top">
      <h4>✂️ Виділення й трансформування</h4>
      Прямокутне й овальне виділення, ласо та прямолінійне ласо, меню «Виділення». Переміщення, рамка, вільне трансформування (Ctrl+T), буфер обміну.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h4>📁 Файли</h4>
      Відкриття PNG, JPG, BMP, WebP, TIFF і PSD. Збереження в PNG, JPG, PSD і власний <code>.pnx</code> із шарами, масками й групами.
    </td>
    <td width="33%" valign="top">
      <h4>↩️ Історія</h4>
      Кожна зміна документа — крок у палітрі «Історія»: багаторазове скасування й повтор.
    </td>
    <td width="33%" valign="top">
      <h4>🌐 Мови</h4>
      Усі тексти проходять через переклади Qt: українська зараз, інші мови можна додати без зміни коду.
    </td>
  </tr>
</table>

## PSD

<p align="center">
  <img src="docs/screenshots/stage-7a-psd-open.png" alt="Пейзаж.psd у Photonux: шар «Сонце» в режимі «Екран» з непрозорістю 86 % і маскою, палітра «Маски»" width="100%">
  <br>
  <sub>PSD-файл: шар у режимі «Екран» з маскою, як його зберегли.</sub>
</p>

- **Відкриття:** шари, непрозорість, режими накладання, маски шарів. «Криві», «Рівні», «Яскравість/контраст», «Відтінок/насиченість» та «Інверсія» стають коригувальними шарами. Файли CMYK відкриваються з прозорістю шарів і переводяться в RGB.
- **Збереження:** ті самі елементи, коригувальні шари — як коригувальні, а не «спечені» пікселі. Параметр «Максимальна сумісність».
- **Нічого не губиться мовчки:** те, чого Photonux ще не вміє, перелічено в повідомленні після відкриття.
- **Поки ні:** групи шарів у PSD — наступний крок (етап 10б).

## Встановлення

### Fedora (RPM, рекомендовано)

1. Відкрийте сторінку [Releases](https://github.com/winnerYuriy/photonux/releases) і завантажте `photonux-<версія>-1.x86_64.rpm`.
2. Встановіть (потрібні системні бібліотеки `dnf` доставить сам):

```bash
sudo dnf install ./photonux-*.rpm
```

Photonux з'явиться в меню KDE («Графіка»), у пошуку й у «Відкрити за допомогою…» для JPG, PNG, PSD і `.pnx`.

- **Оновлення:** завантажте новіший RPM і виконайте ту саму команду.
- **Видалення:** `sudo dnf remove photonux`.
- Пакет не підписаний ключем, тому `dnf` напише «skipped OpenPGP checks» — це очікувано для файлу, завантаженого вручну.
- Якщо раніше ви робили ярлик для AppImage (див. нижче), видаліть його, щоб у меню не було двох Photonux: `rm ~/.local/share/applications/photonux.desktop`.

### Інші дистрибутиви (AppImage)

1. Відкрийте сторінку [Releases](https://github.com/winnerYuriy/photonux/releases) і завантажте `Photonux-<версія>-x86_64.AppImage`.
2. Зробіть файл виконуваним: у Dolphin — правий клік → «Властивості» → «Дозволи» → «Виконуваний», або в терміналі:

```bash
chmod +x Photonux-*.AppImage
./Photonux-*.AppImage
```

Python і бібліотеки вже всередині файлу, нічого додатково ставити не треба.

**Ярлик у меню KDE** (один раз, після завантаження):

```bash
mkdir -p ~/Applications && mv ~/Downloads/Photonux-*.AppImage ~/Applications/
cd ~/Applications
./Photonux-*.AppImage --appimage-extract photonux.svg >/dev/null
./Photonux-*.AppImage --appimage-extract photonux.desktop >/dev/null
install -Dm644 squashfs-root/photonux.svg ~/.local/share/icons/hicolor/scalable/apps/photonux.svg
sed "s|^Exec=.*|Exec=$(ls ~/Applications/Photonux-*.AppImage | tail -1) %F|" squashfs-root/photonux.desktop \
  > ~/.local/share/applications/photonux.desktop
rm -rf squashfs-root
```

(Або встановіть з Discover програму «Gear Lever» — вона робить те саме кліком.)

## Для розробки

### Запуск з коду (Fedora)

```bash
git clone git@github.com:winnerYuriy/photonux.git
cd photonux
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/photonux          # або: .venv/bin/python -m photonux
```

- **Тести:** `.venv/bin/pytest`
- **Точно ті версії, що в CI і збірці:** `.venv/bin/pip install --require-hashes -r requirements/dev.txt`, потім `.venv/bin/pip install --no-deps -e .`. Версії закріплено з хешами в `requirements/*.txt`, їх щотижня оновлює Dependabot; після зміни залежностей у `pyproject.toml` запустіть `scripts/update_requirements.sh` (потрібен `pip install pip-tools`).
- **Перевірки коду:** `ruff check` (правила — у `pyproject.toml`).
- **Типи:** `.venv/bin/mypy` перевіряє модулі зі списку `[tool.mypy] files` у `pyproject.toml`. Решта ще має зауваження; виправивши модуль, додайте його до списку.
- **Переклади:** після зміни текстів у коді запустіть `scripts/update_translations.sh` (потрібен активований `.venv`).
- **Зібрати у себе:** AppImage — `scripts/build_appimage.sh`, RPM — `sudo dnf install rpm-build binutils`, потім `scripts/build_rpm.sh`. Результат — у `dist/`.

### Новий випуск

GitHub → Releases → «Draft a new release» → тег з наступним номером (наприклад, `0.1.8` або `v0.1.8`) → «Publish release». За кілька хвилин AppImage і RPM з'являться у цьому випуску автоматично.

## Документація

| | |
|---|---|
| [Цілі](docs/GOALS.md) | що будуємо і для кого |
| [Гарячі клавіші](docs/SHORTCUTS.md) | таблиця відповідностей клавіш і пунктів меню |

Технологія: Python + PySide6 (Qt), NumPy, Pillow. Цільова система: Fedora (KDE Plasma).

## Подяки

- Іконки: [Tabler Icons](https://tabler.io/icons), ліцензія MIT (`src/photonux/resources/icons/TABLER-LICENSE.txt`).
- Читання й запис PSD — бібліотека [psd-tools](https://github.com/psd-tools/psd-tools), ліцензія MIT. Формули «Яскравість/контраст» і «Відтінок/насиченість» перенесено з неї ([THIRD_PARTY.md](THIRD_PARTY.md)).

## Ліцензія

Photonux — вільна програма. Її можна використовувати, вивчати, змінювати й поширювати за умовами [GNU General Public License версії 3](LICENSE) або, на ваш вибір, будь-якої новішої версії. Якщо ви поширюєте змінену версію, її код теж має бути відкритим за цією ліцензією. Сторонні бібліотеки й запозичений код мають власні ліцензії, див. [THIRD_PARTY.md](THIRD_PARTY.md).

<sub>Photonux — незалежний проєкт і не пов'язаний з виробниками інших графічних редакторів. «CS5» згадано лише для опису звичної розкладки.</sub>
