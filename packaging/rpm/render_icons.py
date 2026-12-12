"""Намалювати PNG-іконки Photonux різних розмірів із SVG (для RPM).

KDE показує SVG, але в деяких місцях (панель задач, старі теми, Discover)
бере PNG потрібного розміру — тоді іконка чіткіша.
Запуск: python3 render_icons.py <photonux.svg> <тека для PNG>
Створює файли 16.png, 22.png, … 256.png.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

SIZES = (16, 22, 24, 32, 48, 64, 128, 256)


def render(svg: Path, out_dir: Path) -> None:
    """Зберегти PNG кожного розміру з SIZES у out_dir."""
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise SystemExit(f"Не вдалося прочитати {svg}")
    out_dir.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        image.save(str(out_dir / f"{size}.png"))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    app = QGuiApplication(sys.argv[:1])
    render(Path(sys.argv[1]), Path(sys.argv[2]))
