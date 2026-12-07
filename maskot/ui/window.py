"""Ana pencere: maskot, balon, giriş çubuğu, sohbet akışı, hatırlatıcılar ve uyarılar."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Dict, List, Optional

import psutil
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QAction, QActionGroup, QApplication, QDialog, QMenu, QSystemTrayIcon, QVBoxLayout,
    QWidget,
)

from ..agent import Agent
from ..config import _is_true, Config
from ..constants import HISTORY_PATH, CHAT_SESSIONS_PATH, log, LOG_PATH, MAX_HISTORY, MEMORY_PATH, RUNTIME
from ..daily import eod_text, mark_eod, mark_morning, morning_prompt, should_show_eod, should_show_morning
from ..focus import is_focus_active, pop_finished, status as focus_status
from ..hotkey import HotkeyManager
from ..logs import last_problems
from ..slash import format_tool_result, help_text, resolve_slash
from ..tools.clipboard import _clipboard_concealed, _GuiBridge, ClipboardHistory
from ..tools.registry import run_tool
from ..tools.reminders import pop_due_reminders, tool_list_reminders
from ..tools.schemas import TOOL_LABELS
from ..tools.todos import todo_stats
from ..voice.controller import VoiceController
from ..tools.web import SEARCH_SETTINGS
from .bubble import BubbleLabel
from .chat_window import ChatWindow
from ..task_engine import TaskEngine
from .confirm import ConfirmBar
from .inputbar import VisorBar
from .settings import SettingsDialog
from .sprites import MascotView
from ..util import _ago, _clip, _load_json, _norm, _save_json, _store_lock
from ..workers import CommandWorker, LLMWorker


class MascotWindow(QWidget):
    WIDTH = 330

    def __init__(self, cfg: Config) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.cfg = cfg
        self.agent = Agent(cfg)
        self.task_engine = TaskEngine()
        self._active_task_id = None
        self.history: List[dict] = []
        self.chat_sessions: List[dict] = _load_json(CHAT_SESSIONS_PATH, [])
        if not isinstance(self.chat_sessions, list):
            self.chat_sessions = []
        self.chat_window = None
        self._worker: Optional[LLMWorker] = None
        self._zombies: List[LLMWorker] = []                 # iptal edilip hâlâ bitmeyi bekleyen işçiler
        self._busy = False
        self._pending_confirm = False
        self._drag_pos = None
        self._stream_buf = ""                              # akan yanıtın birikmiş metni
        self._streamed = False
        self._bubble_persist = False
        self._bubble_hover = False
        self._last_activity = time.monotonic()
        self._cmd_worker: Optional[CommandWorker] = None
        RUNTIME["cfg"] = cfg
        self.clip_history = ClipboardHistory(self._clip_limit())
        RUNTIME["clip_history"] = self.clip_history
        RUNTIME["gui"] = _GuiBridge()                      # araçların GUI işleri için (pano vb.)
        self._alert_last: Dict[str, float] = {}
        if bool(cfg.get("save_history")):
            for m in _load_json(HISTORY_PATH, []):
                if isinstance(m, dict) and m.get("role") in ("user", "assistant") \
                        and isinstance(m.get("content"), str):
                    self.history.append({"role": m["role"], "content": m["content"]})
            self._trim_history()

        self.setWindowTitle(str(cfg.get("mascot_name")))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(self.WIDTH)

        self.bubble = BubbleLabel()
        self.bubble.hide()
        self.bubble.hovered.connect(self._on_bubble_hover)
        self.confirm_bar = ConfirmBar()
        self.confirm_bar.hide()
        self.confirm_bar.answered.connect(self._answer_confirm)
        self.mascot = MascotView(cfg)

        self.input_row = VisorBar()
        self.input = self.input_row.edit
        self.send_btn = self.input_row.button
        self.input.setPlaceholderText("Bir şey yaz ve Enter'a bas…")
        self.input.returnPressed.connect(self._send)
        self.input.textEdited.connect(lambda _t: self._touch())
        self.send_btn.clicked.connect(self._send)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(4)
        root.addWidget(self.bubble, 0, Qt.AlignHCenter)
        root.addWidget(self.confirm_bar, 0, Qt.AlignHCenter)
        root.addWidget(self.mascot, 0, Qt.AlignHCenter)
        root.addWidget(self.input_row)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide_bubble)

        self._confirm_timer = QTimer(self)
        self._confirm_timer.setSingleShot(True)
        self._confirm_timer.timeout.connect(lambda: self._answer_confirm(False))

        self._remind_timer = QTimer(self)
        self._remind_timer.timeout.connect(self._check_reminders)
        self._remind_timer.start(5000)
        QTimer.singleShot(2500, self._check_reminders)      # kapalıyken kaçan hatırlatıcıları yakala

        self._alert_timer = QTimer(self)
        self._alert_timer.timeout.connect(self._check_alerts)
        self._alert_timer.start(30000)

        self._focus_timer = QTimer(self)                    # odak/mola süresi doldu mu? + ipucu metni
        self._focus_timer.timeout.connect(self._check_focus)
        self._focus_timer.start(5000)

        self._daily_timer = QTimer(self)                    # sabah özeti / gün sonu özeti zamanı geldi mi?
        self._daily_timer.timeout.connect(self._check_daily)
        self._daily_timer.start(60000)
        QTimer.singleShot(5000, self._check_daily)          # günün ilk açılışını yakala

        self._stream_timer = QTimer(self)                   # akan metni 60 ms'de bir ekrana yansıt
        self._stream_timer.setSingleShot(True)
        self._stream_timer.timeout.connect(self._flush_stream)

        self._sleep_timer = QTimer(self)
        self._sleep_timer.timeout.connect(self._check_sleep)
        self._sleep_timer.start(10000)

        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)

        self.hotkey = HotkeyManager()
        self.hotkey.triggered.connect(self.summon)
        hotkey_ok = self._apply_hotkey()

        self._fit_height()
        self._place_bottom_right()
        self._voice_origin = False                          # son soru sesle mi soruldu? (yanıtı seslendirmek için)
        self._voice_bubble = False
        self._voice_state = "idle"
        self.voice = VoiceController(cfg, parent=self)
        self.voice.state_changed.connect(self._on_voice_state)
        self.voice.level.connect(self.input_row.mic.set_level)
        self.voice.heard.connect(self._on_heard)
        self.voice.notice.connect(self._on_voice_notice)
        self.voice.error.connect(self._on_voice_error)
        self.input_row.mic.clicked.connect(self.toggle_listening)
        self.input_row.mic.setVisible(self._voice_on())
        if self._voice_on() and _is_true(cfg.get("voice_wake_enabled")):
            QTimer.singleShot(3000, self._start_wake_mode)

        name = cfg.get("mascot_name")
        greeting = f"Merhaba, ben {name}! 👋 Bir şey yaz ya da bana bir iş ver."
        if hotkey_ok:
            greeting += f"\n⌨ {str(cfg.get('hotkey')).upper()} ile beni çağırabilirsin."
        elif hotkey_ok is False:
            greeting += f"\n⚠ '{cfg.get('hotkey')}' kısayolu kaydedilemedi (başka uygulama kullanıyor olabilir)."
        greeting += "\n💬 /yardim ile komutları görebilirsin."
        self.show_bubble(greeting)

    # ── yerleşim ────────────────────────────────────────────────────────────
    def _fit_height(self) -> None:
        """Genişlik sabitken yüksekliği içeriğe göre ayarlar; alt kenarı yerinde tutar."""
        lay = self.layout()
        lay.activate()
        if lay.hasHeightForWidth():
            h = lay.heightForWidth(self.width())
        else:
            h = lay.sizeHint().height()
        h = max(h, lay.minimumSize().height(), 80)
        bottom = self.y() + self.height()
        self.setFixedHeight(h)
        if self.isVisible():
            self.move(self.x(), bottom - h)
            self._clamp_to_screen()

    def _place_bottom_right(self) -> None:
        geo = QApplication.primaryScreen().availableGeometry()
        self.move(geo.right() - self.width() - 20, geo.bottom() - self.height() - 20)

    def _clamp_to_screen(self) -> None:
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        x = min(max(self.x(), geo.left()), max(geo.left(), geo.right() - self.width() + 1))
        y = min(max(self.y(), geo.top()), max(geo.top(), geo.bottom() - self.height() + 1))
        self.move(x, y)

    # ── balon ───────────────────────────────────────────────────────────────
    def show_bubble(self, text: str, persist: bool = False, state: str = "talking",
                    hold_ms: Optional[int] = None, copyable: bool = False, follow: bool = False) -> None:
        self._hide_timer.stop()
        full_text = text
        text = text if len(text) <= 6000 else text[:6000].rstrip() + "…"
        self.bubble.set_text(text, copyable=copyable, follow=follow, copy_text=full_text)
        self.bubble.show()
        self.mascot.set_state(state)
        self._bubble_persist = persist
        self._fit_height()
        if not persist and not (self._bubble_hover and self.bubble.underMouse()):
            self._hide_timer.start(hold_ms or min(60000, max(6000, len(text) * 70)))

    def _on_bubble_hover(self, inside: bool) -> None:
        """Fare balonun üstündeyken (okuma/kaydırma/kopyalama) balon kapanmasın."""
        self._bubble_hover = inside
        if inside:
            self._hide_timer.stop()
        elif self.bubble.isVisible() and not self._bubble_persist:
            self._hide_timer.start(6000)

    def hide_bubble(self) -> None:
        self._hide_timer.stop()
        self._bubble_hover = False                          # gizlenen balon 'leave' göndermeyebilir
        self.bubble.hide()
        if not self._busy:
            self.mascot.set_state("idle")
        self._fit_height()

    # ── sohbet akışı ────────────────────────────────────────────────────────
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.input.setEnabled(not busy)
        self.send_btn.setEnabled(True)
        self.send_btn.set_stop(busy)                        # yanıt beklerken gönder düğmesi 'durdur' olur
        self.input_row.set_busy(busy)
        if not busy:
            self.input.setFocus()

    def _trim_history(self) -> None:
        self.history = self.history[-MAX_HISTORY:]
        while self.history and self.history[0]["role"] != "user":
            self.history.pop(0)

    # ── pano geçmişi ────────────────────────────────────────────────────────
    def _clip_limit(self) -> int:
        try:
            return max(1, min(100, int(self.cfg.get("clipboard_history_size"))))
        except (TypeError, ValueError):
            return 20

    def _on_clipboard_changed(self) -> None:
        if not _is_true(self.cfg.get("clipboard_history")):
            return
        try:
            cb = QApplication.clipboard()
            mime = cb.mimeData()
            if mime is None or not mime.hasText() or _clipboard_concealed(mime):
                return                                       # metin değil ya da parola yöneticisi işaretli
            self.clip_history.set_limit(self._clip_limit())
            self.clip_history.add(cb.text())
        except Exception:
            log.exception("Pano geçmişi güncellenemedi")

    # ── slash komutları ─────────────────────────────────────────────────────
    def _run_slash(self, text: str) -> None:
        action = resolve_slash(text, self.cfg.get("custom_commands"))
        kind = action["type"]
        if kind == "error":
            self.show_bubble(action["message"])
        elif kind == "local":
            self._run_local_command(action["name"], str(action.get("arg", "")))
        elif kind == "tool":
            self._set_busy(True)                              # sonuç gelene kadar yeni mesaj alma
            worker = CommandWorker(action["name"], action["args"], self)
            worker.done.connect(self._on_command_done)
            self._cmd_worker = worker
            worker.start()
        elif kind == "llm":
            self._start_llm(action["prompt"])

    def _on_command_done(self, text: str) -> None:
        self._set_busy(False)
        self.show_bubble(text)

    def _run_local_command(self, name: str, arg: str) -> None:
        if name == "yeni":
            self.clear_history()
        elif name == "ayarlar":
            self.open_settings()
        elif name == "yardim":
            self.show_bubble(help_text(self.cfg.get("custom_commands")), hold_ms=30000)
        elif name == "pano":
            self._slash_clipboard(arg)
        elif name == "gunluk":
            self.open_log()
        elif name == "dinle":
            self.toggle_listening()
        elif name == "konus":
            self._slash_speak(arg)
        elif name == "sessiz":
            self.voice.stop_speaking()
        elif name == "sabah":
            self.run_morning_summary()
        elif name == "gunsonu":
            self.show_eod_summary()

    def _slash_clipboard(self, arg: str) -> None:
        if not _is_true(self.cfg.get("clipboard_history")):
            self.show_bubble("Pano geçmişi kapalı. Ayarlar > Davranış bölümünden açabilirsin.")
            return
        a = _norm(arg)
        if a in ("temizle", "sil", "clear"):
            self.clip_history.clear()
            self.show_bubble("Pano geçmişini temizledim. 🧹")
            return
        items = self.clip_history.items()
        if a.isdigit():
            idx = int(a)
            if not 1 <= idx <= len(items):
                self.show_bubble(f"{idx}. kayıt yok. Geçmişte {len(items)} kayıt var.")
                return
            QApplication.clipboard().setText(items[idx - 1][1])
            self.show_bubble(f"📋 {idx}. kayıt panoya kopyalandı:\n{_clip(items[idx - 1][1], 120)}")
            return
        rows = self.clip_history.search(arg) if a else [(i, ts, t) for i, (ts, t) in enumerate(items, 1)]
        if not rows:
            self.show_bubble("Eşleşen kayıt yok." if a else "Pano geçmişi henüz boş.")
            return
        lines = [f"{i}) {_clip(t, 60)} · {_ago(ts)}" for i, ts, t in rows[:8]]
        more = f"\n… ve {len(rows) - 8} kayıt daha" if len(rows) > 8 else ""
        self.show_bubble("📋 Pano geçmişi\n" + "\n".join(lines) + more +
                         "\n\nGeri kopyalamak için /pano <numara>", hold_ms=25000)

    def _send(self) -> None:
        if self._busy:                                      # 'durdur' düğmesi: süren isteği bırak
            self.cancel_request()
            return
        raw = self.input.text()
        text = raw.strip()
        if not text or self._busy:
            return
        self.input.clear()
        self._touch()
        self._voice_origin = False
        if raw.startswith("/"):                              # başında boşluk varsa normal mesaj sayılır
            self._run_slash(text)
            return
        self._start_llm(text)

    def _start_llm(self, text: str, heard: bool = False) -> None:
        self._stream_timer.stop()
        self._stream_buf = ""
        self._streamed = False
        self.history.append({"role": "user", "content": text})
        planned = getattr(self, "_next_task_plan", None)
        self._next_task_plan = None
        self._active_task_id = self.task_engine.start(text, plan=planned)
        self._trim_history()
        self._set_busy(True)
        self.show_bubble((f"🎙️ “{_clip(text, 120)}”\nDüşünüyorum… (iptal: Esc)" if heard
                          else "Düşünüyorum… (iptal: Esc)"), persist=True, state="thinking")

        worker = LLMWorker(self.agent, list(self.history), self)
        worker.reply.connect(self._on_reply)
        worker.failed.connect(self._on_failed)
        worker.tool_called.connect(self._on_tool)
        worker.confirm_requested.connect(self._on_confirm_requested)
        worker.partial.connect(self._on_partial)
        worker.stream_reset.connect(self._on_stream_reset)
        worker.status.connect(self._on_llm_status)
        self._worker = worker
        worker.start()

    def _on_llm_status(self, text: str) -> None:
        """Bekleme sırasında bilgi: yeniden deneme, yedek modele geçiş."""
        if self._busy and not self._pending_confirm and not self._streamed:
            self.show_bubble("⏳ " + text, persist=True, state="thinking")

    def _drop_zombie(self, worker: LLMWorker) -> None:
        if worker in self._zombies:
            self._zombies.remove(worker)

    def cancel_request(self) -> bool:
        """Süren model isteğini bırakır; geç gelen yanıt yok sayılır. İptal edilecek bir şey yoksa False."""
        worker = self._worker
        if not self._busy or worker is None:
            return False
        for signal in (worker.reply, worker.failed, worker.tool_called, worker.confirm_requested,
                       worker.partial, worker.stream_reset, worker.status):
            try:
                signal.disconnect()
            except TypeError:                               # bağlı alıcı yoksa
                pass
        self._zombies.append(worker)
        worker.finished.connect(lambda w=worker: self._drop_zombie(w))
        worker.cancel()                                     # 'finished' bağlandıktan SONRA: hızlı biten işçi kaçmasın
        if not worker.isRunning():
            self._drop_zombie(worker)
        self._worker = None
        self.task_engine.finish("cancelled", "Kullanıcı isteği iptal etti.")
        self._active_task_id = None
        self._end_confirm()
        self._stream_timer.stop()
        self._stream_buf = ""
        self._streamed = False
        self._voice_origin = False
        if self.history and self.history[-1]["role"] == "user":
            self.history.pop()                              # yanıtsız kalan soru geçmişe karışmasın
        self._set_busy(False)
        self.show_bubble("Tamam, vazgeçtim.", hold_ms=4000)
        return True

    # ── akan yanıt ──────────────────────────────────────────────────────────
    def _on_partial(self, delta: str) -> None:
        self._stream_buf += delta
        if not self._stream_timer.isActive():
            self._stream_timer.start(60)

    def _flush_stream(self) -> None:
        text = self._stream_buf.strip()
        if text and self._busy:
            self._streamed = True
            self.show_bubble(text, persist=True, state="talking", copyable=True, follow=True)

    def _on_stream_reset(self) -> None:
        self._stream_timer.stop()
        self._stream_buf = ""
        self._streamed = False

    def _on_tool(self, name: str) -> None:
        label = TOOL_LABELS.get(name, name)
        self.task_engine.add_step(label, "running", "Araç çağrısı başlatıldı")
        self.show_bubble(f"⚙️ {label}…", persist=True, state="thinking")

    def _save_history(self) -> None:
        if bool(self.cfg.get("save_history")):
            with _store_lock:
                _save_json(HISTORY_PATH, self.history)

    def _end_confirm(self) -> None:
        self._pending_confirm = False
        self._confirm_timer.stop()
        self.confirm_bar.hide()

    def _on_confirm_requested(self, text: str) -> None:
        self._pending_confirm = True
        if not self.isVisible():
            self.show()
        self.show_bubble("🔐 " + text, persist=True, state="thinking")
        self.confirm_bar.show()
        self._fit_height()
        self.activateWindow()
        self._confirm_timer.start(58000)                    # worker 60 sn bekler; biraz erken reddet

    def _answer_confirm(self, ok: bool) -> None:
        if not self._pending_confirm:
            return
        self._end_confirm()
        if self._worker is not None:
            self._worker.answer(ok)
        self.show_bubble("Tamam, yapıyorum…" if ok else "Tamam, vazgeçtim.", persist=True, state="thinking")

    def _on_reply(self, text: str) -> None:
        self._end_confirm()
        self._stream_timer.stop()
        streamed, self._streamed, self._stream_buf = self._streamed, False, ""
        self.history.append({"role": "assistant", "content": text})
        self.task_engine.finish("completed", text)
        self._active_task_id = None
        self._trim_history()
        self._save_history()
        self._set_busy(False)
        self._touch()
        self.show_bubble(text, copyable=True, follow=streamed)
        self._maybe_speak(text)

    def _on_failed(self, message: str) -> None:
        self._end_confirm()
        self._voice_origin = False
        self.task_engine.finish("failed", message)
        self._active_task_id = None
        self._stream_timer.stop()
        self._stream_buf = ""
        self._streamed = False
        # Başarısız isteğin kullanıcı mesajını geçmişten çıkar (tekrar denenebilsin)
        if self.history and self.history[-1]["role"] == "user":
            self.history.pop()
        self._set_busy(False)
        self.show_bubble(f"😵 {message}")

    # ── hatırlatıcılar ──────────────────────────────────────────────────────
    def _check_reminders(self) -> None:
        if self._busy or self._pending_confirm:
            return                                          # konuşma sürerken bekle, sonra göster
        try:
            due = pop_due_reminders(datetime.now())
        except Exception:
            log.exception("Hatırlatıcılar denetlenemedi")
            return
        if not due:
            return
        lines = [f"⏰ {msg}" + (" (kaçırılmıştı)" if late > 120 else "") for msg, late in due]
        text = "\n".join(lines)
        if not self.isVisible():
            self.show()
            self.raise_()
        QApplication.beep()
        self.show_bubble(text, hold_ms=60000)
        tray = getattr(self, "tray", None)
        if tray is not None:
            try:
                tray.showMessage(str(self.cfg.get("mascot_name")), text, QSystemTrayIcon.Information, 8000)
            except Exception:
                pass

    # ── etkinlik, uyku, kısayol, ayarlar ────────────────────────────────────
    def _touch(self) -> None:
        """Kullanıcı etkileşimi oldu: uyku sayacını sıfırla, uyuyorsa uyandır."""
        self._last_activity = time.monotonic()
        self.mascot.wake()

    def _check_sleep(self) -> None:
        try:
            minutes = float(self.cfg.get("sleep_after_min") or 0)
        except (TypeError, ValueError):
            minutes = 0.0
        if minutes <= 0 or not _is_true(self.cfg.get("live_reactions")):
            return
        if self._busy or self._pending_confirm or self.bubble.isVisible():
            return
        if self.input.hasFocus() and self.input.text():
            return                                          # yazı yazılıyor
        if time.monotonic() - self._last_activity >= minutes * 60:
            self.mascot.sleep()

    def _apply_hotkey(self) -> Optional[bool]:
        """Kısayolu ayarlara göre (yeniden) kaydeder. Kapalıysa None, başarıysa True, başarısızsa False."""
        self.hotkey.unregister()
        if not _is_true(self.cfg.get("hotkey_enabled")):
            return None
        return self.hotkey.register(str(self.cfg.get("hotkey") or "ctrl+space"))

    def summon(self) -> None:
        """Genel kısayol: gizliyse/arkadaysa öne getirip yazmaya hazırla; öndeyken tekrar basılırsa gizle."""
        self._touch()
        if self.isVisible() and self.isActiveWindow():
            self.hide()
            return
        self.show()
        self.input_row.show()
        self._fit_height()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def open_settings(self) -> None:
        self._touch()
        if not self.isVisible():
            self.show()
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        hotkey_ok = self._apply_hotkey()
        self._apply_voice_settings()
        SEARCH_SETTINGS["region"] = str(self.cfg.get("search_region") or "tr-tr")
        name = str(self.cfg.get("mascot_name"))
        self.setWindowTitle(name)
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.setToolTip(name)
        msg = "Ayarlar kaydedildi. ✓"
        if hotkey_ok is False:
            msg += f"\n⚠ '{self.cfg.get('hotkey')}' kısayolu kaydedilemedi."
        if dlg.restart_needed:
            msg += "\nBoyut/animasyon değişikliği için beni yeniden başlat."
        self.show_bubble(msg)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._touch()
        super().enterEvent(event)

    # ── proaktif uyarılar ───────────────────────────────────────────────────
    def _cfg_num(self, key: str, default: float) -> float:
        try:
            return float(self.cfg.get(key))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _top_ram_apps(n: int = 3) -> str:
        totals: Dict[str, int] = {}
        for proc in psutil.process_iter(["name", "memory_info"]):
            try:
                info = proc.info
                mi, name = info.get("memory_info"), info.get("name")
                if mi and name:
                    totals[name] = totals.get(name, 0) + mi.rss
            except Exception:
                continue
        top = sorted(totals.items(), key=lambda kv: -kv[1])[:n]
        return ", ".join(f"{name} ({rss / 1024 ** 3:.1f} GB)" for name, rss in top)

    def _check_alerts(self) -> None:
        if not bool(self.cfg.get("proactive_alerts")):
            return
        if self._busy or self._pending_confirm:
            return                                          # konuşma sürerken rahatsız etme
        if is_focus_active():
            return                                          # odak modunda RAM/pil uyarıları susar
        now = time.monotonic()
        cooldown = max(1.0, self._cfg_num("alert_cooldown_min", 30)) * 60

        def ready(kind: str) -> bool:
            return now - self._alert_last.get(kind, -1e9) >= cooldown

        lines: List[str] = []
        try:
            ram = psutil.virtual_memory().percent
            if ram >= self._cfg_num("alert_ram_percent", 90) and ready("ram"):
                self._alert_last["ram"] = now
                msg = f"🧠 RAM %{ram:.0f} doldu."
                top = self._top_ram_apps()
                if top:
                    msg += f" En çok kullananlar: {top}."
                lines.append(msg)
            batt = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
            if (batt is not None and batt.power_plugged is False
                    and batt.percent <= self._cfg_num("alert_battery_percent", 15) and ready("battery")):
                self._alert_last["battery"] = now
                lines.append(f"🔋 Pil %{batt.percent:.0f}'e düştü, şarja takmayı unutma.")
        except Exception:
            log.exception("Sistem uyarıları denetlenemedi")
            return
        if not lines:
            return
        text = "\n".join(lines)
        if self.isVisible():
            self.show_bubble(text, hold_ms=15000)
        else:                                               # gizliyken ekrana atlama, bildirimle haber ver
            tray = getattr(self, "tray", None)
            if tray is not None:
                try:
                    tray.showMessage(str(self.cfg.get("mascot_name")), text, QSystemTrayIcon.Warning, 8000)
                except Exception:
                    pass

    # ── odak modu / Pomodoro ────────────────────────────────────────────────
    @staticmethod
    def _focus_tip(st: dict) -> str:
        if not st.get("active"):
            return ""
        minutes = int((st.get("remaining_sec", 0) + 59) // 60)
        return f"{'🍅 Odak' if st.get('phase') == 'focus' else '☕ Mola'}: {minutes} dk kaldı"

    def _mascot_tip(self) -> str:
        """Fare maskotun üzerindeyken görünen ipucu: odak/mola süresi, yoksa açık iş sayısı."""
        tip = self._focus_tip(focus_status())
        if tip:
            return tip
        try:
            st = todo_stats()
        except Exception:
            return ""
        if not st["open"]:
            return ""
        tip = f"📝 {st['open']} açık iş"
        if st["overdue"]:
            tip += f" · {st['overdue']} gecikmiş"
        elif st["due_today"]:
            tip += f" · bugün {st['due_today']}"
        return tip

    # ── sesli konuşma ───────────────────────────────────────────────────────
    def _voice_on(self) -> bool:
        return _is_true(self.cfg.get("voice_enabled"))

    def toggle_listening(self, _checked: bool = False) -> None:
        """Mikrofon düğmesi / /dinle: konuşuyorsa susturur, dinliyorsa bitirir, anlıyorsa iptal eder, değilse dinlemeye başlar."""
        if not self._voice_on():
            self.show_bubble("Sesli konuşma kapalı. Ayarlar > Ses bölümünden açabilirsin.")
            return
        state = self.voice.state
        if state == "speaking":
            self.voice.stop_speaking()
        elif state == "listening":
            self.voice.finish_now()
        elif state == "transcribing":
            self.voice.cancel()
            self.show_bubble("Tamam, iptal ettim.")
        elif self._busy or self._pending_confirm:
            self.show_bubble("Şu an bir yanıt hazırlıyorum, birazdan tekrar dene.")
        else:
            self._touch()
            self.voice.start_listening()

    def _start_wake_mode(self) -> None:
        ok, message = self.voice.set_wake_mode(True)
        if not ok:
            self.show_bubble("🎙️ " + message, hold_ms=12000)

    def set_wake_mode(self, on: bool = False) -> None:
        if on and not self._voice_on():
            return
        ok, message = self.voice.set_wake_mode(bool(on))
        self.cfg.set("voice_wake_enabled", bool(on and ok))
        self.show_bubble(("🎙️ " if ok else "⚠ ") + message, hold_ms=10000)

    def _apply_voice_settings(self) -> None:
        """Ayarlar kaydedilince mikrofon düğmesini ve uyandırma modunu güncelle."""
        enabled = self._voice_on()
        self.input_row.mic.setVisible(enabled)
        want_wake = enabled and _is_true(self.cfg.get("voice_wake_enabled"))
        if want_wake != self.voice.wake_mode:
            ok, message = self.voice.set_wake_mode(want_wake)
            if want_wake and not ok:
                self.show_bubble("🎙️ " + message, hold_ms=12000)
        elif not enabled:
            self.voice.cancel()
        self._fit_height()

    def _on_voice_state(self, state: str) -> None:
        previous, self._voice_state = self._voice_state, state
        self.input_row.mic.set_state(state)
        self.input_row.set_voice_state(state)
        if state != "idle":
            self._touch()
        if state == "listening":
            self._voice_bubble = True
            self.show_bubble("🎙️ Dinliyorum… (bitirmek için mikrofona tekrar tıkla, iptal için Esc)",
                             persist=True, state="idle")
        elif state == "transcribing":
            self._voice_bubble = True
            self.show_bubble("🎙️ Anlıyorum…", persist=True, state="thinking")
        elif state == "speaking":
            self.mascot.set_state("talking")
        elif state == "idle":
            if previous == "speaking" and not self._busy:
                self.mascot.set_state("idle")
            elif previous in ("listening", "transcribing") and self._voice_bubble and not self._busy:
                self.hide_bubble()
            self._voice_bubble = False

    def _on_heard(self, text: str, by_wake: bool) -> None:
        text = text.strip()
        if not text:
            return
        if by_wake and not self.isVisible():
            self.show()
            self.raise_()
        self._touch()
        if self._busy or self._pending_confirm:
            self.show_bubble("Şu an bir yanıt hazırlıyorum, birazdan tekrar söyler misin?")
            return
        if not _is_true(self.cfg.get("voice_autosend")):
            self.input.setText(text)
            self.input.setFocus()
            self.show_bubble(f"🎙️ “{_clip(text, 120)}”\nGöndermek için Enter'a bas.")
            return
        self._voice_origin = True
        self._start_llm(text, heard=True)

    def _on_voice_notice(self, message: str) -> None:
        self._voice_bubble = False
        self.show_bubble(message, hold_ms=8000)

    def _on_voice_error(self, message: str) -> None:
        self._voice_bubble = False
        self.show_bubble("🎙️ " + message, hold_ms=15000)

    def _maybe_speak(self, text: str) -> None:
        origin, self._voice_origin = self._voice_origin, False
        if not self._voice_on():
            return
        mode = str(self.cfg.get("voice_reply") or "voice").strip().lower()
        if mode == "always" or (mode == "voice" and origin):
            self.voice.speak(text)

    def _slash_speak(self, arg: str) -> None:
        if not self._voice_on():
            self.show_bubble("Sesli konuşma kapalı. Ayarlar > Ses bölümünden açabilirsin.")
            return
        text = arg.strip() or next((m["content"] for m in reversed(self.history) if m["role"] == "assistant"), "")
        if not text:
            self.show_bubble("Okunacak bir metin yok. Kullanım: /konus <metin>")
            return
        if not self.voice.speak(text):
            self.show_bubble("Şu an dinliyorum ya da okunacak bir şey bulamadım.")

    # ── günlük özetler ──────────────────────────────────────────────────────
    def _check_daily(self) -> None:
        if self._busy or self._pending_confirm or not self.isVisible():
            return                                          # meşgulken ya da gizliyken bekle, sonra tekrar bak
        try:
            if is_focus_active():
                return                                      # odak turunda özetler ertelenir
            now = datetime.now()
            if should_show_morning(now, _is_true(self.cfg.get("morning_summary")), self.cfg.get("morning_after")):
                self.run_morning_summary()
                return
            if should_show_eod(now, _is_true(self.cfg.get("todo_eod_enabled")), self.cfg.get("todo_eod_time")):
                text = eod_text(now)
                if text:
                    mark_eod(now)
                    self.show_bubble(text, hold_ms=45000)
        except Exception:
            log.exception("Günlük özetler denetlenemedi")

    def run_morning_summary(self, _checked: bool = False) -> None:
        if self._busy:
            self.show_bubble("Şu an başka bir işle meşgulüm, birazdan tekrar dene.")
            return
        now = datetime.now()
        mark_morning(now)                                   # bugün bir kez; elle çağrılsa da tekrar otomatik çıkmaz
        self._start_llm(morning_prompt(now, str(self.cfg.get("morning_city") or ""),
                                       str(self.cfg.get("morning_news_topics") or "")))

    def show_eod_summary(self, _checked: bool = False) -> None:
        text = eod_text(datetime.now())
        self.show_bubble(text or "Bugün için kayıtlı bir iş yok. Eklemek için: /yapilacak ekle <iş>",
                         hold_ms=45000)

    def open_log(self, _checked: bool = False) -> None:
        if not LOG_PATH.exists():
            self.show_bubble("Günlük dosyası henüz yok. Ayarlar > Davranış bölümünde "
                             "'Günlük dosyası tut' açık olmalı.")
            return
        res = run_tool("open_path", {"path": str(LOG_PATH)})
        text = f"📄 Günlük açıldı: {LOG_PATH}" if not res.get("hata") else f"⚠ {res['hata']}\nDosya: {LOG_PATH}"
        problems = last_problems(LOG_PATH, 3)
        if problems:
            text += "\nSon sorunlar:\n" + problems
        self.show_bubble(text, hold_ms=25000)

    def show_todos(self, _checked: bool = False) -> None:
        self.show_bubble(format_tool_result("list_todos", run_tool("list_todos", {"scope": "open"})),
                         hold_ms=25000)

    def _focus_event_text(self, ev: dict) -> str:
        if ev.get("event") == "focus_done":
            text = f"🍅 Odak süresi bitti! {ev['completed']}. tur tamam."
            kind = "uzun mola" if ev.get("long") else "mola"
            if ev.get("auto_break"):
                return text + f"\nŞimdi {ev['break_minutes']:g} dk {kind} ver. ☕ (Mola sayacı başladı.)"
            return text + f"\nBir {kind} ver: /odak mola ({ev['break_minutes']:g} dk)."
        if ev.get("long"):
            return "☕ Uzun mola bitti, tur sayacı sıfırlandı. Hazırsan yeni tur için /odak yaz."
        return "☕ Mola bitti. Hazırsan yeni tur için /odak yaz."

    def _check_focus(self) -> None:
        try:
            self.mascot.setToolTip(self._mascot_tip())
        except Exception:
            log.exception("Odak durumu okunamadı")
            return
        if self._busy or self._pending_confirm:
            return                                          # konuşma sürerken bekle, sonra bildir
        try:
            ev = pop_finished(datetime.now(),
                              self._cfg_num("focus_break_minutes", 5),
                              self._cfg_num("focus_long_break_minutes", 15),
                              int(self._cfg_num("focus_rounds_before_long_break", 4)),
                              _is_true(self.cfg.get("focus_auto_break")))
        except Exception:
            log.exception("Odak süresi denetlenemedi")
            return
        if not ev:
            return
        text = self._focus_event_text(ev)
        if not self.isVisible():
            self.show()
            self.raise_()
        QApplication.beep()
        self.show_bubble(text, hold_ms=30000)
        self.mascot.setToolTip(self._mascot_tip())
        tray = getattr(self, "tray", None)
        if tray is not None:
            try:
                tray.showMessage(str(self.cfg.get("mascot_name")), text, QSystemTrayIcon.Information, 8000)
            except Exception:
                pass

    def toggle_focus(self, _checked: bool = False) -> None:
        active = bool(focus_status().get("active"))
        result = run_tool("focus_mode", {"action": "stop" if active else "start"})
        self.show_bubble(format_tool_result("focus_mode", result))
        self._check_focus()

    def toggle_alerts(self, _checked: bool = False) -> None:
        new = not bool(self.cfg.get("proactive_alerts"))
        self.cfg.set("proactive_alerts", new)
        self.show_bubble("Proaktif uyarılar açık. 🔔" if new else "Proaktif uyarılar kapalı. 🔕")

    def show_reminders(self) -> None:
        info = tool_list_reminders()
        items = info.get("hatirlaticilar") or []
        if not items:
            self.show_bubble("Kurulu hatırlatıcı yok.")
            return
        lines = [f"#{i['id']} {i['zaman']} — {i['mesaj']}" + (" (her gün)" if i["tekrar"] != "yok" else "")
                 for i in items[:8]]
        self.show_bubble("⏰ Hatırlatıcılar:\n" + "\n".join(lines), hold_ms=20000)

    def clear_memory(self) -> None:
        with _store_lock:
            _save_json(MEMORY_PATH, [])
        self.show_bubble("Hafızamı temizledim. 🧹")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape and self._pending_confirm:
            self._answer_confirm(False)
            return
        if event.key() == Qt.Key_Escape and self.voice.state in ("listening", "transcribing", "speaking"):
            self.voice.cancel()
            return
        if event.key() == Qt.Key_Escape and self._busy and self.cancel_request():
            return
        super().keyPressEvent(event)

    # ── fare / pencere olayları ─────────────────────────────────────────────
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            self._touch()
            self.mascot.react("surprise", 0.9)               # tıklayınca şaşır
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.LeftButton and self._drag_pos is not None:
            self.move(event.globalPos() - self._drag_pos)
            self.mascot.set_held(True)                       # sürüklerken havada sallanır
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        self.mascot.drop()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.toggle_input()

    def toggle_input(self) -> None:
        self.input_row.setVisible(not self.input_row.isVisible())
        self._fit_height()
        if self.input_row.isVisible():
            self.input.setFocus()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)

        group = QActionGroup(menu)
        group.setExclusive(True)
        current = str(self.cfg.get("backend")).lower()
        for key, label in (("ollama", f"Ollama ({self.cfg.get('ollama_model')})"),
                           ("gemini", f"Gemini ({self.cfg.get('gemini_model')})")):
            act = QAction(label, menu, checkable=True)
            act.setChecked(current == key)
            act.triggered.connect(lambda _checked=False, k=key: self.set_backend(k))
            group.addAction(act)
            menu.addAction(act)
        menu.addSeparator()

        menu.addAction("💬 Sohbet penceresini aç", self.open_chat_window)
        menu.addAction("⚙ Ayarlar…", self.open_settings)
        menu.addSeparator()
        try:
            focus_on = bool(focus_status().get("active"))
        except Exception:
            focus_on = False
        menu.addAction("🍅 Odak modunu bitir" if focus_on
                       else f"🍅 Odak başlat ({self._cfg_num('focus_default_minutes', 25):g} dk)", self.toggle_focus)
        menu.addAction("📝 Yapılacaklar", self.show_todos)
        menu.addAction("🌅 Sabah özeti", self.run_morning_summary)
        menu.addAction("🌙 Gün sonu özeti", self.show_eod_summary)
        menu.addAction("Hatırlatıcıları göster", self.show_reminders)
        alert_act = QAction("Proaktif uyarılar (RAM / pil)", menu, checkable=True)
        alert_act.setChecked(bool(self.cfg.get("proactive_alerts")))
        alert_act.triggered.connect(self.toggle_alerts)
        menu.addAction(alert_act)
        menu.addAction("Sohbet geçmişini temizle", self.clear_history)
        menu.addAction("Hafızayı temizle", self.clear_memory)
        menu.addAction("📄 Günlüğü aç", self.open_log)
        if self._voice_on():
            menu.addSeparator()
            if self.voice.state == "speaking":
                menu.addAction("🔇 Konuşmayı durdur", self.voice.stop_speaking)
            else:
                menu.addAction("🎙️ Dinle", self.toggle_listening)
            wake = QAction(f"“{self.cfg.get('voice_wake_word')}” ile uyan (mikrofon sürekli açık)", menu, checkable=True)
            wake.setChecked(self.voice.wake_mode)
            wake.triggered.connect(self.set_wake_mode)
            menu.addAction(wake)
        menu.addAction("Giriş kutusunu göster/gizle", self.toggle_input)
        menu.addAction("Balonu gizle", self.hide_bubble)
        menu.addSeparator()
        menu.addAction("Çıkış", self.quit_app)
        menu.exec_(event.globalPos())

    def set_backend(self, key: str) -> None:
        self.cfg.set("backend", key)
        names = {"ollama": "Ollama (yerel)", "gemini": "Gemini"}
        self.show_bubble(f"Artık {names[key]} kullanıyorum. ✨")

    def open_chat_window(self) -> None:
        if self.chat_window is None:
            self.chat_window = ChatWindow(self)
        self.chat_window.reload_sessions()
        self.chat_window.show()
        self.chat_window.raise_()
        self.chat_window.activateWindow()

    def archive_current_chat(self) -> None:
        messages = [dict(m) for m in self.history]
        if not messages:
            return
        first = next((m.get("content", "") for m in messages if m.get("role") == "user"), "Sohbet")
        title = str(first).replace("\n", " ").strip()[:42] or "Sohbet"
        self.chat_sessions.append({"title": title, "created_at": datetime.now().isoformat(timespec="minutes"),
                                   "messages": messages})
        self.chat_sessions = self.chat_sessions[-50:]
        with _store_lock:
            _save_json(CHAT_SESSIONS_PATH, self.chat_sessions)

    def clear_history(self, silent: bool = False) -> None:
        self.history.clear()
        with _store_lock:
            _save_json(HISTORY_PATH, [])
        if self.chat_window is not None:
            self.chat_window.reload_sessions()
            self.chat_window.refresh()
        if not silent:
            self.show_bubble("Sohbet geçmişini temizledim. 🧹")

    def quit_app(self) -> None:
        self.hotkey.unregister()
        self.voice.shutdown()
        worker = self._worker
        if worker is not None:
            worker.answer(False)                            # onay bekleyen thread'i serbest bırak
        if worker is not None and worker.isRunning():
            worker.wait(1500)
            if worker.isRunning():
                worker.terminate()
                worker.wait(500)
        for old in list(self._zombies):                     # iptal edilmiş ama hâlâ bekleyen istekler
            if old.isRunning():
                old.wait(300)
                if old.isRunning():
                    old.terminate()
                    old.wait(300)
        QApplication.quit()
