"""Kendi slash komutların: doğrulama, şablon doldurma, yardım metni, ayar satırı ayrıştırma."""
import unittest

from tests import _env  # noqa: F401  (ortamı hazırlar)

from maskot.slash import (custom_to_lines, help_text, normalize_custom_commands, parse_custom_lines,
                          render_custom_prompt, resolve_slash, SLASH_HELP)

CUSTOM = {
    "/standup": "Dünkü notlarımdan günlük özet hazırla",
    "/mail": "Şu konuda kısa bir e-posta yaz: {girdi}",
    "/kod": "Şu kodu incele: {pano}",
}


class NormalizeTests(unittest.TestCase):
    def test_valid_entries(self):
        entries, warns = normalize_custom_commands(CUSTOM)
        self.assertEqual(set(entries), {"standup", "mail", "kod"})
        self.assertEqual(entries["mail"]["name"], "/mail")
        self.assertEqual(warns, [])

    def test_turkish_letters_are_folded_for_lookup(self):
        entries, _ = normalize_custom_commands({"/Özetle": "kısalt"})
        self.assertIn("ozetle", entries)
        self.assertEqual(resolve_slash("/ÖZETLE", {"/Özetle": "kısalt"})["type"], "llm")
        self.assertEqual(resolve_slash("/ozetle", {"/Özetle": "kısalt"})["type"], "llm")

    def test_invalid_definitions_are_skipped_with_warnings(self):
        entries, warns = normalize_custom_commands({
            "/ozet": "yerleşikle çakışır", "/iki kelime": "x", "/": "x", "/bos": "  ",
            "/uzun": "a" * 2001, "/ok": "tamam", "/odak": "çakışır", "/x": True})
        self.assertEqual(set(entries), {"ok"})
        self.assertEqual(len(warns), 7)
        self.assertTrue(any("çakış" in w for w in warns))

    def test_non_dict_is_ignored(self):
        for raw in (None, [], "x", 5):
            self.assertEqual(normalize_custom_commands(raw), ({}, []))


class ResolveTests(unittest.TestCase):
    def test_plain_command(self):
        self.assertEqual(resolve_slash("/standup", CUSTOM), {"type": "llm", "prompt": CUSTOM["/standup"]})

    def test_extra_text_is_appended(self):
        r = resolve_slash("/standup bugün toplantı var", CUSTOM)
        self.assertTrue(r["prompt"].startswith(CUSTOM["/standup"]))
        self.assertIn("Ek bilgi: bugün toplantı var", r["prompt"])

    def test_input_placeholder(self):
        self.assertEqual(resolve_slash("/mail zam talebi", CUSTOM)["prompt"],
                         "Şu konuda kısa bir e-posta yaz: zam talebi")
        r = resolve_slash("/mail", CUSTOM)
        self.assertEqual(r["type"], "error")
        self.assertIn("/mail", r["message"])

    def test_clipboard_placeholder_tells_model_to_read_clipboard(self):
        prompt = resolve_slash("/kod", CUSTOM)["prompt"]
        self.assertIn("read_clipboard", prompt)
        self.assertIn("Şu kodu incele: panodaki metin", prompt)

    def test_builtin_commands_take_precedence_and_unknown_still_errors(self):
        self.assertEqual(resolve_slash("/ozet merhaba", {"/ozet": "başka bir şey"})["type"], "llm")
        self.assertIn("merhaba", resolve_slash("/ozet merhaba", {"/ozet": "başka bir şey"})["prompt"])
        self.assertEqual(resolve_slash("/yok", CUSTOM)["type"], "error")
        self.assertEqual(resolve_slash("/yok")["type"], "error")

    def test_render_prompt_directly(self):
        self.assertIsNone(render_custom_prompt("x {girdi}", ""))
        self.assertEqual(render_custom_prompt("x {girdi}", "y"), "x y")
        self.assertEqual(render_custom_prompt("sade", ""), "sade")


class HelpAndLinesTests(unittest.TestCase):
    def test_help_without_custom_is_unchanged(self):
        self.assertEqual(help_text(None), SLASH_HELP)
        self.assertEqual(help_text({}), SLASH_HELP)

    def test_help_lists_custom_and_warnings(self):
        text = help_text({**CUSTOM, "/ozet": "x"})
        self.assertIn("Kendi komutların:", text)
        self.assertIn("/standup", text)
        self.assertIn("⚠", text)
        self.assertTrue(text.rstrip().endswith("önüne bir boşluk koy."), "ipucu satırı en sonda kalmalı")

    def test_parse_lines(self):
        text = "# yorum\n\n/standup = Günlük özet\n/mail = Şu konuda yaz: {girdi}  \n"
        result, errors = parse_custom_lines(text)
        self.assertEqual(result, {"/standup": "Günlük özet", "/mail": "Şu konuda yaz: {girdi}"})
        self.assertEqual(errors, [])

    def test_parse_lines_reports_line_numbers(self):
        _, errors = parse_custom_lines("/a = x\nbozuk satır\n/ozet = y\n/a = z\n")
        self.assertEqual(len(errors), 3)
        self.assertTrue(errors[0].startswith("Satır 2"))
        self.assertTrue(errors[1].startswith("Satır 3"))
        self.assertTrue(errors[2].startswith("Satır 4"))

    def test_roundtrip(self):
        lines = custom_to_lines(CUSTOM)
        again, errors = parse_custom_lines(lines)
        self.assertEqual((again, errors), (CUSTOM, []))
        self.assertEqual(custom_to_lines(None), "")


if __name__ == "__main__":
    unittest.main()
