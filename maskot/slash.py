"""Slash komutları: /ses 40, /ozet, /pano ... komut ayrıştırma ve sonuç biçimleme."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .tools.audio import _MEDIA_ACTIONS
from .util import _clip, _norm


SLASH_HELP = (
    "Komutlar (mesajın başına / koy):\n"
    "/ozet · /cevir [dil] · /duzelt · /acikla  → panodaki metin üzerinde (ya da komuttan sonra yazdığın metinde)\n"
    "/bak [soru]  → ekrana bakar\n"
    "/ses 40 · /ses +10 · /ses sustur · /ses ac\n"
    "/parlaklik 70 · /parlaklik -10\n"
    "/oynat · /sonraki · /onceki · /medya dur\n"
    "/kilitle  → ekranı kilitler\n"
    "/odak [dk] · /odak mola · /odak durum · /odak bitir  → Pomodoro (odakta uyarılar susar)\n"
    "/yapilacak · /yapilacak ekle <iş> [yarın] · /yapilacak bitti <no> · /yapilacak sil <no>\n"
    "/sabah · /gunsonu  → özetleri şimdi göster · /gunluk  → günlük dosyasını aç\n"
    "/dinle · /konus <metin> · /sessiz  → sesli konuşma (mikrofon düğmesi de aynı işi görür)\n"
    "/klasor <ad> [@konum]  → klasör oluşturur (varsayılan: masaüstü; örn. /klasor Fatura @belgeler)\n"
    "/pano · /pano 3 · /pano kelime · /pano temizle\n"
    "/yeni  → sohbeti sıfırla · /ayarlar\n"
    "İpucu: '/' ile başlayan bir mesajı komut olmadan göndermek için önüne bir boşluk koy."
)

_LANGS = {
    "turkce": "Türkçe", "ingilizce": "İngilizce", "english": "İngilizce", "almanca": "Almanca",
    "fransizca": "Fransızca", "ispanyolca": "İspanyolca", "italyanca": "İtalyanca", "rusca": "Rusça",
    "arapca": "Arapça", "japonca": "Japonca", "cince": "Çince", "korece": "Korece", "portekizce": "Portekizce",
}
_LANG_CODES = {"tr": "Türkçe", "en": "İngilizce", "de": "Almanca", "fr": "Fransızca", "es": "İspanyolca",
               "it": "İtalyanca", "ru": "Rusça", "ar": "Arapça", "ja": "Japonca", "zh": "Çince",
               "ko": "Korece", "pt": "Portekizce"}

_SLASH_ALIASES = {
    "ozet": "ozet", "summary": "ozet", "cevir": "cevir", "translate": "cevir",
    "duzelt": "duzelt", "fix": "duzelt", "acikla": "acikla", "explain": "acikla", "bak": "bak",
    "ses": "ses", "volume": "ses", "parlaklik": "parlaklik", "brightness": "parlaklik",
    "medya": "medya", "muzik": "medya",
    "oynat": "oynat", "duraklat": "oynat", "play": "oynat", "pause": "oynat",
    "sonraki": "sonraki", "next": "sonraki", "onceki": "onceki", "prev": "onceki", "previous": "onceki",
    "kilitle": "kilitle", "lock": "kilitle",
    "odak": "odak", "focus": "odak", "pomodoro": "odak", "pomo": "odak",
    "yapilacak": "yapilacak", "yapilacaklar": "yapilacak", "gorev": "yapilacak", "gorevler": "yapilacak",
    "todo": "yapilacak", "todos": "yapilacak",
    "sabah": "sabah", "morning": "sabah", "gunsonu": "gunsonu", "aksam": "gunsonu", "eod": "gunsonu",
    "gunluk": "gunluk", "log": "gunluk",
    "klasor": "klasor", "mkdir": "klasor",
    "dinle": "dinle", "listen": "dinle",
    "konus": "konus", "soyle": "konus", "oku": "konus", "speak": "konus",
    "sessiz": "sessiz", "sus": "sessiz",
    "yeni": "yeni", "sil": "yeni", "temizle": "yeni", "new": "yeni", "clear": "yeni",
    "ayarlar": "ayarlar", "settings": "ayarlar",
    "yardim": "yardim", "help": "yardim", "?": "yardim",
    "pano": "pano", "clip": "pano", "clipboard": "pano",
}
_CLIPBOARD_SRC = "Panodaki metni read_clipboard aracıyla oku ve"


def _split_lang(rest: str) -> Tuple[Optional[str], str]:
    parts = rest.split(None, 1)
    if parts:
        word = _norm(parts[0])
        if word in _LANGS:
            return _LANGS[word], (parts[1] if len(parts) > 1 else "")
        if word in _LANG_CODES and len(parts) == 1:          # 'it', 'de' gibi kısa kodlar yalnızca tek başına
            return _LANG_CODES[word], ""
    return None, rest


def _parse_level_arg(rest: str, allow_mute: bool) -> Optional[Tuple[str, Optional[int]]]:
    r = _norm(rest)
    if not r:
        return "get", None
    if allow_mute:
        if r in ("sustur", "mute", "kapat", "sessiz"):
            return "mute", None
        if r in ("ac", "unmute", "sesli"):
            return "unmute", None
    m = re.fullmatch(r"([+-])\s*%?\s*(\d{1,3})", r)
    if m:
        return ("up" if m.group(1) == "+" else "down"), min(100, int(m.group(2)))
    m = re.fullmatch(r"%?\s*(\d{1,3})\s*%?", r)
    if m:
        return "set", min(100, int(m.group(1)))
    return None


# ── Kendi slash komutların (config.json > custom_commands) ──────────────────
_CUSTOM_NAME = re.compile(r"[a-z0-9_-]{1,30}")
MAX_CUSTOM_PROMPT = 2000


def normalize_custom_commands(raw: object) -> Tuple[Dict[str, dict], List[str]]:
    """{'/ad': 'istem'} sözlüğünü doğrular. Döndürür: ({anahtar: {'name', 'prompt'}}, uyarılar).

    Anahtar, Türkçe harfleri sadeleştirilmiş küçük harfli addır ('/Özet2' → 'ozet2'); yerleşik
    komutlarla çakışanlar ve geçersiz tanımlar uyarıyla birlikte yok sayılır.
    """
    out: Dict[str, dict] = {}
    warns: List[str] = []
    if not isinstance(raw, dict):
        return out, warns
    for k, v in raw.items():
        name = str(k).strip().lstrip("/").strip()
        key = _norm(name)
        if not _CUSTOM_NAME.fullmatch(key):
            warns.append(f"'{k}' geçersiz ad (harf, rakam, - ve _ kullan; en çok 30 karakter)")
            continue
        if key in _SLASH_ALIASES:
            warns.append(f"/{key} yerleşik bir komutla çakıştığı için yok sayıldı")
            continue
        prompt = str(v).strip() if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""
        if not prompt:
            warns.append(f"/{key} için istem boş")
            continue
        if len(prompt) > MAX_CUSTOM_PROMPT:
            warns.append(f"/{key} istemi {MAX_CUSTOM_PROMPT} karakterden uzun")
            continue
        out[key] = {"name": "/" + name.lower(), "prompt": prompt}
    return out, warns


def render_custom_prompt(prompt: str, rest: str) -> Optional[str]:
    """İstem şablonunu doldurur: {girdi} = komuttan sonra yazılan metin, {pano} = panodaki metin.

    {girdi} kullanılıyor ama metin verilmemişse (ve {pano} yoksa) None döner (kullanım hatası).
    """
    uses_input = "{girdi}" in prompt
    uses_clip = "{pano}" in prompt
    if uses_input and not rest and not uses_clip:
        return None
    text = prompt.replace("{girdi}", rest).replace("{pano}", "panodaki metin")
    if uses_clip:
        return (f"{_CLIPBOARD_SRC} aşağıdaki isteği ona uygula ('panodaki metin' derken o metni "
                f"kastediyorum):\n\n{text}")
    if rest and not uses_input:
        return f"{text}\n\nEk bilgi: {rest}"
    return text


def parse_custom_lines(text: str) -> Tuple[Dict[str, str], List[str]]:
    """Ayarlar penceresindeki '/ad = istem' satırlarını sözlüğe çevirir. Döndürür: ({'/ad': istem}, hatalar)."""
    result: Dict[str, str] = {}
    errors: List[str] = []
    seen: Dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, prompt = line.partition("=")
        if not sep:
            errors.append(f"Satır {n}: '/ad = istem' biçiminde olmalı")
            continue
        entries, warns = normalize_custom_commands({name.strip(): prompt.strip()})
        if not entries:
            errors.append(f"Satır {n}: {warns[0] if warns else 'geçersiz tanım'}")
            continue
        (key, entry), = entries.items()
        if key in seen:
            errors.append(f"Satır {n}: {entry['name']} zaten {seen[key]}. satırda tanımlı")
            continue
        seen[key] = n
        result[entry["name"]] = entry["prompt"]
    return result, errors


def custom_to_lines(raw: object) -> str:
    """Kayıtlı özel komutları ayarlar penceresindeki satır biçimine çevirir."""
    if not isinstance(raw, dict):
        return ""
    return "\n".join(f"/{str(k).strip().lstrip('/')} = {v}" for k, v in raw.items())


def help_text(custom: object = None) -> str:
    """Yerleşik yardım metni + (varsa) kendi komutların ve uyarılar."""
    entries, warns = normalize_custom_commands(custom)
    if not entries and not warns:
        return SLASH_HELP
    head, _, tip = SLASH_HELP.rpartition("\n")
    lines = [f"{e['name']}  → {_clip(e['prompt'], 50)}" for e in entries.values()]
    extra = ("\nKendi komutların:\n" + "\n".join(lines)) if lines else ""
    if warns:
        extra += "\n⚠ " + " · ".join(warns[:3])
    return head + extra + "\n" + tip


_TODO_USAGE = ("Kullanım: /yapilacak · /yapilacak ekle <iş> [bugün|yarın|GG.AA.YYYY] · /yapilacak bitti <no> · "
               "/yapilacak sil <no> · /yapilacak bugun · /yapilacak tumu · /yapilacak temizle")


def _split_due(text: str) -> Tuple[str, Optional[str]]:
    """İş metninin sonundaki 'bugün' / 'yarın' / 'YYYY-AA-GG' / 'GG.AA.YYYY' ifadesini ayırır."""
    parts = text.rsplit(None, 1)
    if len(parts) == 2:
        word, today = _norm(parts[1]), datetime.now().date()
        due: Optional[date] = None
        if word in ("bugun", "today"):
            due = today
        elif word in ("yarin", "tomorrow"):
            due = today + timedelta(days=1)
        else:
            m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", word)
            m2 = re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", word)
            try:
                if m:
                    due = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                elif m2:
                    due = date(int(m2.group(3)), int(m2.group(2)), int(m2.group(1)))
            except ValueError:
                due = None
        if due is not None and parts[0].strip():
            return parts[0].strip(), due.isoformat()
    return text.strip(), None


def _resolve_todo(rest: str) -> dict:
    sub, _, arg = rest.partition(" ")
    s, arg = _norm(sub), arg.strip()
    tool = lambda name, args: {"type": "tool", "name": name, "args": args}   # noqa: E731
    if not s:
        return tool("list_todos", {"scope": "open"})
    if s in ("bugun", "today"):
        return tool("list_todos", {"scope": "today"})
    if s in ("tumu", "hepsi", "all"):
        return tool("list_todos", {"scope": "all"})
    if s in ("biten", "bitenler", "tamamlananlar", "done"):
        return tool("list_todos", {"scope": "done"})
    if s in ("temizle", "clear"):
        return tool("delete_todo", {"query": "tamamlananlar"})
    if s in ("ekle", "add", "+"):
        text, due = _split_due(arg)
        if not text:
            return {"type": "error", "message": "Kullanım: /yapilacak ekle <iş> [bugün|yarın|GG.AA.YYYY]"}
        args: Dict[str, object] = {"text": text}
        if due:
            args["due_date"] = due
        return tool("add_todo", args)
    if s in ("bitti", "bitir", "tamam", "tamamla", "yapildi", "done", "x"):
        if not arg:
            return {"type": "error", "message": "Kullanım: /yapilacak bitti <no veya iş metninden bir kelime>"}
        return tool("complete_todo", {"query": arg})
    if s in ("sil", "kaldir", "delete", "rm"):
        if not arg:
            return {"type": "error", "message": "Kullanım: /yapilacak sil <no veya iş metninden bir kelime>"}
        return tool("delete_todo", {"query": arg})
    return {"type": "error", "message": _TODO_USAGE}


def resolve_slash(text: str, custom: object = None) -> dict:
    """'/komut argüman' metnini yapılacak işe çevirir.

    Döndürür: {'type': 'llm', 'prompt'} | {'type': 'tool', 'name', 'args'} |
              {'type': 'local', 'name', 'arg'} | {'type': 'error', 'message'}
    """
    head, _, rest = text[1:].strip().partition(" ")
    rest = rest.strip()
    raw_cmd = _norm(head)
    if not raw_cmd:
        return {"type": "local", "name": "yardim", "arg": ""}
    cmd = _SLASH_ALIASES.get(raw_cmd)
    if cmd is None:
        entry = normalize_custom_commands(custom)[0].get(raw_cmd)
        if entry is not None:
            prompt = render_custom_prompt(entry["prompt"], rest)
            if prompt is None:
                return {"type": "error", "message": f"Kullanım: {entry['name']} <metin>"}
            return {"type": "llm", "prompt": prompt}
        return {"type": "error", "message": f"Bilinmeyen komut: /{head}. Komutlar için /yardim yaz."}

    if cmd in ("yeni", "ayarlar", "yardim", "pano", "sabah", "gunsonu", "gunluk",
               "dinle", "konus", "sessiz"):
        return {"type": "local", "name": cmd, "arg": rest}

    if cmd == "ozet":
        if rest:
            return {"type": "llm", "prompt": f"Şu metni kısaca özetle (3-5 cümle):\n\n{rest}"}
        return {"type": "llm", "prompt": f"{_CLIPBOARD_SRC} kısaca özetle (3-5 cümle). Pano içeriğini tekrar etme."}
    if cmd == "cevir":
        lang, body = _split_lang(rest)
        target = lang or "Türkçe (metin zaten Türkçeyse İngilizce)"
        tail = "Yalnızca çeviriyi yaz, açıklama ekleme."
        if body:
            return {"type": "llm", "prompt": f"Şu metni çevir. Hedef dil: {target}. {tail}\n\n{body}"}
        return {"type": "llm", "prompt": f"{_CLIPBOARD_SRC} çevir. Hedef dil: {target}. {tail}"}
    if cmd == "duzelt":
        tail = ("yazım ve dilbilgisi hatalarını düzelt; anlamı, tonu ve biçimi değiştirme. Yalnızca düzeltilmiş "
                "metni yaz (panoya yazma; kullanıcı balondaki Kopyala düğmesini kullanır).")
        if rest:
            return {"type": "llm", "prompt": f"Şu metnin {tail}\n\n{rest}"}
        return {"type": "llm", "prompt": f"{_CLIPBOARD_SRC} {tail}"}
    if cmd == "acikla":
        tail = ("açıkla. Bir hata mesajı ya da log ise ne anlama geldiğini, olası nedenini ve çözüm adımlarını "
                "kısaca sırala.")
        if rest:
            return {"type": "llm", "prompt": f"Şunu {tail}\n\n{rest}"}
        return {"type": "llm", "prompt": f"{_CLIPBOARD_SRC} {tail}"}
    if cmd == "bak":
        q = rest or "Ekranda ne var, kısaca anlat."
        return {"type": "llm", "prompt": f"Ekrana bak (look_at_screen aracını kullan) ve şunu yanıtla: {q}"}

    if cmd in ("ses", "parlaklik"):
        parsed = _parse_level_arg(rest, allow_mute=(cmd == "ses"))
        if parsed is None:
            use = ("/ses 40 · /ses +10 · /ses -10 · /ses sustur · /ses ac" if cmd == "ses"
                   else "/parlaklik 70 · /parlaklik +10 · /parlaklik -10")
            return {"type": "error", "message": f"Kullanım: {use}"}
        act, level = parsed
        args: Dict[str, object] = {"action": act}
        if level is not None:
            args["level"] = level
        return {"type": "tool", "name": "control_volume" if cmd == "ses" else "control_brightness", "args": args}

    if cmd in ("oynat", "sonraki", "onceki", "medya"):
        if cmd == "medya":
            act = _MEDIA_ACTIONS.get(_norm(rest)) if rest else "play_pause"
            if act is None:
                return {"type": "error", "message": "Kullanım: /medya · /medya sonraki · /medya onceki · /medya dur"}
        else:
            act = {"oynat": "play_pause", "sonraki": "next", "onceki": "previous"}[cmd]
        return {"type": "tool", "name": "media_control", "args": {"action": act}}
    if cmd == "kilitle":
        return {"type": "tool", "name": "lock_screen", "args": {}}
    if cmd == "klasor":
        tokens = rest.split()
        location = tokens.pop()[1:] if tokens and tokens[-1].startswith("@") and len(tokens[-1]) > 1 else ""
        name = " ".join(tokens).strip()
        if not name:
            return {"type": "error", "message": "Kullanım: /klasor <ad> [@konum]  (konum: masaüstü, belgeler, "
                                                "indirilenler, resimler ...)"}
        return {"type": "tool", "name": "create_folder", "args": {"name": name, **({"location": location} if location else {})}}
    if cmd == "yapilacak":
        return _resolve_todo(rest)
    if cmd == "odak":
        usage = "Kullanım: /odak · /odak 45 · /odak mola · /odak mola 10 · /odak durum · /odak bitir"
        r = _norm(rest)
        if not r:
            return {"type": "tool", "name": "focus_mode", "args": {"action": "start"}}
        if r in ("bitir", "dur", "durdur", "iptal", "kapat", "stop", "off"):
            return {"type": "tool", "name": "focus_mode", "args": {"action": "stop"}}
        if r in ("durum", "status", "kalan", "?"):
            return {"type": "tool", "name": "focus_mode", "args": {"action": "status"}}
        m = re.fullmatch(r"(mola|break)(?:\s+(\d{1,3})(?:\s*(?:dk|dakika|min|m))?)?", r)
        if m:
            args: Dict[str, object] = {"action": "break"}
            if m.group(2):
                args["minutes"] = int(m.group(2))
            return {"type": "tool", "name": "focus_mode", "args": args}
        m = re.fullmatch(r"(\d{1,3})(?:\s*(?:dk|dakika|min|m))?", r)
        if m:
            minutes = int(m.group(1))
            if not 1 <= minutes <= 180:
                return {"type": "error", "message": "Odak süresi 1 ile 180 dakika arasında olmalı."}
            return {"type": "tool", "name": "focus_mode", "args": {"action": "start", "minutes": minutes}}
        return {"type": "error", "message": usage}
    return {"type": "error", "message": f"Komut işlenemedi: /{head}"}


_MEDIA_TEXT = {"play_pause": "⏯ Oynat/duraklat gönderildi.", "next": "⏭ Sonraki parça.",
               "previous": "⏮ Önceki parça.", "stop": "⏹ Durdurma komutu gönderildi."}


def format_todo_list(result: dict) -> str:
    """list_todos sonucunu balon metnine çevirir (en çok 8 satır)."""
    items = result.get("gorevler") or []
    scope = result.get("kapsam")
    if not items:
        return {"acik": "Açık işin yok. 🎉", "bugun": "Bugün için bekleyen iş yok. 🎉",
                "tamamlanan": "Henüz tamamlanmış iş yok.", "tumu": "Listede hiç iş yok."}.get(scope, "Liste boş.")
    if scope == "tamamlanan":
        head = "✅ Tamamlananlar"
    else:
        head = f"📝 Yapılacaklar · {result.get('acik_toplam', 0)} açık"
        if result.get("geciken"):
            head += f" · {result['geciken']} gecikmiş"
        if result.get("bugun_icin"):
            head += f" · bugün {result['bugun_icin']}"
    lines = []
    for g in items[:8]:
        mark = "✓" if g.get("tamam") else ("⚠" if g.get("gecikmis") else "•")
        lines.append(f"{mark} #{g['id']} {g['metin']}" + (f" · {g['son_tarih']}" if g.get("son_tarih") else ""))
    extra = max(0, len(items) - 8) + int(result.get("daha_fazla", 0))
    text = head + "\n" + "\n".join(lines)
    if extra:
        text += f"\n… ve {extra} iş daha"
    if scope != "tamamlanan":
        text += "\n/yapilacak bitti <no> ile bitir"
    return text


def format_tool_result(name: str, result: dict) -> str:
    """Slash komutuyla çalıştırılan aracın sonucunu kısa bir balon metnine çevirir."""
    if not isinstance(result, dict):
        return str(result)
    if result.get("hata"):
        return f"⚠ {result['hata']}"
    if name == "control_volume":
        return f"🔊 Ses %{result.get('ses_seviyesi')}" + (" (sessiz)" if result.get("sessiz") else "")
    if name == "control_brightness":
        return f"🔆 Parlaklık %{result.get('parlaklik')}"
    if name == "media_control":
        return _MEDIA_TEXT.get(str(result.get("islem")), "Medya komutu gönderildi.")
    if name == "lock_screen":
        return "🔒 Ekran kilitlendi."
    if name == "create_folder":
        return (f"📁 Klasör oluşturuldu: {result.get('yol')}" if result.get("olusturuldu")
                else f"📁 Klasör zaten vardı: {result.get('yol')}")
    if name == "add_todo":
        text = f"📝 Eklendi: #{result.get('id')} {result.get('metin')}"
        if result.get("son_tarih"):
            text += f" · {result['son_tarih']}"
        if result.get("hatirlatici"):
            text += f"\n⏰ Hatırlatıcı: {result['hatirlatici']}"
        if result.get("hatirlatici_hata"):
            text += f"\n⚠ Hatırlatıcı kurulamadı: {result['hatirlatici_hata']}"
        return text
    if name == "complete_todo":
        left = result.get("kalan_acik", 0)
        return (f"✅ Tamamlandı: #{result.get('id')} {result.get('metin')}"
                + (f" · {left} iş kaldı" if left else " · hepsi bitti! 🎉"))
    if name == "delete_todo":
        return f"🗑 {result.get('silinen_sayisi', 0)} kayıt silindi."
    if name == "list_todos":
        return format_todo_list(result)
    if name == "focus_mode":
        op = result.get("islem")
        if op == "odak_basladi":
            return f"🍅 Odak başladı: {result.get('sure_dk'):g} dk (bitiş {result.get('bitis')}). Uyarılar bu sürede susturuldu."
        if op == "mola_basladi":
            return f"☕ Mola başladı: {result.get('sure_dk'):g} dk (bitiş {result.get('bitis')})."
        if op == "bitirildi":
            return "Odak modunu bitirdim."
        if op == "zaten_kapali":
            return "Odak modu zaten kapalı."
        if result.get("aktif"):
            icon, name_tr = ("🍅", "Odak") if result.get("faz") == "odak" else ("☕", "Mola")
            return (f"{icon} {name_tr}: {result.get('kalan_dk'):g} dk kaldı (bitiş {result.get('bitis')}) · "
                    f"tamamlanan tur: {result.get('tamamlanan_tur', 0)}")
        return f"Odak modu kapalı. Tamamlanan tur: {result.get('tamamlanan_tur', 0)}"
    return "Tamam. ✓"
