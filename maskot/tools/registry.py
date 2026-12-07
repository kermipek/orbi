"""Araç kaydı: araç adı → fonksiyon eşlemesi, onay/güvenilmezlik kümeleri ve run_tool."""

from __future__ import annotations

import inspect
import json
from typing import Callable, Dict

from ..constants import log
from .apps import tool_close_application, tool_open_application
from .audio import tool_control_volume, tool_media_control
from .clipboard import tool_clipboard_history, tool_read_clipboard, tool_write_clipboard
from .files import (tool_create_folder, tool_delete_path, tool_open_path, tool_search_files,
                    tool_move_path, tool_copy_path, tool_rename_path)
from .focus import tool_focus_mode
from .memory import tool_forget_fact, tool_list_memories, tool_remember_fact
from .reminders import tool_cancel_reminder, tool_list_reminders, tool_set_reminder
from .todos import tool_add_todo, tool_complete_todo, tool_delete_todo, tool_list_todos
from .system import (
    tool_control_brightness, tool_get_system_status, tool_lock_screen, tool_take_screenshot,
)
from .vision import tool_look_at_screen
from .web import tool_read_webpage, tool_web_search
from .project import tool_create_project, tool_write_project_file, tool_inspect_project
from ..util import _clip


# Çıktısı güvenilmeyen (içinde talimat olabilecek) araçlar ve onay gerektirebilecek eylem araçları
UNTRUSTED_TOOLS = {"web_search", "read_webpage", "look_at_screen", "read_clipboard", "clipboard_history"}
ACTION_TOOLS = {"open_application", "close_application", "open_path", "take_screenshot",
                "control_volume", "look_at_screen", "remember_fact", "forget_fact",
                "set_reminder", "cancel_reminder", "write_clipboard",
                "media_control", "control_brightness", "lock_screen", "focus_mode",
                "add_todo", "complete_todo", "delete_todo", "create_folder", "delete_path", "move_path", "copy_path", "rename_path", "create_project", "write_project_file"}


def describe_action(name: str, args: dict, backend: str = "") -> str:
    a = args if isinstance(args, dict) else {}
    label = _clip(a.get("name") or a.get("path") or "", 60)
    if name == "close_application":
        force = str(a.get("force", "")).lower() in ("true", "1", "evet", "yes")
        return (f"'{label}' uygulamasını kapatayım mı?" +
                (" (Zorla kapatma: kaydedilmemiş veri kaybolabilir.)" if force else ""))
    if name == "open_application":
        return f"'{label}' uygulamasını açayım mı?"
    if name == "open_path":
        return f"'{label}' yolunu açayım mı?"
    if name == "take_screenshot":
        return "Ekran görüntüsü alıp kaydedeyim mi?"
    if name == "control_volume":
        return "Ses ayarını değiştireyim mi?"
    if name == "look_at_screen":
        dest = "Gemini'ye (Google'a)" if backend == "gemini" else "yerel görüntü modeline"
        return f"Ekranının anlık görüntüsünü {dest} göndereyim mi?"
    if name == "remember_fact":
        return f"Şunu hafızama kaydedeyim mi: '{_clip(a.get('fact'), 120)}'?"
    if name == "forget_fact":
        return f"Hafızamdan şunu sileyim mi: '{_clip(a.get('query'), 80)}'?"
    if name == "set_reminder":
        return f"Hatırlatıcı kurayım mı: '{_clip(a.get('message'), 120)}'?"
    if name == "media_control":
        return "Medya oynatıcıyı kontrol edeyim mi?"
    if name == "control_brightness":
        return "Ekran parlaklığını değiştireyim mi?"
    if name == "lock_screen":
        return "Ekranı kilitleyeyim mi?"
    if name == "write_clipboard":
        return f"Panoya şunu yazayım mı: '{_clip(a.get('text'), 100)}'?"
    if name == "cancel_reminder":
        return f"Hatırlatıcıyı iptal edeyim mi: '{_clip(a.get('query'), 80)}'?"
    if name == "delete_path":
        return f"'{_clip(a.get('path'), 180)}' öğesini Geri Dönüşüm Kutusu'na taşıyayım mı?"
    if name == "move_path":
        return f"'{_clip(a.get('path'), 100)}' öğesini '{_clip(a.get('destination'), 80)}' konumuna taşıyayım mı?"
    if name == "copy_path":
        return f"'{_clip(a.get('path'), 100)}' öğesini '{_clip(a.get('destination'), 80)}' konumuna kopyalayayım mı?"
    if name == "rename_path":
        return f"'{_clip(a.get('path'), 100)}' öğesinin adını '{_clip(a.get('new_name'), 80)}' yapayım mı?"
    if name == "create_folder":
        where = _clip(a.get("location") or "masaüstü", 40)
        return f"'{label}' klasörünü oluşturayım mı? (konum: {where})"
    if name == "add_todo":
        return f"Yapılacaklara ekleyeyim mi: '{_clip(a.get('text'), 100)}'?"
    if name == "complete_todo":
        return f"Şu işi tamamlandı olarak işaretleyeyim mi: '{_clip(a.get('query'), 80)}'?"
    if name == "delete_todo":
        return f"Yapılacaklardan şunu sileyim mi: '{_clip(a.get('query'), 80)}'?"
    if name == "focus_mode":
        return f"Odak modunu değiştireyim mi ({_clip(a.get('action'), 20)})?"
    return f"'{name}' işlemini yapayım mı?"


TOOL_FUNCS: Dict[str, Callable[..., dict]] = {
    "open_application": tool_open_application,
    "close_application": tool_close_application,
    "focus_mode": tool_focus_mode,
    "create_folder": tool_create_folder,
    "delete_path": tool_delete_path,
    "move_path": tool_move_path,
    "copy_path": tool_copy_path,
    "rename_path": tool_rename_path,
    "create_project": tool_create_project,
    "write_project_file": tool_write_project_file,
    "inspect_project": tool_inspect_project,
    "add_todo": tool_add_todo,
    "list_todos": tool_list_todos,
    "complete_todo": tool_complete_todo,
    "delete_todo": tool_delete_todo,
    "get_system_status": tool_get_system_status,
    "take_screenshot": tool_take_screenshot,
    "control_volume": tool_control_volume,
    "open_path": tool_open_path,
    "web_search": tool_web_search,
    "read_webpage": tool_read_webpage,
    "look_at_screen": tool_look_at_screen,
    "remember_fact": tool_remember_fact,
    "forget_fact": tool_forget_fact,
    "list_memories": tool_list_memories,
    "set_reminder": tool_set_reminder,
    "list_reminders": tool_list_reminders,
    "cancel_reminder": tool_cancel_reminder,
    "search_files": tool_search_files,
    "read_clipboard": tool_read_clipboard,
    "write_clipboard": tool_write_clipboard,
    "media_control": tool_media_control,
    "control_brightness": tool_control_brightness,
    "lock_screen": tool_lock_screen,
    "clipboard_history": tool_clipboard_history,
}


def run_tool(name: str, args: object) -> dict:
    """Aracı güvenle çalıştırır; hata olursa istisna yerine {'hata': ...} döner."""
    fn = TOOL_FUNCS.get(name)
    if fn is None:
        return {"hata": f"Bilinmeyen araç: {name}"}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    if not isinstance(args, dict):
        args = {}
    allowed = set(inspect.signature(fn).parameters)
    clean = {k: v for k, v in args.items() if k in allowed}
    try:
        result = fn(**clean)
        return result if isinstance(result, dict) else {"sonuc": result}
    except Exception as exc:
        log.exception("Araç hatası: %s", name)
        return {"hata": f"{type(exc).__name__}: {exc}"}
