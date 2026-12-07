"""VoiceController: dinle → tanı → seslendir durum makinesi ve "Hey Han" modu (sahte mikrofon/motorla)."""
import threading
import unittest
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import fresh_cfg, pump, qapp
from tests._voice import FakeRecorder, FakeSpeaker, chunked, noise, speech_script, tone

from maskot.voice.controller import VoiceController
from maskot.voice.errors import VoiceError


class ControllerCase(unittest.TestCase):
    def setUp(self):
        qapp()
        self.cfg = fresh_cfg(voice_silence_ms=400, voice_stt="whisper", voice_wake_word="hey han")
        patcher = mock.patch("maskot.voice.controller.POLL_MS", 3)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.scripts, self.transcripts, self.recorders, self.stt_calls = [], [], [], []
        self.gate = None
        self.speaker = FakeSpeaker()
        self.vc = VoiceController(self.cfg, recorder_factory=self._factory, transcribe=self._stt, speaker=self.speaker)
        self.states, self.heard, self.notices, self.errors, self.levels = [], [], [], [], []
        self.vc.state_changed.connect(self.states.append)
        self.vc.heard.connect(lambda t, w: self.heard.append((t, w)))
        self.vc.notice.connect(self.notices.append)
        self.vc.error.connect(self.errors.append)
        self.vc.level.connect(self.levels.append)
        self.addCleanup(self.vc.shutdown)

    def _factory(self, cfg):
        script = self.scripts.pop(0) if self.scripts else []
        rec = script if isinstance(script, FakeRecorder) else FakeRecorder(script)
        self.recorders.append(rec)
        return rec

    def _stt(self, pcm, cfg):
        self.stt_calls.append(len(pcm))
        if self.gate is not None:
            self.gate.wait(3)
        result = self.transcripts.pop(0) if self.transcripts else ""
        if isinstance(result, Exception):
            raise result
        return result

    def settle(self, timeout=5):
        self.assertTrue(pump(lambda: self.vc.state in ("idle", "wake"), timeout), f"durum: {self.vc.state}")


class ListeningTests(ControllerCase):
    def test_full_cycle(self):
        self.scripts.append(speech_script())
        self.transcripts.append("merhaba dünya")
        self.assertTrue(self.vc.start_listening())
        self.assertEqual(self.vc.state, "listening")
        self.assertTrue(pump(lambda: self.heard))
        self.settle()
        self.assertEqual(self.heard, [("merhaba dünya", False)])
        self.assertEqual(self.states, ["listening", "transcribing", "idle"])
        self.assertTrue(self.recorders[0].started and self.recorders[0].stopped)
        self.assertTrue(self.levels and max(self.levels) > 0.3, "ses seviyesi bildirilmeli")
        self.assertGreater(self.stt_calls[0], 12800)

    def test_finish_now_transcribes_what_was_said(self):
        rec = FakeRecorder(chunked(noise(400) + tone(1000)))
        self.scripts.append(rec)
        self.transcripts.append("elle bitirdim")
        self.vc.start_listening()
        self.assertTrue(pump(lambda: not rec.chunks))
        self.vc.finish_now()
        self.assertEqual(self.vc.state, "transcribing")
        self.assertTrue(pump(lambda: self.heard))
        self.assertEqual(self.heard[0][0], "elle bitirdim")

    def test_no_speech_gives_notice_and_skips_transcription(self):
        self.scripts.append(chunked(noise(7500)))
        self.vc.start_listening()
        self.settle()
        self.assertEqual(self.notices, ["Ses duyulmadı."])
        self.assertEqual((self.stt_calls, self.heard), ([], []))

    def test_too_short_recording_is_ignored(self):
        rec = FakeRecorder(chunked(tone(200)))
        self.scripts.append(rec)
        self.vc.start_listening()
        pump(lambda: not rec.chunks)
        self.vc.finish_now()
        self.settle()
        self.assertEqual(self.stt_calls, [])

    def test_empty_transcript_asks_to_repeat(self):
        self.scripts.append(speech_script())
        self.transcripts.append("   ")
        self.vc.start_listening()
        self.assertTrue(pump(lambda: self.notices))
        self.assertIn("anlayamadım", self.notices[0])
        self.assertEqual(self.heard, [])

    def test_stt_errors_are_reported_and_state_recovers(self):
        self.scripts += [speech_script(), speech_script()]
        self.transcripts += [VoiceError("Whisper kurulu değil"), RuntimeError("patladı")]
        self.vc.start_listening()
        self.assertTrue(pump(lambda: self.errors))
        self.settle()
        self.assertEqual(self.errors, ["Whisper kurulu değil"])
        self.vc.start_listening()
        self.assertTrue(pump(lambda: len(self.errors) == 2))
        self.assertTrue(self.errors[1].startswith("Beklenmeyen ses hatası"))
        self.settle()

    def test_recorder_start_failure(self):
        self.scripts.append(FakeRecorder(fail=VoiceError("Mikrofon açılamadı: x")))
        self.assertFalse(self.vc.start_listening())
        self.assertEqual(self.errors, ["Mikrofon açılamadı: x"])
        self.assertEqual(self.vc.state, "idle")

    def test_cannot_start_twice(self):
        self.scripts.append([])
        self.assertTrue(self.vc.start_listening())
        self.assertFalse(self.vc.start_listening())
        self.assertEqual(len(self.recorders), 1)

    def test_cancel_while_listening(self):
        self.scripts.append([])
        self.vc.start_listening()
        self.vc.cancel()
        self.assertEqual(self.vc.state, "idle")
        self.assertTrue(self.recorders[0].stopped)

    def test_cancel_while_transcribing_drops_the_result(self):
        self.gate = threading.Event()
        self.scripts.append(speech_script())
        self.transcripts.append("iptal edilecek")
        self.vc.start_listening()
        self.assertTrue(pump(lambda: self.vc.state == "transcribing"))
        self.vc.cancel()
        self.assertEqual(self.vc.state, "idle")
        self.gate.set()
        pump(lambda: False, 0.4)
        self.assertEqual(self.heard, [])


class WakeWordTests(ControllerCase):
    def test_requires_offline_engine(self):
        self.cfg.update({"voice_stt": "gemini"})
        ok, message = self.vc.set_wake_mode(True)
        self.assertFalse(ok)
        self.assertIn("Whisper", message)
        self.assertFalse(self.vc.wake_mode)
        self.assertEqual(self.recorders, [])

    def test_wake_with_command(self):
        self.scripts += [speech_script(), []]
        self.transcripts.append("Hey Han saat kaç?")
        self.assertTrue(self.vc.set_wake_mode(True)[0])
        self.assertEqual(self.vc.state, "wake")
        self.assertTrue(pump(lambda: self.heard))
        self.assertEqual(self.heard, [("saat kaç?", True)])
        self.assertTrue(pump(lambda: len(self.recorders) == 2 and self.vc.state == "wake"), "dinlemeye geri dönmeli")

    def test_other_speech_is_ignored(self):
        self.scripts += [speech_script(), []]
        self.transcripts.append("bugün hava çok güzel")
        self.vc.set_wake_mode(True)
        self.assertTrue(pump(lambda: len(self.recorders) == 2 and self.vc.state == "wake"))
        self.assertEqual((self.heard, self.notices, self.errors), ([], [], []))

    def test_wake_phrase_alone_then_command(self):
        self.scripts += [speech_script(), speech_script(), []]
        self.transcripts += ["Hey Han", "odak başlat"]
        self.vc.set_wake_mode(True)
        self.assertTrue(pump(lambda: self.heard))
        self.assertEqual(self.heard, [("odak başlat", False)])
        self.assertIn("🎙️ Dinliyorum…", self.notices)
        self.assertTrue(pump(lambda: len(self.recorders) == 3 and self.vc.state == "wake"))

    def test_buffer_is_trimmed_while_waiting(self):
        rec = FakeRecorder(chunked(noise(6000)))
        self.scripts.append(rec)
        self.vc.set_wake_mode(True)
        self.assertTrue(pump(lambda: not rec.chunks))
        self.assertIn(600, rec.trimmed)
        self.assertEqual(self.vc.state, "wake")

    def test_turning_it_off_closes_the_microphone(self):
        self.scripts.append([])
        self.vc.set_wake_mode(True)
        self.assertTrue(self.vc.set_wake_mode(False)[0])
        self.assertEqual(self.vc.state, "idle")
        self.assertTrue(self.recorders[0].stopped)
        self.assertFalse(self.vc.wake_mode)

    def test_manual_listening_takes_over_from_wake(self):
        self.scripts += [[], []]
        self.vc.set_wake_mode(True)
        self.assertTrue(self.vc.start_listening())
        self.assertEqual(self.vc.state, "listening")
        self.assertTrue(self.recorders[0].stopped)

    def test_speaking_pauses_wake_and_resumes_after(self):
        self.speaker.hold = True
        self.scripts += [[], []]
        self.vc.set_wake_mode(True)
        self.assertTrue(self.vc.speak("Merhaba"))
        self.assertEqual(self.vc.state, "speaking")
        self.assertTrue(self.recorders[0].stopped, "kendi sesimizi uyandırma sanmamak için mikrofon kapanır")
        self.speaker.release.set()
        self.assertTrue(pump(lambda: len(self.recorders) == 2 and self.vc.state == "wake"))

    def test_missing_library_turns_wake_mode_off(self):
        self.scripts.append(speech_script())
        self.transcripts.append(VoiceError("faster-whisper kurulu değil"))
        self.vc.set_wake_mode(True)
        self.assertTrue(pump(lambda: self.errors))
        self.assertFalse(self.vc.wake_mode, "kütüphane yoksa sonsuz döngüye girilmez")


class SpeakingTests(ControllerCase):
    def test_speaks_cleaned_text_and_returns_to_idle(self):
        self.speaker.hold = True
        self.assertTrue(self.vc.speak("**Merhaba** 😊 dünya"))
        self.assertEqual(self.vc.state, "speaking")
        self.assertTrue(pump(lambda: self.speaker.started.is_set()))
        self.assertEqual(self.speaker.spoken, ["Merhaba dünya."])
        self.speaker.release.set()
        self.assertTrue(pump(lambda: self.vc.state == "idle"))
        self.assertEqual(self.states, ["speaking", "idle"])

    def test_nothing_to_say(self):
        for text in ("", "   ", "😊", None):
            self.assertFalse(self.vc.speak(text))
        self.assertEqual(self.speaker.spoken, [])

    def test_does_not_talk_over_the_user(self):
        self.scripts.append([])
        self.vc.start_listening()
        self.assertFalse(self.vc.speak("Merhaba"))
        self.assertEqual(self.speaker.spoken, [])

    def test_stop_speaking_ignores_late_completion(self):
        self.speaker.hold = True
        self.vc.speak("Uzun bir cevap")
        self.assertTrue(pump(lambda: self.speaker.started.is_set()))
        self.vc.stop_speaking()
        self.assertEqual(self.vc.state, "idle")
        self.assertGreaterEqual(self.speaker.stops, 1)
        pump(lambda: False, 0.3)
        self.assertEqual((self.errors, self.notices), ([], []))
        self.assertEqual(self.states, ["speaking", "idle"])

    def test_new_speech_replaces_old(self):
        self.speaker.hold = True
        self.vc.speak("Birinci.")
        self.assertTrue(pump(lambda: self.speaker.started.is_set()))
        self.vc.speak("İkinci.")
        self.assertTrue(pump(lambda: len(self.speaker.spoken) == 2))
        self.assertEqual(self.speaker.spoken, ["Birinci.", "İkinci."])
        self.assertTrue(pump(lambda: self.vc.state == "idle"))

    def test_errors_and_notes_are_surfaced(self):
        self.vc._speaker = FakeSpeaker(error=VoiceError("ses motoru yok"))
        self.vc.speak("Merhaba")
        self.assertTrue(pump(lambda: self.errors))
        self.assertEqual((self.errors, self.vc.state), (["ses motoru yok"], "idle"))
        self.vc._speaker = FakeSpeaker(note="Türkçe ses bulunamadı")
        self.vc.speak("Merhaba")
        self.assertTrue(pump(lambda: self.notices))
        self.assertEqual(self.notices, ["Türkçe ses bulunamadı"])

    def test_cancel_stops_speech(self):
        self.speaker.hold = True
        self.vc.speak("Merhaba")
        self.vc.cancel()
        self.assertEqual(self.vc.state, "idle")


class IsolationWiringTests(ControllerCase):
    def test_cancelling_while_transcribing_aborts_a_loading_model(self):
        self.gate = threading.Event()
        self.scripts.append(speech_script())
        self.transcripts.append("iptal")
        self.vc.start_listening()
        self.assertTrue(pump(lambda: self.vc.state == "transcribing"))
        with mock.patch("maskot.voice.stt.abort_loading") as abort:
            self.vc.cancel()
        abort.assert_called_once()
        self.gate.set()

    def test_shutdown_closes_the_whisper_worker_only_with_the_default_engine(self):
        with mock.patch("maskot.voice.stt.shutdown") as shut:
            self.vc.shutdown()                                      # özel (sahte) tanıma işlevi: işçiye dokunulmaz
            shut.assert_not_called()
            default = VoiceController(self.cfg, recorder_factory=self._factory, speaker=self.speaker)
            default.shutdown()
            shut.assert_called_once()


class ShutdownTests(ControllerCase):
    def test_shutdown_is_safe_in_every_state_and_repeatable(self):
        self.speaker.hold = True
        self.scripts.append([])
        self.vc.start_listening()
        self.vc.shutdown()
        self.vc.speak("x")
        self.vc.shutdown()
        self.vc.shutdown()
        self.assertEqual(self.vc.state, "idle")
        self.assertFalse(self.vc.wake_mode)


if __name__ == "__main__":
    unittest.main()
