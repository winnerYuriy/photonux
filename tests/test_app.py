"""Тести запуску: версія, іконка, «Про Photonux», швидка перевірка запуску."""

import subprocess
import sys

from photonux import __version__


def test_version_format():
    parts = __version__.split(".")
    assert len(parts) == 3 and all(p.isdigit() for p in parts)


def test_version_flag():
    out = subprocess.run([sys.executable, "-m", "photonux", "--version"],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0
    assert out.stdout.strip() == f"Photonux {__version__}"


def test_window_has_icon(window):
    assert not window.windowIcon().isNull()


def test_about_text_has_version(window):
    assert __version__ in window.about_text()


def test_smoke_test_starts_and_quits():
    """PHOTONUX_SMOKE_TEST=1: вікно відкривається й одразу закривається (для перевірки AppImage)."""
    env = {"QT_QPA_PLATFORM": "offscreen", "PHOTONUX_SMOKE_TEST": "1"}
    import os
    env = {**os.environ, **env}
    out = subprocess.run([sys.executable, "-m", "photonux"], env=env,
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert "Photonux smoke test OK" in out.stdout


def test_start_writes_log(tmp_path):
    """Під час запуску ставиться обробник помилок і з'являється журнал (знахідка 3в аудиту)."""
    import os
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PHOTONUX_SMOKE_TEST": "1",
           "XDG_DATA_HOME": str(tmp_path)}
    out = subprocess.run([sys.executable, "-m", "photonux"], env=env,
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    logs = list(tmp_path.rglob("photonux.log"))
    assert logs, "журнал не створено"
    assert f"Photonux {__version__}" in logs[0].read_text(encoding="utf-8")
