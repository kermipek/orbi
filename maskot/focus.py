"""Odak modu / Pomodoro: süre mantığı (Qt'den bağımsız; durum ~/.ai_maskot/focus.json'da saklanır)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from .constants import FOCUS_PATH
from .util import _load_json, _save_json, _store_lock

MAX_FOCUS_MIN = 180
MAX_BREAK_MIN = 120
STALE_HOURS = 4          # bu kadar süre etkinlik yoksa tamamlanan tur sayacı sıfırlanır


def _now(now: Optional[datetime]) -> datetime:
    return (now or datetime.now()).replace(microsecond=0)


def _load() -> dict:
    data = _load_json(FOCUS_PATH, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("session", None)
    data.setdefault("completed", 0)
    data.setdefault("updated", None)
    return data


def _save(data: dict, now: datetime) -> None:
    data["updated"] = now.isoformat(timespec="seconds")
    _save_json(FOCUS_PATH, data)


def _parse(value) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def start_focus(minutes: float, now: Optional[datetime] = None) -> dict:
    """Yeni bir odak turu başlatır; varsa süren oturumun yerini alır."""
    now = _now(now)
    minutes = max(0.01, min(float(minutes), MAX_FOCUS_MIN))
    with _store_lock:
        data = _load()
        last = _parse(data.get("updated"))
        if last is not None and now - last > timedelta(hours=STALE_HOURS):
            data["completed"] = 0                              # uzun ara: tur sayacını sıfırla
        data["session"] = {"phase": "focus", "started": now.isoformat(timespec="seconds"),
                           "ends": (now + timedelta(seconds=round(minutes * 60))).isoformat(timespec="seconds"),
                           "minutes": minutes, "long": False}
        _save(data, now)
        return dict(data["session"], completed=data["completed"])


def start_break(minutes: float, long: bool = False, now: Optional[datetime] = None) -> dict:
    now = _now(now)
    minutes = max(0.01, min(float(minutes), MAX_BREAK_MIN))
    with _store_lock:
        data = _load()
        data["session"] = {"phase": "break", "started": now.isoformat(timespec="seconds"),
                           "ends": (now + timedelta(seconds=round(minutes * 60))).isoformat(timespec="seconds"),
                           "minutes": minutes, "long": bool(long)}
        _save(data, now)
        return dict(data["session"], completed=data["completed"])


def stop(now: Optional[datetime] = None) -> Optional[dict]:
    """Oturumu bitirir ve tur sayacını sıfırlar. Önceki oturumu (yoksa None) döndürür."""
    now = _now(now)
    with _store_lock:
        data = _load()
        previous = data.get("session")
        data["session"] = None
        data["completed"] = 0
        _save(data, now)
        return previous


def status(now: Optional[datetime] = None) -> dict:
    now = _now(now)
    with _store_lock:
        data = _load()
    s = data.get("session")
    ends = _parse(s.get("ends")) if isinstance(s, dict) else None
    if ends is None:
        return {"active": False, "phase": None, "remaining_sec": 0, "ends": None,
                "completed": int(data.get("completed") or 0)}
    return {"active": True, "phase": s.get("phase"), "remaining_sec": max(0.0, (ends - now).total_seconds()),
            "ends": ends, "minutes": s.get("minutes"), "long": bool(s.get("long")),
            "completed": int(data.get("completed") or 0)}


def is_focus_active(now: Optional[datetime] = None) -> bool:
    """Odak turu sürüyor mu? (Mola ve bitmiş süre 'aktif' sayılmaz; uyarılar yeniden açılır.)"""
    st = status(now)
    return bool(st["active"] and st["phase"] == "focus" and st["remaining_sec"] > 0)


def pop_finished(now: Optional[datetime], break_min: float, long_break_min: float,
                 rounds_before_long: int = 4, auto_break: bool = True) -> Optional[dict]:
    """Süresi dolan oturumu işler ve olayı döndürür: focus_done | break_done | None."""
    now = _now(now)
    rounds = max(1, int(rounds_before_long))
    with _store_lock:
        data = _load()
        s = data.get("session")
        if not isinstance(s, dict):
            return None
        ends = _parse(s.get("ends"))
        if ends is None:                                       # bozuk kaydı temizle
            data["session"] = None
            _save(data, now)
            return None
        if ends > now:
            return None
        overdue = (now - ends).total_seconds()
        if s.get("phase") == "focus":
            data["completed"] = int(data.get("completed") or 0) + 1
            n = data["completed"]
            is_long = n % rounds == 0
            minutes = float(long_break_min if is_long else break_min)
            event = {"event": "focus_done", "completed": n, "long": is_long,
                     "break_minutes": minutes, "auto_break": bool(auto_break), "overdue": overdue}
            if auto_break:
                data["session"] = {"phase": "break", "started": now.isoformat(timespec="seconds"),
                                   "ends": (now + timedelta(seconds=round(minutes * 60))).isoformat(timespec="seconds"),
                                   "minutes": minutes, "long": is_long}
            else:
                data["session"] = None
        else:
            was_long = bool(s.get("long"))
            event = {"event": "break_done", "long": was_long, "overdue": overdue}
            if was_long:
                data["completed"] = 0
            data["session"] = None
        _save(data, now)
        return event
