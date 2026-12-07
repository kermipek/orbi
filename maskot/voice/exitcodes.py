"""Windows çıkış kodlarını anlamlandırır (yerel kütüphane çökmelerini teşhis etmek için). Ağır bağımlılık içermez."""
from __future__ import annotations

from typing import Optional

EXIT_HINTS = {
    0xC0000005: "bellek erişim hatası",
    0xC000001D: "işlemci bu kütüphanenin gerektirdiği komutları desteklemiyor olabilir (AVX2)",
    0xC0000409: "yerel kütüphane kendini sonlandırdı (DLL/OpenMP çakışması olabilir)",
    0xC0000135: "gerekli bir DLL bulunamadı (Visual C++ 2015-2022 Redistributable x64 kurulu mu?)",
    0xC0000139: "bir DLL'de giriş noktası bulunamadı (kütüphane sürümleri uyumsuz olabilir)",
}


def format_exit(code: Optional[int]) -> str:
    if code is None:
        return "bilinmiyor"
    if code < 0 or code > 255:
        unsigned = code & 0xFFFFFFFF
        hint = EXIT_HINTS.get(unsigned)
        return f"{code} (0x{unsigned:08X})" + (f": {hint}" if hint else "")
    return str(code)
