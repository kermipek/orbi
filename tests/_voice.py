"""Ses testleri için yardımcılar: sentetik ses, sahte mikrofon ve sahte konuşmacı."""
from __future__ import annotations

import array
import math
import threading

RATE = 16000


def tone(ms: float, amp: int = 3000, freq: int = 220, rate: int = RATE) -> bytes:
    n = int(rate * ms / 1000)
    return array.array("h", (int(amp * math.sin(2 * math.pi * freq * i / rate)) for i in range(n))).tobytes()


def noise(ms: float, level: int = 40, rate: int = RATE) -> bytes:
    """Sabit genlikli (±level) kare dalga: RMS tam olarak `level`."""
    n = int(rate * ms / 1000)
    return array.array("h", (level if i % 2 else -level for i in range(n))).tobytes()


def chunked(pcm: bytes, ms: int = 80, rate: int = RATE):
    step = int(rate * ms / 1000) * 2
    return [pcm[i:i + step] for i in range(0, len(pcm), step)]


def speech_script(lead_ms: int = 400, speech_ms: int = 800, tail_ms: int = 2000):
    """Sessizlik + konuşma + sessizlik: 80 ms'lik parçalar listesi."""
    return chunked(noise(lead_ms) + tone(speech_ms) + noise(tail_ms))


class FakeRecorder:
    """Her `read_new` çağrısında senaryodaki bir sonraki parçayı veren sahte mikrofon."""

    def __init__(self, chunks=None, fail=None):
        self.chunks = list(chunks or [])
        self.fail = fail
        self.started = self.stopped = False
        self.trimmed = []
        self._buf = bytearray()

    def start(self):
        if self.fail:
            raise self.fail
        self.started = True

    def read_new(self):
        if self.chunks:
            chunk = self.chunks.pop(0)
            self._buf += chunk
            return chunk
        return b""

    def trim_keep(self, ms):
        self.trimmed.append(ms)

    def stop(self):
        self.stopped = True
        return bytes(self._buf)


class FakeSpeaker:
    """`speak` çağrılarını kaydeder; `hold` kurulursa `release` edilene kadar bekler (konuşma sürüyormuş gibi)."""

    def __init__(self, hold: bool = False, error: Exception | None = None, note: str = ""):
        self.spoken = []
        self.stops = 0
        self.error = error
        self._note = note
        self.hold = hold
        self.release = threading.Event()
        self.started = threading.Event()

    def speak(self, text):
        self.spoken.append(text)
        self.started.set()
        if self.hold:
            self.release.wait(5)
        if self.error:
            raise self.error

    def stop(self):
        self.stops += 1
        self.release.set()

    def pop_note(self):
        note, self._note = self._note, ""
        return note
