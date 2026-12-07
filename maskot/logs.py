"""Günlük dosyası ve çökme kaydı: ~/.ai_maskot/maskot.log (döner) ve crash.log."""
from __future__ import annotations

import faulthandler
import logging
import platform
import re
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import List, Optional

from .constants import APP_DIR, CRASH_PATH, LOG_PATH, log

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
MAX_LOG_BYTES = 1_000_000
BACKUPS = 3
MAX_CRASH_BYTES = 200_000
_TAG = "_maskot_handler"
_crash_file = None


def _level(name: object) -> int:
    value = getattr(logging, str(name).strip().upper(), None)
    return value if isinstance(value, int) else logging.INFO


def setup_logging(level: object = "INFO", to_file: bool = True, path: Path = LOG_PATH,
                  console: bool = True) -> Optional[Path]:
    """Konsol ve (isteğe bağlı) dönen günlük dosyası kurar. Tekrar çağrılırsa eski işleyicilerin yerini alır.

    Döndürür: günlük dosyasının yolu (dosya kullanılamıyorsa None).
    """
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, _TAG, False):
            root.removeHandler(h)
            h.close()
    lvl = _level(level)
    root.setLevel(lvl)
    formatter = logging.Formatter(FORMAT)

    if console and sys.stderr is not None:                 # pythonw ile açılınca stderr yoktur
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        setattr(handler, _TAG, True)
        root.addHandler(handler)

    result: Optional[Path] = None
    if to_file:
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            fh = RotatingFileHandler(path, maxBytes=MAX_LOG_BYTES, backupCount=BACKUPS, encoding="utf-8")
            fh.setFormatter(formatter)
            setattr(fh, _TAG, True)
            root.addHandler(fh)
            result = path
        except OSError as exc:
            log.warning("Günlük dosyası açılamadı (%s): %s", path, exc)
    for noisy in ("urllib3", "charset_normalizer", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return result


def install_excepthooks() -> None:
    """Yakalanmamış hataları günlüğe yazar. PyQt5, özel bir excepthook varken slot hatalarında
    uygulamayı çökertmez (varsayılan davranış qFatal ile kapatmaktır)."""
    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("Yakalanmamış hata", exc_info=(exc_type, exc, tb))

    sys.excepthook = hook
    if hasattr(threading, "excepthook"):
        def thread_hook(args) -> None:
            name = args.thread.name if args.thread else "?"
            log.critical("İş parçacığında yakalanmamış hata (%s)", name,
                         exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        threading.excepthook = thread_hook


def enable_faulthandler(path: Path = CRASH_PATH) -> bool:
    """Qt/C katmanındaki ani çökmelerin izini crash.log'a yazar."""
    global _crash_file
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        mode = "w" if path.exists() and path.stat().st_size > MAX_CRASH_BYTES else "a"
        _crash_file = open(path, mode, encoding="utf-8")
        faulthandler.enable(file=_crash_file, all_threads=True)
        return True
    except (OSError, RuntimeError, ValueError) as exc:
        log.warning("Çökme kaydı açılamadı: %s", exc)
        return False


def banner() -> str:
    try:
        from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
        qt = f"Qt {QT_VERSION_STR}, PyQt {PYQT_VERSION_STR}"
    except Exception:  # noqa: BLE001
        qt = "Qt ?"
    from . import __version__
    return (f"AI Maskot {__version__} başlıyor · Python {platform.python_version()} · {qt} · "
            f"{platform.system()} {platform.release()}")


_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} (\d{2}:\d{2}:\d{2}),\d+ ")
_PROBLEM = re.compile(r" (WARNING|ERROR|CRITICAL) ")


def last_problems(path: Path = LOG_PATH, n: int = 3) -> str:
    """Günlüğün sonundaki son n uyarı/hata satırını kısa biçimde döndürür (yoksa boş metin)."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            f.seek(max(0, size - 65536))
            tail = f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    rows: List[str] = []
    for line in tail.splitlines():
        if _PROBLEM.search(line):
            m = _STAMP.match(line)
            text = line[m.end():] if m else line
            rows.append((f"{m.group(1)} " if m else "") + text.replace("ai_maskot: ", "", 1)[:140])
    return "\n".join(rows[-n:])
