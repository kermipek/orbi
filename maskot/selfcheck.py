"""Kurulum denetimi: `python ai_maskot.py --kontrol` eksik paket, anahtar, mikrofon, ses ve bağlantı
sorunlarını tek raporda gösterir (arayüz açmaz). `--cevrimdisi` ağ denemelerini atlar; `--canli` Gemini modellerine küçük bir deneme isteği atar."""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
ICONS = {OK: "✅", WARN: "⚠️ ", FAIL: "❌", INFO: "ℹ️ "}
TIMEOUT = 6


@dataclass
class Check:
    status: str
    title: str
    detail: str = ""
    fix: str = ""


def _app_dir() -> Path:
    return Path.home() / ".ai_maskot"


def load_settings() -> Tuple[dict, str]:
    """Ayarlar (varsayılanlar + dosya + ortam). Maskot paketi yüklenemezse dosyayı doğrudan okur."""
    try:
        from .config import Config
        cfg = Config()
        return {k: cfg.get(k) for k in _KEYS}, ""
    except Exception as exc:  # noqa: BLE001
        data = {}
        try:
            data = json.loads((_app_dir() / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return data, f"Ayar modülü yüklenemedi ({exc}); dosya doğrudan okundu."


_KEYS = ("backend", "ollama_url", "ollama_model", "gemini_model", "gemini_fallback_models", "gemini_api_key", "voice_enabled", "voice_stt",
         "voice_whisper_model", "voice_whisper_isolated", "voice_tts", "voice_gemini_tts_model", "voice_wake_enabled", "hotkey",
         "hotkey_enabled", "log_to_file", "voice_language")


def _is_true(value: object) -> bool:
    return str(value).strip().lower() not in ("false", "0", "no", "off", "", "hayır", "hayir", "none")


# ── ortam ───────────────────────────────────────────────────────────────────
def check_environment() -> List[Check]:
    out = [Check(INFO, f"Python {platform.python_version()}", f"{sys.executable} · {platform.system()} {platform.release()}")]
    app_dir = _app_dir()
    try:
        app_dir.mkdir(parents=True, exist_ok=True)
        probe = app_dir / ".yazma_denemesi"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        out.append(Check(OK, "Veri klasörü yazılabilir", str(app_dir)))
    except OSError as exc:
        out.append(Check(FAIL, "Veri klasörü yazılamıyor", f"{app_dir}: {exc}",
                         "Klasörün izinlerini kontrol edin; ayarlar, hafıza ve günlük burada tutulur."))
    return out


def check_packages() -> List[Check]:
    out: List[Check] = []
    required = (("PyQt5", "arayüz"), ("requests", "ağ istekleri"), ("psutil", "sistem durumu"))
    optional = (("mss", "ekran görüntüsü ve ekrana bakma"), ("ddgs", "internet araması"))
    for name, purpose in required:
        try:
            importlib.import_module(name)
            out.append(Check(OK, f"{name} ({purpose})"))
        except Exception as exc:  # noqa: BLE001
            out.append(Check(FAIL, f"{name} yüklenemedi ({purpose})", str(exc), f"pip install {name}"))
    for name, purpose in optional:
        if importlib.util.find_spec(name) is None:
            out.append(Check(WARN, f"{name} kurulu değil ({purpose} çalışmaz)", fix=f"pip install {name}"))
        else:
            out.append(Check(OK, f"{name} ({purpose})"))
    return out


# ── yapay zekâ bağlantısı ───────────────────────────────────────────────────
def _get(url: str, headers: Optional[dict] = None):
    import requests
    return requests.get(url, headers=headers or {}, timeout=TIMEOUT)


def check_ollama(url: str, model: str, network: bool) -> List[Check]:
    base = url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = "http://" + base
    if not network:
        return [Check(INFO, f"Ollama: {base} · model {model} (ağ denemesi atlandı)")]
    try:
        resp = _get(base + "/api/tags")
    except Exception as exc:  # noqa: BLE001
        return [Check(FAIL, f"Ollama'ya ulaşılamadı ({base})", str(exc)[:160],
                      "Ollama'yı başlatın ('ollama serve') ya da Ayarlar'dan Gemini'yi seçin.")]
    if resp.status_code != 200:
        return [Check(FAIL, f"Ollama beklenmedik yanıt verdi (HTTP {resp.status_code})", fix="'ollama serve' çalışıyor mu?")]
    names = [m.get("name", "") for m in (resp.json().get("models") or [])]
    wanted = model if ":" in model else model + ":"
    if any(n == model or n.startswith(wanted) for n in names):
        return [Check(OK, f"Ollama çalışıyor, '{model}' modeli kurulu", f"{len(names)} model: {', '.join(names[:5])}")]
    return [Check(WARN, f"Ollama çalışıyor ama '{model}' modeli yok", f"Kurulu modeller: {', '.join(names) or 'hiç'}",
                  f"ollama pull {model}")]


def check_gemini(key: str, model: str, network: bool, purpose: str = "sohbet") -> List[Check]:
    if not str(key or "").strip():
        return [Check(FAIL, "Gemini API anahtarı tanımlı değil",
                      fix="GEMINI_API_KEY ortam değişkenini ayarlayın ya da Ayarlar > Genel'e yazın.")]
    hint = f"…{str(key).strip()[-4:]}"
    if not network:
        return [Check(INFO, f"Gemini anahtarı tanımlı ({hint}), {purpose} modeli {model} (ağ denemesi atlandı)")]
    try:
        resp = _get(f"https://generativelanguage.googleapis.com/v1beta/models/{model}",
                    {"x-goog-api-key": str(key).strip()})
    except Exception as exc:  # noqa: BLE001
        return [Check(WARN, "Gemini'ye ulaşılamadı", str(exc)[:160], "İnternet bağlantınızı kontrol edin.")]
    if resp.status_code == 200:
        return [Check(OK, f"Gemini anahtarı geçerli, {purpose} modeli '{model}' var ({hint})")]
    try:
        err = resp.json().get("error", {})
        message = str(err.get("message", ""))[:200] if isinstance(err, dict) else str(err)[:200]
    except Exception:  # noqa: BLE001
        message = resp.text[:200]
    if resp.status_code == 404:
        return [Check(FAIL, f"Gemini {purpose} modeli bulunamadı: '{model}'", message,
                      "Ayarlar'da güncel model adını yazın (hata mesajı çoğu zaman yenisini söyler).")]
    if resp.status_code in (400, 401, 403):
        return [Check(FAIL, f"Gemini anahtarı reddedildi (HTTP {resp.status_code})", message,
                      "Anahtarı https://aistudio.google.com/apikey adresinden yenileyin.")]
    return [Check(WARN, f"Gemini beklenmedik yanıt verdi (HTTP {resp.status_code})", message)]


def check_backend(cfg: dict, network: bool) -> List[Check]:
    backend = str(cfg.get("backend") or "ollama").lower()
    out = [Check(INFO, f"Kullanılan yapay zekâ: {'Gemini' if backend == 'gemini' else 'Ollama (yerel)'}")]
    if backend == "gemini":
        out += check_gemini(cfg.get("gemini_api_key"), str(cfg.get("gemini_model")), network)
    else:
        out += check_ollama(str(cfg.get("ollama_url")), str(cfg.get("ollama_model")), network)
    return out


def _post(url: str, headers: dict, body: dict, timeout: float):
    import requests
    return requests.post(url, headers=headers, json=body, timeout=timeout)


def check_gemini_live(cfg: dict, timeout: float = 25.0) -> List[Check]:
    """Ana ve yedek modellere küçük bir istek atıp hangisinin şu an gerçekten yanıt verdiğini ölçer (az token harcar)."""
    key = str(cfg.get("gemini_api_key") or "").strip()
    if not key:
        return [Check(INFO, "Canlı Gemini denemesi atlandı: API anahtarı yok")]
    primary = str(cfg.get("gemini_model") or "")
    try:
        from .config import gemini_models
        chain = gemini_models(primary, cfg.get("gemini_fallback_models"))
    except Exception:  # noqa: BLE001
        chain = [primary]
    body = {"contents": [{"parts": [{"text": "Tek kelimeyle yanıt ver: tamam"}]}],
            "generationConfig": {"maxOutputTokens": 16, "temperature": 0}}
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    out: List[Check] = []
    healthy: List[str] = []
    for model in chain:
        label = f"{model}" + (" (ana)" if model == primary else " (yedek)")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        t0 = time.monotonic()
        try:
            resp = _post(url, headers, body, timeout)
        except Exception as exc:  # noqa: BLE001
            took = time.monotonic() - t0
            kind = "zaman aşımı" if "imeout" in type(exc).__name__ else type(exc).__name__
            out.append(Check(WARN, f"{label}: yanıt alınamadı ({kind}, {took:.0f} sn)", str(exc)[:120]))
            continue
        took = time.monotonic() - t0
        if resp.status_code == 200:
            if took > 12:
                out.append(Check(WARN, f"{label}: yanıt verdi ama yavaş ({took:.0f} sn)"))
            else:
                out.append(Check(OK, f"{label}: yanıt verdi ({took:.1f} sn)"))
            healthy.append(model)
        elif resp.status_code in (429, 503):
            out.append(Check(FAIL, f"{label}: yoğun ya da kota dolu (HTTP {resp.status_code}, {took:.0f} sn)",
                             fix="Birkaç dakika sonra tekrar deneyin; yedek modeller otomatik devreye girer."))
        elif resp.status_code == 404:
            out.append(Check(FAIL if model == primary else WARN, f"{label}: bulunamadı (HTTP 404)",
                             fix="Ayarlar > Genel'de güncel model adını yazın." if model == primary else
                             "Bu yedek modeli listeden çıkarabilirsiniz."))
        else:
            out.append(Check(FAIL, f"{label}: HTTP {resp.status_code}", resp.text[:120]))
    if healthy and primary not in healthy:
        out.append(Check(INFO, f"Öneri: ana model olarak '{healthy[0]}' kullanın (Ayarlar > Genel > Gemini modeli)"))
    elif not healthy:
        out.append(Check(WARN, "Hiçbir Gemini modeli şu an yanıt vermedi",
                         fix="Birkaç dakika sonra tekrar deneyin ya da maskota sağ tıklayıp Ollama'ya geçin."))
    return out


# ── araçlar ─────────────────────────────────────────────────────────────────
def check_tools() -> List[Check]:
    out: List[Check] = []
    if importlib.util.find_spec("mss") is not None:
        try:
            import mss
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                out.append(Check(OK, f"Ekran yakalama: {max(0, len(sct.monitors) - 1)} ekran bulundu"))
        except Exception as exc:  # noqa: BLE001
            out.append(Check(WARN, "Ekran yakalanamadı", str(exc)[:160], "Masaüstü oturumunda çalıştırdığınızdan emin olun."))
    win, mac = sys.platform.startswith("win"), sys.platform == "darwin"
    if win:
        missing = [m for m in ("pycaw", "comtypes") if importlib.util.find_spec(m) is None]
        out.append(Check(OK, "Ses seviyesi kontrolü (pycaw)") if not missing else
                   Check(WARN, f"Ses seviyesi kontrolü için eksik: {', '.join(missing)}",
                         fix=f"pip install {' '.join(missing)}"))
    elif mac:
        out.append(Check(OK, "Ses kontrolü (osascript)"))
    else:
        found = [t for t in ("pactl", "amixer") if shutil.which(t)]
        out.append(Check(OK, f"Ses kontrolü ({found[0]})") if found else
                   Check(WARN, "Ses kontrolü için pactl ya da amixer gerekir"))
    return out


def check_hotkey(cfg: dict) -> List[Check]:
    if not _is_true(cfg.get("hotkey_enabled", True)):
        return [Check(INFO, "Genel kısayol kapalı")]
    combo = str(cfg.get("hotkey") or "ctrl+space")
    try:
        from .hotkey import parse_hotkey
        if parse_hotkey(combo) is None:
            return [Check(FAIL, f"Kısayol geçersiz: '{combo}'", fix="Ayarlar > Davranış'ta örn. ctrl+space yazın.")]
    except Exception:  # noqa: BLE001
        pass
    if not sys.platform.startswith("win") and importlib.util.find_spec("pynput") is None:
        return [Check(WARN, f"Kısayol '{combo}' için pynput gerekli", fix="pip install pynput")]
    return [Check(OK, f"Genel kısayol: {combo}")]


def check_autostart() -> List[Check]:
    try:
        from . import autostart
        if not autostart.is_supported():
            return [Check(INFO, "Otomatik başlatma bu sistemde desteklenmiyor")]
        return [Check(INFO, "Oturum açılınca otomatik başlatma: " + ("AÇIK" if autostart.is_enabled() else "kapalı"))]
    except Exception as exc:  # noqa: BLE001
        return [Check(WARN, "Otomatik başlatma durumu okunamadı", str(exc)[:120])]


# ── sesli konuşma ───────────────────────────────────────────────────────────
def parse_sapi_voices(output: str) -> List[Tuple[str, str, bool]]:
    """'Ad|kültür|True' satırlarını (ad, kültür, etkin) listesine çevirir."""
    voices = []
    for line in (output or "").splitlines():
        parts = [p.strip() for p in line.strip().split("|")]
        if len(parts) >= 2 and parts[0]:
            voices.append((parts[0], parts[1], (parts[2].lower() != "false") if len(parts) > 2 else True))
    return voices


def _windows_voices() -> List[Tuple[str, str, bool]]:
    script = ("Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer)"
              ".GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name + '|' + $_.VoiceInfo.Culture.Name + '|' + $_.Enabled }")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                         text=True, timeout=20, creationflags=flags)
    return parse_sapi_voices(res.stdout)


def _powershell(script: str, timeout: int = 30):
    from .voice.winspeech import powershell_argv
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(powershell_argv(script), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=flags)


def _windows_onecore_voices() -> List[Tuple[str, str, bool]]:
    """Windows 'OneCore' sesleri (Ayarlar > Konuşma / dil paketiyle eklenenler; Türkçe genellikle burada)."""
    from .voice.winspeech import LIST_ONECORE_SCRIPT
    return parse_sapi_voices(_powershell(LIST_ONECORE_SCRIPT, 25).stdout)


def _onecore_dry_run(lang: str) -> Tuple[bool, str]:
    """OneCore ile kısa bir cümleyi SESİ ÇALMADAN sentezler; (başarılı mı, ayrıntı)."""
    from .voice.winspeech import onecore_command
    argv, env = onecore_command("Merhaba, bu bir deneme.", lang, 0, dry_run=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(argv, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=45, creationflags=flags)
    out = (res.stdout or "").strip()
    if res.returncode == 0 and out.startswith("OK:"):
        name, _, size = out[3:].rpartition(":")
        return True, f"{name} · {int(size) // 1024 if size.isdigit() else '?'} KB ses üretildi"
    err = " | ".join([ln.strip() for ln in (res.stderr or "").splitlines() if ln.strip()][-3:])
    return False, f"çıkış kodu {res.returncode}" + (f": {err[:260]}" if err else "")


def check_windows_voices(lang: str) -> List[Check]:
    try:
        sapi = [v for v in _windows_voices() if v[2]]
    except Exception:  # noqa: BLE001
        sapi = []
    try:
        onecore = [v for v in _windows_onecore_voices() if v[2]]
    except Exception:  # noqa: BLE001
        onecore = []
    pick = lambda voices: [v for v in voices if v[1].lower().startswith(lang)]  # noqa: E731
    on, sa = pick(onecore), pick(sapi)
    if on:
        out = [Check(OK, f"Sistem sesi: {on[0][0]} ({on[0][1]}), Windows 'OneCore' sesi; robot önce bunu kullanır")]
        try:
            ok, detail = _onecore_dry_run(lang)
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, str(exc)[:200]
        out.append(Check(OK, "OneCore ile ses sentezi çalışıyor", detail) if ok else
                   Check(FAIL, "OneCore ile ses sentezi BAŞARISIZ", detail,
                         "Bu satırı iletin; geçici olarak Ayarlar > Ses'ten Gemini sesini seçin."))
        return out
    if sa:
        return [Check(OK, f"Sistem sesi: {sa[0][0]} ({sa[0][1]}), SAPI")]
    installed = ", ".join(f"{n} ({c})" for n, c, _ in (onecore + sapi)[:5]) or "hiç ses bulunamadı"
    return [Check(WARN, f"'{lang}' dili için Windows sesi yok (robot İngilizce sesle okur)", "Kurulu sesler: " + installed,
                  "Windows 11: Ayarlar > Zaman ve dil > Dil ve bölge > Türkçe > Dil seçenekleri > Konuşma özelliğini "
                  "ekleyin (ya da Ayarlar > Zaman ve dil > Konuşma > Ses ekle); ya da Ayarlar > Ses'ten Gemini sesini seçin.")]


def whisper_cached(size: str) -> bool:
    base = Path(os.environ.get("HUGGINGFACE_HUB_CACHE") or (Path(os.environ.get("HF_HOME") or (Path.home() / ".cache" / "huggingface")) / "hub"))
    return any(base.glob(f"models--*faster-whisper-{size}*"))


def check_voice(cfg: dict, network: bool) -> List[Check]:
    if not _is_true(cfg.get("voice_enabled", True)):
        return [Check(INFO, "Sesli konuşma kapalı (Ayarlar > Ses)")]
    out: List[Check] = []
    try:
        import sounddevice as sd
        try:
            default_in = sd.query_devices(kind="input")
            out.append(Check(OK, "Mikrofon bulundu", str(default_in.get("name", default_in)) if isinstance(default_in, dict) else str(default_in)))
        except Exception as exc:  # noqa: BLE001
            out.append(Check(FAIL, "Mikrofon bulunamadı", str(exc)[:160],
                             "Bir mikrofon bağlayın; Windows'ta Ayarlar > Gizlilik > Mikrofon'da masaüstü uygulamalarına izin verin."))
    except ImportError:
        out.append(Check(FAIL, "'sounddevice' kurulu değil (mikrofon ve ses çıkışı çalışmaz)", fix="pip install sounddevice  (ya da maskot_ses_kur.bat)"))
    except OSError as exc:
        out.append(Check(FAIL, "PortAudio yüklenemedi", str(exc)[:160], "Linux'ta: sudo apt install libportaudio2"))

    stt = str(cfg.get("voice_stt") or "whisper").lower()
    if stt == "gemini":
        out.append(Check(INFO, "Ses tanıma: Gemini (kayıtlar Google'a gönderilir)"))
        out += check_gemini(cfg.get("gemini_api_key"), str(cfg.get("gemini_model")), network, "ses tanıma")
    elif importlib.util.find_spec("faster_whisper") is None:
        out.append(Check(FAIL, "'faster-whisper' kurulu değil (çevrimdışı ses tanıma çalışmaz)",
                         fix="pip install faster-whisper  (ya da Ayarlar > Ses'ten Gemini'yi seçin)"))
    else:
        size = str(cfg.get("voice_whisper_model") or "small")
        out.append(Check(OK, f"Çevrimdışı ses tanıma: faster-whisper, model '{size}'",
                         "model bilgisayarda" if whisper_cached(size) else "model ilk kullanımda indirilecek (internet gerekir)"))
        if _is_true(cfg.get("voice_whisper_isolated", True)):
            out.append(Check(INFO, "Whisper ayrı süreçte çalışır (yerel kütüphane çökerse maskot kapanmaz)"))
        else:
            out.append(Check(WARN, "Whisper ana süreçte çalışıyor: yerel kütüphane çökerse maskot da kapanır",
                             fix="Ayarlar > Ses'te 'Whisper ayrı süreçte çalışsın' kutusunu işaretleyin."))
        out.append(check_whisper_import())

    tts = str(cfg.get("voice_tts") or "system").lower()
    if tts == "gemini":
        out.append(Check(INFO, "Seslendirme: Gemini (okunan metin Google'a gönderilir)"))
        out += check_gemini(cfg.get("gemini_api_key"), str(cfg.get("voice_gemini_tts_model")), network, "ses üretme")
    elif sys.platform.startswith("win"):
        out += check_windows_voices(str(cfg.get("voice_language") or "tr").lower())
    elif sys.platform == "darwin":
        out.append(Check(OK, "Sistem sesi: macOS 'say'"))
    else:
        tool = shutil.which("espeak-ng") or shutil.which("espeak") or shutil.which("spd-say")
        out.append(Check(OK, f"Sistem sesi: {Path(tool).name}") if tool else
                   Check(WARN, "Sistem sesi için espeak-ng gerekir", fix="sudo apt install espeak-ng"))
    if _is_true(cfg.get("voice_wake_enabled", False)):
        out.append(Check(WARN if stt != "whisper" else INFO, "“Hey Han” modu açık: mikrofon sürekli dinler",
                         "Yalnızca çevrimdışı Whisper ile çalışır." if stt != "whisper" else ""))
    return out


def _tail_lines(path: Path, n: int, skip_headers: bool = True) -> List[str]:
    try:
        rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rows = [r.strip() for r in rows if r.strip() and not (skip_headers and r.startswith("---"))]
    return [r[:160] for r in rows[-n:]]


def crash_summary(text: str, max_lines: int = 12) -> str:
    """crash.log içindeki SON kaydı (Fatal Python error / Windows fatal exception ...) kısa özetler."""
    lines = text.splitlines()
    marks = [i for i, ln in enumerate(lines) if ln.startswith(("Fatal Python error", "Windows fatal exception",
                                                                  "Segmentation fault", "Current thread", "Thread 0x"))]
    start = next((i for i in reversed(marks) if lines[i].startswith(("Fatal Python error", "Windows fatal exception",
                                                                       "Segmentation fault"))), marks[-1] if marks else 0)
    return "\n      ".join(ln.rstrip() for ln in lines[start:start + max_lines] if ln.strip())


def check_whisper_import() -> Check:
    """faster-whisper'ı AYRI bir süreçte içe aktarmayı dener: yerel kütüphane çökerse bunu burada, maskotu
    etkilemeden yakalar ve çıkış kodunu açıklar."""
    from .voice.exitcodes import format_exit
    code = "import numpy, ctranslate2, onnxruntime, faster_whisper; print('tamam')"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=120, creationflags=flags)
    except subprocess.TimeoutExpired:
        return Check(WARN, "faster-whisper içe aktarma denemesi 120 sn'de bitmedi", fix="Bilgisayar çok yoğun olabilir; tekrar deneyin.")
    except OSError as exc:
        return Check(WARN, "faster-whisper içe aktarma denemesi başlatılamadı", str(exc)[:120])
    if res.returncode == 0 and "tamam" in (res.stdout or ""):
        return Check(OK, "faster-whisper ayrı süreçte sorunsuz yüklendi (numpy, ctranslate2, onnxruntime)")
    err = [ln for ln in (res.stderr or "").strip().splitlines() if ln.strip()]
    return Check(FAIL, f"faster-whisper içe aktarılırken süreç hata verdi (çıkış kodu {format_exit(res.returncode)})",
                 " | ".join(err[-3:])[:300],
                 "pip install --force-reinstall faster-whisper ctranslate2 onnxruntime  ·  Windows'ta Visual C++ "
                 "2015-2022 Redistributable (x64) kurulu olmalı  ·  olmazsa Ayarlar > Ses'ten Gemini'yi seçin.")


def check_log() -> List[Check]:
    path = _app_dir() / "maskot.log"
    if not path.exists():
        crash_only = _app_dir() / "crash.log"
        if crash_only.exists() and crash_only.stat().st_size > 0:
            return [Check(INFO, "Günlük dosyası yok"),
                    Check(WARN, f"crash.log'da kayıt var ({crash_only})", crash_summary(crash_only.read_text(encoding="utf-8", errors="replace")))]
        return [Check(INFO, "Günlük dosyası henüz yok (maskot hiç çalıştırılmamış olabilir)")]
    try:
        from .logs import last_problems
        problems = last_problems(path, 5)
    except Exception:  # noqa: BLE001
        problems = ""
    out: List[Check] = []
    if problems:
        out.append(Check(WARN, f"Günlükte son uyarı/hatalar ({path})", problems.replace("\n", "\n      ")))
    else:
        out.append(Check(OK, "Günlükte uyarı/hata yok", str(path)))
    crash = _app_dir() / "crash.log"
    try:
        crash_text = crash.read_text(encoding="utf-8", errors="replace") if crash.exists() else ""
    except OSError:
        crash_text = ""
    if crash_text.strip():
        out.append(Check(WARN, f"crash.log'da kayıt var: maskot daha önce ani çökmüş ({crash})", crash_summary(crash_text),
                         "Bu satırları paylaşırsanız hangi kütüphanenin çöktüğünü bulabiliriz."))
    worker = _tail_lines(_app_dir() / "whisper_worker.log", 4)
    if worker:
        out.append(Check(INFO, "Whisper işçi günlüğünün son satırları", "\n      ".join(worker)))
    return out


# ── rapor ───────────────────────────────────────────────────────────────────
Section = Tuple[str, List[Check]]


def collect(network: bool = True, live: bool = False) -> List[Section]:
    cfg, note = load_settings()
    sections: List[Section] = [("Ortam", check_environment() + ([Check(WARN, note)] if note else [])),
                               ("Paketler", check_packages()),
                               ("Yapay zekâ bağlantısı", check_backend(cfg, network)),
                               *([("Gemini canlı deneme (ana ve yedek modeller)", check_gemini_live(cfg))]
                                 if (live and network) else []),
                               ("Araçlar", check_tools() + check_hotkey(cfg) + check_autostart()),
                               ("Sesli konuşma", check_voice(cfg, network)),
                               ("Günlük", check_log())]
    return sections


def format_report(sections: List[Section], version: str = "") -> str:
    lines = [f"AI Maskot kurulum denetimi {version} · {datetime.now():%d.%m.%Y %H:%M}", "─" * 60]
    counts = {OK: 0, WARN: 0, FAIL: 0, INFO: 0}
    for title, checks in sections:
        lines += ["", f"▌ {title}"]
        for c in checks:
            counts[c.status] += 1
            lines.append(f"  {ICONS[c.status]} {c.title}")
            if c.detail:
                lines.append(f"      {c.detail}")
            if c.fix:
                lines.append(f"      → Çözüm: {c.fix}")
    lines += ["", "─" * 60, f"Özet: {counts[OK]} tamam · {counts[WARN]} uyarı · {counts[FAIL]} hata"]
    lines.append("Hata yok: maskotu başlatabilirsiniz." if not counts[FAIL] else
                 "Önce ❌ satırlarındaki çözümleri uygulayın, sonra bu denetimi tekrar çalıştırın.")
    return "\n".join(lines)


def _safe_print(text: str, stream=None) -> None:
    stream = stream or sys.stdout
    try:
        print(text, file=stream)
    except UnicodeEncodeError:                             # eski konsol kod sayfası: emojileri düşür
        enc = getattr(stream, "encoding", None) or "ascii"
        print(text.encode(enc, errors="replace").decode(enc, errors="replace"), file=stream)


def _utf8_when_redirected() -> None:
    """Çıktı bir dosyaya/boruya yönleniyorsa UTF-8 yaz (Windows'ta varsayılan kod sayfası Türkçe/emoji bozar)."""
    try:
        if not sys.stdout.isatty():
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass


def run(argv: Optional[List[str]] = None, stream=None, save: bool = True) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if stream is None:
        _utf8_when_redirected()
    try:
        from . import __version__
    except Exception:  # noqa: BLE001
        __version__ = ""
    report = format_report(collect(network="--cevrimdisi" not in argv, live="--canli" in argv),
                           f"v{__version__}" if __version__ else "")
    _safe_print(report, stream)
    if save:
        try:
            path = _app_dir() / "kontrol.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(report + "\n", encoding="utf-8")
            _safe_print(f"\nRapor kaydedildi: {path}", stream)
        except OSError:
            pass
    return 0
