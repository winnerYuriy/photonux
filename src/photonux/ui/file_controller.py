"""Файлові операції без вікна: відкрити, зберегти, закрити (ARCH-M9 аудиту).

Тут лише рішення: коли питати «Зберегти як», коли PNG чи JPEG зведе шари,
що робити з якістю JPEG і сумісністю PSD, як не загубити шари при
закритті. Самі питання ставить вікно (або заглушка в тестах) через FileUI,
тож контролер можна перевіряти без жодного віджета.

Тексти перекладаються в контексті "MainWindow", як і раніше у вікні.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from PySide6.QtCore import QCoreApplication

from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.i18n import fill
from photonux.io import formats, images, open_file, psd, save_file

# Розширення, у які «Зберегти» пише без «Зберегти як» (каталог форматів)
SAVE_EXTENSIONS = tuple(ext for fmt in formats.save_formats() for ext in fmt.extensions)


def _tr(text: str) -> str:
    return QCoreApplication.translate("MainWindow", text)


def flattens(document: Document, path: Path) -> bool:
    """Збереження у path зведе шари документа (PNG, JPEG, TIFF, BMP, GIF, Targa, WebP)."""
    return Path(path).suffix.lower() in images.SAVE_EXTENSIONS and images.loses_layers(document)


class FileUI(Protocol):
    """Що контролер просить у вікна: фонову роботу, питання і повідомлення."""

    def run_task(self, label: str, func: Callable[..., Any], *args: Any) -> Any: ...
    def ask_save_path(self, document: Document) -> Path | None: ...
    def ask_jpeg_quality(self) -> int | None: ...
    def ask_save_options(self, key: str) -> images.SaveOptions | None: ...
    def ask_profile_mismatch(self, file: str, profile: str) -> str | None: ...
    def ask_maximize_compatibility(self) -> bool | None: ...
    def confirm_lossy_save(self, name: str) -> bool: ...
    def ask_save_changes(self, name: str) -> str: ...
    def ask_close_without_layers(self, name: str, file: str) -> str: ...
    def show_error(self, text: str) -> None: ...
    def remember_file(self, path: Path) -> None: ...


class FileController:
    """Відкриття, збереження і закриття документів; питання — через ui."""

    def __init__(self, ui: FileUI) -> None:
        self.ui = ui
        self.flat_copy: Path | None = None   # останнє збереження було копією без шарів

    def open(self, path: Path) -> Document | None:
        """Прочитати файл у фоновому потоці. None — не вдалося (помилку показано)."""
        path = Path(path).resolve()
        if not formats.can_open(path):
            # Текст як у CS5 («…не розпізнає цей тип документа»)
            self.ui.show_error(fill(QCoreApplication.translate(
                "MainWindow", "Could not open “%1” because Photonux does not recognize "
                              "this type of document."), path.name))
            return None
        profile = images.PROFILE_CONVERT
        fmt = formats.format_for(path)
        if fmt is not None and fmt.reader == formats.READ_IMAGE:
            name = images.foreign_profile_name(path)
            if name is not None:
                # «Невідповідність вбудованого профілю», як у CS5; None — «Скасувати»
                choice = self.ui.ask_profile_mismatch(path.name, name)
                if choice is None:
                    return None
                profile = choice
        try:
            document = self.ui.run_task(fill(_tr("Opening “%1”…"), path.name), open_file, path,
                                        profile)
        except Exception as error:  # будь-яка помилка читання — повідомляємо, не падаємо
            self.ui.show_error(fill(_tr("Could not open “%1”:\n%2"), path.name, error))
            return None
        document.path = path
        self.ui.remember_file(path)
        return document

    def save(self, document: Document, history: History) -> bool:
        """Файл → Зберегти. False — збереження скасовано або не вдалося."""
        path = document.path
        if path is None or path.suffix.lower() not in SAVE_EXTENSIONS:
            return self.save_as(document, history)
        if flattens(document, path):
            # Шари в PNG/JPEG пропадуть: спершу спитати, куди зберегти (типово .pnx)
            return self.save_as(document, history)
        return self.write(document, history, path)

    def save_as(self, document: Document, history: History, path: Path | None = None) -> bool:
        """Файл → Зберегти як. Без path — спитати, куди."""
        if path is None:
            path = self.ui.ask_save_path(document)
            if path is None:
                return False
        return self.write(document, history, Path(path))

    def write(self, document: Document, history: History, path: Path) -> bool:
        """Записати документ у path, спершу поставивши потрібні питання."""
        # Перезапис оригіналу, з якого при відкритті щось прибрано (PSD, 16-бітний PNG…)
        if (document.import_notes
                and document.path is not None and path.resolve() == document.path.resolve()
                and not self.ui.confirm_lossy_save(document.name)):
            return False
        quality = images.DEFAULT_JPEG_QUALITY
        options = None
        fmt = formats.format_for(path)
        key = fmt.key if fmt is not None else ""
        if key == "jpeg":
            asked_quality = self.ui.ask_jpeg_quality()
            if asked_quality is None:
                return False
            quality = asked_quality
        elif key in images.OPTION_FORMATS:
            # Вікно «Параметри TIFF / BMP / GIF / Targa / WebP», як у CS5
            options = self.ui.ask_save_options(key)
            if options is None:
                return False
        maximize = True
        if path.suffix.lower() == psd.EXTENSION:
            asked_maximize = self.ui.ask_maximize_compatibility()
            if asked_maximize is None:
                return False
            maximize = asked_maximize
        try:
            self.ui.run_task(fill(_tr("Saving “%1”…"), path.name),
                             save_file, document, path, quality, maximize, options)
        except Exception as error:
            self.ui.show_error(fill(_tr("Could not save “%1”:\n%2"), path.name, error))
            return False
        self.ui.remember_file(path)
        self.flat_copy = path if flattens(document, path) else None
        if self.flat_copy is not None:
            # Це лише копія без шарів: документ лишається незбереженим і зі своєю назвою,
            # щоб при закритті Photonux спитав і шари не пропали
            return True
        document.path = path.resolve()
        document.name = path.name
        document.import_notes = []  # у збереженому файлі вже нічого не втрачено
        history.mark_saved()
        return True

    def may_close(self, document: Document, history: History) -> bool:
        """Чи можна закрити документ. Незбережені зміни — спитати; False — «Скасувати»."""
        if not history.dirty:
            return True
        answer = self.ui.ask_save_changes(document.name)
        if answer != "save":
            return answer == "discard"
        saved = self.save(document, history)
        # PNG чи JPEG пишуть лише зведену копію: документ лишається незбереженим.
        # Не закриваємо мовчки, а питаємо, поки шари не збережено або їх не відкинуто.
        while saved and history.dirty and self.flat_copy is not None:
            answer = self.ui.ask_close_without_layers(document.name, self.flat_copy.name)
            if answer != "save":
                return answer == "discard"
            saved = self.save_as(document, history)
        return saved
