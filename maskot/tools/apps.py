"""Araç: uygulama başlatma ve kapatma (open_application, close_application)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional

import psutil

from ..constants import IS_WIN, log, PLATFORM_KEY
from ..util import _norm


_HOME = str(Path.home())

APPS: List[dict] = [
    {"id": "Hesap makinesi",
     "names": ["hesap makinesi", "hesap makinasi", "hesaplayici", "calculator", "calc"],
     "win": [["calc.exe"]], "mac": [["open", "-a", "Calculator"]],
     "linux": [["gnome-calculator"], ["kcalc"], ["galculator"], ["mate-calc"],
               ["xfce4-calculator"], ["qalculate-gtk"]]},
    {"id": "Not defteri",
     "names": ["not defteri", "notepad", "metin duzenleyici", "text editor"],
     "win": [["notepad.exe"]], "mac": [["open", "-a", "TextEdit"]],
     "linux": [["gnome-text-editor"], ["gedit"], ["kate"], ["mousepad"], ["xed"], ["pluma"]]},
    {"id": "Paint",
     "names": ["paint", "boyama", "resim cizim"],
     "win": [["mspaint.exe"]], "mac": [], "linux": [["pinta"], ["kolourpaint"], ["gimp"]]},
    {"id": "Dosya gezgini",
     "names": ["dosya gezgini", "dosya yoneticisi", "explorer", "file manager", "file explorer"],
     "win": [["explorer.exe"]], "mac": [["open", _HOME]], "linux": [["xdg-open", _HOME]]},
    {"id": "Terminal", "console": True,
     "names": ["komut satiri", "terminal", "powershell", "command prompt", "cmd"],
     "win": [["cmd.exe"]], "mac": [["open", "-a", "Terminal"]],
     "linux": [["gnome-terminal"], ["konsole"], ["xfce4-terminal"], ["xterm"]]},
    {"id": "Görev yöneticisi",
     "names": ["gorev yoneticisi", "task manager", "activity monitor", "sistem izleyici"],
     "win": [["taskmgr.exe"]], "mac": [["open", "-a", "Activity Monitor"]],
     "linux": [["gnome-system-monitor"], ["ksysguard"], ["plasma-systemmonitor"]]},
    {"id": "Ayarlar",
     "names": ["ayarlar", "settings", "denetim masasi"],
     "win": [["shell:ms-settings:"]], "mac": [["open", "-a", "System Settings"]],
     "linux": [["gnome-control-center"], ["systemsettings"]]},
    {"id": "Google Chrome",
     "names": ["google chrome", "chrome"],
     "win": [["shell:chrome"]], "mac": [["open", "-a", "Google Chrome"]],
     "linux": [["google-chrome"], ["google-chrome-stable"], ["chromium"], ["chromium-browser"]]},
    {"id": "Firefox",
     "names": ["firefox"],
     "win": [["shell:firefox"]], "mac": [["open", "-a", "Firefox"]], "linux": [["firefox"]]},
    {"id": "Microsoft Edge",
     "names": ["microsoft edge", "edge"],
     "win": [["shell:msedge"]], "mac": [["open", "-a", "Microsoft Edge"]],
     "linux": [["microsoft-edge"], ["microsoft-edge-stable"]]},
    {"id": "Visual Studio Code",
     "names": ["visual studio code", "vs code", "vscode"],
     "win": [["shell:code"]], "mac": [["open", "-a", "Visual Studio Code"]], "linux": [["code"]]},
    # Genel "tarayıcı" isteği → varsayılan tarayıcı (en sonda olmalı)
    {"id": "Varsayılan tarayıcı",
     "names": ["tarayici", "web tarayicisi", "internet", "browser"],
     "url": "https://www.google.com"},
]

# Kapatma için süreç adları (küçük harf, .exe olmadan). Boş liste = güvenlik nedeniyle kapatılmaz.
PROC_NAMES: Dict[str, List[str]] = {
    "Hesap makinesi": ["calculatorapp", "calculator", "calc", "gnome-calculator", "kcalc",
                       "galculator", "mate-calc", "xfce4-calculator", "qalculate-gtk"],
    "Not defteri": ["notepad", "gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma", "textedit"],
    "Paint": ["mspaint", "paintstudio.view", "pinta", "kolourpaint", "gimp"],
    "Dosya gezgini": [],      # explorer.exe kapatılırsa görev çubuğu da gider
    "Terminal": [],           # maskotu çalıştıran terminal kapanabilir
    "Görev yöneticisi": ["taskmgr", "gnome-system-monitor", "ksysguard", "plasma-systemmonitor", "activity monitor"],
    "Ayarlar": ["systemsettings", "gnome-control-center", "system settings"],
    "Google Chrome": ["chrome", "google chrome", "google-chrome", "chromium", "chromium-browser"],
    "Firefox": ["firefox"],
    "Microsoft Edge": ["msedge", "microsoft edge", "microsoft-edge"],
    "Visual Studio Code": ["code", "visual studio code"],
    "Varsayılan tarayıcı": [],  # hangi tarayıcı olduğu bilinmiyor
}

# Asla kapatılmayacak sistem/kabuk süreçleri
PROTECTED_PROCS = {
    "explorer", "winlogon", "csrss", "svchost", "system", "lsass", "services", "wininit", "dwm",
    "smss", "registry", "python", "pythonw", "python3", "cmd", "powershell", "pwsh",
    "windowsterminal", "conhost", "launchd", "systemd", "init", "finder", "dock", "loginwindow",
    "xorg", "gnome-shell", "plasmashell",
}


def _spawn(cmd: List[str], console: bool = False) -> None:
    """Komutu arka planda başlatır; başlatılamazsa istisna fırlatır."""
    first = cmd[0]
    if first.startswith("shell:"):
        if not IS_WIN:
            raise OSError("shell: yalnızca Windows'ta desteklenir")
        os.startfile(first[len("shell:"):])  # type: ignore[attr-defined]
        return
    if not Path(first).is_absolute() and not shutil.which(first):
        raise FileNotFoundError(first)
    kwargs: Dict[str, object] = dict(
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    if IS_WIN:
        if console:
            kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)  # noqa: S603


def tool_open_application(name: str) -> dict:
    q = _norm(name)
    if not q:
        return {"hata": "Uygulama adı boş."}

    if q.startswith(("http://", "https://", "www.")):
        url = name.strip() if q.startswith("http") else "https://" + name.strip()
        webbrowser.open(url)
        return {"durum": "başarılı", "açılan": url}

    for app in APPS:
        if any(re.search(rf"(?<!\w){re.escape(_norm(n))}", q) for n in app["names"]):
            if app.get("url"):
                webbrowser.open(app["url"])
                return {"durum": "başarılı", "açılan": app["id"]}
            errors: List[str] = []
            for cmd in app.get(PLATFORM_KEY, []):
                try:
                    _spawn(cmd, console=bool(app.get("console")))
                    return {"durum": "başarılı", "açılan": app["id"]}
                except Exception as exc:
                    errors.append(f"{cmd[0]}: {exc}")
            return {"hata": f"{app['id']} bu sistemde başlatılamadı.", "ayrıntı": errors[:3]}

    # Tanımsız uygulama: önce PATH'te ara
    raw = name.strip()
    exe = shutil.which(raw)
    if exe:
        try:
            _spawn([exe])
            return {"durum": "başarılı", "açılan": raw}
        except Exception as exc:
            return {"hata": f"'{raw}' başlatılamadı: {exc}"}
    # Windows'ta kayıtlı uygulama adları (App Paths) için ShellExecute
    if IS_WIN and re.fullmatch(r"[\w\-. ]{1,60}", raw):
        try:
            os.startfile(raw)  # type: ignore[attr-defined]
            return {"durum": "başarılı", "açılan": raw}
        except OSError:
            pass
    return {"hata": f"'{raw}' adlı bir uygulama bulunamadı."}


def _proc_key(name: str) -> str:
    n = name.lower().strip()
    return n[:-4] if n.endswith(".exe") else n


# Kaydedilmemiş veri riski olmayan, gerekirse zorla kapatılabilen uygulamalar
SAFE_FORCE_APPS = {"Hesap makinesi", "Ayarlar", "Görev yöneticisi"}


def tool_close_application(name: str, force: object = False) -> dict:
    force = str(force).strip().lower() in ("true", "1", "evet", "yes")
    q = _norm(name)
    if not q:
        return {"hata": "Uygulama adı boş."}

    label = name.strip()
    targets: Optional[set] = None
    for app in APPS:
        if any(re.search(rf"(?<!\w){re.escape(_norm(n))}", q) for n in app["names"]):
            label = app["id"]
            targets = set(PROC_NAMES.get(app["id"], []))
            if not targets:
                if app.get("url"):
                    return {"hata": "Hangi tarayıcıyı kapatmamı istersin? (Chrome, Edge, Firefox)"}
                return {"hata": f"{label} güvenlik nedeniyle bu araçla kapatılmaz."}
            break
    if targets is None:
        # Tanımsız uygulama: yalnızca süreç adı birebir eşleşirse (örn. 'spotify')
        targets = {_proc_key(name)}

    if targets & PROTECTED_PROCS:
        return {"hata": f"{label} sistem için kritik olduğundan kapatılmaz."}

    # Maskotu çalıştıran uygulamaları (örn. VS Code terminali) asla kapatma
    me = psutil.Process()
    protected = {_proc_key(me.name())}
    try:
        protected |= {_proc_key(p.name()) for p in me.parents()}
    except Exception:
        pass
    if targets & protected:
        return {"hata": f"{label}, maskotu çalıştıran uygulama olduğu için kapatılmadı."}

    found: Dict[str, list] = {}
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            key = _proc_key(proc.info["name"] or "")
        except Exception:
            continue
        if key in targets and proc.pid != os.getpid():
            found.setdefault(key, []).append(proc)
    if not found:
        return {"hata": f"'{label}' şu an çalışmıyor görünüyor."}

    all_procs = [p for plist in found.values() for p in plist]

    # 1) Nazik kapatma isteği
    if IS_WIN:
        # /F yok: pencereye normal kapatma isteği gider, kaydedilmemiş iş varsa uygulama sorar
        for key in found:
            try:
                subprocess.run(["taskkill", "/IM", key + ".exe"], capture_output=True, timeout=10)
            except Exception:
                log.warning("taskkill çalıştırılamadı: %s", key)
    else:
        for proc in all_procs:
            try:
                proc.terminate()
            except Exception:
                pass
    _gone, alive = psutil.wait_procs(all_procs, timeout=2.5)

    # 2) Hâlâ açıksa: yalnızca güvenli uygulamalarda ya da kullanıcı "zorla" dediyse sonlandır
    forced = False
    if alive and (force or label in SAFE_FORCE_APPS):
        for proc in alive:
            try:
                proc.kill()
            except Exception:
                log.warning("Süreç zorla sonlandırılamadı: %s", proc.pid)
        _gone, alive = psutil.wait_procs(alive, timeout=2.0)
        forced = True

    if not alive:
        return {"durum": "kapatıldı", "uygulama": label, "zorla_kapatildi": forced}
    return {"durum": "uygulama hâlâ açık", "uygulama": label,
            "not": ("Uygulama kapatma isteğini işlemedi; kaydedilmemiş içerik için onay bekliyor olabilir. "
                    "Kullanıcı isterse force=true ile zorla kapatılabilir (kaydedilmemiş veri kaybolur).")}
