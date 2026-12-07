"""Oturum açılışında otomatik başlatma: Windows (HKCU Run anahtarı) ve Linux (~/.config/autostart)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Tuple

from .constants import IS_MAC, IS_WIN, log, SCRIPT_DIR

APP_NAME = "AIMaskot"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _winreg():
    try:
        import winreg
        return winreg
    except ImportError:
        return None


def launcher_path() -> Path:
    return SCRIPT_DIR / "ai_maskot.py"


def python_executable() -> str:
    """Windows'ta konsol penceresi açmasın diye varsa pythonw.exe kullanılır."""
    exe = Path(sys.executable)
    if IS_WIN:
        pyw = exe.with_name("pythonw.exe")
        if pyw.exists():
            return str(pyw)
    return str(exe)


def command_line() -> str:
    return f'"{python_executable()}" "{launcher_path()}"'


def desktop_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "autostart" / "ai-maskot.desktop"


def is_supported() -> bool:
    if IS_WIN:
        return _winreg() is not None
    return not IS_MAC


def is_enabled() -> bool:
    try:
        if IS_WIN:
            reg = _winreg()
            if reg is None:
                return False
            key = reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY)
            try:
                value, _ = reg.QueryValueEx(key, APP_NAME)
            finally:
                reg.CloseKey(key)
            return bool(str(value).strip())
        if IS_MAC:
            return False
        return desktop_file().exists()
    except OSError:                                         # kayıt yok / erişilemiyor = kapalı
        return False


def set_enabled(on: bool) -> Tuple[bool, str]:
    """Otomatik başlatmayı açar/kapatır. Döndürür: (başarılı mı, kullanıcıya gösterilecek ileti)."""
    try:
        if IS_WIN:
            reg = _winreg()
            if reg is None:
                return False, "Bu sistemde Windows kayıt defteri kullanılamıyor."
            key = reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE)
            try:
                if on:
                    reg.SetValueEx(key, APP_NAME, 0, reg.REG_SZ, command_line())
                else:
                    try:
                        reg.DeleteValue(key, APP_NAME)
                    except FileNotFoundError:
                        pass
            finally:
                reg.CloseKey(key)
        elif IS_MAC:
            return False, "macOS için otomatik başlatma henüz desteklenmiyor."
        else:
            path = desktop_file()
            if on:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    "[Desktop Entry]\nType=Application\nName=AI Maskot\n"
                    f"Exec={command_line()}\nPath={SCRIPT_DIR}\nTerminal=false\n"
                    "X-GNOME-Autostart-enabled=true\n", encoding="utf-8")
            else:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
    except OSError as exc:
        log.warning("Otomatik başlatma ayarlanamadı: %s", exc)
        return False, f"Otomatik başlatma ayarlanamadı: {exc}"
    return True, "Açılışta otomatik başlatma açıldı." if on else "Açılışta otomatik başlatma kapatıldı."
