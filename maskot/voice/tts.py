"""Seslendirme: çevrimdışı sistem sesi (Windows SAPI / macOS say / Linux espeak) ya da bulut Gemini TTS."""
from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import threading
import unicodedata
from typing import Dict, List, Optional, Tuple

from ..constants import IS_MAC, IS_WIN, log
from .audio import play_pcm
from .errors import VoiceError
from .gemini import generate_content
from .winspeech import ONECORE_NO_VOICE_EXIT, onecore_command

GEMINI_PCM_RATE = 24000                   # Gemini TTS ham PCM: 24 kHz, mono, 16 bit
_CODE_BLOCK = re.compile(r"```.*?```", re.S)
_URL = re.compile(r"https?://\S+")
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_SYMBOLS = re.compile(r"[*_`#>~|]+")
_LIST_MARK = re.compile(r"^\s*(?:[-•▪◦‣]|\d+[.)])\s+")

# Windows: Türkçe (ya da ayarlı dilde) kurulu bir ses seçer; metin ortam değişkeniyle (UTF-16) geçer
_PS_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$v=$s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like ($env:MASKOT_SPEAK_LANG+'*') } | Select-Object -First 1;"
    "if($v){ $s.SelectVoice($v.VoiceInfo.Name) } else { [Console]::Out.Write('NO_VOICE') };"
    "$s.Rate=[int]$env:MASKOT_SPEAK_RATE;"
    "$s.Speak($env:MASKOT_SPEAK_TEXT)"
)


def _strip_symbols(text: str) -> str:
    out = []
    for ch in text:
        if ch in "\ufe0f\u200d" or ord(ch) >= 0x1F000 or unicodedata.category(ch) in ("So", "Cs", "Cf"):
            continue
        out.append(ch)
    return "".join(out)


def clean_for_speech(text: object, limit: int = 700) -> str:
    """Balon metnini okunabilir hale getirir: kod, bağlantı, işaretleme ve emojileri atar; uzunsa cümle sonunda keser."""
    t = _CODE_BLOCK.sub(" ", str(text or ""))
    t = _MD_LINK.sub(r"\1", t)
    t = _URL.sub(" bağlantı ", t)
    t = t.replace("°C", " derece").replace("°", " derece")
    lines = []
    for line in t.splitlines():
        s = _LIST_MARK.sub("", line)
        s = _strip_symbols(_MD_SYMBOLS.sub(" ", s))
        s = re.sub(r"\s+", " ", s).strip()
        if s:
            lines.append(s if s[-1] in ".!?:;,…" else s + ".")
    t = " ".join(lines).strip()
    if len(t) > limit:
        cut = t[:limit]
        last = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[:last + 1] if last > limit * 0.5 else cut.rstrip() + "…"
    return t


def system_command(text: str, cfg, platform: Optional[str] = None) -> Tuple[List[str], Dict[str, str]]:
    """İşletim sisteminin yerleşik konuşma motoru için (komut, ortam) döndürür."""
    plat = platform or ("win" if IS_WIN else "mac" if IS_MAC else "linux")
    lang = str(cfg.get("voice_language") or "tr").strip().lower() or "tr"
    try:
        rate = int(float(cfg.get("voice_rate") or 0))
    except (TypeError, ValueError):
        rate = 0
    text = text.lstrip("-–— ")                             # komut satırı seçeneği sanılmasın
    if plat == "win":
        rate = max(-10, min(10, rate))
        env = dict(os.environ, MASKOT_SPEAK_TEXT=text, MASKOT_SPEAK_LANG=lang, MASKOT_SPEAK_RATE=str(rate))
        return (["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-Command", _PS_SCRIPT], env)
    if plat == "mac":
        argv = ["say", "-r", str(max(90, min(320, 185 + rate * 15)))]
        if lang.startswith("tr"):
            argv += ["-v", "Yelda"]
        return argv + ["--", text], dict(os.environ)
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        return [espeak, "-v", lang, "-s", str(max(80, min(300, 150 + rate * 15))), "--", text], dict(os.environ)
    spd = shutil.which("spd-say")
    if spd:
        return [spd, "-l", lang, "-w", "--", text], dict(os.environ)
    raise VoiceError("Sistem sesi için 'espeak-ng' (ya da speech-dispatcher) kurulu değil. "
                     "Kurabilir ya da Ayarlar > Ses bölümünden Gemini sesini seçebilirsin.")


def system_plan(text: str, cfg, platform: Optional[str] = None) -> List[Tuple[str, List[str], Dict[str, str]]]:
    """Sistem sesi için sırayla denenecek motorlar: (ad, komut, ortam). Windows'ta önce OneCore, sonra SAPI."""
    plat = platform or ("win" if IS_WIN else "mac" if IS_MAC else "linux")
    plan: List[Tuple[str, List[str], Dict[str, str]]] = []
    if plat == "win":
        lang = str(cfg.get("voice_language") or "tr").strip().lower() or "tr"
        argv, env = onecore_command(text.lstrip("-–— "), lang, cfg.get("voice_rate"))
        plan.append(("onecore", argv, env))
    argv, env = system_command(text, cfg, platform=plat)
    plan.append(("sapi" if plat == "win" else "sistem", argv, env))
    return plan


def gemini_tts(text: str, cfg) -> Tuple[bytes, int]:
    """Gemini TTS ile ham PCM üretir. Döndürür: (pcm, örnekleme hızı)."""
    model = str(cfg.get("voice_gemini_tts_model") or "gemini-3.1-flash-tts-preview")
    voice = str(cfg.get("voice_gemini_voice") or "Kore")
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    data = generate_content(model, body, cfg)
    parts = (((data.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
    inline = next((p.get("inlineData") or p.get("inline_data") for p in parts
                   if p.get("inlineData") or p.get("inline_data")), None)
    if not inline or not inline.get("data"):
        raise VoiceError("Gemini ses üretmedi (yanıtta ses verisi yok). Ayarlar > Ses'teki model adını kontrol et.")
    mime = inline.get("mimeType") or inline.get("mime_type") or ""
    m = re.search(r"rate=(\d+)", mime)
    return base64.b64decode(inline["data"]), int(m.group(1)) if m else GEMINI_PCM_RATE


class Speaker:
    """Metni sesli okur. `speak` engelleyicidir (iş parçacığında çağır); `stop` başka iş parçacığından kesebilir."""

    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._proc: Optional[subprocess.Popen] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._note = ""

    def pop_note(self) -> str:
        note, self._note = self._note, ""
        return note

    def speak(self, text: str) -> None:
        self._stop.clear()
        if str(self.cfg.get("voice_tts") or "system").strip().lower() == "gemini":
            pcm, rate = gemini_tts(text, self.cfg)
            if not self._stop.is_set():
                play_pcm(pcm, rate, self._stop)
            return
        self._speak_system(text)

    def _run(self, argv: List[str], env: Dict[str, str]) -> Tuple[Optional[int], bytes, bytes]:
        """Komutu çalıştırır. Döndürür: (çıkış kodu; susturulduysa None, stdout, stderr)."""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if IS_WIN else 0
        try:
            with self._lock:
                if self._stop.is_set():
                    return None, b"", b""
                self._proc = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                              stderr=subprocess.PIPE, creationflags=flags)
            proc = self._proc
            try:
                out, err = proc.communicate(timeout=180)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise VoiceError("Sistem sesi zaman aşımına uğradı.")
        except OSError as exc:
            raise VoiceError(f"Sistem sesi başlatılamadı: {exc}") from exc
        finally:
            self._proc = None
        if self._stop.is_set():
            return None, out or b"", err or b""
        return proc.returncode, out or b"", err or b""

    def _speak_system(self, text: str) -> None:
        plan = system_plan(text, self.cfg)
        failure: Optional[VoiceError] = None
        for index, (engine, argv, env) in enumerate(plan):
            last = index == len(plan) - 1
            try:
                code, out, err = self._run(argv, env)
            except VoiceError as exc:
                if last:
                    raise
                log.warning("Konuşma motoru '%s' çalışmadı: %s", engine, exc)
                failure = exc
                continue
            if code is None:
                return                                      # kullanıcı susturdu
            if code == 0:
                if b"NO_VOICE" in out:
                    self._note = ("Sistemde Türkçe konuşma sesi bulunamadı, varsayılan ses kullanıldı. Windows 11: Ayarlar > "
                                  "Zaman ve dil > Dil ve bölge > Türkçe > Dil seçenekleri > Konuşma özelliğini ekleyin; "
                                  "ya da Ayarlar > Ses'ten Gemini sesini seçin.")
                return
            if engine == "onecore" and code == ONECORE_NO_VOICE_EXIT:
                log.info("OneCore'da istenen dilde ses yok; SAPI deneniyor")
                continue
            lines = (err or b"").decode("utf-8", errors="replace").strip().splitlines()
            detail = lines[-1][:160] if lines else ""
            log.warning("Konuşma motoru '%s' başarısız (çıkış kodu %s): %s", engine, code, detail)
            failure = VoiceError(f"Sistem sesi çalışmadı: {detail}")
            if last:
                raise failure
        if failure is not None:
            raise failure

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
