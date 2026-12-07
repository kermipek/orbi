"""Ses tanıma: çevrimdışı Whisper (varsayılan olarak AYRI SÜREÇTE) veya bulut Gemini.

Whisper'ın yerel kütüphaneleri (ctranslate2, onnxruntime) Windows'ta bazen Qt ile çakışıp uygulamayı çökertebilir.
Bu yüzden model, `whisper_worker` adlı ayrı bir süreçte çalışır: çökerse yalnızca o süreç gider, maskot bir hata
mesajı gösterir ve bir sonraki kullanımda süreci yeniden başlatır.
"""
from __future__ import annotations

import atexit
import base64
import importlib.util
import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple

from ..config import _is_true
from ..constants import APP_DIR, IS_WIN, SCRIPT_DIR, log
from ..util import _norm
from .audio import BYTES_PER_SEC, pcm_to_wav
from .exitcodes import format_exit
from .errors import VoiceError
from .gemini import generate_content

READY_TIMEOUT = 900.0                     # model indirme + yükleme için (sn)
RESULT_TIMEOUT = 180.0                    # tek bir kaydın tanınması için (sn)
WORKER_LOG = APP_DIR / "whisper_worker.log"
INSTALL_HINT = ("Çevrimdışı ses tanıma için 'faster-whisper' gerekli. Kurulum: pip install faster-whisper "
                "(ya da Ayarlar > Ses bölümünden Gemini'yi seç).")

_models: Dict[Tuple[str, str, str], object] = {}                # süreç içi (yalıtımsız) mod için
_lock = threading.Lock()
_server: Optional["_WhisperProcess"] = None
_server_lock = threading.Lock()

# Whisper'ın sessizlikte uydurmaya meyilli olduğu kalıplar (yalnızca kısa kayıtlarda elenir)
_HALLUCINATIONS = {"altyazi m.k", "izlediginiz icin tesekkurler", "tesekkurler", "abone olun", "iyi seyirler"}   # noktalamasız

GEMINI_PROMPT = ("Bu ses kaydını olduğu gibi Türkçe yazıya dök. Yalnızca konuşulan metni yaz; açıklama, "
                 "tırnak işareti veya not ekleme. Ses anlaşılmıyorsa ya da konuşma yoksa boş bırak.")


def _settings(cfg) -> Tuple[str, str]:
    return (str(cfg.get("voice_whisper_model") or "small"), str(cfg.get("voice_language") or "tr").strip().lower())


def _isolated(cfg) -> bool:
    return _is_true(cfg.get("voice_whisper_isolated") if cfg.get("voice_whisper_isolated") is not None else True)


def _filter(pcm: bytes, text: str) -> str:
    if len(pcm) < 3 * BYTES_PER_SEC and _norm(text).strip(" .!?,") in _HALLUCINATIONS:
        return ""
    return text


# ── ayrı süreç istemcisi ────────────────────────────────────────────────────
class _WorkerDied(Exception):
    """İşçi süreç beklenmedik şekilde kapandı."""


def worker_python() -> str:
    """İşçi için python yolu: pythonw.exe'nin stdio'su yoktur, bu yüzden yanındaki python.exe kullanılır."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.exists():
            return str(console)
    return str(exe)


class _WhisperProcess:
    def __init__(self, key: Tuple[str, str, str]) -> None:
        self.key = key
        self.proc: Optional[subprocess.Popen] = None
        self.ready = False
        self._lines: "queue.Queue[Optional[bytes]]" = queue.Queue()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self) -> None:
        model, lang, factory = self.key
        APP_DIR.mkdir(parents=True, exist_ok=True)
        argv = [worker_python(), "-m", "maskot.voice.whisper_worker", model, lang] + ([factory] if factory else [])
        env = dict(os.environ, PYTHONIOENCODING="utf-8", HF_HUB_DISABLE_PROGRESS_BARS="1",
                   HF_HUB_DISABLE_SYMLINKS_WARNING="1", MASKOT_WORKER="1")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if IS_WIN else 0
        with open(WORKER_LOG, "ab") as log_file:
            log_file.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} model={model} dil={lang} ---\n".encode("utf-8"))
            log_file.flush()
            self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log_file,
                                         cwd=str(SCRIPT_DIR), env=env, creationflags=flags)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True, name="whisper-okuyucu").start()
        log.info("Whisper işçi süreci başlatıldı (model %s)", model)

    def _pump(self, proc: subprocess.Popen) -> None:
        try:
            for line in iter(proc.stdout.readline, b""):
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            self._lines.put(None)                           # akış bitti: süreç kapandı

    def _next_message(self, timeout: float) -> dict:
        end = time.monotonic() + timeout
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            try:
                item = self._lines.get(timeout=min(1.0, remaining))
            except queue.Empty:
                continue
            if item is None:
                raise _WorkerDied()
            try:
                message = json.loads(item.decode("ascii", "replace"))
            except ValueError:
                continue                                    # protokol dışı satır
            if isinstance(message, dict):
                return message

    def wait_ready(self) -> None:
        message = self._next_message(READY_TIMEOUT)
        if message.get("ready"):
            self.ready = True
            return
        if message.get("missing"):
            raise VoiceError(INSTALL_HINT)
        raise VoiceError(str(message.get("error") or "Ses tanıma motoru başlatılamadı."))

    def transcribe(self, pcm: bytes) -> str:
        try:
            self.proc.stdin.write(len(pcm).to_bytes(8, "little") + pcm)
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise _WorkerDied() from exc
        message = self._next_message(RESULT_TIMEOUT)
        if not message.get("ok"):
            raise VoiceError(str(message.get("error") or "Ses tanıma başarısız."))
        return str(message.get("text") or "")

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None:
            return
        for action in (lambda: proc.stdin.close(), proc.terminate):
            try:
                action()
            except (OSError, ValueError):
                pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            proc.stdout.close()
        except (OSError, ValueError):
            pass

    def died_error(self) -> VoiceError:
        code = None
        if self.proc is not None:
            try:
                code = self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                code = None
        tail = _log_tail(3)
        message = (f"Çevrimdışı ses tanıma motoru beklenmedik şekilde kapandı (çıkış kodu {format_exit(code)}). "
                   f"Maskot çalışmaya devam ediyor; ayrıntı için {WORKER_LOG} dosyasına bak. "
                   "Geçici çözüm: Ayarlar > Ses bölümünden Gemini'yi seç.")
        return VoiceError(message + (f" Son satırlar: {tail}" if tail else ""))


def _log_tail(lines: int = 3) -> str:
    try:
        text = WORKER_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    rows = [r.strip() for r in text if r.strip() and not r.startswith("---")]
    return " | ".join(r[:160] for r in rows[-lines:])


def _drop_server() -> None:
    global _server
    _server = None


def _ensure_server(cfg) -> _WhisperProcess:
    global _server
    model, lang = _settings(cfg)
    factory = os.environ.get("MASKOT_WHISPER_FACTORY", "")          # yalnızca testler: sahte model
    key = (model, lang, factory)
    if _server is not None and (_server.key != key or not _server.alive()):
        _server.stop()
        _server = None
    if _server is None:
        if not factory and importlib.util.find_spec("faster_whisper") is None:
            raise VoiceError(INSTALL_HINT)
        srv = _WhisperProcess(key)
        try:
            srv.start()
            _server = srv                                   # yükleme sürerken de erişilebilsin (iptal / kapanış için)
            srv.wait_ready()
        except _WorkerDied:
            error = srv.died_error()
            srv.stop()
            _server = None
            raise error
        except TimeoutError:
            srv.stop()
            _server = None
            raise VoiceError(f"Whisper modeli {READY_TIMEOUT:g} sn içinde hazır olmadı. İnternet bağlantını ve disk "
                             "alanını kontrol et (ilk kullanımda model indirilir).")
        except VoiceError:
            srv.stop()
            _server = None
            raise
        except OSError as exc:
            srv.stop()
            _server = None
            raise VoiceError(f"Ses tanıma süreci başlatılamadı: {exc}") from exc
    return _server


def _transcribe_isolated(pcm: bytes, cfg) -> str:
    with _server_lock:
        srv = _ensure_server(cfg)
        try:
            return srv.transcribe(pcm)
        except _WorkerDied:
            error = srv.died_error()
            srv.stop()
            _drop_server()
            raise error
        except TimeoutError:
            srv.stop()
            _drop_server()
            raise VoiceError(f"Ses tanıma {RESULT_TIMEOUT:g} sn içinde bitmedi (zaman aşımı); motor bir sonraki "
                             "kullanımda yeniden başlatılacak.")


def shutdown() -> None:
    """İşçi süreci kapatır. Kilidi almaz: model yüklenirken/tanırken bloke olan iş parçacığını serbest bırakır."""
    srv = _server
    if srv is not None:
        srv.stop()


def abort_loading() -> None:
    """Model hâlâ yükleniyorsa (indirme dahil) işlemi keser; hazır motoru bozmaz."""
    srv = _server
    if srv is not None and not srv.ready:
        srv.stop()


atexit.register(shutdown)


def model_loaded(cfg) -> bool:
    """Whisper modeli hazır mı? (Değilse ilk kullanımda indirilip yüklenir.)"""
    if _isolated(cfg):
        srv = _server
        model, lang = _settings(cfg)
        return bool(srv is not None and srv.ready and srv.alive()
                    and srv.key == (model, lang, os.environ.get("MASKOT_WHISPER_FACTORY", "")))
    return (_settings(cfg)[0], "cpu", "int8") in _models


# ── süreç içi (yalıtımsız) mod: ayarlardan kapatılırsa ──────────────────────
def _load_whisper(cfg):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise VoiceError(INSTALL_HINT) from exc
    key = (_settings(cfg)[0], "cpu", "int8")
    with _lock:
        model = _models.get(key)
        if model is None:
            try:
                model = WhisperModel(key[0], device=key[1], compute_type=key[2])
            except Exception as exc:  # noqa: BLE001
                raise VoiceError(f"Whisper modeli yüklenemedi ({key[0]}): {exc}. İlk kullanımda model internetten "
                                 "indirilir; bağlantını ve disk alanını kontrol et.") from exc
            _models[key] = model
    return model


def _transcribe_inprocess(pcm: bytes, cfg) -> str:
    try:
        import numpy as np
    except ImportError as exc:
        raise VoiceError("'numpy' gerekli. Kurulum: pip install faster-whisper (numpy ile gelir).") from exc
    model = _load_whisper(cfg)
    lang = _settings(cfg)[1]
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    try:
        segments, _info = model.transcribe(audio, language=None if lang in ("", "auto") else lang, beam_size=1,
                                           vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments).strip()
    except Exception as exc:  # noqa: BLE001
        raise VoiceError(f"Ses tanıma başarısız: {exc}") from exc


def transcribe_whisper(pcm: bytes, cfg) -> str:
    text = _transcribe_isolated(pcm, cfg) if _isolated(cfg) else _transcribe_inprocess(pcm, cfg)
    return _filter(pcm, text)


def transcribe_gemini(pcm: bytes, cfg) -> str:
    wav = pcm_to_wav(pcm)
    body = {"contents": [{"role": "user", "parts": [
        {"text": GEMINI_PROMPT},
        {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode("ascii")}}]}],
        "generationConfig": {"temperature": 0.0}}
    data = generate_content(str(cfg.get("gemini_model")), body, cfg)
    parts = (((data.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def transcribe(pcm: bytes, cfg) -> str:
    """Ayardaki motorla kaydı yazıya çevirir: 'whisper' (çevrimdışı, varsayılan) ya da 'gemini' (bulut)."""
    if str(cfg.get("voice_stt") or "whisper").strip().lower() == "gemini":
        return transcribe_gemini(pcm, cfg)
    return transcribe_whisper(pcm, cfg)
