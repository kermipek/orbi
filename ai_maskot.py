#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Başlatıcı: `python ai_maskot.py` (kodun tamamı maskot/ paketindedir).

`python ai_maskot.py --kontrol` kurulum denetimini çalıştırır (arayüz açmaz; eksik paketleri de raporlar).
"""
from __future__ import annotations

import sys

if "--kontrol" in sys.argv:                  # PyQt5 gibi paketler eksik olsa bile rapor verebilsin
    from maskot.selfcheck import run
    sys.exit(run(sys.argv[1:]))

from maskot.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
