"""Konuşma metni temizleme ve "Hey Han" uyandırma ifadesi eşleştirme."""
import unittest

from tests import _env  # noqa: F401  (ortamı hazırlar)

from maskot.voice.tts import clean_for_speech
from maskot.voice.wake import match_wake_word


class CleanForSpeechTests(unittest.TestCase):
    def test_markdown_emoji_and_symbols_are_removed(self):
        text = "**Merhaba!** 😊 Bugün 25°C ve güneşli ☀️."
        self.assertEqual(clean_for_speech(text), "Merhaba! Bugün 25 derece ve güneşli .")

    def test_links_urls_and_code(self):
        text = "Haber: [Başlık](http://h.com/x) ve https://site.com/a?b=1\n```py\nprint(1)\n```\nbitti"
        out = clean_for_speech(text)
        self.assertIn("Başlık", out)
        self.assertIn("bağlantı", out)
        self.assertNotIn("http", out)
        self.assertNotIn("print", out)
        self.assertTrue(out.endswith("bitti."))

    def test_lists_become_sentences(self):
        out = clean_for_speech("Yapılacaklar:\n- Ekmek al\n• Süt al\n1) Faturayı öde\n2. Rapor yaz")
        self.assertEqual(out, "Yapılacaklar: Ekmek al. Süt al. Faturayı öde. Rapor yaz.")

    def test_turkish_letters_survive(self):
        self.assertEqual(clean_for_speech("Çok güzel şöyle ığüşöç İĞÜŞÖÇ"), "Çok güzel şöyle ığüşöç İĞÜŞÖÇ.")

    def test_long_text_is_cut_at_a_sentence_boundary(self):
        text = " ".join(f"Bu {i}. cümledir." for i in range(100))
        out = clean_for_speech(text, limit=120)
        self.assertLessEqual(len(out), 120)
        self.assertTrue(out.endswith("."))
        self.assertNotIn("…", out)

    def test_long_text_without_sentences_gets_ellipsis(self):
        out = clean_for_speech("a" * 500, limit=100)
        self.assertEqual(len(out), 101)
        self.assertTrue(out.endswith("…"))

    def test_empty_inputs(self):
        for value in (None, "", "   ", "😊😊", "```x```"):
            self.assertEqual(clean_for_speech(value), "", repr(value))


class WakeWordTests(unittest.TestCase):
    def test_matches_with_command(self):
        cases = {
            "Hey Han saat kaç?": "saat kaç?",
            "Hey, Han! hava nasıl": "hava nasıl",
            "hey han ekranıma bak": "ekranıma bak",
            "HEY HAN, odak başlat": "odak başlat",
            "hayhan ekranıma bak": "ekranıma bak",          # birleşik yazılış
            "Hay Han yapılacaklarım": "yapılacaklarım",     # Whisper'ın "hey"i "hay" yazması
        }
        for text, rest in cases.items():
            with self.subTest(text=text):
                self.assertEqual(match_wake_word(text, "hey han"), rest)

    def test_matches_without_command(self):
        for text in ("Hey Han", "hey han.", "Hey, Han!", "Heyhan"):
            with self.subTest(text=text):
                self.assertEqual(match_wake_word(text, "hey han"), "")

    def test_rejects_other_speech(self):
        for text in ("Merhaba han", "hey ahmet nasılsın", "", "   ", "bugün hava güzel", "saat kaç hey han",
                     "han hey"):
            with self.subTest(text=text):
                self.assertIsNone(match_wake_word(text, "hey han"))

    def test_custom_wake_phrases(self):
        self.assertEqual(match_wake_word("Tamam Robot ışığı aç", "tamam robot"), "ışığı aç")
        self.assertEqual(match_wake_word("Orbi bana yardım et", "orbi"), "bana yardım et")
        self.assertIsNone(match_wake_word("Hey Han", "tamam robot"))

    def test_empty_wake_phrase_never_matches(self):
        for wake in ("", "  ", "...", None):
            self.assertIsNone(match_wake_word("hey han", wake))


if __name__ == "__main__":
    unittest.main()
