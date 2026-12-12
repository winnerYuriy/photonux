"""Головне вікно Photonux: меню, інструменти, панелі, полотно."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QSettings, QT_TRANSLATE_NOOP, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget, QLabel, QMainWindow, QMenu, QMessageBox, QTabWidget, QWidget,
)

from photonux.core.colors import ColorPair
from photonux.core.document import Document
from photonux.core.tools import Tool, ToolBox
from photonux.ui.canvas_view import CanvasView
from photonux.ui.options_bar import OptionsBar
from photonux.ui.panels.placeholder import PlaceholderPanel
from photonux.ui.toolbox import ToolboxWidget

# Збільшуйте, коли розкладка панелей змінюється несумісно:
# тоді збережена у користувача розкладка просто ігнорується.
LAYOUT_VERSION = 1

# Розмір тимчасового документа «Файл → Новий» (справжній діалог — етап 2)
NEW_DOCUMENT_SIZE = (1920, 1080)

TR = "MainWindow"

# Опис меню. Кожен пункт: (текст, гаряча клавіша, назва методу або None).
# Пункти без методу поки неактивні — вони з'являться на наступних етапах.
# "-" — роздільник; (назва, [пункти]) — підменю.
MENUS = [
    (QT_TRANSLATE_NOOP("MainWindow", "&File"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&New..."), "Ctrl+N", "new_document"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Open..."), "Ctrl+O", None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Close"), "Ctrl+W", "close_document"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Save"), "Ctrl+S", None),
        (QT_TRANSLATE_NOOP("MainWindow", "Save &As..."), "Shift+Ctrl+S", None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "E&xit"), "Ctrl+Q", "close"),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Edit"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&Undo"), "Ctrl+Z", None),
        (QT_TRANSLATE_NOOP("MainWindow", "Step &Forward"), "Shift+Ctrl+Z", None),
        (QT_TRANSLATE_NOOP("MainWindow", "Step &Backward"), "Alt+Ctrl+Z", None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Cu&t"), "Ctrl+X", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Copy"), "Ctrl+C", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Paste"), "Ctrl+V", None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Free &Transform"), "Ctrl+T", None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Pre&ferences..."), "Ctrl+K", None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Image"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&Adjustments"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Brightness/Contrast..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Levels..."), "Ctrl+L", None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Curves..."), "Ctrl+M", None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Hue/Saturation..."), "Ctrl+U", None),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Image &Size..."), "Alt+Ctrl+I", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Canvas Size..."), "Alt+Ctrl+C", None),
        (QT_TRANSLATE_NOOP("MainWindow", "Image &Rotation"), None, None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Layer"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&New Layer..."), "Shift+Ctrl+N", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Duplicate Layer..."), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "De&lete Layer"), None, None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Layer &Mask"), None, None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Merge Do&wn"), "Ctrl+E", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Flatten Image"), None, None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Select"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&All"), "Ctrl+A", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Deselect"), "Ctrl+D", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Reselect"), "Shift+Ctrl+D", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Inverse"), "Shift+Ctrl+I", None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "Fil&ter"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&Blur"), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Sharpen"), None, None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&View"), [
        (QT_TRANSLATE_NOOP("MainWindow", "Zoom &In"), "Ctrl+=", "zoom_in"),
        (QT_TRANSLATE_NOOP("MainWindow", "Zoom &Out"), "Ctrl+-", "zoom_out"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Fit on Screen"), "Ctrl+0", "fit_on_screen"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Actual Pixels"), "Ctrl+1", "actual_pixels"),
    ]),
    # Меню «Вікно» будується окремо: у ньому перемикачі панелей
    (QT_TRANSLATE_NOOP("MainWindow", "&Window"), None),
    (QT_TRANSLATE_NOOP("MainWindow", "&Help"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&About Photonux..."), None, "show_about"),
    ]),
]


def tr(text: str) -> str:
    return QCoreApplication.translate(TR, text)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("main_window")
        self.setWindowTitle("Photonux")
        self.resize(1400, 900)

        self.toolbox = ToolBox()
        self.colors = ColorPair()
        self._untitled_counter = 0

        self._build_central()
        self._build_options_bar()
        self._build_docks()
        self._build_status_bar()
        self._build_menus()
        self._build_shortcuts()

        self.toolbox.add_listener(self._on_tool_changed)
        self._on_tool_changed(self.toolbox.current)

        # Початкова розкладка — для «Скинути робоче середовище»
        self._default_state = self.saveState(LAYOUT_VERSION)
        self._restore_layout()

    # --- побудова вікна ---------------------------------------------------

    def _build_central(self) -> None:
        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._update_status())
        self.setCentralWidget(self.tabs)

    def _build_options_bar(self) -> None:
        self.options_bar = OptionsBar(self)
        self.addToolBar(Qt.TopToolBarArea, self.options_bar)

    def _make_dock(self, object_name: str, title: str, widget: QWidget,
                   area: Qt.DockWidgetArea) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(object_name)
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable
                         | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(area, dock)
        return dock

    def _build_docks(self) -> None:
        self.toolbox_widget = ToolboxWidget(self.toolbox, self.colors)
        self.tools_dock = self._make_dock("tools_dock", self.tr("Tools"),
                                          self.toolbox_widget, Qt.LeftDockWidgetArea)

        self.color_dock = self._make_dock(
            "color_dock", self.tr("Color"),
            PlaceholderPanel(self.tr("Color picker will appear here.")), Qt.RightDockWidgetArea)
        self.history_dock = self._make_dock(
            "history_dock", self.tr("History"),
            PlaceholderPanel(self.tr("History of changes will appear here.")), Qt.RightDockWidgetArea)
        self.layers_dock = self._make_dock(
            "layers_dock", self.tr("Layers"),
            PlaceholderPanel(self.tr("Layers will appear here.")), Qt.RightDockWidgetArea)

    def right_docks(self) -> list[QDockWidget]:
        return [self.color_dock, self.history_dock, self.layers_dock]

    def _build_status_bar(self) -> None:
        self.zoom_label = QLabel(self)
        self.size_label = QLabel(self)
        self.statusBar().addWidget(self.zoom_label)
        self.statusBar().addWidget(self.size_label)

    def _build_menus(self) -> None:
        for title, items in MENUS:
            menu = self.menuBar().addMenu(tr(title))
            if items is None:
                self._fill_window_menu(menu)
            else:
                self._fill_menu(menu, items)

    def _fill_menu(self, menu: QMenu, items: list) -> None:
        for item in items:
            if item == "-":
                menu.addSeparator()
                continue
            text, second, *rest = item
            if isinstance(second, list):  # підменю
                self._fill_menu(menu.addMenu(tr(text)), second)
                continue
            shortcut, handler = second, rest[0]
            action = menu.addAction(tr(text))
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            if handler:
                action.triggered.connect(lambda _=False, h=handler: getattr(self, h)())
            else:
                action.setEnabled(False)

    def _fill_window_menu(self, menu: QMenu) -> None:
        workspace = menu.addMenu(self.tr("&Workspace"))
        reset = workspace.addAction(self.tr("&Reset Workspace"))
        reset.triggered.connect(self.reset_workspace)
        menu.addSeparator()
        for widget in (self.tools_dock, self.options_bar, *self.right_docks()):
            menu.addAction(widget.toggleViewAction())

    def _build_shortcuts(self) -> None:
        """Однолітерні клавіші інструментів (V, M, B…) і кольорів (D, X)."""
        keys = sorted({group.key for group in self.toolbox.groups})
        for key in keys:
            for shift in (False, True):
                action = QAction(self)
                action.setShortcut(QKeySequence(("Shift+" if shift else "") + key))
                action.triggered.connect(
                    lambda _=False, k=key, s=shift: self.toolbox.handle_key(k, s))
                self.addAction(action)
        for key, method in (("D", self.colors.reset), ("X", self.colors.swap)):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(method)
            self.addAction(action)

    # --- інструменти ------------------------------------------------------

    def _on_tool_changed(self, tool: Tool) -> None:
        self.options_bar.show_tool(tool)
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_tool(tool.id)

    # --- документи --------------------------------------------------------

    def current_canvas(self) -> CanvasView | None:
        return self.tabs.currentWidget()

    def new_document(self) -> None:
        self._untitled_counter += 1
        name = self.tr("Untitled-%1").replace("%1", str(self._untitled_counter))
        canvas = CanvasView(Document(name, *NEW_DOCUMENT_SIZE), self.tabs)
        canvas.set_tool(self.toolbox.current.id)
        canvas.zoom_changed.connect(lambda _z, c=canvas: self._on_zoom_changed(c))
        index = self.tabs.addTab(canvas, "")
        self.tabs.setCurrentIndex(index)
        self._on_zoom_changed(canvas)
        canvas.setFocus()

    def close_document(self) -> None:
        if self.tabs.count():
            self._close_tab(self.tabs.currentIndex())

    def _close_tab(self, index: int) -> None:
        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)
        widget.deleteLater()
        self._update_status()

    def _on_zoom_changed(self, canvas: CanvasView) -> None:
        index = self.tabs.indexOf(canvas)
        if index >= 0:
            # Як у класичних редакторах: «Назва @ 100% (RGB/8)»
            self.tabs.setTabText(index, f"{canvas.document.name} @ {format_zoom(canvas.zoom)} (RGB/8)")
        self._update_status()

    def _update_status(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            self.zoom_label.setText("")
            self.size_label.setText("")
            return
        w, h = canvas.document.size()
        self.zoom_label.setText(format_zoom(canvas.zoom))
        self.size_label.setText(self.tr("%1 × %2 px").replace("%1", str(w)).replace("%2", str(h)))

    # --- меню «Перегляд» --------------------------------------------------

    def _with_canvas(self, method: str) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            getattr(canvas, method)()

    def zoom_in(self) -> None:
        self._with_canvas("zoom_in")

    def zoom_out(self) -> None:
        self._with_canvas("zoom_out")

    def fit_on_screen(self) -> None:
        self._with_canvas("fit_on_screen")

    def actual_pixels(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_zoom(1.0)

    # --- довідка ----------------------------------------------------------

    def show_about(self) -> None:
        QMessageBox.about(self, self.tr("About Photonux"),
                          self.tr("Photonux — raster image editor for Linux.\nIcons: Tabler Icons (MIT License)."))

    # --- розкладка панелей -----------------------------------------------

    def _restore_layout(self) -> None:
        settings = QSettings()
        geometry = settings.value("window/geometry")
        state = settings.value("window/state")
        if geometry is not None:
            self.restoreGeometry(geometry)
        if state is not None:
            self.restoreState(state, LAYOUT_VERSION)
        self.toolbox_widget.set_columns(int(settings.value("toolbox/columns", 1)))

    def save_layout(self) -> None:
        settings = QSettings()
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/state", self.saveState(LAYOUT_VERSION))
        settings.setValue("toolbox/columns", self.toolbox_widget.columns)
        settings.sync()

    def reset_workspace(self) -> None:
        """Вікно → Робоче середовище → Скинути."""
        self.restoreState(self._default_state, LAYOUT_VERSION)
        for dock in (self.tools_dock, *self.right_docks()):
            dock.setFloating(False)
            dock.show()
        self.options_bar.show()
        self.toolbox_widget.set_columns(1)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.save_layout()
        super().closeEvent(event)


def format_zoom(value: float) -> str:
    """0.5 → «50%», 2/3 → «66,67%» (два знаки після коми, якщо потрібно)."""
    percent = round(value * 100, 2)
    if percent == int(percent):
        return f"{int(percent)}%"
    return f"{percent:.2f}".rstrip("0").replace(".", ",") + "%"
