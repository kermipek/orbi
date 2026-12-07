"""Araçlar: sistem durumu, ekran görüntüsü, parlaklık ve ekran kilidi."""

from __future__ import annotations

import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import psutil
from PyQt5.QtCore import QStandardPaths

from ..constants import IS_MAC, IS_WIN
from ..util import new_mss, _clip, _norm, _run_cmd


def tool_get_system_status() -> dict:
    cpu = psutil.cpu_percent(interval=0.6)
    vm = psutil.virtual_memory()
    out: Dict[str, object] = {
        "cpu_yuzde": cpu,
        "cpu_cekirdek": psutil.cpu_count(logical=True),
        "ram_yuzde": vm.percent,
        "ram_kullanilan_gb": round(vm.used / 1024 ** 3, 2),
        "ram_toplam_gb": round(vm.total / 1024 ** 3, 2),
    }
    try:
        anchor = Path.home().anchor or "/"
        du = psutil.disk_usage(anchor)
        out["disk_yuzde"] = du.percent
        out["disk_bos_gb"] = round(du.free / 1024 ** 3, 1)
    except Exception:
        pass
    try:
        batt = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    except Exception:
        batt = None
    if batt is not None:
        out["pil_yuzde"] = round(batt.percent)
        out["sarj_oluyor"] = bool(batt.power_plugged)
        if batt.secsleft and batt.secsleft > 0 and not batt.power_plugged:
            out["kalan_sure_dk"] = int(batt.secsleft // 60)
    else:
        out["pil"] = "Pil bilgisi yok (masaüstü bilgisayar olabilir)."
    return out


def tool_take_screenshot() -> dict:
    try:
        import mss
        import mss.tools
    except ImportError:
        return {"hata": "'mss' kütüphanesi kurulu değil. Kurulum: pip install mss"}

    pictures = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
    base = Path(pictures) if pictures else Path.home()
    folder = base / "AI_Maskot_Ekran_Goruntuleri"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        folder = Path.home()
    path = folder / f"ekran_{datetime.now():%Y%m%d_%H%M%S}.png"
    with new_mss() as sct:
        shot = sct.grab(sct.monitors[0])  # tüm ekranlar
        mss.tools.to_png(shot.rgb, shot.size, output=str(path))
    return {"durum": "başarılı", "kayit_yolu": str(path), "boyut": f"{shot.size[0]}x{shot.size[1]}"}


def _powershell(script: str, timeout: int = 12) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=timeout, creationflags=flags)
    if res.returncode != 0:
        raise RuntimeError((res.stderr or res.stdout).strip()[:200] or "PowerShell hatası")
    return res.stdout


def _bright_get() -> int:
    try:                                                    # isteğe bağlı: harici monitörleri de destekler
        import screen_brightness_control as sbc
        vals = sbc.get_brightness()
        return int(vals[0] if isinstance(vals, (list, tuple)) else vals)
    except Exception:
        pass
    if IS_WIN:
        out = _powershell("(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness")
        return int(out.strip().splitlines()[0])
    if IS_MAC:
        m = re.search(r"brightness\s+([0-9.]+)", _run_cmd(["brightness", "-l"]))
        if m:
            return round(float(m.group(1)) * 100)
        raise RuntimeError("parlaklık okunamadı")
    m = re.search(r",(\d+)%,", _run_cmd(["brightnessctl", "-m"]))
    if m:
        return int(m.group(1))
    raise RuntimeError("parlaklık okunamadı")


def _bright_set(level: int) -> None:
    level = max(0, min(100, int(level)))
    try:
        import screen_brightness_control as sbc
        sbc.set_brightness(level)
        return
    except Exception:
        pass
    if IS_WIN:
        _powershell("(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
                    f".WmiSetBrightness(1,{level})")
    elif IS_MAC:
        _run_cmd(["brightness", f"{level / 100.0:.2f}"])
    else:
        _run_cmd(["brightnessctl", "set", f"{level}%"])


_BRIGHT_ACTIONS = {
    "get": "get", "durum": "get",
    "set": "set", "ayarla": "set",
    "up": "up", "increase": "up", "artir": "up", "yukselt": "up",
    "down": "down", "decrease": "down", "azalt": "down", "kis": "down",
}


def tool_control_brightness(action: str = "get", level: object = None) -> dict:
    act = _BRIGHT_ACTIONS.get(_norm(action))
    if not act:
        return {"hata": f"Geçersiz parlaklık işlemi: '{action}'. Geçerliler: get, set, up, down"}
    try:
        value: Optional[int] = None
        if level is not None and str(level).strip() != "":
            value = max(0, min(100, int(float(level))))
        current = _bright_get()
        if act == "get":
            return {"durum": "başarılı", "parlaklik": current}
        if act == "set":
            if value is None:
                return {"hata": "Parlaklık seviyesi (0-100) belirtilmedi."}
            _bright_set(value)
        else:
            step = value if value is not None else 10
            _bright_set(current + step if act == "up" else current - step)
        return {"durum": "başarılı", "parlaklik": _bright_get()}
    except (FileNotFoundError, RuntimeError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        return {"hata": ("Parlaklık ayarlanamadı. Windows'ta yalnızca dizüstü iç ekranı desteklenir; harici "
                         "monitör için: pip install screen-brightness-control "
                         f"(Linux'ta brightnessctl gerekir). Ayrıntı: {_clip(exc, 120)}")}


def tool_lock_screen() -> dict:
    try:
        if IS_WIN:
            import ctypes
            if not ctypes.windll.user32.LockWorkStation():
                return {"hata": "Ekran kilitlenemedi."}
        elif IS_MAC:
            _run_cmd(["pmset", "displaysleepnow"])           # parola 'hemen' isteniyorsa kilitler
        else:
            for cmd in (["loginctl", "lock-session"], ["xdg-screensaver", "lock"]):
                if shutil.which(cmd[0]):
                    _run_cmd(cmd)
                    break
            else:
                return {"hata": "Ekranı kilitlemek için loginctl ya da xdg-screensaver gerekir."}
    except subprocess.CalledProcessError as exc:
        return {"hata": f"Kilitleme komutu başarısız oldu: {exc}"}
    return {"durum": "başarılı"}
