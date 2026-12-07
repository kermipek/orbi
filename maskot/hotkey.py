"""Genel kısayol: Windows'ta RegisterHotKey, diğer sistemlerde pynput."""

from __future__ import annotations

import re
from typing import Callable, Optional, Tuple

from PyQt5.QtCore import pyqtSignal, QAbstractNativeEventFilter, QObject
from PyQt5.QtWidgets import QApplication

from .constants import IS_WIN, log

try:
    from ctypes import wintypes
except Exception:  # pragma: no cover
    wintypes = None  # type: ignore[assignment]


HOTKEY_ID = 0xA11C
_MOD_ALT, _MOD_CTRL, _MOD_SHIFT, _MOD_WIN, _MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x0008, 0x4000
_WM_HOTKEY = 0x0312


def parse_hotkey(spec: object) -> Optional[Tuple[int, int]]:
    """'ctrl+alt+m' gibi metni (değiştirici bayrakları, sanal tuş kodu) çiftine çevirir; geçersizse None."""
    mods = 0
    vk: Optional[int] = None
    for tok in [t.strip().lower() for t in str(spec).split("+") if t.strip()]:
        if tok in ("ctrl", "control"):
            mods |= _MOD_CTRL
        elif tok == "alt":
            mods |= _MOD_ALT
        elif tok == "shift":
            mods |= _MOD_SHIFT
        elif tok in ("win", "super", "meta", "cmd"):
            mods |= _MOD_WIN
        elif vk is None:
            if tok == "space":
                vk = 0x20
            elif len(tok) == 1 and tok.isascii() and tok.isalnum():
                vk = ord(tok.upper())
            elif re.fullmatch(r"f([1-9]|1[0-2])", tok):
                vk = 0x70 + int(tok[1:]) - 1
            else:
                return None
        else:
            return None                                     # birden çok asıl tuş
    if vk is None or mods == 0:
        return None                                         # tek başına tuş genel kısayol olamaz
    return mods, vk


def _pynput_combo(spec: str) -> str:
    """Windows dışı sistemler için pynput biçimi: '<ctrl>+<space>'."""
    out = []
    for tok in [t.strip().lower() for t in spec.split("+") if t.strip()]:
        if tok in ("ctrl", "control"):
            out.append("<ctrl>")
        elif tok in ("alt", "shift"):
            out.append(f"<{tok}>")
        elif tok in ("win", "super", "meta", "cmd"):
            out.append("<cmd>")
        elif tok == "space" or re.fullmatch(r"f\d{1,2}", tok):
            out.append(f"<{tok}>")
        else:
            out.append(tok)
    return "+".join(out)


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    """Windows'ta WM_HOTKEY iletisini yakalar."""

    def __init__(self, callback: Callable[[], None]) -> None:
        super().__init__()
        self._cb = callback

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        try:
            if wintypes is not None and bytes(event_type) == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == _WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self._cb()
                    return True, 0
        except Exception:
            log.exception("Kısayol iletisi işlenemedi")
        return False, 0


class HotkeyManager(QObject):
    """Genel kısayol: Windows'ta yerel RegisterHotKey, diğer sistemlerde (kuruluysa) pynput."""
    triggered = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self._win_filter: Optional[_WinHotkeyFilter] = None
        self._listener = None
        self._registered = False

    def register(self, spec: str) -> bool:
        self.unregister()
        parsed = parse_hotkey(spec)
        if parsed is None:
            log.warning("Geçersiz kısayol: %r", spec)
            return False
        try:
            if IS_WIN:
                import ctypes
                if not ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, parsed[0] | _MOD_NOREPEAT, parsed[1]):
                    log.warning("Kısayol kaydedilemedi (başka bir uygulama kullanıyor olabilir): %s", spec)
                    return False
                self._win_filter = _WinHotkeyFilter(self.triggered.emit)
                QApplication.instance().installNativeEventFilter(self._win_filter)
            else:
                from pynput import keyboard                  # isteğe bağlı bağımlılık
                self._listener = keyboard.GlobalHotKeys({_pynput_combo(spec): self.triggered.emit})
                self._listener.start()
        except ImportError:
            log.warning("Genel kısayol için 'pip install pynput' gerekli.")
            return False
        except Exception:
            log.exception("Kısayol kaydedilemedi")
            return False
        self._registered = True
        return True

    def unregister(self) -> None:
        if not self._registered:
            return
        self._registered = False
        try:
            if IS_WIN:
                import ctypes
                ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
                if self._win_filter is not None:
                    QApplication.instance().removeNativeEventFilter(self._win_filter)
                self._win_filter = None
            elif self._listener is not None:
                self._listener.stop()
                self._listener = None
        except Exception:
            log.exception("Kısayol kaldırılamadı")
