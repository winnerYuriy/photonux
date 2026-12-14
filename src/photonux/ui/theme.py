"""Темна тема інтерфейсу.

Усі кольори зібрані тут, щоб тему було легко змінити
(наприклад, додати світлу).
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

# Основні кольори теми
WINDOW = "#3c3c3c"        # тло вікна й панелей
PANEL_DARK = "#2e2e2e"    # тло списків, полів
PASTEBOARD = "#282828"    # тло навколо полотна
BORDER = "#1e1e1e"
TEXT = "#d4d4d4"
TEXT_DIM = "#8c8c8c"
HIGHLIGHT = "#4a6c9b"

STYLESHEET = f"""
QMainWindow::separator {{ background: {BORDER}; width: 3px; height: 3px; }}
QDockWidget {{ color: {TEXT}; font-size: 11px; }}
QDockWidget::title {{
    background: #333333; padding: 3px 6px; border-bottom: 1px solid {BORDER};
}}
QToolBar {{ background: {WINDOW}; border-bottom: 1px solid {BORDER}; spacing: 6px; padding: 2px; }}
QToolButton {{ border: 1px solid transparent; border-radius: 2px; padding: 3px; }}
QToolButton:hover {{ border-color: #5a5a5a; }}
QToolButton:checked {{ background: #222222; border-color: #111111; }}
QTabWidget::pane {{ border: none; background: {PASTEBOARD}; }}
QTabBar::tab {{
    background: #2f2f2f; color: {TEXT_DIM}; padding: 4px 10px;
    border: 1px solid {BORDER}; border-bottom: none;
}}
QTabBar::tab:selected {{ background: #4a4a4a; color: {TEXT}; }}
QStatusBar {{ background: {WINDOW}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ padding: 0 8px; }}
QMenuBar {{ background: {WINDOW}; color: {TEXT}; }}
QMenuBar::item:selected {{ background: {HIGHLIGHT}; }}
QMenu {{ background: #353535; color: {TEXT}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background: {HIGHLIGHT}; }}
QMenu::item:disabled {{ color: #6a6a6a; }}
"""


def apply_dark_theme(app: QApplication) -> None:
    """Увімкнути темну тему для всього застосунку."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(WINDOW))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor(PANEL_DARK))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(WINDOW))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(WINDOW))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#202020"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(HIGHLIGHT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6a6a6a"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)
