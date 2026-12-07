"""Araçlar: dosya/klasör açma ve dosya arama."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QStandardPaths

from ..constants import IS_MAC, IS_WIN
from ..util import _clip, _norm, _std_dir


def _folder_aliases() -> Dict[str, Path]:
    S = QStandardPaths
    return {
        "masaustu": _std_dir(S.DesktopLocation), "desktop": _std_dir(S.DesktopLocation),
        "belgeler": _std_dir(S.DocumentsLocation), "dokumanlar": _std_dir(S.DocumentsLocation),
        "documents": _std_dir(S.DocumentsLocation),
        "indirilenler": _std_dir(S.DownloadLocation), "downloads": _std_dir(S.DownloadLocation),
        "resimler": _std_dir(S.PicturesLocation), "fotograflar": _std_dir(S.PicturesLocation),
        "pictures": _std_dir(S.PicturesLocation),
        "muzik": _std_dir(S.MusicLocation), "music": _std_dir(S.MusicLocation),
        "videolar": _std_dir(S.MoviesLocation), "videos": _std_dir(S.MoviesLocation),
        "ev": Path.home(), "home": Path.home(), "kullanici klasoru": Path.home(),
    }


_BLOCKED_EXT = {".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe", ".js",
                ".jse", ".wsf", ".scr", ".lnk", ".reg", ".sh", ".command", ".app", ".jar"}


# ── klasör oluşturma ────────────────────────────────────────────────────────
_WIN_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_BAD_NAME_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
MAX_FOLDER_DEPTH = 5


def _clean_segment(segment: str) -> Optional[str]:
    """Tek bir klasör adı parçasını Windows/Linux için güvenli hale getirir; kullanılamazsa None."""
    seg = segment.strip().rstrip(". ")
    if (not seg or seg in (".", "..") or len(seg) > 100 or _BAD_NAME_CHARS.search(seg)
            or seg.split(".")[0].lower() in _WIN_RESERVED):
        return None
    return seg


def _resolve_location(location: str) -> Tuple[Optional[Path], str]:
    """'masaüstü', 'belgeler' gibi bir adı ya da kullanıcı klasörü içindeki bir yolu klasöre çevirir."""
    raw = str(location or "").strip().strip('"').strip("'") or "masaüstü"
    aliases = _folder_aliases()
    key = _norm(raw)
    if key in aliases:
        return aliases[key], ""
    words = key.split()
    for alias, folder in aliases.items():
        # Türkçe ekli söylenişler ("masaüstüne", "belgelerime"): yalnızca uzun takma adlarda sonek payı bırak;
        # kısa olanlar ("ev") birebir eşleşmeli, yoksa "evrak" gibi sözcükler yanlış konuma gider.
        if words and len(words) <= 2 and (words[0] == alias or (
                len(alias) >= 5 and words[0].startswith(alias) and len(words[0]) - len(alias) <= 5)):
            return folder, ""
    if re.search(r"[\\/]|^[A-Za-z]:|^~", raw):
        path = Path(os.path.expandvars(os.path.expanduser(raw)))
        try:
            path.resolve().relative_to(Path.home().resolve())
        except (ValueError, OSError):
            return None, "Güvenlik nedeniyle yalnızca kullanıcı klasörünün içinde klasör oluşturabilirim."
        return path, ""
    known = ", ".join(sorted({"masaüstü", "belgeler", "indirilenler", "resimler", "müzik", "videolar", "ev"}))
    return None, f"'{raw}' konumunu tanıyamadım. Şunlardan birini söyle: {known}."


def tool_create_folder(name: str, location: str = "masaüstü") -> dict:
    raw = str(name or "").strip().strip('"').strip("'")
    if not raw:
        return {"hata": "Klasör adı boş."}
    if re.match(r"^[A-Za-z]:", raw) or raw.startswith(("\\", "/", "~")):
        return {"hata": "Tam yol yerine klasör adını ve konumunu ayrı ver (örn. ad: Proje, konum: masaüstü)."}
    parts = [p for p in re.split(r"[\\/]+", raw) if p.strip()]
    segments = [_clean_segment(p) for p in parts]
    if not segments or len(segments) > MAX_FOLDER_DEPTH or any(seg is None for seg in segments):
        return {"hata": "Klasör adı geçersiz: boş olamaz, '..' içeremez ve şu karakterleri kullanamaz: < > : \" | ? *"}
    base, error = _resolve_location(location)
    if base is None:
        return {"hata": error}
    target = base.joinpath(*segments)
    try:
        target.resolve().relative_to(base.resolve())            # üst klasöre taşan yollar kabul edilmez
    except (ValueError, OSError):
        return {"hata": "Klasör, belirtilen konumun dışına çıkamaz."}
    if target.exists():
        if target.is_dir():
            return {"durum": "başarılı", "yol": str(target), "olusturuldu": False, "not": "Klasör zaten vardı."}
        return {"hata": f"'{target.name}' adında bir dosya zaten var."}
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"hata": f"Klasör oluşturulamadı: {exc}"}
    return {"durum": "başarılı", "yol": str(target), "olusturuldu": True}


def tool_open_path(path: str) -> dict:
    raw = str(path).strip().strip('"').strip("'")
    if not raw:
        return {"hata": "Yol boş."}

    aliases = _folder_aliases()
    key = _norm(raw)
    # "masaüstü klasörünü" gibi ekli kullanımlar için kelime başı eşleşmesi
    target: Optional[Path] = aliases.get(key)
    if target is None:
        for alias, folder in aliases.items():
            if re.match(rf"{re.escape(alias)}(\b|$)", key) and len(key.split()) <= 2:
                target = folder
                break

    if target is None:
        candidate = Path(os.path.expandvars(os.path.expanduser(raw)))
        if candidate.exists():
            target = candidate
        elif not candidate.is_absolute():
            # Göreli ad → yaygın klasörlerde ara
            for base in (Path.home(), aliases["masaustu"], aliases["belgeler"],
                         aliases["indirilenler"], aliases["resimler"]):
                if (base / raw).exists():
                    target = base / raw
                    break

    if target is None or not target.exists():
        return {"hata": f"'{raw}' yolu bulunamadı."}

    if target.is_file() and target.suffix.lower() in _BLOCKED_EXT:
        return {"hata": "Güvenlik nedeniyle çalıştırılabilir/komut dosyaları bu araçla açılmaz. "
                        "Uygulama açmak için open_application kullanılmalı."}

    try:
        if IS_WIN:
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif IS_MAC:
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
    except Exception as exc:
        return {"hata": f"Açılamadı: {exc}"}
    return {"durum": "başarılı", "açılan": str(target),
            "tür": "klasör" if target.is_dir() else "dosya"}



def tool_delete_path(path: str) -> dict:
    """Bir dosya/klasörü kalıcı silmeden, Windows Geri Dönüşüm Kutusu'na taşır."""
    raw = str(path or "").strip().strip('"').strip("'")
    if not raw:
        return {"hata": "Silinecek dosya veya klasör yolu boş."}

    candidate = Path(os.path.expandvars(os.path.expanduser(raw)))
    if not candidate.is_absolute():
        # Göreli isimler yalnızca bilinen kullanıcı klasörlerinde aranır.
        for base in (Path.home(), _folder_aliases()["masaustu"],
                     _folder_aliases()["belgeler"], _folder_aliases()["indirilenler"]):
            possible = base / raw
            if possible.exists():
                candidate = possible
                break
    try:
        target = candidate.resolve(strict=True)
        home = Path.home().resolve()
        target.relative_to(home)
    except FileNotFoundError:
        return {"hata": f"Silinecek öğe bulunamadı: {raw}"}
    except (ValueError, OSError):
        return {"hata": "Güvenlik nedeniyle yalnızca kullanıcı klasörünün içindeki öğeler Geri Dönüşüm Kutusu'na taşınabilir."}

    # Kullanıcı profilinin kendisini veya önemli kök klasörlerini hedeflemeyi engelle.
    protected = {home, *(home / name for name in ("Desktop", "Documents", "Downloads", "Pictures", "AppData"))}
    if target in protected or target == Path(target.anchor):
        return {"hata": "Bu sistem/kullanıcı klasörünü silmeye izin verilmiyor."}
    if target.is_symlink():
        return {"hata": "Güvenlik nedeniyle sembolik bağlantılar silinemez."}

    item_kind = "klasör" if target.is_dir() else "dosya"
    try:
        if IS_WIN:
            import ctypes
            from ctypes import wintypes

            class SHFILEOPSTRUCTW(ctypes.Structure):
                _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                            ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                            ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
                            ("hNameMappings", wintypes.LPVOID), ("lpszProgressTitle", wintypes.LPCWSTR)]

            op = SHFILEOPSTRUCTW()
            op.hwnd = None
            op.wFunc = 3  # FO_DELETE
            source_buffer = ctypes.create_unicode_buffer(str(target) + "\0\0")
            op.pFrom = ctypes.cast(source_buffer, wintypes.LPCWSTR)
            op.pTo = None
            op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO + no UI
            op.fAnyOperationsAborted = False
            result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
            if result != 0 or op.fAnyOperationsAborted:
                return {"hata": f"Geri Dönüşüm Kutusu'na taşıma başarısız (kod: {result})."}
        else:
            try:
                from send2trash import send2trash
            except ImportError:
                return {"hata": "Geri Dönüşüm Kutusu desteği bulunamadı. Kalıcı silme yapılmadı."}
            send2trash(str(target))
    except Exception as exc:
        return {"hata": f"Öğe Geri Dönüşüm Kutusu'na taşınamadı: {exc}"}

    if target.exists():
        return {"hata": "Taşıma komutu tamamlandı ancak öğe hâlâ yerinde görünüyor; işlem doğrulanamadı."}
    return {"durum": "başarılı", "islem": "geri_donusum_kutusuna_tasindi",
            "yol": str(target), "tur": item_kind,
            "dogrulama": "Kaynak konumda artık bulunmuyor."}


def _resolve_user_item(raw: str) -> Tuple[Optional[Path], str]:
    """Tam yol veya bilinen kullanıcı klasörlerinde bulunan göreli öğeyi çözer."""
    value = str(raw or "").strip().strip('"').strip("'")
    if not value:
        return None, "Dosya/klasör yolu boş."
    candidate = Path(os.path.expandvars(os.path.expanduser(value)))
    if not candidate.is_absolute():
        for base in (Path.home(), _folder_aliases()["masaustu"], _folder_aliases()["belgeler"],
                     _folder_aliases()["indirilenler"], _folder_aliases()["resimler"]):
            possible = base / value
            if possible.exists():
                candidate = possible
                break
    try:
        if candidate.is_symlink():
            return None, "Sembolik bağlantılar üzerinde işlem yapılamaz."
        target = candidate.resolve(strict=True)
        home = Path.home().resolve()
        target.relative_to(home)
        protected = {home, *(home / name for name in ("Desktop", "Documents", "Downloads", "Pictures", "AppData"))}
        if target in protected:
            return None, "Masaüstü/Belgeler gibi ana kullanıcı klasörleri üzerinde toplu işlem yapılamaz."
        return target, ""
    except FileNotFoundError:
        return None, f"Öğe bulunamadı: {value}"
    except (ValueError, OSError):
        return None, "Güvenlik nedeniyle yalnızca kullanıcı klasörünün içindeki öğelerde işlem yapılabilir."


def tool_move_path(path: str, destination: str) -> dict:
    """Öğe taşır; hedef klasör mevcut olmalı ve üzerine yazma yapılmaz."""
    source, error = _resolve_user_item(path)
    if source is None:
        return {"hata": error}
    dest_dir, error = _resolve_location(destination)
    if dest_dir is None:
        return {"hata": error}
    try:
        dest_dir = dest_dir.resolve(strict=True)
        dest_dir.relative_to(Path.home().resolve())
    except (ValueError, OSError):
        return {"hata": "Hedef yalnızca kullanıcı klasörünün içindeki mevcut bir klasör olabilir."}
    if not dest_dir.is_dir():
        return {"hata": "Hedef konum bir klasör değil veya mevcut değil."}
    if source == dest_dir or (source.is_dir() and dest_dir.is_relative_to(source)):
        return {"hata": "Bir klasör kendi içine taşınamaz."}
    target = dest_dir / source.name
    if target.exists():
        return {"hata": f"Hedefte '{source.name}' zaten var. Üzerine yazmadım."}
    try:
        shutil.move(str(source), str(target))
    except OSError as exc:
        return {"hata": f"Taşıma başarısız: {exc}"}
    return {"durum": "başarılı" if target.exists() and not source.exists() else "hata",
            "islem": "taşıma", "kaynak": str(source), "yeni_yol": str(target),
            "dogrulama": bool(target.exists() and not source.exists())}

def tool_copy_path(path: str, destination: str) -> dict:
    """Dosya/klasör kopyalar; hedefteki mevcut öğelerin üzerine yazmaz."""
    source, error = _resolve_user_item(path)
    if source is None:
        return {"hata": error}
    dest_dir, error = _resolve_location(destination)
    if dest_dir is None:
        return {"hata": error}
    try:
        dest_dir = dest_dir.resolve(strict=True)
        dest_dir.relative_to(Path.home().resolve())
    except (ValueError, OSError):
        return {"hata": "Hedef yalnızca kullanıcı klasörünün içindeki mevcut bir klasör olabilir."}
    if not dest_dir.is_dir():
        return {"hata": "Hedef konum bir klasör değil veya mevcut değil."}
    if source.is_dir() and dest_dir.is_relative_to(source):
        return {"hata": "Bir klasör kendi alt klasörüne kopyalanamaz."}
    target = dest_dir / source.name
    if target.exists():
        return {"hata": f"Hedefte '{source.name}' zaten var. Üzerine yazmadım."}
    try:
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
    except OSError as exc:
        return {"hata": f"Kopyalama başarısız: {exc}"}
    return {"durum": "başarılı" if target.exists() else "hata", "islem": "kopyalama",
            "kaynak": str(source), "yeni_yol": str(target), "dogrulama": target.exists()}

def tool_rename_path(path: str, new_name: str) -> dict:
    """Dosya/klasör adını değiştirir; yalnızca aynı klasör içinde ve çakışmasız."""
    source, error = _resolve_user_item(path)
    if source is None:
        return {"hata": error}
    name = _clean_segment(str(new_name or ""))
    if not name:
        return {"hata": "Yeni ad geçersiz."}
    target = source.with_name(name)
    if target.exists():
        return {"hata": f"'{name}' adında başka bir öğe zaten var."}
    try:
        source.rename(target)
    except OSError as exc:
        return {"hata": f"Yeniden adlandırma başarısız: {exc}"}
    return {"durum": "başarılı" if target.exists() and not source.exists() else "hata",
            "islem": "yeniden_adlandırma", "eski_yol": str(source), "yeni_yol": str(target),
            "dogrulama": bool(target.exists() and not source.exists())}

_SEARCH_SKIP_DIRS = {"node_modules", "__pycache__", "appdata", "$recycle.bin",
                     "system volume information", "site-packages", "venv"}
SEARCH_MAX_DEPTH = 4            # klasör derinliği sınırı
SEARCH_MAX_FILES = 60000        # en çok bu kadar dosyaya bakılır
SEARCH_TIME_LIMIT = 6.0         # saniye


def _fmt_size(n: float) -> str:
    if n < 1024:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
    return ""


def _parse_exts(raw: object) -> set:
    parts = re.split(r"[,\s;|]+", str(raw or "").lower())
    out = set()
    for p in parts:
        p = p.strip().lstrip("*").lstrip(".")
        if p:
            out.add(p)
    return out


def _search_roots(folder: object) -> Tuple[List[Path], Optional[str]]:
    aliases = _folder_aliases()
    raw = str(folder or "").strip().strip('"').strip("'")
    if not raw:
        cands = [aliases[k] for k in ("indirilenler", "masaustu", "belgeler",
                                      "resimler", "videolar", "muzik")]
    else:
        target = aliases.get(_norm(raw))
        if target is None:
            p = Path(os.path.expandvars(os.path.expanduser(raw)))
            if p.is_dir():
                target = p
        if target is None:
            return [], f"'{raw}' klasörü bulunamadı."
        cands = [target]
    roots: List[Path] = []
    seen = set()
    for c in cands:
        try:
            if not c.is_dir():
                continue
            key = os.path.normcase(str(c.resolve()))
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            roots.append(c)
    if not roots:
        return [], "Aranacak klasör bulunamadı."
    return roots, None


def tool_search_files(query: str = "", extension: str = "", folder: str = "",
                      sort: str = "newest", max_results: object = 5) -> dict:
    words = [w for w in _norm(query).split() if w]
    exts = _parse_exts(extension)
    if not words and not exts:
        return {"hata": "En az bir arama sözcüğü ya da dosya uzantısı gerekli."}
    roots, err = _search_roots(folder)
    if err:
        return {"hata": err}
    try:
        limit = max(1, min(10, int(max_results)))
    except (TypeError, ValueError):
        limit = 5

    deadline = time.monotonic() + SEARCH_TIME_LIMIT
    # path -> (değişiklik zamanı, boyut, klasör mü?)
    found: Dict[str, Tuple[float, int, bool]] = {}
    visited = 0
    partial = False
    for root in roots:
        base = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda _e: None):
            depth = len(Path(dirpath).parts) - base

            # Klasör adlarını da eşleştir. Önceki sürüm yalnızca filenames
            # üzerinde arama yaptığı için "Orbi_Test" gibi klasörleri bulamıyordu.
            kept_dirs = []
            for dirname in dirnames:
                if dirname.startswith(".") or _norm(dirname) in _SEARCH_SKIP_DIRS:
                    continue
                full_dir = os.path.join(dirpath, dirname)
                if words and not exts and all(w in _norm(dirname) for w in words):
                    try:
                        st = os.stat(full_dir)
                        found[full_dir] = (st.st_mtime, 0, True)
                    except OSError:
                        pass
                if depth < SEARCH_MAX_DEPTH:
                    kept_dirs.append(dirname)
            dirnames[:] = kept_dirs

            for fn in filenames:
                visited += 1
                if fn.startswith((".", "~$")):
                    continue
                if exts and Path(fn).suffix.lower().lstrip(".") not in exts:
                    continue
                if words and not all(w in _norm(fn) for w in words):
                    continue
                full = os.path.join(dirpath, fn)
                if full in found:
                    continue
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                found[full] = (st.st_mtime, st.st_size, False)
            if visited >= SEARCH_MAX_FILES or time.monotonic() > deadline:
                partial = True
                break
        if partial:
            break

    if not found:
        out = {"hata": "Eşleşen dosya bulunamadı.",
               "aranan_klasorler": [str(r) for r in roots]}
        if partial:
            out["kismen_tarandi"] = True
        return out

    items = list(found.items())
    mode = _norm(sort)
    if mode == "oldest":
        items.sort(key=lambda kv: kv[1][0])
    elif mode == "largest":
        items.sort(key=lambda kv: (kv[1][2], -kv[1][1]))
    else:
        items.sort(key=lambda kv: -kv[1][0])

    results = [{"ad": _clip(os.path.basename(p), 120), "yol": p,
                "tur": "klasör" if is_dir else "dosya",
                "boyut": "-" if is_dir else _fmt_size(size),
                "degisiklik": datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")}
               for p, (mtime, size, is_dir) in items[:limit]]
    out = {"durum": "başarılı", "toplam_eslesme": len(items), "sonuclar": results,
           "aranan_klasorler": [str(r) for r in roots],
           "ipucu": "Bir dosyayı açmak için 'yol' değerini open_path aracına ver."}
    if partial:
        out["kismen_tarandi"] = True
    return out
