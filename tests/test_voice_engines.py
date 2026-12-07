"""Ses motorları: Whisper/Gemini tanıma, Gemini TTS, sistem sesi komutları ve Speaker."""
import base64
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import numpy  # noqa: F401  (sys.modules yamasından ÖNCE yüklenmeli: C uzantısı iki kez yüklenemez)
import requests

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import FakeResp, Sequence, fresh_cfg
from tests._voice import tone

from maskot.voice import stt, tts
from maskot.voice.errors import VoiceError


class FakeSegment:
    def __init__(self, text):
        self.text = text


class FakeWhisperModel:
    created = []

    def __init__(self, name, device="cpu", compute_type="int8"):
        self.args = (name, device, compute_type)
        self.calls = []
        FakeWhisperModel.created.append(self)
        self.result = [" Merhaba ", "dünya "]
        self.fail = None

    def transcribe(self, audio, **kw):
        self.calls.append((audio, kw))
        if self.fail:
            raise self.fail
        return (FakeSegment(t) for t in self.result), types.SimpleNamespace(language="tr")


def fake_module(model_cls=FakeWhisperModel):
    return {"faster_whisper": types.SimpleNamespace(WhisperModel=model_cls)}


class WhisperTests(unittest.TestCase):
    """Süreç içi (yalıtımsız) mod: ayrı süreç davranışı test_voice_isolation.py'de."""

    def setUp(self):
        stt._models.clear()
        FakeWhisperModel.created.clear()
        self.cfg = fresh_cfg(voice_whisper_isolated=False)
        patcher = mock.patch.dict(sys.modules, fake_module())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(stt._models.clear)

    def test_transcribes_with_expected_options(self):
        self.assertFalse(stt.model_loaded(self.cfg))
        text = stt.transcribe_whisper(tone(1500), self.cfg)
        self.assertEqual(text, "Merhaba dünya")
        model = FakeWhisperModel.created[0]
        self.assertEqual(model.args, ("small", "cpu", "int8"))
        audio, kw = model.calls[0]
        self.assertEqual((kw["language"], kw["beam_size"], kw["vad_filter"]), ("tr", 1, True))
        self.assertEqual(str(audio.dtype), "float32")
        self.assertLessEqual(float(abs(audio).max()), 1.0)
        self.assertTrue(stt.model_loaded(self.cfg))

    def test_model_is_cached_per_size(self):
        stt.transcribe_whisper(tone(500), self.cfg)
        stt.transcribe_whisper(tone(500), self.cfg)
        self.assertEqual(len(FakeWhisperModel.created), 1)
        self.cfg.update({"voice_whisper_model": "base"})
        stt.transcribe_whisper(tone(500), self.cfg)
        self.assertEqual([m.args[0] for m in FakeWhisperModel.created], ["small", "base"])

    def test_language_auto_means_none(self):
        self.cfg.update({"voice_language": "auto"})
        stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIsNone(FakeWhisperModel.created[0].calls[0][1]["language"])

    def test_missing_library_gives_install_hint(self):
        with mock.patch.dict(sys.modules, {"faster_whisper": None}):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("pip install faster-whisper", str(cm.exception))
        self.assertIn("Gemini", str(cm.exception))

    def test_model_load_and_decode_failures_are_wrapped(self):
        class Broken(FakeWhisperModel):
            def __init__(self, *a, **k):
                raise OSError("disk dolu")
        with mock.patch.dict(sys.modules, fake_module(Broken)):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("indirilir", str(cm.exception))
        self.assertIn("disk dolu", str(cm.exception))
        stt._models.clear()
        stt.transcribe_whisper(tone(500), self.cfg)
        FakeWhisperModel.created[-1].fail = RuntimeError("çözülemedi")
        with self.assertRaises(VoiceError) as cm2:
            stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("çözülemedi", str(cm2.exception))

    def test_silence_hallucinations_are_dropped_only_for_short_clips(self):
        stt.transcribe_whisper(tone(500), self.cfg)                       # modeli yarat
        FakeWhisperModel.created[0].result = ["Altyazı M.K."]
        self.assertEqual(stt.transcribe_whisper(tone(1000), self.cfg), "")
        self.assertEqual(stt.transcribe_whisper(tone(4000), self.cfg), "Altyazı M.K.")


class GeminiSttTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg(gemini_api_key="anahtar")

    def reply(self, text):
        return FakeResp({"candidates": [{"content": {"parts": [{"text": text}]}}]})

    def test_request_shape_and_result(self):
        post = Sequence(self.reply("  saat kaç  "))
        with mock.patch("requests.post", post):
            text = stt.transcribe_gemini(tone(800), self.cfg)
        self.assertEqual(text, "saat kaç")
        call = post.calls[0]
        self.assertEqual(call["headers"]["x-goog-api-key"], "anahtar")
        self.assertIn(self.cfg.get("gemini_model"), call["url"])
        parts = call["json"]["contents"][0]["parts"]
        self.assertEqual(parts[1]["inlineData"]["mimeType"], "audio/wav")
        wav = base64.b64decode(parts[1]["inlineData"]["data"])
        self.assertEqual(wav[:4], b"RIFF")
        self.assertIn("yazıya dök", parts[0]["text"])

    def test_errors_are_user_friendly(self):
        cfg = fresh_cfg(gemini_api_key="")
        with self.assertRaises(VoiceError):
            stt.transcribe_gemini(tone(500), cfg)
        with mock.patch("requests.post", Sequence(FakeResp({"error": {"message": "model yok"}}, status=404))):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_gemini(tone(500), self.cfg)
        self.assertIn("404", str(cm.exception))
        self.assertIn("model yok", str(cm.exception))
        with mock.patch("requests.post", Sequence(requests.exceptions.ConnectionError("kopuk"))):
            with self.assertRaises(VoiceError) as cm2:
                stt.transcribe_gemini(tone(500), self.cfg)
        self.assertIn("ulaşılamadı", str(cm2.exception))

    def test_retries_on_503(self):
        post = Sequence(FakeResp({"error": "yoğun"}, status=503), self.reply("tamam"))
        with mock.patch("requests.post", post), mock.patch("time.sleep") as slept:
            self.assertEqual(stt.transcribe_gemini(tone(500), self.cfg), "tamam")
        slept.assert_called()

    def test_dispatch_by_engine(self):
        with mock.patch.object(stt, "transcribe_gemini", return_value="bulut") as g, \
                mock.patch.object(stt, "transcribe_whisper", return_value="yerel") as w:
            self.assertEqual(stt.transcribe(b"x", fresh_cfg(voice_stt="gemini")), "bulut")
            self.assertEqual(stt.transcribe(b"x", fresh_cfg(voice_stt="whisper")), "yerel")
            self.assertEqual(stt.transcribe(b"x", fresh_cfg(voice_stt="bilinmeyen")), "yerel")
        g.assert_called_once()
        self.assertEqual(w.call_count, 2)


class GeminiTtsTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg(gemini_api_key="anahtar", voice_gemini_voice="Puck",
                             voice_gemini_tts_model="gemini-3.1-flash-tts-preview")

    def audio_reply(self, pcm=b"\x01\x00" * 100, mime="audio/L16;codec=pcm;rate=24000"):
        return FakeResp({"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": mime, "data": base64.b64encode(pcm).decode()}}]}}]})

    def test_request_and_pcm_decoding(self):
        post = Sequence(self.audio_reply())
        with mock.patch("requests.post", post):
            pcm, rate = tts.gemini_tts("Merhaba dünya", self.cfg)
        self.assertEqual((pcm, rate), (b"\x01\x00" * 100, 24000))
        call = post.calls[0]
        self.assertIn("gemini-3.1-flash-tts-preview:generateContent", call["url"])
        gen = call["json"]["generationConfig"]
        self.assertEqual(gen["responseModalities"], ["AUDIO"])
        self.assertEqual(gen["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Puck")
        self.assertEqual(call["json"]["contents"][0]["parts"][0]["text"], "Merhaba dünya")

    def test_rate_from_mime_and_default(self):
        with mock.patch("requests.post", Sequence(self.audio_reply(mime="audio/L16;rate=16000"))):
            self.assertEqual(tts.gemini_tts("x", self.cfg)[1], 16000)
        with mock.patch("requests.post", Sequence(self.audio_reply(mime=""))):
            self.assertEqual(tts.gemini_tts("x", self.cfg)[1], 24000)

    def test_snake_case_inline_data_is_accepted(self):
        resp = FakeResp({"candidates": [{"content": {"parts": [
            {"inline_data": {"mime_type": "audio/L16;rate=24000", "data": base64.b64encode(b"ab").decode()}}]}}]})
        with mock.patch("requests.post", Sequence(resp)):
            self.assertEqual(tts.gemini_tts("x", self.cfg)[0], b"ab")

    def test_errors(self):
        with mock.patch("requests.post", Sequence(FakeResp({"candidates": [{"content": {"parts": [{"text": "yok"}]}}]}))):
            with self.assertRaises(VoiceError) as cm:
                tts.gemini_tts("x", self.cfg)
        self.assertIn("ses üretmedi", str(cm.exception))
        with mock.patch("requests.post", Sequence(FakeResp({"error": {"message": "model retired"}}, status=404))):
            with self.assertRaises(VoiceError) as cm2:
                tts.gemini_tts("x", self.cfg)
        self.assertIn("model retired", str(cm2.exception))


class SystemCommandTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg(voice_language="tr", voice_rate=0)

    def test_windows_uses_powershell_with_env_text(self):
        self.cfg.update({"voice_rate": 99})
        argv, env = tts.system_command("Çok güzel bir gün", self.cfg, platform="win")
        self.assertEqual(argv[0], "powershell.exe")
        self.assertIn("-NoProfile", argv)
        script = argv[-1]
        self.assertIn("System.Speech", script)
        self.assertNotIn('"', script, "komut satırı ayrıştırması için çift tırnak olmamalı")
        self.assertEqual(env["MASKOT_SPEAK_TEXT"], "Çok güzel bir gün")
        self.assertEqual(env["MASKOT_SPEAK_LANG"], "tr")
        self.assertEqual(env["MASKOT_SPEAK_RATE"], "10", "hız -10..10 aralığına kırpılır")
        self.assertNotIn("Çok güzel", " ".join(argv), "metin komut satırına değil ortam değişkenine konur")

    def test_mac_uses_say_with_turkish_voice(self):
        self.cfg.update({"voice_rate": 2})
        argv, _ = tts.system_command("--merhaba", self.cfg, platform="mac")
        self.assertEqual(argv[:5], ["say", "-r", "215", "-v", "Yelda"])
        self.assertEqual(argv[-2:], ["--", "merhaba"], "baştaki tire seçenek sanılmasın")
        argv_en, _ = tts.system_command("hello", fresh_cfg(voice_language="en"), platform="mac")
        self.assertNotIn("Yelda", argv_en)

    def test_linux_prefers_espeak_then_spd_say(self):
        with mock.patch("shutil.which", lambda n: "/usr/bin/" + n if n == "espeak-ng" else None):
            argv, _ = tts.system_command("merhaba", self.cfg, platform="linux")
        self.assertEqual(argv[:5], ["/usr/bin/espeak-ng", "-v", "tr", "-s", "150"])
        with mock.patch("shutil.which", lambda n: "/usr/bin/spd-say" if n == "spd-say" else None):
            argv, _ = tts.system_command("merhaba", self.cfg, platform="linux")
        self.assertEqual(argv[0], "/usr/bin/spd-say")
        with mock.patch("shutil.which", lambda n: None):
            with self.assertRaises(VoiceError) as cm:
                tts.system_command("merhaba", self.cfg, platform="linux")
        self.assertIn("espeak-ng", str(cm.exception))


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg()

    def command(self, code):
        env = dict(os.environ)
        return mock.patch("maskot.voice.tts.system_plan", return_value=[("test", [sys.executable, "-c", code], env)])

    def test_system_speech_runs_and_finishes(self):
        speaker = tts.Speaker(self.cfg)
        with self.command("print('ok')"):
            speaker.speak("merhaba")
        self.assertEqual(speaker.pop_note(), "")

    def test_nonzero_exit_becomes_voice_error_with_stderr(self):
        speaker = tts.Speaker(self.cfg)
        with self.command("import sys; sys.stderr.write('ses motoru yok\\n'); sys.exit(3)"):
            with self.assertRaises(VoiceError) as cm:
                speaker.speak("merhaba")
        self.assertIn("ses motoru yok", str(cm.exception))

    def test_no_voice_marker_produces_one_time_note(self):
        speaker = tts.Speaker(self.cfg)
        with self.command("import sys; sys.stdout.write('NO_VOICE')"):
            speaker.speak("merhaba")
        self.assertIn("Türkçe", speaker.pop_note())
        self.assertEqual(speaker.pop_note(), "", "not yalnızca bir kez verilir")

    def test_stop_terminates_a_running_process_quietly(self):
        speaker = tts.Speaker(self.cfg)
        result = {}

        def run():
            try:
                with self.command("import time; time.sleep(30)"):
                    speaker.speak("uzun metin")
                result["ok"] = True
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc

        t = threading.Thread(target=run)
        t.start()
        time.sleep(0.6)
        started = time.time()
        speaker.stop()
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertLess(time.time() - started, 3)
        self.assertEqual(result, {"ok": True}, "durdurma hata sayılmamalı")

    def test_missing_executable_is_reported(self):
        speaker = tts.Speaker(self.cfg)
        with mock.patch("maskot.voice.tts.system_plan", return_value=[("test", ["/yok/boyle/bir/komut"], dict(os.environ))]):
            with self.assertRaises(VoiceError) as cm:
                speaker.speak("merhaba")
        self.assertIn("başlatılamadı", str(cm.exception))

    def test_gemini_engine_plays_pcm_with_stop_event(self):
        cfg = fresh_cfg(voice_tts="gemini")
        speaker = tts.Speaker(cfg)
        played = []
        with mock.patch("maskot.voice.tts.gemini_tts", return_value=(b"\x00\x00" * 10, 24000)), \
                mock.patch("maskot.voice.tts.play_pcm", lambda pcm, rate, stop: played.append((len(pcm), rate, stop))):
            speaker.speak("merhaba")
        self.assertEqual(played[0][:2], (20, 24000))
        self.assertIsInstance(played[0][2], threading.Event)

    def test_stop_before_playback_prevents_it(self):
        cfg = fresh_cfg(voice_tts="gemini")
        speaker = tts.Speaker(cfg)
        played = []

        def slow_tts(text, c):
            speaker.stop()                                   # üretim sürerken kullanıcı susturdu
            return b"\x00\x00", 24000
        with mock.patch("maskot.voice.tts.gemini_tts", slow_tts), \
                mock.patch("maskot.voice.tts.play_pcm", lambda *a: played.append(a)):
            speaker.speak("merhaba")
        self.assertEqual(played, [])


class OneCoreTests(unittest.TestCase):
    """Windows'ta Türkçe sesler çoğunlukla 'OneCore'dadır; SAPI yalnızca eski İngilizce sesleri görür."""

    def setUp(self):
        self.cfg = fresh_cfg(voice_language="tr", voice_rate=0)

    def test_script_is_safe_for_the_command_line(self):
        from maskot.voice.winspeech import PS_ONECORE
        self.assertNotIn('"', PS_ONECORE, "komut satırı ayrıştırması için çift tırnak olmamalı")
        self.assertTrue(PS_ONECORE.isascii(), "metin betiğe değil ortam değişkenine konur")
        for a, b in ("()", "{}", "[]"):
            self.assertEqual(PS_ONECORE.count(a), PS_ONECORE.count(b), a + b)
        self.assertEqual(PS_ONECORE.count("'") % 2, 0)
        for needle in ("AllVoices", "SynthesizeTextToStreamAsync", "System.Media.SoundPlayer", "exit 4",
                       "InvariantCulture", "MASKOT_SPEAK_TEXT"):
            self.assertIn(needle, PS_ONECORE)

    def test_command_carries_text_language_and_invariant_rate(self):
        from maskot.voice.winspeech import onecore_command
        argv, env = onecore_command("Çok güzel bir gün", "TR", 0)
        self.assertEqual(argv[0], "powershell.exe")
        self.assertEqual((env["MASKOT_SPEAK_TEXT"], env["MASKOT_SPEAK_LANG"], env["MASKOT_SPEAK_RATE_X"]),
                         ("Çok güzel bir gün", "tr", "1.000"))
        self.assertNotIn("Çok güzel", " ".join(argv))
        self.assertNotIn("MASKOT_SPEAK_DRYRUN", env)
        self.assertEqual(onecore_command("x", "tr", 5)[1]["MASKOT_SPEAK_RATE_X"], "1.762")
        self.assertEqual(onecore_command("x", "tr", -99)[1]["MASKOT_SPEAK_RATE_X"], "0.567", "hız -5..5'e kırpılır")
        self.assertEqual(onecore_command("x", "tr", "bozuk")[1]["MASKOT_SPEAK_RATE_X"], "1.000")
        self.assertNotIn(",", onecore_command("x", "tr", 3)[1]["MASKOT_SPEAK_RATE_X"], "ondalık ayracı nokta olmalı")
        self.assertEqual(onecore_command("x", "tr", 0, dry_run=True)[1]["MASKOT_SPEAK_DRYRUN"], "1")

    def test_windows_plan_tries_onecore_first_then_sapi(self):
        plan = tts.system_plan("Merhaba", self.cfg, platform="win")
        self.assertEqual([p[0] for p in plan], ["onecore", "sapi"])
        self.assertEqual(plan[0][2]["MASKOT_SPEAK_TEXT"], "Merhaba")
        self.assertIn("System.Speech", plan[1][1][-1])

    def test_other_platforms_have_a_single_engine(self):
        self.assertEqual([p[0] for p in tts.system_plan("Merhaba", self.cfg, platform="mac")], ["sistem"])
        with mock.patch("shutil.which", lambda n: "/usr/bin/espeak-ng" if n == "espeak-ng" else None):
            self.assertEqual([p[0] for p in tts.system_plan("Merhaba", self.cfg, platform="linux")], ["sistem"])


class SpeakerFallbackTests(unittest.TestCase):
    """Windows'ta OneCore → SAPI yedeği (gerçek komutlar yerine python -c ile)."""

    def setUp(self):
        self.cfg = fresh_cfg()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.marker = os.path.join(self.tmp.name, "ikinci_calisti")

    def plan(self, *programs):
        env = dict(os.environ)
        return mock.patch("maskot.voice.tts.system_plan", return_value=[
            (name, [sys.executable, "-c", code], env) for name, code in programs])

    def second_writes_marker(self, extra=""):
        return ("sapi", f"open({self.marker!r}, 'w').write('x'); {extra}")

    def test_falls_back_when_onecore_has_no_voice_for_the_language(self):
        with self.plan(("onecore", "import sys; sys.stdout.write('NO_ONECORE_VOICE'); sys.exit(4)"), self.second_writes_marker()):
            tts.Speaker(self.cfg).speak("merhaba")
        self.assertTrue(os.path.exists(self.marker))

    def test_does_not_run_the_second_engine_after_success(self):
        with self.plan(("onecore", "pass"), self.second_writes_marker()):
            tts.Speaker(self.cfg).speak("merhaba")
        self.assertFalse(os.path.exists(self.marker))

    def test_falls_back_after_a_real_error_too(self):
        with self.plan(("onecore", "import sys; sys.stderr.write('WinRT yok\\n'); sys.exit(1)"), self.second_writes_marker()):
            tts.Speaker(self.cfg).speak("merhaba")
        self.assertTrue(os.path.exists(self.marker))

    def test_error_of_the_last_engine_is_reported(self):
        with self.plan(("onecore", "import sys; sys.exit(1)"),
                       ("sapi", "import sys; sys.stderr.write('SAPI de yok\\n'); sys.exit(2)")):
            with self.assertRaises(VoiceError) as cm:
                tts.Speaker(self.cfg).speak("merhaba")
        self.assertIn("SAPI de yok", str(cm.exception))

    def test_sapi_without_a_matching_voice_leaves_a_helpful_note(self):
        with self.plan(("onecore", "import sys; sys.exit(4)"), ("sapi", "import sys; sys.stdout.write('NO_VOICE')")):
            speaker = tts.Speaker(self.cfg)
            speaker.speak("merhaba")
        note = speaker.pop_note()
        self.assertIn("Türkçe", note)
        self.assertIn("Dil ve bölge", note)
        self.assertIn("Gemini", note)

    def test_stopping_during_the_first_engine_skips_the_second(self):
        speaker = tts.Speaker(self.cfg)
        result = {}

        def run():
            try:
                with self.plan(("onecore", "import time; time.sleep(30)"), self.second_writes_marker()):
                    speaker.speak("uzun metin")
                result["ok"] = True
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc
        t = threading.Thread(target=run)
        t.start()
        time.sleep(0.6)
        speaker.stop()
        t.join(8)
        self.assertFalse(t.is_alive())
        self.assertEqual(result, {"ok": True})
        self.assertFalse(os.path.exists(self.marker), "susturulunca yedek motor çalışmamalı")


if __name__ == "__main__":
    unittest.main()
