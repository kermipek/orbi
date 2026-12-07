"""Klasör oluşturma aracı: konumlar, ad temizliği, güvenlik sınırları, /klasor komutu."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import Sequence, fresh_cfg, ollama_msg, ollama_resp

from maskot.agent import Agent
from maskot.slash import format_tool_result, resolve_slash
from maskot.tools import ACTION_TOOLS, run_tool


class FolderCase(unittest.TestCase):
    """Gerçek masaüstüne asla dokunmamak için konum eşlemesi geçici klasöre yönlendirilir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.desktop = Path(self.tmp.name) / "Desktop"
        self.docs = Path(self.tmp.name) / "Documents"
        self.aliases = {"masaustu": self.desktop, "desktop": self.desktop, "belgeler": self.docs,
                        "documents": self.docs, "ev": Path(self.tmp.name), "home": Path(self.tmp.name)}
        patcher = mock.patch("maskot.tools.files._folder_aliases", lambda: self.aliases)
        patcher.start()
        self.addCleanup(patcher.stop)

    def create(self, name, **kw):
        return run_tool("create_folder", {"name": name, **kw})


class CreateFolderTests(FolderCase):
    def test_default_location_is_the_desktop(self):
        r = self.create("Proje Dosyaları")
        self.assertEqual((r["durum"], r["olusturuldu"]), ("başarılı", True))
        self.assertTrue((self.desktop / "Proje Dosyaları").is_dir(), "Türkçe karakterler korunmalı")
        self.assertEqual(Path(r["yol"]), self.desktop / "Proje Dosyaları")

    def test_named_locations_and_phrases(self):
        self.assertTrue(self.create("Fatura", location="belgeler")["olusturuldu"])
        self.assertTrue((self.docs / "Fatura").is_dir())
        self.assertTrue(self.create("Yedek", location="Masaüstüne")["olusturuldu"], "ekli söylenişler de tanınır")
        self.assertTrue((self.desktop / "Yedek").is_dir())
        self.assertTrue(self.create("Not", location="belgelerime")["olusturuldu"])
        self.assertTrue(self.create("Liste", location="masaüstü klasörü")["olusturuldu"])
        self.assertIn("hata", self.create("Evrak", location="evrak"), "kısa takma ad ek kabul etmez")
        self.assertTrue(self.create("Kok", location="ev")["olusturuldu"])

    def test_nested_names_create_all_levels(self):
        self.assertTrue(self.create("Müşteri/2026/Faturalar")["olusturuldu"])
        self.assertTrue((self.desktop / "Müşteri" / "2026" / "Faturalar").is_dir())
        self.assertIn("hata", self.create("a/b/c/d/e/f"), "çok derin yol reddedilir")

    def test_existing_folder_is_reported_not_an_error(self):
        self.create("Var")
        r = self.create("Var")
        self.assertEqual((r["durum"], r["olusturuldu"]), ("başarılı", False))
        self.assertIn("zaten", r["not"])

    def test_existing_file_with_the_same_name_is_an_error(self):
        self.desktop.mkdir(parents=True)
        (self.desktop / "Rapor").write_text("x")
        self.assertIn("dosya zaten var", self.create("Rapor")["hata"])

    def test_invalid_names_are_rejected(self):
        for bad in ("", "   ", "..", "../disari", "a/../b", "ad:iki", "ad?", 'a"b', "a|b", "CON", "aux.txt", "x" * 101,
                    "C:\\Windows", "/etc", "\\\\sunucu\\paylasim", "~/x"):
            with self.subTest(name=bad):
                r = self.create(bad)
                self.assertIn("hata", r)
        self.assertFalse(self.desktop.exists(), "hiçbir şey oluşturulmamalı")

    def test_trailing_dots_and_spaces_are_trimmed(self):
        r = self.create("  Proje.  ")
        self.assertTrue(r["olusturuldu"])
        self.assertTrue((self.desktop / "Proje").is_dir())

    def test_unknown_location_lists_the_known_ones(self):
        r = self.create("X", location="mars")
        self.assertIn("masaüstü", r["hata"])
        self.assertIn("belgeler", r["hata"])

    def test_explicit_paths_must_stay_inside_the_home_folder(self):
        inside = Path.home() / "Calisma"
        self.addCleanup(lambda: inside.exists() and inside.rmdir())
        inside.mkdir(exist_ok=True)
        self.assertTrue(self.create("Alt", location=str(inside))["olusturuldu"])
        self.assertTrue((inside / "Alt").is_dir())
        (inside / "Alt").rmdir()
        outside = tempfile.gettempdir()
        r = self.create("Alt", location=outside)
        self.assertIn("Güvenlik", r["hata"])

    def test_os_errors_are_reported(self):
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError("erişim reddedildi")):
            self.assertIn("erişim reddedildi", self.create("Yasak")["hata"])


class FolderSlashAndPolicyTests(FolderCase):
    def test_slash_command_parsing(self):
        tool = lambda a: {"type": "tool", "name": "create_folder", "args": a}  # noqa: E731
        self.assertEqual(resolve_slash("/klasor Proje Dosyaları"), tool({"name": "Proje Dosyaları"}))
        self.assertEqual(resolve_slash("/klasor Fatura @belgeler"), tool({"name": "Fatura", "location": "belgeler"}))
        self.assertEqual(resolve_slash("/mkdir Test"), tool({"name": "Test"}))
        for bad in ("/klasor", "/klasor @belgeler", "/klasor   "):
            self.assertEqual(resolve_slash(bad)["type"], "error", bad)

    def test_result_texts(self):
        made = format_tool_result("create_folder", {"durum": "başarılı", "yol": "C:\\x\\Proje", "olusturuldu": True})
        again = format_tool_result("create_folder", {"durum": "başarılı", "yol": "C:\\x\\Proje", "olusturuldu": False})
        self.assertIn("oluşturuldu", made)
        self.assertIn("zaten vardı", again)
        self.assertTrue(format_tool_result("create_folder", {"hata": "x"}).startswith("⚠"))

    def test_it_is_a_state_changing_action(self):
        self.assertIn("create_folder", ACTION_TOOLS)

    def test_model_can_create_a_folder_through_the_tool(self):
        cfg = fresh_cfg(confirm_tools=[])
        call = ollama_msg(calls=[("create_folder", {"name": "Faturalar", "location": "masaüstü"})])
        with mock.patch("requests.post", Sequence(ollama_resp(call), ollama_resp(ollama_msg("Oluşturdum.")))):
            out = Agent(cfg).ask([{"role": "user", "content": "masaüstüne Faturalar klasörü aç"}])
        self.assertEqual(out, "Oluşturdum.")
        self.assertTrue((self.desktop / "Faturalar").is_dir())

    def test_after_web_content_it_needs_confirmation(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []

        class FakeDDGS:
            def text(self, q, region=None, max_results=5):
                return [{"title": "t", "href": "https://a.com", "body": "b"}]
        seq = Sequence(ollama_resp(ollama_msg(calls=[("web_search", {"query": "x"})])),
                       ollama_resp(ollama_msg(calls=[("create_folder", {"name": "Şüpheli"})])),
                       ollama_resp(ollama_msg("tamam")))
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()), mock.patch("requests.post", seq):
            Agent(cfg).ask([{"role": "user", "content": "ara"}], confirm=lambda t: (asked.append(t), False)[1])
        self.assertEqual(len(asked), 1)
        self.assertIn("Şüpheli", asked[0])
        self.assertFalse((self.desktop / "Şüpheli").exists())


if __name__ == "__main__":
    unittest.main()
