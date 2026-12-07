"""Araçlar: ses seviyesi ve medya tuşları (Windows/macOS/Linux)."""

from __future__ import annotations

import gc
import re
import shutil
import subprocess
from contextlib import contextmanager
from typing import Optional, Tuple

from ..constants import IS_MAC, IS_WIN
from ..util import _norm, _run_cmd


@contextmanager
def _win_volume():
    """Windows çekirdek ses uç noktasını (pycaw) güvenli biçimde açar/kapatır."""
    import comtypes
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    comtypes.CoInitialize()
    endpoint = None
    try:
        speakers = AudioUtilities.GetSpeakers()
        if hasattr(speakers, "EndpointVolume"):          # yeni pycaw sürümleri
            endpoint = speakers.EndpointVolume
        else:                                            # eski pycaw sürümleri
            iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            endpoint = cast(iface, POINTER(IAudioEndpointVolume))
        yield endpoint
    finally:
        endpoint = None
        gc.collect()
        comtypes.CoUninitialize()


def _vol_get() -> Tuple[int, bool]:
    if IS_WIN:
        with _win_volume() as ep:
            level = round(ep.GetMasterVolumeLevelScalar() * 100)
            muted = bool(ep.GetMute())
            del ep
        return int(level), muted
    if IS_MAC:
        level = int(_run_cmd(["osascript", "-e", "output volume of (get volume settings)"]).strip())
        muted = _run_cmd(["osascript", "-e", "output muted of (get volume settings)"]).strip() == "true"
        return level, muted
    if shutil.which("pactl"):
        m = re.search(r"(\d+)%", _run_cmd(["pactl", "get-sink-volume", "@DEFAULT_SINK@"]))
        muted = "yes" in _run_cmd(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]).lower()
        return int(m.group(1)) if m else 0, muted
    out = _run_cmd(["amixer", "sget", "Master"])
    m = re.search(r"\[(\d+)%\]", out)
    return int(m.group(1)) if m else 0, "[off]" in out


def _vol_set(level: int) -> None:
    level = max(0, min(100, int(level)))
    if IS_WIN:
        with _win_volume() as ep:
            ep.SetMasterVolumeLevelScalar(level / 100.0, None)
            del ep
    elif IS_MAC:
        _run_cmd(["osascript", "-e", f"set volume output volume {level}"])
    elif shutil.which("pactl"):
        _run_cmd(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])
    else:
        _run_cmd(["amixer", "sset", "Master", f"{level}%"])


def _vol_mute(flag: bool) -> None:
    if IS_WIN:
        with _win_volume() as ep:
            ep.SetMute(1 if flag else 0, None)
            del ep
    elif IS_MAC:
        _run_cmd(["osascript", "-e", f"set volume output muted {'true' if flag else 'false'}"])
    elif shutil.which("pactl"):
        _run_cmd(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if flag else "0"])
    else:
        _run_cmd(["amixer", "sset", "Master", "mute" if flag else "unmute"])


_VOLUME_ACTIONS = {
    "get": "get", "durum": "get",
    "set": "set", "ayarla": "set",
    "up": "up", "increase": "up", "artir": "up", "yukselt": "up",
    "down": "down", "decrease": "down", "azalt": "down", "kis": "down",
    "mute": "mute", "sustur": "mute", "sessize al": "mute",
    "unmute": "unmute", "sesi ac": "unmute",
    "toggle_mute": "toggle", "toggle": "toggle",
}


def tool_control_volume(action: str = "get", level: object = None) -> dict:
    act = _VOLUME_ACTIONS.get(_norm(action))
    if not act:
        return {"hata": f"Geçersiz ses işlemi: '{action}'. Geçerliler: get, set, up, down, mute, unmute, toggle_mute"}
    try:
        value: Optional[int] = None
        if level is not None and str(level).strip() != "":
            value = max(0, min(100, int(float(level))))

        current, muted = _vol_get()
        if act == "get":
            return {"durum": "başarılı", "ses_seviyesi": current, "sessiz": muted}

        if act == "set":
            if value is None:
                return {"hata": "Ses seviyesi (0-100) belirtilmedi."}
            _vol_set(value)
            if muted and value > 0:
                _vol_mute(False)
        elif act in ("up", "down"):
            step = value if value is not None else 10
            _vol_set(current + step if act == "up" else current - step)
        elif act == "mute":
            _vol_mute(True)
        elif act == "unmute":
            _vol_mute(False)
        elif act == "toggle":
            _vol_mute(not muted)

        current, muted = _vol_get()
        return {"durum": "başarılı", "ses_seviyesi": current, "sessiz": muted}
    except ImportError:
        return {"hata": "Windows ses kontrolü için gerekli: pip install pycaw comtypes"}
    except FileNotFoundError as exc:
        return {"hata": f"Ses aracı bulunamadı: {exc}. (Linux'ta pactl veya amixer gerekir.)"}
    except subprocess.CalledProcessError as exc:
        return {"hata": f"Ses komutu başarısız oldu: {exc}"}


_MEDIA_ACTIONS = {
    "play_pause": "play_pause", "play": "play_pause", "pause": "play_pause", "oynat": "play_pause",
    "duraklat": "play_pause", "toggle": "play_pause",
    "next": "next", "sonraki": "next", "ileri": "next",
    "previous": "previous", "prev": "previous", "onceki": "previous", "geri": "previous",
    "stop": "stop", "dur": "stop", "durdur": "stop",
}
_WIN_MEDIA_VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
_MAC_MEDIA_VERB = {"play_pause": "playpause", "next": "next track", "previous": "previous track", "stop": "pause"}


def _send_media_key(act: str) -> str:
    """Medya tuşunu işletim sistemine gönderir; hangi oynatıcının yanıt vereceği sistemin son medya oturumuna bağlıdır."""
    if IS_WIN:
        import ctypes
        user32 = ctypes.windll.user32
        vk = _WIN_MEDIA_VK[act]
        user32.keybd_event(vk, 0, 0x0001, 0)                 # KEYEVENTF_EXTENDEDKEY
        user32.keybd_event(vk, 0, 0x0001 | 0x0002, 0)        # ... | KEYEVENTF_KEYUP
        return "medya tuşu"
    if IS_MAC:
        for app in ("Spotify", "Music"):
            running = _run_cmd(["osascript", "-e", f'application "{app}" is running']).strip() == "true"
            if running:
                _run_cmd(["osascript", "-e", f'tell application "{app}" to {_MAC_MEDIA_VERB[act]}'])
                return app
        raise FileNotFoundError("Çalışan bir müzik uygulaması (Spotify/Music) bulunamadı")
    if shutil.which("playerctl"):
        _run_cmd(["playerctl", {"play_pause": "play-pause"}.get(act, act)])
        return "playerctl"
    if shutil.which("xdotool"):
        key = {"play_pause": "XF86AudioPlay", "next": "XF86AudioNext",
               "previous": "XF86AudioPrev", "stop": "XF86AudioStop"}[act]
        _run_cmd(["xdotool", "key", key])
        return "xdotool"
    raise FileNotFoundError("playerctl ya da xdotool")


def tool_media_control(action: str = "play_pause") -> dict:
    act = _MEDIA_ACTIONS.get(_norm(action))
    if not act:
        return {"hata": f"Geçersiz medya işlemi: '{action}'. Geçerliler: play_pause, next, previous, stop"}
    try:
        via = _send_media_key(act)
    except FileNotFoundError as exc:
        return {"hata": f"Medya kontrolü için gerekli araç bulunamadı: {exc}"}
    except subprocess.CalledProcessError as exc:
        return {"hata": f"Medya komutu başarısız oldu: {exc}"}
    return {"durum": "başarılı", "islem": act, "yontem": via,
            "not": "Komut gönderildi; çalan bir medya oynatıcı yoksa görünür bir etki olmaz."}
