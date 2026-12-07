"""Ayarlar: varsayılan değerler, ortam değişkeni geçersiz kılmaları ve JSON tabanlı Config sınıfı."""

from __future__ import annotations

import json
import re
import os
from typing import Dict

from .constants import APP_DIR, CONFIG_PATH, log


def _is_true(value: object) -> bool:
    """Ayar değerini (bool ya da metin) doğruluk değerine çevirir."""
    return str(value).strip().lower() not in ("false", "0", "no", "off", "hayir", "hayır", "")


DEFAULT_CONFIG = {
    "backend": "ollama",                      # "ollama" | "gemini"
    "ollama_url": "http://localhost:11434",
    "ollama_model": "llama3.1",
    "gemini_model": "gemini-3.8-flash",
    "gemini_fallback_models": "gemini-3.5-flash-lite, gemini-3.1-flash-lite, gemini-3.8-flash",   # ana model yoğunken sırayla denenir
    "gemini_api_key": "",
    "mascot_name": "Orbi",
    "mascot_size": 170,                       # piksel (maskot görseli)
    "asset_path": "",                         # özel GIF/PNG yolu (boşsa assets/ aranır)
    "animate_sprite": True,                   # sabit PNG maskotu kodla canlandır (false = durağan)
    "request_timeout": 120,                   # saniye
    "search_region": "tr-tr",                 # web araması bölgesi (örn. tr-tr, us-en)
    "confirm_tools": ["close_application", "look_at_screen"],   # çalışmadan önce onay istenen araçlar
    "confirm_after_untrusted": True,          # web/ekran içeriği okunduysa, sonraki her işlem için onay iste
    "ollama_vision_model": "gemma3:4b",       # Ollama ile ekrana bakmak için görüntü destekli model
    "save_history": True,                     # sohbet geçmişini kapanınca saklama
    "proactive_alerts": True,                 # RAM / pil eşiği aşılınca robot kendiliğinden haber verir
    "alert_ram_percent": 90,                  # RAM bu yüzdeye ulaşınca uyar
    "alert_battery_percent": 15,              # pil (şarjda değilken) bu yüzdeye inince uyar
    "alert_cooldown_min": 30,                 # aynı uyarı en erken kaç dakika sonra tekrarlanır
    "stream_response": True,                  # yanıtı kelime kelime akıt
    "live_reactions": True,                   # imleci izleme, uyuma, şaşırma animasyonları
    "sleep_after_min": 5,                     # bu kadar dakika etkileşim olmazsa uyur (0 = hiç uyuma)
    "hotkey_enabled": True,                   # genel kısayol ile robotu çağır
    "hotkey": "ctrl+space",                   # örn. ctrl+space, ctrl+alt+m, win+j
    "clipboard_history": True,                # kopyalananları bellekte tut (diske yazılmaz)
    "clipboard_history_size": 20,             # kaç kayıt tutulur
    "focus_default_minutes": 25,              # /odak süresi (Pomodoro)
    "focus_break_minutes": 5,                 # kısa mola
    "focus_long_break_minutes": 15,           # her N turdan sonra uzun mola
    "focus_rounds_before_long_break": 4,
    "focus_auto_break": True,                 # odak bitince mola sayacını kendiliğinden başlat
    "todo_eod_enabled": True,                 # gün sonunda yapılacaklar özetini göster
    "todo_eod_time": "18:00",                 # gün sonu özeti saati (SS:DD)
    "morning_summary": False,                 # günün ilk açılışında hava/haber/iş özeti (varsayılan kapalı)
    "morning_after": "06:00",                 # sabah özeti bu saatten önce gösterilmez
    "morning_city": "",                       # hava durumu için şehir (boşsa hava atlanır)
    "morning_news_topics": "Türkiye gündemi, teknoloji",   # virgülle ayrılmış haber konuları
    "log_to_file": True,                      # ~/.ai_maskot/maskot.log dosyasına yaz
    "log_level": "INFO",                      # INFO | DEBUG (DEBUG araç argümanlarını da yazar)
    "voice_enabled": True,                    # mikrofon düğmesi ve sesli yanıt (kütüphaneler kuruluysa çalışır)
    "voice_stt": "whisper",                   # "whisper" (çevrimdışı) | "gemini" (bulut: ses Google'a gider)
    "voice_whisper_isolated": True,           # Whisper ayrı süreçte çalışsın (yerel kütüphane çökerse maskot kapanmaz)
    "voice_whisper_model": "small",           # tiny | base | small | medium (ilk kullanımda indirilir)
    "voice_language": "tr",                   # tanıma ve sistem sesi dili ("auto" = otomatik tanıma)
    "voice_tts": "system",                    # "system" (çevrimdışı sistem sesi) | "gemini" (bulut)
    "voice_reply": "voice",                   # off | voice (sesle sorunca) | always
    "voice_rate": 0,                          # sistem sesi hızı: -5 (yavaş) .. 5 (hızlı)
    "voice_silence_ms": 1200,                 # bu kadar sessizlikten sonra konuşma bitti sayılır
    "voice_max_seconds": 30,                  # tek kaydın üst sınırı
    "voice_autosend": True,                   # tanınan metni doğrudan gönder (False: kutuya yaz)
    "voice_input_device": "",                 # boşsa varsayılan mikrofon (numara ya da ad parçası)
    "voice_wake_enabled": False,              # "Hey Han" ile uyanma (mikrofon sürekli açık; yalnızca Whisper)
    "voice_wake_word": "hey han",
    "voice_gemini_tts_model": "gemini-3.1-flash-tts-preview",
    "voice_gemini_voice": "Kore",
    "custom_commands": {},                    # kendi slash komutların: {"/standup": "istem metni {girdi}"}
}

ENV_OVERRIDES = {
    "gemini_api_key": "GEMINI_API_KEY",
    "ollama_model": "OLLAMA_MODEL",
    "ollama_url": "OLLAMA_HOST",
    "backend": "AI_MASKOT_BACKEND",
}


def gemini_models(primary: object, fallbacks: object) -> list:
    """Ana model + yedek modeller (virgül/noktalı virgül/satırla ayrılmış metin ya da liste); tekrarsız, sıralı."""
    items = fallbacks if isinstance(fallbacks, (list, tuple)) else re.split(r"[,;\n]", str(fallbacks or ""))
    out: list = []
    for name in [primary, *items]:
        name = str(name or "").strip()
        if name and name not in out:
            out.append(name)
    return out


class Config:
    """JSON dosyası + ortam değişkenlerinden oluşan basit ayar yöneticisi."""

    def __init__(self) -> None:
        self._file: Dict[str, object] = {}
        try:
            if CONFIG_PATH.exists():
                self._file = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            log.warning("Ayar dosyası okunamadı: %s", exc)
            self._file = {}

        self._data: Dict[str, object] = {**DEFAULT_CONFIG, **self._file}
        for key, env in ENV_OVERRIDES.items():
            value = os.environ.get(env)
            if value:
                self._data[key] = value

        if not CONFIG_PATH.exists():
            self._file = dict(DEFAULT_CONFIG)
            self._save()

    def get(self, key: str):
        return self._data.get(key, DEFAULT_CONFIG.get(key))

    def set(self, key: str, value) -> None:
        self._data[key] = value
        self._file[key] = value
        self._save()

    def update(self, values: Dict[str, object]) -> None:
        """Birden çok ayarı tek seferde yazar."""
        for key, value in values.items():
            self._data[key] = value
            self._file[key] = value
        self._save()

    def _save(self) -> None:
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(
                json.dumps(self._file, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as exc:
            log.warning("Ayar dosyası yazılamadı: %s", exc)

    def ollama_base(self) -> str:
        url = str(self.get("ollama_url")).strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            url = "http://" + url
        return url
