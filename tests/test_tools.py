"""Araçların birim testleri (ağ ve gerçek ekran gerektirmez)."""
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import FakeResp, fresh_cfg, qapp, reset_state

from maskot.config import Config, _is_true
from maskot.slash import resolve_slash
from maskot.tools import run_tool

IS_WIN = sys.platform.startswith("win")


class MemoryTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_remember_dedupe_forget(self):
        self.assertEqual(run_tool("remember_fact", {"fact": "Adım Kerim"})["durum"], "başarılı")
        again = run_tool("remember_fact", {"fact": "adım kerim"})
        self.assertIn("zaten", again.get("not", ""))
        self.assertEqual(run_tool("list_memories", {})["adet"], 1)
        self.assertEqual(run_tool("forget_fact", {"query": "kerim"})["silinen_sayisi"], 1)
        self.assertIn("hata", run_tool("forget_fact", {"query": "kerim"}))

    def test_sensitive_data_is_refused(self):
        for text in ("kart numaram 4111 1111 1111 1111", "wifi şifresi abc123", "TC 12345678901", "IBAN TR00"):
            with self.subTest(text=text):
                self.assertIn("hata", run_tool("remember_fact", {"fact": text}))
        self.assertEqual(run_tool("list_memories", {})["adet"], 0)

    def test_forget_all(self):
        run_tool("remember_fact", {"fact": "bir"})
        run_tool("remember_fact", {"fact": "iki"})
        self.assertEqual(run_tool("forget_fact", {"query": "hepsi"})["silinen_sayisi"], 2)


class ReminderTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_relative_reminder_fires_once(self):
        from maskot.tools.reminders import pop_due_reminders
        r = run_tool("set_reminder", {"message": "su iç", "minutes_from_now": 5})
        self.assertEqual(r["durum"], "başarılı")
        self.assertEqual(pop_due_reminders(datetime.now()), [])
        due = pop_due_reminders(datetime.now() + timedelta(minutes=6))
        self.assertEqual([m for m, _ in due], ["su iç"])
        self.assertEqual(pop_due_reminders(datetime.now() + timedelta(minutes=7)), [])

    def test_daily_reminder_repeats(self):
        from maskot.tools.reminders import pop_due_reminders
        run_tool("set_reminder", {"message": "toplantı", "time_of_day": "07:05", "repeat": "daily"})
        far = datetime.now() + timedelta(days=2)
        self.assertEqual(len(pop_due_reminders(far)), 1)
        self.assertEqual(run_tool("list_reminders", {})["adet"], 1)     # silinmedi, ertesi güne taşındı

    def test_invalid_inputs(self):
        self.assertIn("hata", run_tool("set_reminder", {"message": "x", "time_of_day": "25:99"}))
        self.assertIn("hata", run_tool("set_reminder", {"message": "x"}))
        self.assertIn("hata", run_tool("set_reminder", {"message": "", "minutes_from_now": 1}))
        self.assertIn("hata", run_tool("set_reminder",
                                       {"message": "x", "time_of_day": "10:00", "date": "2020-01-01"}))

    def test_cancel(self):
        run_tool("set_reminder", {"message": "toplantıya gir", "minutes_from_now": 30})
        rid = run_tool("set_reminder", {"message": "su iç", "minutes_from_now": 60})["id"]
        self.assertEqual(run_tool("cancel_reminder", {"query": str(rid)})["iptal_edilen"], 1)
        self.assertEqual(run_tool("cancel_reminder", {"query": "toplantı"})["iptal_edilen"], 1)
        self.assertIn("hata", run_tool("cancel_reminder", {"query": "yok"}))


class _Page(BaseHTTPRequestHandler):
    BODY = ("<html><head><title>Deneme Sayfası</title><meta charset='windows-1254'><style>x{}</style></head>"
            "<body><nav>MENÜ GİZLE</nav><h1>Merhaba Dünya</h1><script>alert(1)</script>"
            "<p>İstanbul'da hava güneşli.</p><footer>ALT BİLGİ</footer></body></html>").encode("cp1254")

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(self.BODY)

    def log_message(self, *args):
        pass


class WebTests(unittest.TestCase):
    def test_search_formats_results(self):
        class FakeDDGS:
            def text(self, q, region=None, max_results=5):
                return [{"title": "Başlık " + q, "href": "https://ornek.com/a", "body": "Özet " * 100}]

            def news(self, q, region=None, max_results=5):
                return [{"title": "Haber", "url": "https://haber.com/x", "body": "gövde",
                         "source": "Haber", "date": "2026-10-25"}]

        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            web = run_tool("web_search", {"query": "dolar"})
            news = run_tool("web_search", {"query": "dolar", "kind": "news"})
            empty = run_tool("web_search", {"query": "  "})
        self.assertEqual(web["sonuclar"][0]["url"], "https://ornek.com/a")
        self.assertLessEqual(len(web["sonuclar"][0]["ozet"]), 301)
        self.assertIn("uyari", web)
        self.assertEqual(news["sonuclar"][0]["kaynak"], "Haber")
        self.assertIn("hata", empty)

    def test_search_failure_is_reported_not_raised(self):
        class Boom:
            def text(self, *a, **k):
                raise RuntimeError("ratelimit")
        with mock.patch("maskot.tools.web._ddgs_client", lambda: Boom()):
            self.assertIn("hata", run_tool("web_search", {"query": "x"}))

    def test_private_addresses_are_blocked(self):
        for url in ("http://127.0.0.1:8000/", "http://169.254.169.254/latest/meta-data",
                    "http://localhost/", "file:///etc/passwd", "http://192.168.1.1/"):
            with self.subTest(url=url):
                r = run_tool("read_webpage", {"url": url})
                self.assertIn("hata", r)

    def test_read_webpage_extracts_text_and_decodes_turkish(self):
        srv = socketserver.TCPServer(("127.0.0.1", 0), _Page)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with mock.patch("maskot.tools.web._is_public_url", lambda u: (True, "")):
                r = run_tool("read_webpage", {"url": f"http://127.0.0.1:{srv.server_address[1]}/"})
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(r["durum"], "başarılı")
        self.assertEqual(r["baslik"], "Deneme Sayfası")
        self.assertIn("İstanbul'da hava güneşli.", r["icerik"])
        for noise in ("alert(1)", "MENÜ GİZLE", "ALT BİLGİ"):
            self.assertNotIn(noise, r["icerik"])


class VisionTests(unittest.TestCase):
    class _Shot:
        width, height = 3000, 1800
        bgra = bytes([30, 90, 200, 255]) * (3000 * 1800)

    class _Sct:
        monitors = [{}, {"left": 0, "top": 0, "width": 3000, "height": 1800}]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def grab(self, mon):
            return VisionTests._Shot()

    def setUp(self):
        qapp()
        self._mss = mock.patch.dict(sys.modules, {"mss": types.SimpleNamespace(mss=lambda: self._Sct())})
        self._mss.start()
        self.addCleanup(self._mss.stop)

    def test_capture_scales_and_encodes_jpeg(self):
        from maskot.tools.vision import _capture_screen_jpeg
        jpeg, size = _capture_screen_jpeg()
        self.assertEqual(jpeg[:3], b"\xff\xd8\xff")
        self.assertEqual(max(size), 1600)

    def test_gemini_request_contains_image(self):
        fresh_cfg(backend="gemini", gemini_api_key="x")
        body = {}

        def post(url, headers=None, json=None, **kw):
            body.update(json)
            return FakeResp({"candidates": [{"content": {"parts": [{"text": "Mavi pencere."}]}}]})
        with mock.patch("requests.post", post):
            r = run_tool("look_at_screen", {"question": "ne var"})
        self.assertEqual(r["ekran_analizi"], "Mavi pencere.")
        self.assertIn("inlineData", json.dumps(body))
        self.assertIn("uyari", r)

    def test_ollama_uses_vision_model_and_reports_missing_model(self):
        fresh_cfg(backend="ollama")
        seen = {}

        def ok(url, json=None, **kw):
            seen.update(json)
            return FakeResp({"message": {"content": "Terminal açık."}})
        with mock.patch("requests.post", ok):
            r = run_tool("look_at_screen", {})
        self.assertEqual(r["ekran_analizi"], "Terminal açık.")
        self.assertEqual(seen["model"], "gemma3:4b")
        self.assertEqual(len(seen["messages"][0]["images"]), 1)
        with mock.patch("requests.post", lambda *a, **k: FakeResp({"error": "yok"}, status=404)):
            miss = run_tool("look_at_screen", {})
        self.assertIn("ollama pull", miss["hata"])


class FilesAndAppsTests(unittest.TestCase):
    def test_open_path_blocks_executables(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "x.exe"
            exe.write_text("x")
            self.assertIn("hata", run_tool("open_path", {"path": str(exe)}))
        self.assertIn("hata", run_tool("open_path", {"path": "/yok/boyle/bir/yol"}))

    def test_search_files_finds_by_name_and_extension(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "aylik_rapor.pdf").write_text("x")
            (Path(d) / "notlar.txt").write_text("x")
            r = run_tool("search_files", {"query": "rapor", "folder": d})
            by_ext = run_tool("search_files", {"extension": "txt", "folder": d})
        self.assertIn("aylik_rapor.pdf", json.dumps(r, ensure_ascii=False))
        self.assertIn("notlar.txt", json.dumps(by_ext, ensure_ascii=False))
        self.assertIn("hata", run_tool("search_files", {}))

    def test_protected_processes_cannot_be_closed(self):
        for name in ("explorer", "dosya gezgini", "python", "tarayıcı", "terminal"):
            with self.subTest(name=name):
                self.assertIn("hata", run_tool("close_application", {"name": name}))

    def test_unknown_app_reports_error(self):
        self.assertIn("hata", run_tool("open_application", {"name": "olmayanprogram123"}))

    @unittest.skipIf(IS_WIN, "Linux/macOS: 'sleep' süreciyle denenir")
    def test_close_application_terminates_process(self):
        proc = subprocess.Popen(["sleep", "300"])
        time.sleep(0.4)
        try:
            r = run_tool("close_application", {"name": "sleep"})
            self.assertEqual(r["durum"], "kapatıldı")
            self.assertTrue(_wait(lambda: proc.poll() is not None))
        finally:
            proc.kill()


def _wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class SlashTests(unittest.TestCase):
    def test_commands(self):
        r = resolve_slash("/ses 40")
        self.assertEqual((r["type"], r["name"]), ("tool", "control_volume"))
        self.assertEqual(r["args"].get("level"), 40)
        self.assertEqual(resolve_slash("/ses sustur")["name"], "control_volume")
        self.assertEqual(resolve_slash("/kilitle")["name"], "lock_screen")
        self.assertEqual(resolve_slash("/medya sonraki")["args"]["action"], "next")
        self.assertEqual(resolve_slash("/yeni")["type"], "local")
        self.assertEqual(resolve_slash("/")["name"], "yardim")

    def test_llm_prompts(self):
        r = resolve_slash("/ozet bu bir deneme metnidir")
        self.assertEqual(r["type"], "llm")
        self.assertIn("deneme metnidir", r["prompt"])
        for cmd in ("/cevir ingilizce merhaba dünya", "/duzelt yanlis yazilmis", "/acikla hata", "/bak", "/ozet"):
            with self.subTest(cmd=cmd):
                self.assertEqual(resolve_slash(cmd)["type"], "llm")

    def test_errors(self):
        self.assertEqual(resolve_slash("/bilinmeyenkomut")["type"], "error")
        self.assertEqual(resolve_slash("/ses abc")["type"], "error")
        self.assertEqual(resolve_slash("/ses")["args"], {"action": "get"})     # argümansız: mevcut seviyeyi oku


class ConfigTests(unittest.TestCase):
    def test_defaults_persist_and_reload(self):
        cfg = fresh_cfg()
        self.assertEqual(cfg.get("backend"), "ollama")
        cfg.update({"mascot_name": "Han", "alert_ram_percent": 77})
        again = Config()
        self.assertEqual(again.get("mascot_name"), "Han")
        self.assertEqual(again.get("alert_ram_percent"), 77)

    def test_env_overrides_and_url_normalisation(self):
        reset_state()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "abc", "OLLAMA_HOST": "127.0.0.1:11434"}):
            cfg = Config()
        self.assertEqual(cfg.get("gemini_api_key"), "abc")
        self.assertEqual(cfg.ollama_base(), "http://127.0.0.1:11434")

    def test_is_true(self):
        for v in (True, "true", "1", "evet", 1):
            self.assertTrue(_is_true(v), v)
        for v in (False, "false", "0", "no", "off", "", "hayır"):
            self.assertFalse(_is_true(v), v)


if __name__ == "__main__":
    unittest.main()


class MssCompatTests(unittest.TestCase):
    def test_new_api_is_preferred_and_old_one_is_the_fallback(self):
        from maskot.util import new_mss
        new_only = types.SimpleNamespace(MSS=lambda: "yeni", mss=lambda: "eski")
        old_only = types.SimpleNamespace(mss=lambda: "eski")
        with mock.patch.dict(sys.modules, {"mss": new_only}):
            self.assertEqual(new_mss(), "yeni")
        with mock.patch.dict(sys.modules, {"mss": old_only}):
            self.assertEqual(new_mss(), "eski")
        with mock.patch.dict(sys.modules, {"mss": None}):
            with self.assertRaises(ImportError):
                new_mss()
