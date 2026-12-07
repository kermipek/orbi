"""Whisper'ın ayrı süreçte çalışması: çökme, zaman aşımı, kapanış ve iptal senaryoları (sahte modelle)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import fresh_cfg
from tests._voice import tone

from maskot.voice import stt
from maskot.voice.errors import VoiceError


class IsolationCase(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg()                                           # voice_whisper_isolated varsayılan: True
        env = mock.patch.dict(os.environ, {"MASKOT_WHISPER_FACTORY": "tests._fake_whisper:make_model",
                                           "FAKE_WHISPER_LOAD": "", "FAKE_WHISPER_MODE": "echo"})
        env.start()
        self.addCleanup(env.stop)
        stt.shutdown()
        stt._drop_server()
        self.addCleanup(stt._drop_server)
        self.addCleanup(stt.shutdown)

    def pid(self):
        return stt._server.proc.pid


class BasicTests(IsolationCase):
    def test_transcribes_in_a_separate_process_and_reuses_it(self):
        self.assertFalse(stt.model_loaded(self.cfg))
        text = stt.transcribe_whisper(tone(1000), self.cfg)
        self.assertIn("duydum 16000 örnek", text)
        self.assertIn("model=small", text)
        self.assertIn("dil=tr", text)
        self.assertIn("vad=True", text)
        pid = self.pid()
        self.assertNotEqual(pid, os.getpid())
        self.assertTrue(stt.model_loaded(self.cfg))
        stt.transcribe_whisper(tone(500), self.cfg)
        self.assertEqual(self.pid(), pid, "model her seferinde yeniden yüklenmemeli")

    def test_worker_does_not_load_qt_or_the_app_dependencies(self):
        """Yalıtımın amacı: Qt DLL'leri işçi süreçte hiç yüklenmemeli (ctranslate2/onnxruntime ile çakışmasın)."""
        text = stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("qt=False", text)
        self.assertIn("psutil=False", text)

    def test_changed_settings_restart_the_worker(self):
        stt.transcribe_whisper(tone(500), self.cfg)
        first = self.pid()
        self.cfg.update({"voice_whisper_model": "base"})
        self.assertIn("model=base", stt.transcribe_whisper(tone(500), self.cfg))
        self.assertNotEqual(self.pid(), first)
        self.cfg.update({"voice_language": "auto"})
        self.assertIn("dil=None", stt.transcribe_whisper(tone(500), self.cfg))

    def test_noisy_library_output_does_not_break_the_protocol(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_MODE": "noisy"}):
            self.assertTrue(stt.transcribe_whisper(tone(500), self.cfg).startswith("duydum"))

    def test_hallucination_filter_applies_only_to_short_clips(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_MODE": "hallu"}):
            self.assertEqual(stt.transcribe_whisper(tone(1000), self.cfg), "")
            self.assertEqual(stt.transcribe_whisper(tone(4000), self.cfg), "Altyazı M.K.")

    def test_worker_log_is_created(self):
        stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("--- ", stt.WORKER_LOG.read_text(encoding="utf-8"))

    def test_isolation_can_be_turned_off(self):
        cfg = fresh_cfg(voice_whisper_isolated=False)
        with mock.patch.object(stt, "_transcribe_inprocess", return_value="yerel"), \
                mock.patch.object(stt, "_transcribe_isolated", side_effect=AssertionError("ayrı süreç kullanılmamalı")):
            self.assertEqual(stt.transcribe_whisper(tone(500), cfg), "yerel")
        self.assertFalse(stt._isolated(cfg))
        self.assertTrue(stt._isolated(fresh_cfg()))


class FailureTests(IsolationCase):
    def test_native_crash_is_contained_and_next_call_recovers(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_MODE": "crash"}):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        message = str(cm.exception)
        self.assertIn("beklenmedik şekilde kapandı", message)
        self.assertIn("çıkış kodu 139", message)
        self.assertIn("Maskot çalışmaya devam ediyor", message)
        self.assertIn("Gemini", message, "kullanıcıya çıkış yolu söylenmeli")
        self.assertIsNone(stt._server)
        self.assertIn("duydum", stt.transcribe_whisper(tone(500), self.cfg), "sonraki kullanımda yeniden başlamalı")

    def test_load_failure_is_reported_without_leaving_a_worker(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_LOAD": "fail"}):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("Model yüklenemedi", str(cm.exception))
        self.assertIn("model dosyası bozuk", str(cm.exception))
        self.assertIsNone(stt._server)

    def test_missing_library_inside_the_worker_maps_to_install_hint(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_LOAD": "missing"}):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("pip install faster-whisper", str(cm.exception))

    def test_missing_library_is_detected_before_spawning_anything(self):
        env = {k: v for k, v in os.environ.items() if k != "MASKOT_WHISPER_FACTORY"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(stt.importlib.util, "find_spec", lambda name: None), \
                mock.patch.object(stt.subprocess, "Popen", side_effect=AssertionError("süreç başlatılmamalı")):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("pip install faster-whisper", str(cm.exception))

    def test_hanging_transcription_times_out_and_the_worker_is_killed(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_MODE": "hang"}), mock.patch.object(stt, "RESULT_TIMEOUT", 1.5):
            started = time.time()
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("zaman aşımı", str(cm.exception))
        self.assertLess(time.time() - started, 15)
        self.assertIsNone(stt._server)

    def test_slow_model_load_times_out(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_LOAD": "slow"}), mock.patch.object(stt, "READY_TIMEOUT", 1.5):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
        self.assertIn("hazır olmadı", str(cm.exception))
        self.assertIsNone(stt._server)

    def test_errors_inside_the_worker_do_not_kill_it(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_MODE": "error"}):
            with self.assertRaises(VoiceError) as cm:
                stt.transcribe_whisper(tone(500), self.cfg)
            self.assertIn("çözülemedi", str(cm.exception))
            self.assertTrue(stt._server.alive(), "kütüphane hatası süreci öldürmemeli")


class ShutdownAndAbortTests(IsolationCase):
    def run_in_thread(self, **kw):
        result = {}

        def target():
            try:
                result["text"] = stt.transcribe_whisper(tone(500), self.cfg)
            except VoiceError as exc:
                result["error"] = str(exc)
        t = threading.Thread(target=target)
        t.start()
        return t, result

    def test_shutdown_terminates_the_worker(self):
        stt.transcribe_whisper(tone(500), self.cfg)
        proc = stt._server.proc
        stt.shutdown()
        proc.wait(5)
        self.assertIsNotNone(proc.poll())

    def test_shutdown_unblocks_a_waiting_transcription_without_deadlock(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_MODE": "hang"}):
            t, result = self.run_in_thread()
            deadline = time.time() + 15
            while stt._server is None or not stt._server.ready:
                time.sleep(0.05)
                self.assertLess(time.time(), deadline, "işçi hazır olmadı")
            time.sleep(0.4)
            stt.shutdown()
            t.join(10)
        self.assertFalse(t.is_alive(), "kapanış, bekleyen tanımayı serbest bırakmalı")
        self.assertIn("error", result)

    def test_abort_loading_cancels_a_slow_load_but_spares_a_ready_worker(self):
        with mock.patch.dict(os.environ, {"FAKE_WHISPER_LOAD": "slow"}):
            t, result = self.run_in_thread()
            deadline = time.time() + 15
            while stt._server is None:
                time.sleep(0.05)
                self.assertLess(time.time(), deadline, "işçi başlamadı")
            stt.abort_loading()
            t.join(10)
        self.assertFalse(t.is_alive())
        self.assertIn("error", result)
        stt._drop_server()
        stt.transcribe_whisper(tone(500), self.cfg)                      # hazır işçi
        stt.abort_loading()
        self.assertTrue(stt._server.alive(), "hazır motor iptalden etkilenmemeli")


class HelperTests(unittest.TestCase):
    def test_worker_python_prefers_the_console_interpreter(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "python.exe").write_text("")
            (Path(d) / "pythonw.exe").write_text("")
            with mock.patch.object(sys, "executable", str(Path(d) / "pythonw.exe")):
                self.assertEqual(stt.worker_python(), str(Path(d) / "python.exe"))
            with mock.patch.object(sys, "executable", str(Path(d) / "python.exe")):
                self.assertEqual(stt.worker_python(), str(Path(d) / "python.exe"))
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "pythonw.exe").write_text("")
            with mock.patch.object(sys, "executable", str(Path(d) / "pythonw.exe")):
                self.assertTrue(stt.worker_python().endswith("pythonw.exe"), "python.exe yoksa mevcut olan kullanılır")

    def test_exit_code_formatting_explains_windows_crashes(self):
        self.assertEqual(stt.format_exit(None), "bilinmiyor")
        self.assertEqual(stt.format_exit(139), "139")
        self.assertIn("0xC0000005", stt.format_exit(3221225477))
        self.assertIn("bellek erişim", stt.format_exit(3221225477))
        self.assertIn("0xC0000005", stt.format_exit(-1073741819), "işaretli gösterim de aynı kodu verir")
        self.assertIn("AVX2", stt.format_exit(0xC000001D))
        self.assertIn("Visual C++", stt.format_exit(0xC0000135))
        self.assertIn("0xDEADBEEF", stt.format_exit(0xDEADBEEF))


if __name__ == "__main__":
    unittest.main()
