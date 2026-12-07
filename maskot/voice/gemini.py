"""Gemini ses çağrıları için ortak HTTP yardımcısı (yeniden denemeli)."""
from __future__ import annotations

import time

import requests

from ..util import err_text
from .errors import VoiceError

BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def generate_content(model: str, body: dict, cfg) -> dict:
    key = str(cfg.get("gemini_api_key") or "").strip()
    if not key:
        raise VoiceError("Gemini API anahtarı yok. Ayarlar > Genel bölümünden anahtarını gir.")
    url = f"{BASE}/{model}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    resp = None
    for attempt in range(3):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=float(cfg.get("request_timeout")))
        except requests.exceptions.RequestException as exc:
            raise VoiceError(f"Gemini'ye ulaşılamadı: {exc}") from exc
        if resp.status_code in (429, 500, 503) and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        break
    if resp.status_code != 200:
        raise VoiceError(f"Gemini ses hatası ({resp.status_code}): {err_text(resp)}")
    return resp.json()
