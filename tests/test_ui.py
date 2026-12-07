"""Arayüz testleri (başsız/offscreen): pencere, sohbet akışı, onay, slash, hatırlatıcı, ayarlar."""
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import requests

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import (FakeResp, Sequence, fresh_cfg, gemini_resp, ollama_msg, ollama_resp, pump, qapp,
                        stop_timers)
from tests._voice import FakeRecorder, FakeSpeaker, speech_script

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QTabWidget

from maskot import constants
from maskot.config import Config
from maskot.hotkey import parse_hotkey
from maskot.slash import SLASH_HELP
from maskot.agent import Agent
from maskot.tools import run_tool
from maskot.voice.errors import VoiceError
from maskot.ui.sprites import MascotView, draw_default_frame
from maskot.ui.window import MascotWindow

QUIET = dict(proactive_alerts=False, live_reactions=False, hotkey_enabled=False,
             clipboard_history=False, save_history=True, todo_eod_enabled=False, morning_summary=False,
             voice_wake_enabled=False)


class WindowCase(unittest.TestCase):
    def make(self, **over):
        qapp()
        self.cfg = fresh_cfg(**{**QUIET, **over})
        self.win = MascotWindow(self.cfg)
        self.win.show()
        pump(lambda: self.win.isVisible(), 2)
        self.addCleanup(self._close)
        return self.win

    def _close(self):
        voice = getattr(self.win, "voice", None)
        if voice is not None:
            voice.shutdown()                                # çalışan ses iş parçacıklarını bekle/durdur
        worker = getattr(self.win, "_worker", None)
        if worker is not None:
            worker.wait(3000)                               # çalışan LLM iş parçacığı varsa bitmesini bekle
        stop_timers(self.win)
        qapp().processEvents()
        self.win.hide()

    def btext(self):
        return self.win.bubble.label.text()

    def send(self, text):
        self.win.input.setText(text)
        self.win._send()

    def reminders(self):
        return run_tool("list_reminders", {})["adet"]


class WindowBasicsTests(WindowCase):
    def test_welcome_bubble_then_hide(self):
        win = self.make()
        self.assertTrue(win.bubble.isVisible())
        self.assertIn("Merhaba", self.btext())
        win.hide_bubble()
        self.assertFalse(win.bubble.isVisible())

    def test_window_flags_and_size(self):
        win = self.make()
        flags = win.windowFlags()
        self.assertTrue(flags & Qt.FramelessWindowHint)
        self.assertTrue(flags & Qt.WindowStaysOnTopHint)
        self.assertTrue(win.testAttribute(Qt.WA_TranslucentBackground))
        self.assertGreater(win.height(), 100)

    def test_toggle_input(self):
        win = self.make()
        self.assertTrue(win.input_row.isVisible())
        win.toggle_input()
        self.assertFalse(win.input_row.isVisible())
        win.toggle_input()
        self.assertTrue(win.input_row.isVisible())


class ChatFlowTests(WindowCase):
    def test_streaming_roundtrip_saves_history(self):
        win = self.make()
        post = Sequence(ollama_resp(ollama_msg("Merhaba dünya!"), chunks=["Mer", "haba ", "dünya!"]))
        with mock.patch("requests.post", post):
            self.send("selam")
            self.assertTrue(win._busy)
            self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Merhaba dünya!", self.btext())
        self.assertEqual(win.history[-1], {"role": "assistant", "content": "Merhaba dünya!"})
        saved = constants.HISTORY_PATH.read_text(encoding="utf-8")
        self.assertIn("Merhaba dünya!", saved)

    def test_history_reloaded_on_next_start(self):
        win = self.make()
        with mock.patch("requests.post", Sequence(ollama_resp(ollama_msg("tamam")))):
            self.send("hatırla")
            pump(lambda: not win._busy)
        again = MascotWindow(self.cfg)
        self.addCleanup(again.hide)
        self.assertEqual([m["role"] for m in again.history], ["user", "assistant"])

    def test_failed_request_restores_input_state(self):
        win = self.make()
        with mock.patch("requests.post", Sequence(requests.exceptions.ConnectionError())):
            self.send("selam")
            self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Ollama", self.btext())
        self.assertEqual(win.history, [])                 # başarısız mesaj geçmişe karışmaz
        self.assertTrue(win.input.isEnabled())

    def test_empty_input_is_ignored(self):
        win = self.make()
        self.send("   ")
        self.assertFalse(win._busy)


class ConfirmFlowTests(WindowCase):
    CALL = ollama_msg(calls=[("set_reminder", {"message": "su iç", "minutes_from_now": 5})])

    def start(self):
        win = self.make(confirm_tools=["set_reminder"], stream_response=False)
        post = Sequence(ollama_resp(self.CALL), ollama_resp(ollama_msg("Tamamdır.")))
        patcher = mock.patch("requests.post", post)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.send("hatırlat")
        self.assertTrue(pump(lambda: win._pending_confirm), "onay istenmedi")
        self.assertTrue(win.confirm_bar.isVisible())
        self.assertIn("Hatırlatıcı kurayım mı", self.btext())
        return win

    def test_approve(self):
        win = self.start()
        win.confirm_bar.yes.click()
        self.assertTrue(pump(lambda: not win._busy))
        self.assertEqual(self.reminders(), 1)
        self.assertFalse(win.confirm_bar.isVisible())

    def test_deny(self):
        win = self.start()
        win.confirm_bar.no.click()
        self.assertTrue(pump(lambda: not win._busy))
        self.assertEqual(self.reminders(), 0)

    def test_escape_denies(self):
        win = self.start()
        QTest.keyClick(win, Qt.Key_Escape)
        self.assertTrue(pump(lambda: not win._busy))
        self.assertEqual(self.reminders(), 0)


class SlashAndReminderTests(WindowCase):
    def test_help_unknown_and_new(self):
        win = self.make()
        self.send("/yardim")
        self.assertIn("/ses", self.btext())
        self.send("/bilinmeyenkomut")
        self.assertIn("Bilinmeyen komut", self.btext())
        win.history.append({"role": "user", "content": "x"})
        self.send("/yeni")
        self.assertEqual(win.history, [])

    def test_tool_command_runs_in_background(self):
        win = self.make()
        self.send("/ses")                                  # control_volume get (CommandWorker)
        self.assertTrue(pump(lambda: not win._busy))
        self.assertTrue(win.bubble.isVisible())

    def test_due_reminder_shows_bubble(self):
        win = self.make()
        run_tool("set_reminder", {"message": "Toplantıya gir", "minutes_from_now": 0.01})
        time.sleep(1.1)
        win._busy = False
        win._check_reminders()
        self.assertIn("⏰ Toplantıya gir", self.btext())
        self.assertEqual(self.reminders(), 0)

    def test_slash_help_text_is_nonempty(self):
        self.assertIn("/", SLASH_HELP)


class WidgetTests(unittest.TestCase):
    def test_default_sprite_frames(self):
        qapp()
        for state in ("idle", "thinking", "talking"):
            pm = draw_default_frame(120, 3, state)
            self.assertFalse(pm.isNull(), state)

    def test_png_asset_is_animated(self):
        qapp()
        cfg = fresh_cfg(mascot_size=120)
        constants.APP_DIR.mkdir(parents=True, exist_ok=True)
        path = constants.APP_DIR / "mascot.png"
        img = QImage(60, 100, QImage.Format_ARGB32)
        img.fill(0xFF2F8BFF)
        self.assertTrue(img.save(str(path)))
        self.addCleanup(lambda: path.unlink())
        view = MascotView(cfg)
        self.addCleanup(stop_timers, view)
        self.assertTrue(view._sprite)
        for state in ("idle", "thinking", "talking"):
            view.set_state(state)
            view._advance_sprite()
        self.assertFalse(view.pixmap().isNull())

    def test_parse_hotkey(self):
        self.assertIsNotNone(parse_hotkey("ctrl+space"))
        self.assertIsNotNone(parse_hotkey("Ctrl+Alt+M"))
        self.assertIsNotNone(parse_hotkey("win+j"))
        for bad in ("space", "ctrl", "ctrl+ab", "ctrl+a+b", ""):
            self.assertIsNone(parse_hotkey(bad), bad)

    def test_settings_dialog_builds(self):
        qapp()
        from maskot.ui.settings import SettingsDialog
        dlg = SettingsDialog(fresh_cfg())
        self.addCleanup(dlg.close)
        tabs = dlg.findChildren(QTabWidget)
        self.assertEqual(len(tabs), 1)
        self.assertGreaterEqual(tabs[0].count(), 4)


class FocusUITests(WindowCase):
    def _ram(self, percent):
        return mock.patch("psutil.virtual_memory", return_value=SimpleNamespace(percent=percent))

    def test_alerts_are_silenced_during_focus_and_return_after(self):
        win = self.make(proactive_alerts=True)
        win.hide_bubble()
        with self._ram(97), mock.patch("psutil.sensors_battery", return_value=None):
            run_tool("focus_mode", {"action": "start", "minutes": 25})
            win._check_alerts()
            self.assertFalse(win.bubble.isVisible(), "odak modunda uyarı gösterilmemeli")
            run_tool("focus_mode", {"action": "stop"})
            win._check_alerts()
        self.assertTrue(win.bubble.isVisible())
        self.assertIn("RAM", self.btext())

    def test_break_phase_does_not_silence_alerts(self):
        win = self.make(proactive_alerts=True)
        win.hide_bubble()
        run_tool("focus_mode", {"action": "break", "minutes": 5})
        with self._ram(97), mock.patch("psutil.sensors_battery", return_value=None):
            win._check_alerts()
        self.assertIn("RAM", self.btext())

    def test_finished_focus_shows_bubble_and_starts_break(self):
        win = self.make()
        run_tool("focus_mode", {"action": "start", "minutes": 0.05})
        win._check_focus()
        self.assertIn("kaldı", win.mascot.toolTip())                 # ipucu: kalan süre
        time.sleep(3.3)
        win._check_focus()
        self.assertIn("Odak süresi bitti", self.btext())
        self.assertIn("1. tur", self.btext())
        self.assertIn("Mola", win.mascot.toolTip())
        self.assertEqual(run_tool("focus_mode", {"action": "status"})["faz"], "mola")

    def test_finished_focus_waits_while_a_conversation_is_running(self):
        win = self.make()
        run_tool("focus_mode", {"action": "start", "minutes": 0.05})
        time.sleep(3.3)
        win._busy = True
        win._check_focus()
        self.assertNotIn("Odak süresi bitti", self.btext())
        win._busy = False
        win._check_focus()
        self.assertIn("Odak süresi bitti", self.btext())

    def test_toggle_focus_from_menu_action(self):
        win = self.make()
        win.toggle_focus()
        self.assertIn("Odak başladı", self.btext())
        self.assertTrue(run_tool("focus_mode", {"action": "status"})["aktif"])
        win.toggle_focus()
        self.assertIn("bitirdim", self.btext())
        self.assertFalse(run_tool("focus_mode", {"action": "status"})["aktif"])

    def test_slash_focus_runs_in_background(self):
        win = self.make()
        self.send("/odak 30")
        self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Odak başladı: 30 dk", self.btext())
        self.send("/odak bitir")
        self.assertTrue(pump(lambda: not win._busy))
        self.assertFalse(run_tool("focus_mode", {"action": "status"})["aktif"])


class CustomCommandUITests(WindowCase):
    def test_custom_command_sends_its_prompt_to_the_model(self):
        win = self.make(custom_commands={"/standup": "Dünkü notlarımdan günlük özet hazırla"},
                        stream_response=False)
        post = Sequence(ollama_resp(ollama_msg("Özet hazır.")))
        with mock.patch("requests.post", post):
            self.send("/standup")
            self.assertTrue(pump(lambda: not win._busy))
        users = [m for m in post.calls[0]["json"]["messages"] if m["role"] == "user"]
        self.assertEqual(users[-1]["content"], "Dünkü notlarımdan günlük özet hazırla")
        self.assertIn("Özet hazır.", self.btext())

    def test_help_lists_custom_commands(self):
        self.make(custom_commands={"/standup": "günlük özet"})
        self.send("/yardim")
        self.assertIn("/standup", self.btext())

    def test_missing_input_shows_usage_without_calling_the_model(self):
        win = self.make(custom_commands={"/mail": "Şu konuda e-posta yaz: {girdi}"})
        with mock.patch("requests.post", Sequence()) as post:
            self.send("/mail")
        self.assertIn("Kullanım: /mail", self.btext())
        self.assertEqual(post.calls, [])
        self.assertFalse(win._busy)

    def test_unknown_command_still_reports_error(self):
        self.make(custom_commands={"/standup": "x"})
        self.send("/yoksuz")
        self.assertIn("Bilinmeyen komut", self.btext())


class SettingsTabsTests(unittest.TestCase):
    def setUp(self):
        qapp()
        self.cfg = fresh_cfg()
        from maskot.ui.settings import SettingsDialog
        self.dlg = SettingsDialog(self.cfg)
        self.addCleanup(self.dlg.close)

    def test_tabs_present(self):
        tabs = self.dlg.findChildren(QTabWidget)[0]
        titles = [tabs.tabText(i) for i in range(tabs.count())]
        self.assertIn("Odak", titles)
        self.assertIn("Komutlar", titles)

    def test_custom_commands_are_saved(self):
        self.dlg._cmd_edit.setPlainText("/standup = Günlük özet\n/mail = Şunu yaz: {girdi}")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 1)                      # QDialog.Accepted
        self.assertEqual(self.cfg.get("custom_commands"), {"/standup": "Günlük özet", "/mail": "Şunu yaz: {girdi}"})
        self.assertEqual(Config().get("custom_commands")["/standup"], "Günlük özet")

    def test_invalid_command_lines_block_saving(self):
        self.dlg._cmd_edit.setPlainText("bozuk satır")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 0)
        self.assertIn("Satır 1", self.dlg.status.text())
        self.assertEqual(self.cfg.get("custom_commands"), {})

    def test_focus_settings_are_saved(self):
        self.dlg._w["focus_default_minutes"].setValue(40)
        self.dlg._w["focus_auto_break"].setChecked(False)
        self.dlg._save()
        self.assertEqual(self.cfg.get("focus_default_minutes"), 40)
        self.assertFalse(self.cfg.get("focus_auto_break"))


class TodoUITests(WindowCase):
    def todos(self):
        return run_tool("list_todos", {"scope": "all"})

    def test_slash_commands_roundtrip(self):
        win = self.make()
        self.send("/yapilacak ekle rapor yaz yarın")
        self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Eklendi: #1 rapor yaz · yarın", self.btext())
        self.send("/yapilacak")
        self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("1 açık", self.btext())
        self.assertIn("#1 rapor yaz", self.btext())
        self.send("/yapilacak bitti 1")
        self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Tamamlandı: #1 rapor yaz", self.btext())
        self.send("/yapilacak")
        self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Açık işin yok", self.btext())

    def test_tooltip_shows_open_count_and_focus_has_priority(self):
        win = self.make()
        run_tool("add_todo", {"text": "geciken", "due_date": (datetime.now() - timedelta(days=2)).date().isoformat()})
        run_tool("add_todo", {"text": "normal"})
        win._check_focus()
        self.assertEqual(win.mascot.toolTip(), "📝 2 açık iş · 1 gecikmiş")
        run_tool("focus_mode", {"action": "start", "minutes": 25})
        win._check_focus()
        self.assertIn("Odak", win.mascot.toolTip())
        run_tool("focus_mode", {"action": "stop"})
        run_tool("delete_todo", {"query": "hepsi"})
        win._check_focus()
        self.assertEqual(win.mascot.toolTip(), "")

    def test_menu_action_lists_todos(self):
        win = self.make()
        run_tool("add_todo", {"text": "yedek al"})
        win.show_todos()
        self.assertIn("#1 yedek al", self.btext())

    def test_model_can_add_a_todo_through_the_tool(self):
        win = self.make(stream_response=False, confirm_tools=[])
        call = ollama_msg(calls=[("add_todo", {"text": "sunum hazırla", "due_date": "2026-12-01"})])
        post = Sequence(ollama_resp(call), ollama_resp(ollama_msg("Ekledim.")))
        with mock.patch("requests.post", post):
            self.send("yapılacaklara sunum hazırla ekle")
            self.assertTrue(pump(lambda: not win._busy))
        self.assertEqual([g["metin"] for g in self.todos()["gorevler"]], ["sunum hazırla"])
        self.assertIn("Ekledim.", self.btext())


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 10, 27, 18, 30)


class DailyUITests(WindowCase):
    def post_with(self, text="Günaydın! Bugün hava güzel."):
        return Sequence(ollama_resp(ollama_msg(text)))

    def test_morning_summary_runs_once_per_day(self):
        win = self.make(morning_summary=True, morning_after="00:00", morning_city="Ankara", stream_response=False)
        post = self.post_with()
        with mock.patch("requests.post", post):
            win._check_daily()
            self.assertTrue(win._busy)
            self.assertTrue(pump(lambda: not win._busy))
            win._check_daily()                                  # aynı gün ikinci kez çalışmamalı
            self.assertFalse(win._busy)
        self.assertEqual(len(post.calls), 1)
        prompt = post.calls[0]["json"]["messages"][-1]["content"]
        self.assertIn("[Otomatik sabah özeti]", prompt)
        self.assertIn("Ankara", prompt)
        self.assertIn("Günaydın! Bugün hava güzel.", self.btext())

    def test_morning_summary_is_off_by_default(self):
        win = self.make()
        with mock.patch("requests.post", Sequence()) as post:
            win._check_daily()
        self.assertFalse(win._busy)
        self.assertEqual(post.calls, [])

    def test_morning_summary_waits_during_focus_and_conversation(self):
        win = self.make(morning_summary=True, morning_after="00:00", stream_response=False)
        with mock.patch("requests.post", Sequence()) as post:
            run_tool("focus_mode", {"action": "start", "minutes": 25})
            win._check_daily()
            run_tool("focus_mode", {"action": "stop"})
            win._busy = True
            win._check_daily()
            win._busy = False
        self.assertEqual(post.calls, [])
        with mock.patch("requests.post", self.post_with("Günaydın!")):
            win._check_daily()                                  # engeller kalkınca çalışır
            self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("Günaydın!", self.btext())

    def test_eod_summary_shows_once_and_only_when_there_is_something_to_say(self):
        win = self.make(todo_eod_enabled=True, todo_eod_time="18:00")
        win.hide_bubble()
        with mock.patch("maskot.ui.window.datetime", FixedClock):
            win._check_daily()
            self.assertFalse(win.bubble.isVisible(), "anlatacak iş yokken sessiz kalmalı")
            run_tool("add_todo", {"text": "yedek al"})
            win._check_daily()
            self.assertIn("Gün sonu özeti", self.btext())
            self.assertIn("1 iş açık", self.btext())
            win.hide_bubble()
            win._check_daily()
            self.assertFalse(win.bubble.isVisible(), "günde bir kez gösterilmeli")

    def test_eod_summary_respects_the_time_window(self):
        win = self.make(todo_eod_enabled=True, todo_eod_time="20:00")      # sabit saat 18:30: henüz erken
        run_tool("add_todo", {"text": "yedek al"})
        win.hide_bubble()
        with mock.patch("maskot.ui.window.datetime", FixedClock):
            win._check_daily()
        self.assertFalse(win.bubble.isVisible())

    def test_slash_summaries_on_demand(self):
        win = self.make(stream_response=False)
        self.send("/gunsonu")
        self.assertIn("Bugün için kayıtlı bir iş yok", self.btext())
        run_tool("add_todo", {"text": "yedek al"})
        self.send("/gunsonu")
        self.assertIn("Gün sonu özeti", self.btext())
        post = self.post_with("Günaydın!")
        with mock.patch("requests.post", post):
            self.send("/sabah")
            self.assertTrue(pump(lambda: not win._busy))
        self.assertIn("[Otomatik sabah özeti]", post.calls[0]["json"]["messages"][-1]["content"])


class OpenLogUITests(WindowCase):
    def test_open_log_reports_recent_problems(self):
        self.make()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "maskot.log"
            path.write_text("2026-10-27 10:00:02,100 WARNING ai_maskot: Gemini 503 döndü\n", encoding="utf-8")
            with mock.patch("maskot.ui.window.LOG_PATH", path), \
                    mock.patch("maskot.ui.window.run_tool", return_value={"durum": "başarılı"}) as run:
                self.send("/gunluk")
        run.assert_called_once_with("open_path", {"path": str(path)})
        self.assertIn("Günlük açıldı", self.btext())
        self.assertIn("Son sorunlar", self.btext())
        self.assertIn("Gemini 503 döndü", self.btext())

    def test_missing_log_file_and_open_error(self):
        self.make()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "maskot.log"
            with mock.patch("maskot.ui.window.LOG_PATH", path):
                self.send("/gunluk")
                self.assertIn("henüz yok", self.btext())
                path.write_text("x", encoding="utf-8")
                with mock.patch("maskot.ui.window.run_tool", return_value={"hata": "açılamadı"}):
                    self.send("/gunluk")
        self.assertIn("⚠ açılamadı", self.btext())


class SettingsDailyTests(unittest.TestCase):
    def setUp(self):
        qapp()
        self.cfg = fresh_cfg()
        self.patches = [mock.patch("maskot.autostart.is_enabled", return_value=False),
                        mock.patch("maskot.autostart.is_supported", return_value=True)]
        self.set_enabled = mock.patch("maskot.autostart.set_enabled", return_value=(True, "ok"))
        self.set_mock = self.set_enabled.start()
        for p in self.patches:
            p.start()
        self.addCleanup(self.set_enabled.stop)
        self.addCleanup(lambda: [p.stop() for p in self.patches])
        from maskot.ui.settings import SettingsDialog
        self.dlg = SettingsDialog(self.cfg)
        self.addCleanup(self.dlg.close)

    def test_daily_tab_exists_and_times_are_normalised(self):
        tabs = self.dlg.findChildren(QTabWidget)[0]
        self.assertIn("Günlük", [tabs.tabText(i) for i in range(tabs.count())])
        self.dlg._w["todo_eod_time"].setText("6.30")
        self.dlg._w["morning_summary"].setChecked(True)
        self.dlg._w["morning_city"].setText("Ankara")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 1)
        self.assertEqual((self.cfg.get("todo_eod_time"), self.cfg.get("morning_summary"),
                          self.cfg.get("morning_city")), ("06:30", True, "Ankara"))

    def test_invalid_time_blocks_saving(self):
        self.dlg._w["morning_after"].setText("25:99")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 0)
        self.assertIn("Sabah özeti saati", self.dlg.status.text())
        self.set_mock.assert_not_called()

    def test_autostart_toggle_is_applied(self):
        self.dlg._save()
        self.set_mock.assert_not_called()                        # değişmediyse dokunulmaz
        self.dlg._autostart_box.setChecked(True)
        self.dlg._save()
        self.set_mock.assert_called_once_with(True)

    def test_autostart_failure_keeps_dialog_open(self):
        self.set_mock.return_value = (False, "Otomatik başlatma ayarlanamadı: erişim reddedildi")
        self.dlg._autostart_box.setChecked(True)
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 0)
        self.assertIn("erişim reddedildi", self.dlg.status.text())

    def test_log_level_requires_restart(self):
        self.assertEqual(self.dlg._w["log_level"].currentData(), "INFO")
        self.dlg._w["log_level"].setCurrentIndex(1)
        self.dlg._save()
        self.assertEqual(self.cfg.get("log_level"), "DEBUG")
        self.assertTrue(self.dlg.restart_needed)


class VoiceUITests(WindowCase):
    """Sahte mikrofon/konuşmacı ile pencere akışı: dinle → tanı → LLM → seslendir."""

    def setUp(self):
        patcher = mock.patch("maskot.voice.controller.POLL_MS", 3)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_voice(self, transcripts=("saat kaç",), **over):
        over.setdefault("voice_silence_ms", 400)
        over.setdefault("stream_response", False)
        win = self.make(**over)
        items = list(transcripts)
        self.speaker = FakeSpeaker()
        win.voice._recorder_factory = lambda cfg: FakeRecorder(speech_script())
        win.voice._transcribe = lambda pcm, cfg: items.pop(0) if items else ""
        win.voice._speaker = self.speaker
        return win

    def ask_by_voice(self, win, reply="Saat on."):
        post = Sequence(ollama_resp(ollama_msg(reply)))
        with mock.patch("requests.post", post):
            win.input_row.mic.click()
            self.assertEqual(win.voice.state, "listening")
            self.assertTrue(pump(lambda: bool(post.calls) and not win._busy))
        return post

    def test_mic_click_listens_then_answers_aloud(self):
        win = self.make_voice()
        post = self.ask_by_voice(win)
        self.assertEqual(post.calls[0]["json"]["messages"][-1]["content"], "saat kaç")
        self.assertIn("Saat on.", self.btext())
        self.assertTrue(pump(lambda: self.speaker.spoken == ["Saat on."]))

    def test_listening_bubble_and_mic_state(self):
        win = self.make_voice()
        win.input_row.mic.click()
        self.assertEqual((win.input_row.mic._state, win.input_row._voice), ("listening", "listening"))
        self.assertIn("Dinliyorum", self.btext())
        win.voice.cancel()
        self.assertEqual((win.input_row.mic._state, win.input_row._voice), ("idle", "idle"))
        self.assertFalse(win.bubble.isVisible(), "iptal edilince 'Dinliyorum' balonu kapanmalı")

    def test_heard_text_is_shown_while_thinking(self):
        win = self.make_voice()
        post = Sequence(ollama_resp(ollama_msg("Tamam.")))
        with mock.patch("requests.post", post), mock.patch.object(win, "show_bubble", wraps=win.show_bubble) as bubble:
            win.input_row.mic.click()
            self.assertTrue(pump(lambda: bool(post.calls) and not win._busy))
        shown = [c.args[0] for c in bubble.call_args_list if c.args]
        self.assertTrue(any("🎙️ “saat kaç”" in t and "Düşünüyorum" in t for t in shown), shown)

    def test_reply_modes(self):
        cases = (("voice", True, True), ("voice", False, False), ("always", False, True),
                 ("always", True, True), ("off", True, False), ("off", False, False))
        for mode, by_voice, spoken in cases:
            with self.subTest(mode=mode, by_voice=by_voice):
                win = self.make_voice(voice_reply=mode)
                post = Sequence(ollama_resp(ollama_msg("Yanıt.")))
                with mock.patch("requests.post", post):
                    if by_voice:
                        win.input_row.mic.click()
                    else:
                        self.send("yazarak sordum")
                    self.assertTrue(pump(lambda: bool(post.calls) and not win._busy))
                pump(lambda: False, 0.15)
                self.assertEqual(self.speaker.spoken, ["Yanıt."] if spoken else [])

    def test_slash_speech_commands(self):
        win = self.make_voice()
        self.send("/konus Merhaba dünya")
        self.assertTrue(pump(lambda: self.speaker.spoken == ["Merhaba dünya."]))
        win.history.append({"role": "assistant", "content": "Önceki cevap"})
        self.send("/konus")
        self.assertTrue(pump(lambda: self.speaker.spoken[-1] == "Önceki cevap."))
        win.history.clear()
        self.send("/konus")
        self.assertIn("Okunacak bir metin yok", self.btext())

    def test_stop_commands_and_mic_click_silence_speech(self):
        win = self.make_voice()
        self.speaker.hold = True
        win.voice.speak("Uzun bir cevap")
        self.assertTrue(pump(lambda: win.voice.state == "speaking"))
        self.assertEqual(win.input_row.mic._state, "speaking")
        win.input_row.mic.click()                                  # konuşurken tıklamak susturur
        self.assertEqual(win.voice.state, "idle")
        self.speaker.hold = True
        self.speaker.release.clear()
        win.voice.speak("Bir daha")
        self.assertTrue(pump(lambda: win.voice.state == "speaking"))
        self.send("/sessiz")
        self.assertEqual(win.voice.state, "idle")

    def test_escape_cancels_listening(self):
        win = self.make_voice()
        win.input_row.mic.click()
        QTest.keyClick(win, Qt.Key_Escape)
        self.assertEqual(win.voice.state, "idle")

    def test_second_click_finishes_listening(self):
        win = self.make_voice()
        rec = FakeRecorder(speech_script(400, 1500, 0))           # konuşma sürüyor, sessizlik yok
        win.voice._recorder_factory = lambda cfg: rec
        post = Sequence(ollama_resp(ollama_msg("Tamam.")))
        with mock.patch("requests.post", post):
            win.input_row.mic.click()
            self.assertTrue(pump(lambda: not rec.chunks))
            win.input_row.mic.click()                              # elle bitir
            self.assertTrue(pump(lambda: bool(post.calls) and not win._busy))
        self.assertEqual(post.calls[0]["json"]["messages"][-1]["content"], "saat kaç")

    def test_voice_disabled(self):
        win = self.make_voice(voice_enabled=False)
        self.assertFalse(win.input_row.mic.isVisible())
        win.toggle_listening()
        self.assertIn("Sesli konuşma kapalı", self.btext())
        self.send("/konus merhaba")
        self.assertIn("Sesli konuşma kapalı", self.btext())
        self.assertEqual(self.speaker.spoken, [])

    def test_autosend_off_fills_the_input_box(self):
        win = self.make_voice(voice_autosend=False)
        with mock.patch("requests.post", Sequence()) as post:
            win.input_row.mic.click()
            self.assertTrue(pump(lambda: win.input.text() == "saat kaç"))
        self.assertEqual(post.calls, [])
        self.assertIn("Enter", self.btext())

    def test_heard_while_busy_is_not_sent(self):
        win = self.make_voice()
        win._busy = True
        with mock.patch.object(win, "_start_llm") as start:
            win._on_heard("merhaba", False)
        start.assert_not_called()
        self.assertIn("yanıt hazırlıyorum", self.btext())
        win._busy = False

    def test_recorder_error_is_shown(self):
        win = self.make_voice()
        win.voice._recorder_factory = lambda cfg: FakeRecorder(fail=VoiceError("Mikrofon açılamadı: yok"))
        win.input_row.mic.click()
        self.assertEqual(win.voice.state, "idle")
        self.assertIn("🎙️ Mikrofon açılamadı: yok", self.btext())

    def test_wake_mode_toggle_and_privacy_light(self):
        win = self.make_voice()
        win.voice._recorder_factory = lambda cfg: FakeRecorder([])
        win.set_wake_mode(True)
        self.assertEqual((win.voice.state, win.input_row._voice, win.input_row.mic._state), ("wake",) * 3)
        self.assertTrue(win.cfg.get("voice_wake_enabled"))
        win.set_wake_mode(False)
        self.assertEqual(win.voice.state, "idle")
        self.assertFalse(win.cfg.get("voice_wake_enabled"))

    def test_wake_mode_refused_with_cloud_engine(self):
        win = self.make_voice(voice_stt="gemini")
        win.set_wake_mode(True)
        self.assertIn("Whisper", self.btext())
        self.assertFalse(win.cfg.get("voice_wake_enabled"))
        self.assertEqual(win.voice.state, "idle")

    def test_applying_settings_hides_mic_and_stops_wake(self):
        win = self.make_voice()
        win.voice._recorder_factory = lambda cfg: FakeRecorder([])
        win.set_wake_mode(True)
        win.cfg.update({"voice_enabled": False})
        win._apply_voice_settings()
        self.assertFalse(win.input_row.mic.isVisible())
        self.assertEqual(win.voice.state, "idle")
        self.assertFalse(win.voice.wake_mode)

    def test_wake_word_brings_a_hidden_window_back(self):
        win = self.make_voice(stream_response=False)
        win.hide()
        post = Sequence(ollama_resp(ollama_msg("Buradayım.")))
        with mock.patch("requests.post", post):
            win._on_heard("saat kaç", True)
            self.assertTrue(pump(lambda: bool(post.calls) and not win._busy))
        self.assertTrue(win.isVisible())


class SettingsVoiceTests(unittest.TestCase):
    def setUp(self):
        qapp()
        self.cfg = fresh_cfg()
        patches = [mock.patch("maskot.autostart.is_enabled", return_value=False),
                   mock.patch("maskot.autostart.is_supported", return_value=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        from maskot.ui.settings import SettingsDialog
        self.dlg = SettingsDialog(self.cfg)
        self.addCleanup(self.dlg.close)

    def test_voice_tab_defaults_and_saving(self):
        tabs = self.dlg.findChildren(QTabWidget)[0]
        self.assertIn("Ses", [tabs.tabText(i) for i in range(tabs.count())])
        w = self.dlg._w
        self.assertEqual((w["voice_stt"].currentData(), w["voice_tts"].currentData(), w["voice_reply"].currentData(),
                          w["voice_whisper_model"].currentData()), ("whisper", "system", "voice", "small"))
        w["voice_tts"].setCurrentIndex(1)
        w["voice_reply"].setCurrentIndex(2)
        w["voice_rate"].setValue(-2)
        w["voice_gemini_voice"].setText("Puck")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 1)
        self.assertEqual((self.cfg.get("voice_tts"), self.cfg.get("voice_reply"), self.cfg.get("voice_rate"),
                          self.cfg.get("voice_gemini_voice")), ("gemini", "always", -2, "Puck"))

    def test_wake_word_requires_offline_engine(self):
        self.dlg._w["voice_stt"].setCurrentIndex(1)                # gemini
        self.dlg._w["voice_wake_enabled"].setChecked(True)
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 0)
        self.assertIn("Whisper", self.dlg.status.text())
        self.assertFalse(self.cfg.get("voice_wake_enabled"))

    def test_wake_phrase_must_be_long_enough(self):
        self.dlg._w["voice_wake_enabled"].setChecked(True)
        self.dlg._w["voice_wake_word"].setText("ab")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 0)
        self.assertIn("en az 3", self.dlg.status.text())
        self.dlg._w["voice_wake_word"].setText("hey han")
        self.dlg._save()
        self.assertEqual(self.dlg.result(), 1)
        self.assertTrue(self.cfg.get("voice_wake_enabled"))

    def test_enabling_voice_needs_restart_flag(self):
        self.dlg._w["voice_enabled"].setChecked(False)
        self.dlg._save()
        self.assertTrue(self.dlg.restart_needed)


class OverloadAndCancelUITests(WindowCase):
    """Gemini yoğunken kullanıcı donmuş bir ekran görmemeli: durum iletisi, yedek model, iptal."""

    def make_gemini(self, **over):
        over.setdefault("gemini_fallback_models", "")
        return self.make(backend="gemini", gemini_api_key="anahtar", stream_response=False, **over)

    def test_retry_progress_is_shown_in_the_bubble(self):
        win = self.make_gemini()
        busy = lambda: FakeResp({"error": {"message": "overloaded"}}, status=503)  # noqa: E731
        post = Sequence(busy(), busy(), gemini_resp([{"text": "Sonunda geldi."}]))
        with mock.patch("requests.post", post), mock.patch.object(Agent, "_sleep", lambda self, s: None), \
                mock.patch.object(win, "show_bubble", wraps=win.show_bubble) as bubble:
            self.send("merhaba")
            self.assertTrue(pump(lambda: not win._busy))
        texts = [c.args[0] for c in bubble.call_args_list if c.args]
        self.assertTrue(any("⏳ Gemini yoğun, yeniden deniyorum (2/3)" in t for t in texts), texts)
        self.assertIn("Sonunda geldi.", self.btext())

    def test_fallback_model_switch_is_announced(self):
        win = self.make_gemini(gemini_model="ana", gemini_fallback_models="yedek")
        busy = lambda: FakeResp({"error": {"message": "overloaded"}}, status=503)  # noqa: E731
        post = Sequence(busy(), busy(), busy(), gemini_resp([{"text": "Yedekten."}]))
        with mock.patch("requests.post", post), mock.patch.object(Agent, "_sleep", lambda self, s: None), \
                mock.patch.object(win, "show_bubble", wraps=win.show_bubble) as bubble:
            self.send("merhaba")
            self.assertTrue(pump(lambda: not win._busy))
        texts = [c.args[0] for c in bubble.call_args_list if c.args]
        self.assertTrue(any("ana yanıt vermiyor, yedek modeline geçiyorum" in t for t in texts), texts)
        self.assertIn("Yedekten.", self.btext())

    def test_status_is_ignored_when_nothing_is_running(self):
        win = self.make_gemini()
        win.hide_bubble()
        win._on_llm_status("Gemini yoğun")
        self.assertFalse(win.bubble.isVisible())

    def slow_post(self, block_on):
        """İstek gövdesinde `block_on` geçiyorsa bir olay beklenene kadar bloke eder (iptal edilen eski istek gibi)."""
        gate, entered = threading.Event(), threading.Event()

        def post(url, **kw):
            if block_on in json.dumps(kw.get("json", {}), ensure_ascii=False):
                entered.set()
                gate.wait(10)
                return gemini_resp([{"text": "GEÇ GELEN YANIT"}])
            return gemini_resp([{"text": "İkinci yanıt"}])
        return gate, entered, post

    def test_stop_button_cancels_and_late_reply_is_ignored(self):
        win = self.make_gemini()
        gate, entered, post = self.slow_post("uzun sürecek soru")
        with mock.patch("requests.post", post):
            self.send("uzun sürecek soru")
            self.assertTrue(pump(entered.is_set), "istek gerçekten havada olmalı")
            self.assertTrue(win._busy)
            self.assertTrue(win.send_btn._stop)
            self.assertIn("İptal", win.send_btn.toolTip())
            win.send_btn.click()                                   # durdur
            self.assertFalse(win._busy)
            self.assertFalse(win.send_btn._stop)
            self.assertTrue(win.input.isEnabled())
            self.assertIn("vazgeçtim", self.btext())
            self.assertEqual(win.history, [], "yanıtsız kalan soru geçmişe karışmamalı")
            self.assertEqual(len(win._zombies), 1)
            gate.set()
            self.assertTrue(pump(lambda: not win._zombies), "iptal edilen işçi bitince listeden çıkmalı")
        pump(lambda: False, 0.2)
        self.assertNotIn("GEÇ GELEN", self.btext())
        self.assertEqual(win.history, [])

    def test_escape_cancels_the_request(self):
        win = self.make_gemini()
        gate, entered, post = self.slow_post("soru")
        with mock.patch("requests.post", post):
            self.send("soru")
            self.assertTrue(pump(entered.is_set))
            QTest.keyClick(win, Qt.Key_Escape)
            self.assertFalse(win._busy)
            self.assertIn("vazgeçtim", self.btext())
            gate.set()
            self.assertTrue(pump(lambda: not win._zombies))

    def test_a_new_question_works_after_cancelling(self):
        win = self.make_gemini()
        gate, entered, post = self.slow_post("ilk soru")
        with mock.patch("requests.post", post):
            self.send("ilk soru")
            self.assertTrue(pump(entered.is_set))
            win.cancel_request()
            self.send("ikinci soru")
            self.assertTrue(pump(lambda: not win._busy and "İkinci yanıt" in self.btext()))
            gate.set()
            self.assertTrue(pump(lambda: not win._zombies))
        self.assertEqual([m["content"] for m in win.history], ["ikinci soru", "İkinci yanıt"])
        self.assertNotIn("GEÇ GELEN", self.btext())

    def test_cancel_with_nothing_running_does_nothing(self):
        win = self.make_gemini()
        self.assertFalse(win.cancel_request())
        QTest.keyClick(win, Qt.Key_Escape)
        self.assertFalse(win._busy)

    def test_cancelling_a_pending_confirmation_denies_it(self):
        win = self.make(backend="ollama", stream_response=False, confirm_tools=["set_reminder"])
        call = ollama_msg(calls=[("set_reminder", {"message": "su iç", "minutes_from_now": 5})])
        post = Sequence(ollama_resp(call), ollama_resp(ollama_msg("bitti")))
        with mock.patch("requests.post", post):
            self.send("hatırlat")
            self.assertTrue(pump(lambda: win._pending_confirm))
            win.cancel_request()
            self.assertFalse(win.confirm_bar.isVisible())
            self.assertFalse(win._pending_confirm)
            self.assertTrue(pump(lambda: not win._zombies))
        self.assertEqual(run_tool("list_reminders", {})["adet"], 0)


if __name__ == "__main__":
    unittest.main()
