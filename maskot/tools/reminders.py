"""Araçlar: hatırlatıcı, alarm ve zamanlayıcı."""

from __future__ import annotations

import re
from datetime import datetime, time as dtime, timedelta
from typing import List, Optional, Tuple

from ..constants import REMINDERS_PATH
from ..util import _clip, _fmt_dt, _load_json, _norm, _save_json, _store_lock


def tool_set_reminder(message: str, minutes_from_now: object = None, time_of_day: object = None,
                      date: object = None, repeat: str = "none") -> dict:
    msg = _clip(message, 200)
    if not msg:
        return {"hata": "Hatırlatma metni boş."}
    now = datetime.now().replace(microsecond=0)
    rep = "daily" if _norm(repeat) in ("daily", "gunluk", "her gun") else "none"

    due: Optional[datetime] = None
    if minutes_from_now not in (None, ""):
        try:
            mins = float(minutes_from_now)
        except (TypeError, ValueError):
            return {"hata": "Dakika sayısı anlaşılamadı."}
        if not 0 < mins <= 60 * 24 * 365:
            return {"hata": "Süre 0'dan büyük ve en fazla 1 yıl olmalı."}
        due = now + timedelta(seconds=round(mins * 60))
    elif time_of_day not in (None, ""):
        m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(time_of_day))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return {"hata": "Saat 'SS:DD' (24 saatlik) biçiminde olmalı."}
        day = now.date()
        if date not in (None, ""):
            try:
                day = datetime.strptime(str(date).strip(), "%Y-%m-%d").date()
            except ValueError:
                return {"hata": "Tarih 'YYYY-AA-GG' biçiminde olmalı."}
        due = datetime.combine(day, dtime(int(m.group(1)), int(m.group(2))))
        if due <= now:
            if date in (None, ""):
                due += timedelta(days=1)                   # bugün geçtiyse yarına kur
            else:
                return {"hata": "Belirtilen tarih ve saat geçmişte."}
    else:
        return {"hata": "Süre (minutes_from_now) ya da saat (time_of_day) belirtilmeli."}

    with _store_lock:
        items = _load_json(REMINDERS_PATH, [])
        if len(items) >= 50:
            return {"hata": "En fazla 50 hatırlatıcı kurulabilir."}
        rid = max([int(i.get("id", 0)) for i in items] + [0]) + 1
        items.append({"id": rid, "message": msg, "due": due.isoformat(timespec="seconds"), "repeat": rep})
        _save_json(REMINDERS_PATH, items)
    return {"durum": "başarılı", "id": rid, "mesaj": msg, "zaman": _fmt_dt(due),
            "tekrar": "her gün" if rep == "daily" else "yok"}


def _load_reminders() -> List[dict]:
    items = _load_json(REMINDERS_PATH, [])
    return sorted(items, key=lambda i: str(i.get("due", "")))


def tool_list_reminders() -> dict:
    with _store_lock:
        items = _load_reminders()
    out = []
    for i in items:
        try:
            when = _fmt_dt(datetime.fromisoformat(i["due"]))
        except Exception:
            when = str(i.get("due"))
        out.append({"id": i.get("id"), "mesaj": i.get("message"), "zaman": when,
                    "tekrar": "her gün" if i.get("repeat") == "daily" else "yok"})
    return {"durum": "başarılı", "adet": len(out), "hatirlaticilar": out}


def tool_cancel_reminder(query: str) -> dict:
    q = _norm(query)
    if not q:
        return {"hata": "Hangi hatırlatıcının iptal edileceği belirtilmedi."}
    with _store_lock:
        items = _load_json(REMINDERS_PATH, [])
        if q in ("hepsi", "hepsini", "tumu", "tumunu", "all"):
            keep: List[dict] = []
        elif q.isdigit():
            keep = [i for i in items if str(i.get("id")) != q]
        else:
            keep = [i for i in items if q not in _norm(i.get("message", ""))]
        removed = len(items) - len(keep)
        if removed:
            _save_json(REMINDERS_PATH, keep)
    if not removed:
        return {"hata": "Eşleşen bir hatırlatıcı bulunamadı."}
    return {"durum": "başarılı", "iptal_edilen": removed}


def pop_due_reminders(now: datetime) -> List[Tuple[str, float]]:
    """Zamanı gelen hatırlatıcıları (mesaj, gecikme_sn) döndürür; tek seferlikleri siler, günlükleri ertesi güne taşır."""
    out: List[Tuple[str, float]] = []
    with _store_lock:
        items = _load_json(REMINDERS_PATH, [])
        if not items:
            return out
        keep: List[dict] = []
        changed = False
        for it in sorted(items, key=lambda i: str(i.get("due", ""))):
            try:
                due = datetime.fromisoformat(it["due"])
            except Exception:
                changed = True                              # bozuk kaydı at
                continue
            if due <= now:
                out.append((str(it.get("message", "")), (now - due).total_seconds()))
                changed = True
                if it.get("repeat") == "daily":
                    while due <= now:
                        due += timedelta(days=1)
                    it["due"] = due.isoformat(timespec="seconds")
                    keep.append(it)
            else:
                keep.append(it)
        if changed:
            _save_json(REMINDERS_PATH, keep)
    return out
