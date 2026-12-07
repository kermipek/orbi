"""Ses katmanı hataları."""
from __future__ import annotations


class VoiceError(Exception):
    """Kullanıcıya olduğu gibi gösterilebilen ses hatası (eksik kütüphane, mikrofon, ağ ...)."""
