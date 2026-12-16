# Налаштування PyInstaller: збирає Photonux разом із Python і бібліотеками в одну теку.
# Запуск: pyinstaller packaging/photonux.spec (див. scripts/build_bundle.sh)
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
PKG = ROOT / "src" / "photonux"

sys.path.insert(0, str(ROOT / "packaging"))
from host_libs import without_host_libraries  # noqa: E402
from third_party_licenses import license_datas  # noqa: E402

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(PKG / "resources" / "icons"), "photonux/resources/icons"),
        (str(PKG / "i18n" / "photonux_uk.qm"), "photonux/i18n"),
        # Ліцензія Photonux (GPL-3.0) і ліцензії стороннього коду (MIT вимагає класти їх разом із програмою)
        (str(ROOT / "LICENSE"), "."),
        (str(ROOT / "THIRD_PARTY.md"), "."),
        # Тексти ліцензій вкладених бібліотек (Qt/PySide6 — LGPL-3.0, NumPy, Pillow…) → licenses/
        *license_datas(),
    ],
    # _median — модуль на C (медіана), імпортується в try, тож назвемо його явно
    hiddenimports=["PySide6.QtSvg", "photonux.core._median"],
    # Не тягнемо те, що Photonux не використовує (менший розмір)
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtWebEngineCore", "PySide6.QtMultimedia", "PySide6.Qt3DCore",
              "PySide6.QtPdf", "pytest", "pytestqt"],
    noarchive=False,
)
# Системні бібліотеки (XKB, GLib, GTK, X11…) беремо з системи користувача — див. host_libs.py
a.binaries = without_host_libraries(a.binaries)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="photonux",
          console=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="photonux")
