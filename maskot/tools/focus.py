"""Araç: odak modu / Pomodoro (focus_mode)."""
from __future__ import annotations

from datetime import datetime

from ..constants import RUNTIME
from ..focus import MAX_BREAK_MIN, MAX_FOCUS_MIN, start_break, start_focus, status, stop
from ..util import _norm

_ACTIONS = {
    "start": "start", "baslat": "start", "odaklan": "start", "on": "start",
    "stop": "stop", "bitir": "stop", "dur": "stop", "durdur": "stop", "iptal": "stop", "kapat": "stop", "off": "stop",
    "break": "break", "mola": "break",
    "status": "status", "durum": "status", "kalan": "status",
}


def _cfg_num(key: str, default: float) -> float:
    cfg = RUNTIME.get("cfg")
    try:
        return float(cfg.get(key)) if cfg is not None else default
    except (TypeError, ValueError):
        return default


def _hhmm(dt: datetime) -> str:
    return f"{dt:%H:%M}"


def tool_focus_mode(action: str = "status", minutes: object = None) -> dict:
    act = _ACTIONS.get(_norm(action))
    if act is None:
        return {"hata": f"Geçersiz işlem: '{action}'. Geçerliler: start, stop, break, status"}

    if act in ("start", "break"):
        default = _cfg_num("focus_default_minutes", 25) if act == "start" else _cfg_num("focus_break_minutes", 5)
        limit = MAX_FOCUS_MIN if act == "start" else MAX_BREAK_MIN
        try:
            value = float(minutes) if minutes not in (None, "") else default
        except (TypeError, ValueError):
            return {"hata": "Süre (dakika) anlaşılamadı."}
        if not 0 < value <= limit:
            return {"hata": f"Süre 0 ile {limit} dakika arasında olmalı."}
        if act == "start":
            s = start_focus(value)
            return {"durum": "başarılı", "islem": "odak_basladi", "sure_dk": value,
                    "bitis": _hhmm(datetime.fromisoformat(s["ends"])), "tamamlanan_tur": s["completed"],
                    "not": "Odak süresince RAM/pil uyarıları susturulur; hatırlatıcılar çalmaya devam eder."}
        s = start_break(value)
        return {"durum": "başarılı", "islem": "mola_basladi", "sure_dk": value,
                "bitis": _hhmm(datetime.fromisoformat(s["ends"]))}

    if act == "stop":
        previous = stop()
        return {"durum": "başarılı", "islem": "bitirildi" if previous else "zaten_kapali"}

    st = status()
    if not st["active"]:
        return {"durum": "başarılı", "aktif": False, "tamamlanan_tur": st["completed"]}
    return {"durum": "başarılı", "aktif": True, "faz": "odak" if st["phase"] == "focus" else "mola",
            "kalan_dk": round(st["remaining_sec"] / 60, 1), "bitis": _hhmm(st["ends"]),
            "tamamlanan_tur": st["completed"]}
