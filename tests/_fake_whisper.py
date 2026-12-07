"""Sahte Whisper modeli: işçi sürecin (maskot.voice.whisper_worker) protokolünü gerçek model olmadan sınamak için.

Davranış, süreç başlatılırken ortam değişkenleriyle seçilir:
  FAKE_WHISPER_LOAD = fail | missing | slow
  FAKE_WHISPER_MODE = echo (varsayılan) | crash | hang | noisy | hallu | error
"""
import os
import sys
import time


class Segment:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self, name):
        self.name = name

    def transcribe(self, audio, **kw):
        mode = os.environ.get("FAKE_WHISPER_MODE", "echo")
        if mode == "crash":
            os._exit(139)                                   # yerel kütüphane çökmesini taklit eder
        if mode == "hang":
            time.sleep(60)
        if mode == "error":
            raise RuntimeError("çözülemedi")
        if mode == "noisy":
            print("kütüphane stdout'a yazdı")                # protokolü bozmamalı
        if mode == "hallu":
            return iter([Segment("Altyazı M.K.")]), None
        text = (f"duydum {len(audio)} örnek model={self.name} dil={kw.get('language')} vad={kw.get('vad_filter')} "
                f"qt={'PyQt5' in sys.modules} psutil={'psutil' in sys.modules}")
        return iter([Segment(text)]), None


def make_model(name):
    load = os.environ.get("FAKE_WHISPER_LOAD", "")
    if load == "fail":
        raise RuntimeError("model dosyası bozuk")
    if load == "missing":
        raise ImportError("No module named 'faster_whisper'", name="faster_whisper")
    if load == "slow":
        time.sleep(30)
    return FakeModel(name)
