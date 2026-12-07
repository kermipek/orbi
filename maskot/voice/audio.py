"""Mikrofon yakalama (sounddevice), sessizlik algılama (VAD) ve ses yardımcıları."""
from __future__ import annotations

import io
import sys
import threading
import wave
from array import array
from typing import Optional, Union

from .errors import VoiceError

SAMPLE_RATE = 16000                       # Whisper ve Gemini için 16 kHz, tek kanal, 16 bit
BYTES_PER_SEC = SAMPLE_RATE * 2


def pcm_to_wav(pcm: bytes, rate: int = SAMPLE_RATE, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def rms(pcm: bytes) -> float:
    """16 bit PCM bloğunun etkin (RMS) genliği; boşsa 0."""
    n = len(pcm) // 2
    if n == 0:
        return 0.0
    samples = array("h")
    samples.frombytes(pcm[:n * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return (sum(s * s for s in samples) / n) ** 0.5


def parse_device(value: object) -> Optional[Union[int, str]]:
    """Ayardaki mikrofon: boş = varsayılan, rakam = cihaz numarası, metin = ad parçası."""
    text = str(value or "").strip()
    if not text:
        return None
    return int(text) if text.isdigit() else text


class Endpointer:
    """Enerji tabanlı konuşma başı/sonu algılayıcı.

    Başta kısa bir süre ortam gürültüsünü ölçer, eşiği ona göre belirler. Konuşma başladıktan sonra
    `silence_ms` kadar sessizlik olursa "end" döner. Olaylar: "end", "timeout", "no_speech" ya da None.
    """
    CALIBRATE_MS = 300
    MIN_THRESHOLD = 300.0
    MAX_THRESHOLD = 1500.0
    MIN_SPEECH_MS = 200

    def __init__(self, silence_ms: int = 1200, max_ms: int = 30000, no_speech_ms: Optional[int] = 7000,
                 rate: int = SAMPLE_RATE) -> None:
        self.silence_ms = silence_ms
        self.max_ms = max_ms
        self.no_speech_ms = no_speech_ms
        self.rate = rate
        self.threshold = self.MIN_THRESHOLD
        self.calibrated = False
        self.speech_started = False
        self.elapsed_ms = 0.0
        self.waiting_ms = 0.0               # konuşma başlamadan geçen süre
        self.speech_ms = 0.0
        self._floor: Optional[float] = None
        self._cal_ms = 0.0
        self._silence_run = 0.0

    def reset_wait(self) -> None:
        """Konuşma beklerken sayacı sıfırlar (eşik korunur)."""
        self.waiting_ms = 0.0
        self.speech_ms = 0.0

    def feed(self, pcm: bytes) -> Optional[str]:
        ms = len(pcm) / 2 / self.rate * 1000.0
        if ms <= 0:
            return None
        level = rms(pcm)
        self.elapsed_ms += ms
        if not self.calibrated:
            self._floor = level if self._floor is None else min(self._floor, level)
            self._cal_ms += ms
            self.waiting_ms += ms
            if self._cal_ms >= self.CALIBRATE_MS:
                self.threshold = min(self.MAX_THRESHOLD, max(self.MIN_THRESHOLD, 3.0 * (self._floor or 0.0)))
                self.calibrated = True
            return self._limit_event()

        if level > self.threshold:
            self.speech_ms += ms
            self._silence_run = 0.0
            if not self.speech_started and self.speech_ms >= self.MIN_SPEECH_MS:
                self.speech_started = True
        else:
            if self.speech_started:
                self._silence_run += ms
            else:
                self.speech_ms = 0.0        # tek seferlik gürültü patlamasını konuşma sayma
                self.waiting_ms += ms
        if self.speech_started and self._silence_run >= self.silence_ms:
            return "end"
        return self._limit_event()

    def _limit_event(self) -> Optional[str]:
        if self.elapsed_ms >= self.max_ms:
            return "timeout"
        if self.no_speech_ms and not self.speech_started and self.waiting_ms >= self.no_speech_ms:
            return "no_speech"
        return None


class Recorder:
    """sounddevice ile mikrofondan 16 kHz/mono/16 bit ham ses toplar (diske yazmaz)."""

    def __init__(self, device: Optional[Union[int, str]] = None, rate: int = SAMPLE_RATE) -> None:
        self.device = device
        self.rate = rate
        self._buf = bytearray()
        self._pos = 0
        self._lock = threading.Lock()
        self._stream = None

    def start(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceError("Mikrofon için 'sounddevice' kütüphanesi gerekli. "
                             "Kurulum: pip install sounddevice") from exc
        except OSError as exc:              # PortAudio kütüphanesi yok (Linux)
            raise VoiceError(f"PortAudio bulunamadı ({exc}). Linux'ta 'libportaudio2' paketi gerekir.") from exc
        try:
            self._stream = sd.RawInputStream(samplerate=self.rate, channels=1, dtype="int16",
                                             blocksize=int(self.rate * 0.05), device=self.device,
                                             callback=self._callback)
            self._stream.start()
        except Exception as exc:  # noqa: BLE001 - PortAudioError dahil her şey kullanıcıya iletilir
            self._stream = None
            raise VoiceError(f"Mikrofon açılamadı: {exc}. Windows'ta Ayarlar > Gizlilik > Mikrofon altında "
                             "masaüstü uygulamalarına izin verildiğinden emin ol.") from exc

    def _callback(self, indata, frames, time_info, status) -> None:  # PortAudio iş parçacığında çalışır
        with self._lock:
            self._buf.extend(bytes(indata))

    def read_new(self) -> bytes:
        """Son okumadan beri gelen ses."""
        with self._lock:
            data = bytes(self._buf[self._pos:])
            self._pos = len(self._buf)
        return data

    def trim_keep(self, ms: int) -> None:
        """Belleği sınırlı tutmak için yalnızca son `ms` milisaniyeyi bırakır."""
        keep = int(self.rate * ms / 1000) * 2
        with self._lock:
            removed = len(self._buf) - keep
            if removed > 0:
                del self._buf[:removed]
                self._pos = max(0, self._pos - removed)

    def stop(self) -> bytes:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            return bytes(self._buf)


def play_pcm(pcm: bytes, rate: int, stop: threading.Event) -> None:
    """Ham 16 bit mono sesi çalar; `stop` kurulursa hemen keser (engelleyicidir: iş parçacığında çağır)."""
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise VoiceError("Ses çalmak için 'sounddevice' kütüphanesi gerekli. Kurulum: pip install sounddevice") from exc
    step = max(2, (rate // 10) * 2)         # 100 ms'lik parçalar
    try:
        with sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16") as out:
            for i in range(0, len(pcm), step):
                if stop.is_set():
                    break
                out.write(pcm[i:i + step])
    except Exception as exc:  # noqa: BLE001
        raise VoiceError(f"Ses çıkışı açılamadı: {exc}") from exc
