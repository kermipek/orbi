"""Whisper ayrı bir süreçte çalışır: yerel kütüphaneler (ctranslate2/onnxruntime) çökse bile maskot kapanmaz.

Kullanım (ana süreç başlatır): python -m maskot.voice.whisper_worker <model> <dil> [<fabrika modül:işlev>]

Protokol (ikili stdin/stdout):
  ana süreç → 8 bayt uzunluk (little-endian) + o kadar bayt 16 kHz/mono/int16 PCM
  işçi      → her yanıt tek satırlık ASCII JSON:  {"ready": true}
                                                   {"ok": true, "text": "..."}
                                                   {"ok": false, "error": "...", "missing": "faster_whisper"?}
Üçüncü argüman yalnızca testlerde modeli sahte bir sınıfla değiştirmek içindir.
"""
from __future__ import annotations

import importlib
import json
import os
import sys


def _emit(out, obj: dict) -> None:
    out.write((json.dumps(obj, ensure_ascii=True) + "\n").encode("ascii"))
    out.flush()


def _read_exact(stream, n: int):
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


def _load_model(name: str, factory: str):
    if factory:
        module, _, func = factory.partition(":")
        return getattr(importlib.import_module(module), func or "make_model")(name)
    from faster_whisper import WhisperModel
    return WhisperModel(name, device="cpu", compute_type="int8")


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    model_name = args[0] if args else "small"
    language = args[1] if len(args) > 1 else "tr"
    factory = args[2] if len(args) > 2 else ""

    out = sys.stdout.buffer
    inp = sys.stdin.buffer
    sys.stdout = sys.stderr                  # kütüphanelerin yanlışlıkla print etmesi protokolü bozmasın
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

    try:
        import numpy as np
        model = _load_model(model_name, factory)
    except ImportError as exc:
        _emit(out, {"ok": False, "missing": getattr(exc, "name", "") or "faster_whisper",
                    "error": f"Gerekli kütüphane yüklenemedi: {exc}"})
        return 3
    except BaseException as exc:  # noqa: BLE001 - yükleme sırasındaki her hata ana sürece iletilir
        _emit(out, {"ok": False, "error": f"Model yüklenemedi ({model_name}): {exc}"})
        return 2
    _emit(out, {"ready": True})

    lang = None if language in ("", "auto") else language
    while True:
        header = _read_exact(inp, 8)
        if header is None:                   # ana süreç kapandı
            return 0
        size = int.from_bytes(header, "little")
        data = _read_exact(inp, size) if size else b""
        if data is None:
            return 0
        try:
            audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            segments, _info = model.transcribe(audio, language=lang, beam_size=1, vad_filter=True,
                                               condition_on_previous_text=False)
            _emit(out, {"ok": True, "text": " ".join(s.text.strip() for s in segments).strip()})
        except BaseException as exc:  # noqa: BLE001
            _emit(out, {"ok": False, "error": f"Ses tanıma başarısız: {exc}"})


if __name__ == "__main__":
    sys.exit(main())
