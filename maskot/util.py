"""Küçük yardımcılar: metin sadeleştirme, JSON okuma/yazma, tarih biçimleme, komut çalıştırma."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import List

import requests
from PyQt5.QtCore import QStandardPaths

from .constants import APP_DIR, log


def _norm(text: object) -> str:
    """Türkçe karakterleri sadeleştirip küçük harfe çevirir (eşleştirme için)."""
    s = str(text).replace("İ", "i").lower()
    for a, b in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c")):
        s = s.replace(a, b)
    return s.strip()


def _run_cmd(cmd: List[str], timeout: int = 8) -> str:
    env = dict(os.environ, LC_ALL="C")
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout, check=True, env=env
    ).stdout


def _std_dir(loc) -> Path:
    p = QStandardPaths.writableLocation(loc)
    return Path(p) if p else Path.home()


def _ago(ts: float) -> str:
    secs = max(0, int(time.time() - ts))
    if secs < 45:
        return "az önce"
    if secs < 3600:
        return f"{max(1, secs // 60)} dk önce"
    if secs < 86400:
        return f"{secs // 3600} sa önce"
    return f"{secs // 86400} gün önce"


def _clip(text: object, n: int) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[:n].rstrip() + "…"


def new_mss():
    """mss ekran yakalayıcısı: yeni sürümlerde `mss.MSS`, eskilerde `mss.mss` (o, yeni sürümlerde kullanımdan kalkıyor)."""
    import mss
    return (getattr(mss, "MSS", None) or mss.mss)()


def err_text(resp: "requests.Response") -> str:
    """HTTP hata yanıtından okunabilir bir ileti çıkarır (Ollama ve Gemini biçimleri)."""
    try:
        data = resp.json()
        if isinstance(data.get("error"), dict):
            return str(data["error"].get("message", data["error"]))
        return str(data.get("error", data))
    except Exception:
        return resp.text[:300]


_store_lock = threading.RLock()
TR_DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
             "Eylül", "Ekim", "Kasım", "Aralık"]


def _load_json(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("%s okunamadı: %s", path.name, exc)
    return default


def _save_json(path: Path, data) -> None:
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        log.warning("%s yazılamadı: %s", path.name, exc)


def _fmt_dt(d: datetime) -> str:
    return f"{d.day} {TR_MONTHS[d.month - 1]} {d.year} {TR_DAYS[d.weekday()]} {d:%H:%M}"


def now_text() -> str:
    return "Şu an yerel tarih ve saat: " + _fmt_dt(datetime.now()) + "."
