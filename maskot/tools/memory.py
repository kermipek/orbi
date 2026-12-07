"""Araçlar: kalıcı hafıza (remember_fact, forget_fact, list_memories)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import List

from ..constants import MEMORY_PATH
from ..util import _clip, _load_json, _norm, _save_json, _store_lock


MAX_MEMORIES = 100
_SENSITIVE_RE = re.compile(
    r"(\b\d{11}\b|(?:\d[ -]?){13,19}|şifre|sifre|parola|password|\bcvv\b|\biban\b)", re.I)


def tool_remember_fact(fact: str) -> dict:
    text = _clip(fact, 300)
    if not text:
        return {"hata": "Kaydedilecek bilgi boş."}
    if _SENSITIVE_RE.search(text):
        return {"hata": "Şifre, kart numarası, IBAN veya kimlik numarası gibi hassas bilgileri kaydetmem."}
    with _store_lock:
        items = _load_json(MEMORY_PATH, [])
        if any(_norm(i.get("text", "")) == _norm(text) for i in items):
            return {"durum": "başarılı", "not": "Bu bilgi zaten kayıtlı.", "kaydedilen": text}
        if len(items) >= MAX_MEMORIES:
            items.pop(0)                                   # en eski kaydı at
        items.append({"text": text, "created": datetime.now().isoformat(timespec="seconds")})
        _save_json(MEMORY_PATH, items)
    return {"durum": "başarılı", "kaydedilen": text}


def tool_forget_fact(query: str) -> dict:
    q = _norm(query)
    if not q:
        return {"hata": "Neyi unutacağım belirtilmedi."}
    with _store_lock:
        items = _load_json(MEMORY_PATH, [])
        if q in ("hepsi", "hepsini", "tumu", "tumunu", "all", "her sey", "hersey"):
            keep: List[dict] = []
        else:
            keep = [i for i in items if q not in _norm(i.get("text", ""))]
        removed = len(items) - len(keep)
        if removed:
            _save_json(MEMORY_PATH, keep)
    if not removed:
        return {"hata": "Eşleşen bir kayıt bulunamadı."}
    return {"durum": "başarılı", "silinen_sayisi": removed}


def tool_list_memories() -> dict:
    with _store_lock:
        items = _load_json(MEMORY_PATH, [])
    return {"durum": "başarılı", "adet": len(items), "kayitlar": [i.get("text", "") for i in items]}


def memory_prompt_block() -> str:
    with _store_lock:
        items = _load_json(MEMORY_PATH, [])
    lines = [f"- {_clip(i.get('text', ''), 300)}" for i in items[-30:] if i.get("text")]
    return "\n".join(lines)
