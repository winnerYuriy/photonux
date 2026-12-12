# Photonux

Растровий графічний редактор для Linux із розкладкою та логікою роботи класичних фоторедакторів (темний інтерфейс, інструменти ліворуч, шари й історія праворуч). Головна задача — ретуш фото: криві, штамп, маски шарів.

![Photonux, етап 1](docs/screenshots/stage-1.png)

## Встановлення і запуск (Fedora)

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
