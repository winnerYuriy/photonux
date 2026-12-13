# Photonux

Растровий графічний редактор для Linux із розкладкою та логікою роботи класичних фоторедакторів (темний інтерфейс, інструменти ліворуч, шари й історія праворуч). Головна задача — ретуш фото: криві, штамп, маски шарів.

![Photonux: шар із маскою та палітра «Маски»](docs/screenshots/stage-5a-mask.png)

Поточна версія — **0.1.3**. Інтерфейс українською, оформлення й гарячі клавіші — як у класичному редакторі зразка CS5.

## Що вже вміє

- **Вікно:** меню, панель інструментів ліворуч, панель параметрів угорі, палітри праворуч (відкріплюються й перетягуються, розкладка зберігається), вкладки документів, масштаб і прокрутка.
- **Файли:** новий документ; відкриття PNG, JPG, BMP, WebP, TIFF; збереження в PNG, JPG і власний формат `.pnx` (зберігає шари й маски).
- **Зображення:** поворот на 90°/180° і віддзеркалення полотна.
- **Історія:** багаторазове скасування й повтор, палітра «Історія».
- **Шари:** додати, видалити, дублювати, перейменувати, змінити порядок; видимість, непрозорість, 12 режимів накладання; об'єднання та зведення; групи шарів (Ctrl+G), обтравлювальні маски (Alt+Ctrl+G), вибір кількох шарів, колір шару.
- **Малювання:** пензель, олівець, гумка, заливка, піпетка; діалог «Вибір кольору» з «Бібліотеками кольорів»; палітри «Колір», «Зразки», «Пензель» (F5) і «Набори пензлів».
- **Виділення й трансформування:** прямокутне та овальне виділення, ласо й прямолінійне ласо, меню «Виділення»; переміщення, рамка (обрізка), вільне трансформування (Ctrl+T); вирізати, копіювати, вставити.
- **Маски:** маски шарів (малювання по масці, вимкнути, застосувати, видалити), Швидка маска (Q), палітра «Маски».
- **Ретуш:** штамп (S) — джерело через Alt+клік, режим «Вирівняно», палітра «Джерело клонування».

**Далі:** криві, рівні та інші корекції, згодом формат PSD. Повний план — у [docs/PLAN.md](docs/PLAN.md).

## Встановлення на Fedora (RPM, рекомендовано)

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

Зібрати RPM у себе на Fedora: `sudo dnf install rpm-build binutils`, потім `scripts/build_rpm.sh` → `dist/`.

## Встановлення з AppImage (інші дистрибутиви)

1. Відкрийте сторінку [Releases](https://github.com/winnerYuriy/photonux/releases) і завантажте `Photonux-<версія>-x86_64.AppImage`.
2. Зробіть файл виконуваним: у Dolphin — правий клік → «Властивості» → «Дозволи» → «Виконуваний», або в терміналі `chmod +x Photonux-*.AppImage`.
3. Запустіть подвійним кліком.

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

## Новий випуск

GitHub → Releases → «Draft a new release» → тег `0.1.4` (наступний номер; можна й з літерою: `v0.1.4`) → «Publish release». За кілька хвилин AppImage і RPM з'являться у цьому випуску автоматично.
Зібрати AppImage у себе: `scripts/build_appimage.sh` → `dist/`.

## Запуск з коду (для розробки, Fedora)

```bash
git clone git@github.com:winnerYuriy/photonux.git
cd photonux
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/photonux          # або: .venv/bin/python -m photonux
```

Тести: `.venv/bin/pytest`

Переклади: після зміни текстів у коді запустіть `scripts/update_translations.sh` (потрібен активований `.venv`).

- [Цілі](docs/GOALS.md)
- [План робіт](docs/PLAN.md)
- [Рішення та відповіді на питання](docs/QUESTIONS.md)
- [Вибір назви й ліцензії](docs/NAMES.md)
- [Гарячі клавіші](docs/SHORTCUTS.md)
- [Плани етапів](docs/stages/)
- [Правила роботи для Claude](CLAUDE.md)

Технологія: Python + PySide6 (Qt). Цільова система: Fedora (KDE Plasma).

Іконки: [Tabler Icons](https://tabler.io/icons), ліцензія MIT (`src/photonux/resources/icons/TABLER-LICENSE.txt`).

Формули «Яскравість/контраст» і «Відтінок/насиченість» перенесено з [psd-tools](https://github.com/psd-tools/psd-tools), ліцензія MIT ([THIRD_PARTY.md](THIRD_PARTY.md)).
