"""Uyandırma ifadesi ("Hey Han") eşleştirme: Whisper çıktısındaki küçük yazım farklarına toleranslıdır."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Optional

from ..util import _norm

_WORD = re.compile(r"\w+", re.UNICODE)
_TOKEN_MIN = 0.78
_JOINED_MIN = 0.8


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def match_wake_word(text: str, wake: str) -> Optional[str]:
    """Metin uyandırma ifadesiyle başlıyorsa kalan komutu ('' olabilir) döndürür; başlamıyorsa None.

    "Hey, Han! saat kaç?" → "saat kaç?"; "Hayhan" ve "hey han." gibi yazılışlar da kabul edilir.
    """
    wake_tokens = [_norm(t) for t in _WORD.findall(wake or "")]
    if not wake_tokens:
        return None
    spans = [(m.start(), m.end(), _norm(m.group())) for m in _WORD.finditer(text or "")]
    if not spans:
        return None
    n = len(wake_tokens)
    joined = "".join(wake_tokens)

    def rest_after(count: int) -> str:
        end = spans[count - 1][1]
        return text[end:].lstrip(" ,.:;!?-–—\t\n").strip()

    if len(spans) >= n and all(_ratio(spans[i][2], wake_tokens[i]) >= _TOKEN_MIN for i in range(n)):
        return rest_after(n)
    if len(spans) >= n and _ratio("".join(s[2] for s in spans[:n]), joined) >= _JOINED_MIN:
        return rest_after(n)
    if n > 1 and _ratio(spans[0][2], joined) >= _JOINED_MIN:        # "heyhan" tek sözcük olarak yazılmış
        return rest_after(1)
    return None
