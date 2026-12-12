# Photonux

Растровий графічний редактор для Linux із розкладкою та логікою роботи класичних фоторедакторів (темний інтерфейс, інструменти ліворуч, шари й історія праворуч). Головна задача — ретуш фото: криві, штамп, маски шарів.

![Photonux, етап 1](docs/screenshots/stage-1.png)

## Встановлення з AppImage (рекомендовано)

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

GitHub → Releases → «Draft a new release» → тег `v0.1.3` (наступний номер) → «Publish release». За кілька хвилин AppImage з'явиться у цьому випуску автоматично.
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
- [Правила роботи для Claude](CLAUDE.md)

Технологія: Python + PySide6 (Qt). Цільова система: Fedora (KDE Plasma).

Іконки: [Tabler Icons](https://tabler.io/icons), ліцензія MIT (`src/photonux/resources/icons/TABLER-LICENSE.txt`).
