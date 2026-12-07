"""Araçlar: yapılacaklar listesi (add_todo, list_todos, complete_todo, delete_todo)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Dict, List, Optional

from ..constants import TODOS_PATH
from ..util import _clip, _load_json, _norm, _save_json, _store_lock, TR_MONTHS
from .reminders import tool_cancel_reminder, tool_set_reminder

MAX_OPEN_TODOS = 200
LIST_LIMIT = 30
_DONE_WORDS = ("tamamlananlar", "tamamlanan", "bitenler", "bitenleri", "biten", "completed", "done")
_ALL_WORDS = ("hepsi", "hepsini", "tumu", "tumunu", "all")


def _today(today: Optional[date] = None) -> date:
    return today or datetime.now().date()


def _load() -> List[dict]:
    items = _load_json(TODOS_PATH, [])
    return [i for i in items if isinstance(i, dict) and i.get("text")] if isinstance(items, list) else []


def _due(item: dict) -> Optional[date]:
    try:
        return date.fromisoformat(item["due"]) if item.get("due") else None
    except (TypeError, ValueError):
        return None


def day_label(d: Optional[date], today: Optional[date] = None) -> Optional[str]:
    """'bugün' / 'yarın' / 'dün' ya da '28 Ekim' gibi kısa tarih metni."""
    if d is None:
        return None
    delta = (d - _today(today)).days
    if delta == 0:
        return "bugün"
    if delta == 1:
        return "yarın"
    if delta == -1:
        return "dün"
    return f"{d.day} {TR_MONTHS[d.month - 1]}"


def _sort_key(item: dict):
    d = _due(item)
    return (d is None, d or date.max, int(item.get("id", 0)))


def open_todos(today: Optional[date] = None) -> List[dict]:
    """Açık işler: son tarihi olanlar tarih sırasıyla (gecikenler başta), sonra tarihsizler."""
    with _store_lock:
        items = _load()
    return sorted((i for i in items if not i.get("done")), key=_sort_key)


def done_today(today: Optional[date] = None) -> List[dict]:
    t = _today(today).isoformat()
    with _store_lock:
        items = _load()
    return [i for i in items if i.get("done") and str(i.get("done_at", ""))[:10] == t]


def todo_stats(today: Optional[date] = None) -> dict:
    t = _today(today)
    opened = open_todos(t)
    dues = [_due(i) for i in opened]
    return {"open": len(opened),
            "due_today": sum(1 for d in dues if d == t),
            "overdue": sum(1 for d in dues if d is not None and d < t),
            "done_today": len(done_today(t))}


def _public(item: dict, today: date) -> dict:
    d = _due(item)
    out = {"id": item["id"], "metin": item["text"], "tamam": bool(item.get("done")),
           "gecikmis": bool(d and d < today and not item.get("done"))}
    if d:
        out["son_tarih"] = day_label(d, today)
    return out


def _find(items: List[dict], query: str, only_open: bool) -> List[dict]:
    q = _norm(query)
    pool = [i for i in items if not (only_open and i.get("done"))]
    if q.isdigit():
        return [i for i in pool if str(i.get("id")) == q]
    return [i for i in pool if q and q in _norm(i.get("text", ""))]


def _ambiguous(matches: List[dict]) -> dict:
    names = ", ".join(f"#{i['id']} {_clip(i['text'], 40)}" for i in matches[:5])
    return {"hata": f"Birden fazla eşleşme var: {names}. Numarasını belirt."}


def _drop_reminder(item: dict) -> None:
    rid = item.get("reminder_id")
    if rid:
        tool_cancel_reminder(str(rid))                 # bağlı hatırlatıcı varsa iptal et (hata önemsiz)


def tool_add_todo(text: str, due_date: object = None, remind_time: object = None) -> dict:
    t = _clip(text, 200)
    if not t:
        return {"hata": "Yapılacak iş metni boş."}
    due: Optional[date] = None
    if due_date not in (None, ""):
        try:
            due = datetime.strptime(str(due_date).strip(), "%Y-%m-%d").date()
        except ValueError:
            return {"hata": "Son tarih 'YYYY-AA-GG' biçiminde olmalı."}
    with _store_lock:
        if sum(1 for i in _load() if not i.get("done")) >= MAX_OPEN_TODOS:
            return {"hata": f"En fazla {MAX_OPEN_TODOS} açık iş tutulabilir."}

    reminder_id = reminder_when = reminder_err = None
    if remind_time not in (None, ""):
        res = tool_set_reminder(message=f"Yapılacak: {t}", time_of_day=remind_time,
                                date=due.isoformat() if due else None)
        if res.get("hata"):
            reminder_err = res["hata"]
        else:
            reminder_id, reminder_when = res.get("id"), res.get("zaman")

    with _store_lock:
        items = _load()
        tid = max([int(i.get("id", 0)) for i in items] + [0]) + 1
        items.append({"id": tid, "text": t, "due": due.isoformat() if due else None, "done": False,
                      "created": datetime.now().isoformat(timespec="seconds"), "done_at": None,
                      "reminder_id": reminder_id})
        _save_json(TODOS_PATH, items)
    out: Dict[str, object] = {"durum": "başarılı", "id": tid, "metin": t}
    if due:
        out["son_tarih"] = day_label(due)
    if reminder_when:
        out["hatirlatici"] = reminder_when
    if reminder_err:
        out["hatirlatici_hata"] = reminder_err
    return out


def tool_list_todos(scope: str = "open") -> dict:
    sc = _norm(scope or "open")
    today = _today()
    with _store_lock:
        items = _load()
    opened = sorted((i for i in items if not i.get("done")), key=_sort_key)
    done = sorted((i for i in items if i.get("done")), key=lambda i: str(i.get("done_at", "")), reverse=True)
    if sc in ("today", "bugun"):
        shown, kind = [i for i in opened if (_due(i) or date.max) <= today], "bugun"
    elif sc in ("done", "tamam", "tamamlanan") or sc in _DONE_WORDS:
        shown, kind = done, "tamamlanan"
    elif sc in _ALL_WORDS:
        shown, kind = opened + done, "tumu"
    else:
        shown, kind = opened, "acik"
    stats = todo_stats(today)
    out: Dict[str, object] = {
        "durum": "başarılı", "kapsam": kind, "adet": len(shown), "acik_toplam": stats["open"],
        "bugun_icin": stats["due_today"], "geciken": stats["overdue"], "bugun_tamamlanan": stats["done_today"],
        "gorevler": [_public(i, today) for i in shown[:LIST_LIMIT]]}
    if len(shown) > LIST_LIMIT:
        out["daha_fazla"] = len(shown) - LIST_LIMIT
    return out


def tool_complete_todo(query: str) -> dict:
    if not _norm(query):
        return {"hata": "Hangi işin tamamlandığı belirtilmedi."}
    with _store_lock:
        items = _load()
        matches = _find(items, query, only_open=True)
        if not matches:
            already = [i for i in _find(items, query, only_open=False) if i.get("done")]
            return {"hata": "Bu iş zaten tamamlanmış." if already else "Eşleşen açık bir iş bulunamadı."}
        if len(matches) > 1:
            return _ambiguous(matches)
        item = matches[0]
        item["done"] = True
        item["done_at"] = datetime.now().isoformat(timespec="seconds")
        _save_json(TODOS_PATH, items)
    _drop_reminder(item)
    stats = todo_stats()
    return {"durum": "başarılı", "id": item["id"], "metin": item["text"],
            "kalan_acik": stats["open"], "bugun_tamamlanan": stats["done_today"]}


def tool_delete_todo(query: str) -> dict:
    q = _norm(query)
    if not q:
        return {"hata": "Hangi işin silineceği belirtilmedi."}
    with _store_lock:
        items = _load()
        if q in _DONE_WORDS:
            removed = [i for i in items if i.get("done")]
        elif q in _ALL_WORDS:
            removed = list(items)
        else:
            removed = _find(items, query, only_open=False)
            if len(removed) > 1:
                return _ambiguous(removed)
        if not removed:
            return {"hata": "Eşleşen bir iş bulunamadı."}
        ids = {i["id"] for i in removed}
        _save_json(TODOS_PATH, [i for i in items if i["id"] not in ids])
    for item in removed:
        if not item.get("done"):
            _drop_reminder(item)
    return {"durum": "başarılı", "silinen_sayisi": len(removed)}
