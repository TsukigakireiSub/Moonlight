from __future__ import annotations

import os
import ctypes
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _clean_stale_bundles():
    if not getattr(sys, "frozen", False):
        return
    cur = Path(getattr(sys, "_MEIPASS", ""))
    if not cur.name.startswith("_MEI"):
        return
    root = cur.parent
    if not root.is_dir():
        return
    import shutil
    import time

    now = time.time()
    for d in root.glob("_MEI*"):
        try:
            if d == cur or not d.is_dir():
                continue
            if now - d.stat().st_mtime < 120:
                continue
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass


def _probe_cli():
    from moonlight.presets import preset_dir
    from moonlight.tools import probe_version, resolve_tools
    tools = resolve_tools()
    for key, path in tools.items():
        ver = probe_version(key, path) if path else ""
        print(f"{key:<12} {path or '(未找到)'}" + (f"  [{ver}]" if ver else ""))
    print(f"{'preset':<12} {preset_dir()}")
    return 0


def main():
    _clean_stale_bundles()

    from moonlight import logbook
    logbook.setup()

    if "--probe" in sys.argv[1:]:
        return _probe_cli()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    from moonlight import APP_NAME
    from moonlight.ui.main_window import MainWindow, resource_path
    from moonlight.ui.theme import UI_FAMILY, apply_font
    from moonlight.ui.widgets import install_wheel_guard

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Moonlight")
    except Exception:
        pass
    apply_font(app, UI_FAMILY)
    install_wheel_guard()

    ic = resource_path("icon.png") or resource_path("icon.ico")
    if ic:
        app.setWindowIcon(QIcon(ic))

    from PySide6.QtCore import QTimer

    from moonlight.ui.splash import FADE_IN_MS, Splash

    splash = Splash(resource_path("splash.png") or resource_path("icon.png"))
    splash.show()
    splash.fade_in()
    deadline = time.time() + 0.12
    while time.time() < deadline:
        app.processEvents()

    t0 = time.time()
    win = MainWindow()

    args = sys.argv[1:]
    if "--shot" in args:
        i = args.index("--shot")
        out = args[i + 1] if i + 1 < len(args) else "shot.png"
        splash.hide()
        win.resize(1180, 780)
        win.show()

        def grab():
            pm = win.grab()
            pm.save(out)
            print(f"saved {out} {pm.width()}x{pm.height()}")
            app.quit()

        QTimer.singleShot(1200, grab)
        return app.exec()

    def _reveal():
        win.show()
        splash.fade_out()

    QTimer.singleShot(
        max(0, int(FADE_IN_MS + 40 - (time.time() - t0) * 1000)), _reveal)
    return app.exec()


if __name__ == "__main__":
    _rc = main()
    try:
        from moonlight import logbook as _lb
        _lb.cleanup()
    except Exception:
        pass
    sys.exit(_rc)
