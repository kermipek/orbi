"""Ses katmanı: WAV/RMS, sessizlik algılama (Endpointer), mikrofon kaydedici ve ses çıkışı."""
import sys
import threading
import types
import unittest
import wave
import io
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._voice import chunked, noise, speech_script, tone

from maskot.voice.audio import Endpointer, Recorder, SAMPLE_RATE, parse_device, pcm_to_wav, play_pcm, rms
from maskot.voice.errors import VoiceError


class HelperTests(unittest.TestCase):
    def test_wav_roundtrip(self):
        pcm = tone(250)
        with wave.open(io.BytesIO(pcm_to_wav(pcm)), "rb") as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, SAMPLE_RATE))
            self.assertEqual(w.readframes(w.getnframes()), pcm)

    def test_rms(self):
        self.assertEqual(rms(b""), 0.0)
        self.assertEqual(rms(b"\x01"), 0.0, "yarım örnek sayılmaz")
        self.assertAlmostEqual(rms(noise(100, 400)), 400, delta=1)
        self.assertAlmostEqual(rms(tone(200, 3000)), 3000 / 2 ** 0.5, delta=60)
        self.assertEqual(rms(tone(100) + b"\x7f"), rms(tone(100)), "tek kalan bayt yok sayılır")

    def test_parse_device(self):
        self.assertIsNone(parse_device(""))
        self.assertIsNone(parse_device(None))
        self.assertEqual(parse_device(" 3 "), 3)
        self.assertEqual(parse_device("USB Mikrofon"), "USB Mikrofon")


def run(ep, chunks):
    """Parçaları sırayla besler; ilk olayı ve kaçıncı parçada geldiğini döndürür."""
    for i, c in enumerate(chunks):
        event = ep.feed(c)
        if event:
            return event, i
    return None, len(chunks)


class EndpointerTests(unittest.TestCase):
    def test_speech_then_silence_ends_after_silence_window(self):
        ep = Endpointer(silence_ms=1200)
        chunks = chunked(noise(400) + tone(800) + noise(2000))
        event, i = run(ep, chunks)
        self.assertEqual(event, "end")
        silent_before_end = (i + 1) * 80 - 400 - 800                     # konuşmadan sonra geçen sessizlik
        self.assertGreaterEqual(silent_before_end, 1200)
        self.assertLess(silent_before_end, 1200 + 160)

    def test_no_event_while_talking(self):
        ep = Endpointer(silence_ms=1200)
        self.assertEqual(run(ep, chunked(noise(400) + tone(3000)))[0], None)
        self.assertTrue(ep.speech_started)

    def test_short_noise_burst_is_not_speech(self):
        ep = Endpointer(silence_ms=800, no_speech_ms=None)
        event, _ = run(ep, chunked(noise(400) + tone(80) + noise(3000)))
        self.assertIsNone(event)
        self.assertFalse(ep.speech_started)

    def test_no_speech_event(self):
        event, i = run(Endpointer(no_speech_ms=7000), chunked(noise(8000)))
        self.assertEqual(event, "no_speech")
        self.assertGreaterEqual((i + 1) * 80, 7000)

    def test_wake_mode_never_gives_up_and_can_reset_wait(self):
        ep = Endpointer(no_speech_ms=None)
        self.assertIsNone(run(ep, chunked(noise(10000)))[0])
        self.assertGreater(ep.waiting_ms, 9000)
        ep.reset_wait()
        self.assertEqual(ep.waiting_ms, 0.0)
        self.assertTrue(ep.calibrated, "eşik korunur")

    def test_timeout(self):
        event, _ = run(Endpointer(max_ms=2000), chunked(noise(400) + tone(5000)))
        self.assertEqual(event, "timeout")

    def test_threshold_adapts_to_noisy_room(self):
        ep = Endpointer(silence_ms=800, no_speech_ms=None)
        chunks = chunked(noise(400, 400) + noise(1500, 400) + tone(800) + noise(1500, 400))
        event, _ = run(ep, chunks)
        self.assertEqual(event, "end")
        self.assertAlmostEqual(ep.threshold, 1200, delta=20)

    def test_loud_start_is_still_detected(self):
        ep = Endpointer(silence_ms=800)
        event, _ = run(ep, chunked(tone(1200) + noise(2000)))
        self.assertEqual(event, "end")
        self.assertLessEqual(ep.threshold, Endpointer.MAX_THRESHOLD)

    def test_chunk_size_does_not_matter(self):
        pcm = noise(400) + tone(800) + noise(2000)
        small, _ = run(Endpointer(silence_ms=1200), chunked(pcm, 20))
        large, _ = run(Endpointer(silence_ms=1200), chunked(pcm, 100))
        self.assertEqual((small, large), ("end", "end"))

    def test_empty_chunk_is_ignored(self):
        self.assertIsNone(Endpointer().feed(b""))

    def test_speech_script_helper_ends(self):
        self.assertEqual(run(Endpointer(silence_ms=1200), speech_script())[0], "end")


class FakeStream:
    instances = []

    def __init__(self, **kw):
        self.kw = kw
        self.started = self.stopped = self.closed = False
        FakeStream.instances.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


class RecorderTests(unittest.TestCase):
    def setUp(self):
        FakeStream.instances.clear()
        fake = types.SimpleNamespace(RawInputStream=FakeStream)
        patcher = mock.patch.dict(sys.modules, {"sounddevice": fake})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_records_incrementally_and_closes_stream(self):
        rec = Recorder(device="USB")
        rec.start()
        stream = FakeStream.instances[0]
        self.assertEqual((stream.kw["samplerate"], stream.kw["channels"], stream.kw["dtype"], stream.kw["device"]),
                         (16000, 1, "int16", "USB"))
        self.assertTrue(stream.started)
        stream.kw["callback"](b"\x01\x00" * 100, 100, None, None)
        self.assertEqual(rec.read_new(), b"\x01\x00" * 100)
        stream.kw["callback"](b"\x02\x00" * 50, 50, None, None)
        self.assertEqual(rec.read_new(), b"\x02\x00" * 50)
        self.assertEqual(rec.read_new(), b"")
        self.assertEqual(rec.stop(), b"\x01\x00" * 100 + b"\x02\x00" * 50)
        self.assertTrue(stream.stopped and stream.closed)
        self.assertEqual(rec.stop(), b"\x01\x00" * 100 + b"\x02\x00" * 50, "ikinci stop zararsız")

    def test_trim_keeps_tail_and_read_position(self):
        rec = Recorder()
        rec.start()
        cb = FakeStream.instances[0].kw["callback"]
        cb(b"\x01\x00" * 16000, 16000, None, None)                       # 1 sn
        rec.read_new()
        rec.trim_keep(500)
        cb(b"\x02\x00" * 10, 10, None, None)
        self.assertEqual(rec.read_new(), b"\x02\x00" * 10, "kırpmadan sonra yalnızca yeni ses okunur")
        self.assertEqual(len(rec.stop()), int(16000 * 0.5) * 2 + 20)

    def test_missing_library_message(self):
        with mock.patch.dict(sys.modules, {"sounddevice": None}):
            with self.assertRaises(VoiceError) as cm:
                Recorder().start()
        self.assertIn("pip install sounddevice", str(cm.exception))

    def test_device_error_is_wrapped(self):
        class Broken:
            def __init__(self, **kw):
                raise OSError("Invalid device")
        with mock.patch.dict(sys.modules, {"sounddevice": types.SimpleNamespace(RawInputStream=Broken)}):
            with self.assertRaises(VoiceError) as cm:
                Recorder().start()
        self.assertIn("Mikrofon açılamadı", str(cm.exception))
        self.assertIn("Invalid device", str(cm.exception))


class PlayTests(unittest.TestCase):
    def fake_sd(self, writes, stop=None):
        class Out:
            def __init__(self, **kw):
                self.kw = kw

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def write(self, data):
                writes.append(len(data))
                if stop is not None and len(writes) == 2:
                    stop.set()
        return types.SimpleNamespace(RawOutputStream=Out)

    def test_plays_in_100ms_chunks(self):
        writes = []
        with mock.patch.dict(sys.modules, {"sounddevice": self.fake_sd(writes)}):
            play_pcm(b"\x00\x00" * 24000, 24000, threading.Event())
        self.assertEqual(writes, [4800] * 10)

    def test_stop_event_interrupts_playback(self):
        writes, stop = [], threading.Event()
        with mock.patch.dict(sys.modules, {"sounddevice": self.fake_sd(writes, stop)}):
            play_pcm(b"\x00\x00" * 24000, 24000, stop)
        self.assertEqual(len(writes), 2)

    def test_errors(self):
        with mock.patch.dict(sys.modules, {"sounddevice": None}):
            with self.assertRaises(VoiceError):
                play_pcm(b"\x00\x00", 24000, threading.Event())

        class Broken:
            def __init__(self, **kw):
                raise OSError("çıkış yok")
        with mock.patch.dict(sys.modules, {"sounddevice": types.SimpleNamespace(RawOutputStream=Broken)}):
            with self.assertRaises(VoiceError) as cm:
                play_pcm(b"\x00\x00", 24000, threading.Event())
        self.assertIn("Ses çıkışı", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
