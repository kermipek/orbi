"""AI Maskot: masaüstünde duran, şeffaf, sürüklenebilir yapay zeka asistanı.

Paket yapısı için README.md dosyasına bakın.
"""
from __future__ import annotations

import os
import sys

__version__ = "1.4.1"

# Atlananlar: kurulum denetimi (--kontrol) eksik paketleri kendisi raporlar; Whisper işçi süreci Qt'yi YÜKLEMEMELİ
# (yalıtımın amacı: Qt ile ctranslate2/onnxruntime DLL'lerini aynı süreçte buluşturmamak).
if "--kontrol" not in sys.argv and not os.environ.get("MASKOT_WORKER"):
    try:  # gerekli kütüphaneler yoksa anlaşılır bir iletiyle çık
        import psutil  # noqa: F401
        import requests  # noqa: F401
        from PyQt5 import QtCore  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        sys.exit(
            f"Eksik kütüphane: {exc.name}\n"
            "Kurulum: pip install -r requirements.txt"
        )
