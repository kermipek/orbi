"""Günlük dosyası, hata kancaları, gizlilik (günlüğe içerik yazılmaması) ve otomatik başlatma."""
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import Sequence, fresh_cfg, ollama_msg, ollama_resp

from maskot import autostart, logs
from maskot.agent import Agent


def _managed_handlers():
    return [h for h in logging.getLogger().handlers if getattr(h, logs._TAG, False)]


class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.root = logging.getLogger()
        self._level = self.root.level
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "maskot.log"
        self.addCleanup(self._restore)

    def _restore(self):
        for h in _managed_handlers():
            self.root.removeHandler(h)
            h.close()
        self.root.setLevel(self._level)
        self.tmp.cleanup()

    def flush(self):
        for h in _managed_handlers():
            h.flush()

    def test_writes_to_file_and_is_idempotent(self):
        self.assertEqual(logs.setup_logging("INFO", True, self.path, console=False), self.path)
        logs.setup_logging("INFO", True, self.path, console=False)             # ikinci çağrı yinelenen işleyici eklemez
        self.assertEqual(len(_managed_handlers()), 1)
        logging.getLogger("ai_maskot").info("merhaba günlük")
        self.flush()
        self.assertEqual(self.path.read_text(encoding="utf-8").count("merhaba günlük"), 1)

    def test_level_and_disabled_file(self):
        logs.setup_logging("WARNING", True, self.path, console=False)
        logging.getLogger("ai_maskot").info("gizli bilgi satırı")
        logging.getLogger("ai_maskot").warning("uyarı satırı")
        self.flush()
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("bilgi satırı", text)
        self.assertIn("uyarı satırı", text)
        self.assertIsNone(logs.setup_logging("INFO", False, self.path, console=False))
        self.assertEqual(logs._level("saçma"), logging.INFO)

    def test_unwritable_path_does_not_crash(self):
        bad = Path(self.tmp.name) / "dosya.txt" / "alt" / "maskot.log"
        (Path(self.tmp.name) / "dosya.txt").write_text("x")
        self.assertIsNone(logs.setup_logging("INFO", True, bad, console=False))

    def test_rotation_limits_size(self):
        logs.setup_logging("INFO", True, self.path, console=False)
        with mock.patch.object(_managed_handlers()[0], "maxBytes", 2000):
            for i in range(200):
                logging.getLogger("ai_maskot").info("satır %03d %s", i, "x" * 40)
        self.flush()
        self.assertTrue(self.path.with_name("maskot.log.1").exists())
        self.assertLess(self.path.stat().st_size, 4000)

    def test_last_problems_filters_and_trims(self):
        self.path.write_text(
            "2026-10-27 10:00:01,123 INFO ai_maskot: normal\n"
            "2026-10-27 10:00:02,456 WARNING ai_maskot: Gemini 503 döndü\n"
            "Traceback (most recent call last):\n"
            "2026-10-27 10:00:03,789 ERROR ai_maskot: Araç hatası: web_search\n"
            "2026-10-27 10:00:04,000 INFO ai_maskot: yine normal\n", encoding="utf-8")
        text = logs.last_problems(self.path, 5)
        self.assertEqual(text.splitlines(), ["10:00:02 WARNING Gemini 503 döndü", "10:00:03 ERROR Araç hatası: web_search"])
        self.assertEqual(logs.last_problems(self.path, 1), "10:00:03 ERROR Araç hatası: web_search")
        self.assertEqual(logs.last_problems(Path(self.tmp.name) / "yok.log"), "")

    def test_banner_mentions_versions(self):
        text = logs.banner()
        self.assertIn("AI Maskot", text)
        self.assertIn("Python", text)


class ExceptHookTests(unittest.TestCase):
    def setUp(self):
        self._hook, self._thook = sys.excepthook, getattr(__import__("threading"), "excepthook", None)
        self.addCleanup(self._restore)

    def _restore(self):
        import threading
        sys.excepthook = self._hook
        if self._thook is not None:
            threading.excepthook = self._thook

    def test_uncaught_exception_is_logged_not_raised(self):
        logs.install_excepthooks()
        with self.assertLogs("ai_maskot", level="CRITICAL") as cm:
            try:
                raise ValueError("deneme hatası")
            except ValueError:
                sys.excepthook(*sys.exc_info())
        self.assertIn("Yakalanmamış hata", cm.output[0])
        self.assertIn("ValueError: deneme hatası", cm.output[0])

    def test_thread_exception_is_logged(self):
        import threading
        logs.install_excepthooks()
        with self.assertLogs("ai_maskot", level="CRITICAL") as cm:
            t = threading.Thread(target=lambda: 1 / 0, name="deneme-iş-parçacığı")
            t.start()
            t.join()
        self.assertIn("deneme-iş-parçacığı", cm.output[0])

    def test_faulthandler_writes_to_given_file(self):
        import faulthandler
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "crash.log"
            try:
                self.assertTrue(logs.enable_faulthandler(path))
                self.assertTrue(faulthandler.is_enabled())
                self.assertTrue(path.exists())
            finally:
                faulthandler.disable()
                logs._crash_file.close()


class PrivacyTests(unittest.TestCase):
    """Araç argümanları ve sonuçları (pano, hafıza, web...) normal günlüğe yazılmamalı."""
    SECRET = "gizli-içerik-12345"

    def run_agent(self, level):
        cfg = fresh_cfg(confirm_tools=[])
        seq = Sequence(ollama_resp(ollama_msg(calls=[("remember_fact", {"fact": f"Kod adım {self.SECRET}"})])),
                       ollama_resp(ollama_msg("tamam")))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "maskot.log"
            logs.setup_logging(level, True, path, console=False)
            try:
                with mock.patch("requests.post", seq):
                    Agent(cfg).ask([{"role": "user", "content": "kaydet"}])
                for h in _managed_handlers():
                    h.flush()
                return path.read_text(encoding="utf-8")
            finally:
                for h in _managed_handlers():
                    logging.getLogger().removeHandler(h)
                    h.close()

    def test_info_log_has_no_tool_content_but_shows_activity(self):
        text = self.run_agent("INFO")
        self.assertNotIn(self.SECRET, text)
        self.assertIn("Araç çağrısı: remember_fact (alanlar: fact)", text)
        self.assertIn("Araç sonucu: remember_fact → başarılı", text)

    def test_debug_level_includes_details(self):
        self.assertIn(self.SECRET, self.run_agent("DEBUG"))


class FakeRegistry:
    """winreg yerine geçen sahte kayıt defteri."""
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}
        self.fail = False

    def OpenKey(self, root, sub, reserved=0, access=0):  # noqa: N802
        if self.fail:
            raise PermissionError("erişim reddedildi")
        return self.values

    def QueryValueEx(self, key, name):  # noqa: N802
        if name not in key:
            raise FileNotFoundError(name)
        return key[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802
        key[name] = value

    def DeleteValue(self, key, name):  # noqa: N802
        if name not in key:
            raise FileNotFoundError(name)
        del key[name]

    def CloseKey(self, key):  # noqa: N802
        pass


class AutostartWindowsTests(unittest.TestCase):
    def setUp(self):
        self.reg = FakeRegistry()
        self.tmp = tempfile.TemporaryDirectory()
        (Path(self.tmp.name) / "python.exe").write_text("")
        (Path(self.tmp.name) / "pythonw.exe").write_text("")
        for p in (mock.patch.object(autostart, "IS_WIN", True), mock.patch.object(autostart, "IS_MAC", False),
                  mock.patch.object(autostart, "_winreg", lambda: self.reg),
                  mock.patch.object(sys, "executable", str(Path(self.tmp.name) / "python.exe"))):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_enable_writes_run_key_with_pythonw_and_launcher(self):
        self.assertFalse(autostart.is_enabled())
        ok, _ = autostart.set_enabled(True)
        self.assertTrue(ok)
        cmd = self.reg.values[autostart.APP_NAME]
        self.assertIn("pythonw.exe", cmd)
        self.assertTrue(cmd.endswith('ai_maskot.py"'))
        self.assertTrue(cmd.startswith('"'))
        self.assertTrue(autostart.is_enabled())

    def test_disable_removes_value_and_is_idempotent(self):
        autostart.set_enabled(True)
        self.assertTrue(autostart.set_enabled(False)[0])
        self.assertFalse(autostart.is_enabled())
        self.assertTrue(autostart.set_enabled(False)[0], "olmayan değeri silmek hata vermemeli")

    def test_registry_errors_are_reported(self):
        self.reg.fail = True
        ok, msg = autostart.set_enabled(True)
        self.assertFalse(ok)
        self.assertIn("ayarlanamadı", msg)
        self.assertFalse(autostart.is_enabled(), "erişilemeyen kayıt 'kapalı' sayılır")

    def test_supported_flag(self):
        self.assertTrue(autostart.is_supported())
        with mock.patch.object(autostart, "_winreg", lambda: None):
            self.assertFalse(autostart.is_supported())
            self.assertFalse(autostart.set_enabled(True)[0])


class AutostartLinuxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for p in (mock.patch.object(autostart, "IS_WIN", False), mock.patch.object(autostart, "IS_MAC", False),
                  mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_desktop_file_roundtrip(self):
        self.assertFalse(autostart.is_enabled())
        self.assertTrue(autostart.set_enabled(True)[0])
        text = autostart.desktop_file().read_text(encoding="utf-8")
        self.assertIn("[Desktop Entry]", text)
        self.assertIn("ai_maskot.py", text)
        self.assertTrue(autostart.is_enabled())
        self.assertTrue(autostart.set_enabled(False)[0])
        self.assertFalse(autostart.desktop_file().exists())
        self.assertTrue(autostart.set_enabled(False)[0])

    def test_mac_is_reported_unsupported(self):
        with mock.patch.object(autostart, "IS_MAC", True):
            self.assertFalse(autostart.is_supported())
            ok, msg = autostart.set_enabled(True)
        self.assertFalse(ok)
        self.assertIn("macOS", msg)


if __name__ == "__main__":
    unittest.main()
