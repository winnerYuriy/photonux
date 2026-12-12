# Налаштування PyInstaller: збирає Photonux разом із Python і бібліотеками в одну теку.
# Запуск: pyinstaller packaging/photonux.spec (див. scripts/build_appimage.sh)
from pathlib import Path

ROOT = Path(SPECPATH).parent
PKG = ROOT / "src" / "photonux"

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(PKG / "resources" / "icons"), "photonux/resources/icons"),
        (str(PKG / "i18n" / "photonux_uk.qm"), "photonux/i18n"),
    ],
    hiddenimports=["PySide6.QtSvg"],
    # Не тягнемо те, що Photonux не використовує (менший розмір)
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtWebEngineCore", "PySide6.QtMultimedia", "PySide6.Qt3DCore",
              "PySide6.QtPdf", "pytest", "pytestqt"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="photonux",
          console=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="photonux")
