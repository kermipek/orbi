"""Uygulama girişi: sistem tepsisi simgesi ve main()."""

from __future__ import annotations

import sys
from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .config import _is_true, Config
from .constants import log
from .logs import banner, enable_faulthandler, install_excepthooks, setup_logging
from .tools.web import SEARCH_SETTINGS
from .ui.window import MascotWindow


def setup_tray(app: QApplication, win: MascotWindow) -> Optional[QSystemTrayIcon]:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon(QIcon(win.mascot.snapshot()), app)
    tray.setToolTip(str(win.cfg.get("mascot_name")))
    menu = QMenu()

    def toggle() -> None:
        if win.isVisible():
            win.hide()
        else:
            win.show()
            win.raise_()

    menu.addAction("Göster / Gizle", toggle)
    menu.addAction("Ayarlar…", win.open_settings)
    menu.addSeparator()
    menu.addAction("Çıkış", win.quit_app)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: toggle() if reason == QSystemTrayIcon.Trigger else None)
    tray._menu = menu  # type: ignore[attr-defined]  # GC'den koru
    tray.show()
    return tray


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--kontrol" in args:                     # kurulum denetimi: arayüz açmadan rapor ver
        from .selfcheck import run as run_selfcheck
        return run_selfcheck(args)
    cfg = Config()
    setup_logging(level=cfg.get("log_level"), to_file=_is_true(cfg.get("log_to_file")))
    install_excepthooks()
    enable_faulthandler()
    log.info(banner())
    try:
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("AI Maskot")

    try:
        SEARCH_SETTINGS["region"] = str(cfg.get("search_region") or "tr-tr")
        win = MascotWindow(cfg)
        win.show()
        win.activateWindow()
        win.input.setFocus()
        win.tray = setup_tray(app, win)  # type: ignore[attr-defined]
    except Exception:
        log.exception("Uygulama başlatılamadı")
        return 1
    return app.exec_()
