"""Kurulum denetimi (--kontrol): paket, bağlantı, ses kontrolleri ve rapor biçimi."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import FakeResp, ROOT

from maskot import selfcheck as sc
from maskot.selfcheck import FAIL, INFO, OK, WARN, Check


def statuses(checks):
    return [c.status for c in checks]


class ReportTests(unittest.TestCase):
    def test_format_counts_and_messages(self):
        sections = [("Bir", [Check(OK, "iyi"), Check(WARN, "şüpheli", "ayrıntı", "şunu yap"), Check(INFO, "bilgi")]),
                    ("İki", [Check(FAIL, "kötü", fix="düzelt")])]
        text = sc.format_report(sections, "v9")
        self.assertIn("v9", text)
        self.assertIn("▌ Bir", text)
        self.assertIn("✅ iyi", text)
        self.assertIn("      ayrıntı", text)
        self.assertIn("→ Çözüm: şunu yap", text)
        self.assertIn("Özet: 1 tamam · 1 uyarı · 1 hata", text)
        self.assertIn("Önce ❌", text)

    def test_all_clear_message(self):
        text = sc.format_report([("A", [Check(OK, "x"), Check(INFO, "y")])])
        self.assertIn("Hata yok: maskotu başlatabilirsiniz.", text)

    def test_safe_print_survives_legacy_console_encoding(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii", errors="strict")
        sc._safe_print("✅ tamam şğ", stream)
        stream.flush()
        self.assertIn(b"tamam", raw.getvalue())


class PackageTests(unittest.TestCase):
    def test_required_package_failure_and_optional_warning(self):
        real = sc.importlib.import_module

        def fake_import(name, *a, **k):
            if name == "psutil":
                raise ImportError("No module named 'psutil'")
            return real(name, *a, **k)
        with mock.patch.object(sc.importlib, "import_module", fake_import), \
                mock.patch.object(sc.importlib.util, "find_spec", lambda n: None if n == "mss" else object()):
            checks = sc.check_packages()
        by = {c.title.split()[0]: c for c in checks}
        self.assertEqual(by["psutil"].status, FAIL)
        self.assertEqual(by["psutil"].fix, "pip install psutil")
        self.assertEqual(by["mss"].status, WARN)
        self.assertEqual(by["ddgs"].status, OK)


class OllamaTests(unittest.TestCase):
    def tags(self, *names):
        return FakeResp({"models": [{"name": n} for n in names]})

    def test_installed_model_matches_with_tag(self):
        with mock.patch.object(sc, "_get", return_value=self.tags("llama3.1:latest", "qwen2.5:3b")):
            self.assertEqual(statuses(sc.check_ollama("http://localhost:11434", "llama3.1", True)), [OK])
            self.assertEqual(statuses(sc.check_ollama("127.0.0.1:11434", "qwen2.5:3b", True)), [OK])

    def test_missing_model_suggests_pull(self):
        with mock.patch.object(sc, "_get", return_value=self.tags("qwen2.5:3b")):
            (c,) = sc.check_ollama("http://localhost:11434", "llama3.1", True)
        self.assertEqual((c.status, c.fix), (WARN, "ollama pull llama3.1"))

    def test_unreachable_and_bad_status(self):
        with mock.patch.object(sc, "_get", side_effect=OSError("bağlantı reddedildi")):
            (c,) = sc.check_ollama("http://localhost:11434", "llama3.1", True)
        self.assertEqual(c.status, FAIL)
        self.assertIn("ollama serve", c.fix)
        with mock.patch.object(sc, "_get", return_value=FakeResp({}, status=500)):
            self.assertEqual(statuses(sc.check_ollama("http://localhost:11434", "x", True)), [FAIL])

    def test_offline_mode_makes_no_request(self):
        with mock.patch.object(sc, "_get", side_effect=AssertionError("ağa çıkılmamalı")):
            self.assertEqual(statuses(sc.check_ollama("http://localhost:11434", "llama3.1", False)), [INFO])


class GeminiTests(unittest.TestCase):
    def test_valid_key_and_model(self):
        with mock.patch.object(sc, "_get", return_value=FakeResp({"name": "models/x"})) as get:
            (c,) = sc.check_gemini("AIzaSecretKey1234", "gemini-3.5-flash-lite", True)
        self.assertEqual(c.status, OK)
        self.assertIn("…1234", c.title)
        self.assertNotIn("AIzaSecretKey1234", c.title + c.detail, "anahtar raporda açıkça görünmemeli")
        self.assertEqual(get.call_args.args[1]["x-goog-api-key"], "AIzaSecretKey1234")
        self.assertTrue(get.call_args.args[0].endswith("/models/gemini-3.5-flash-lite"))

    def test_missing_key(self):
        (c,) = sc.check_gemini("  ", "m", True)
        self.assertEqual(c.status, FAIL)
        self.assertIn("GEMINI_API_KEY", c.fix)

    def test_unknown_model_and_rejected_key(self):
        with mock.patch.object(sc, "_get", return_value=FakeResp({"error": {"message": "model retired"}}, status=404)):
            (c,) = sc.check_gemini("k" * 10, "eski-model", True)
        self.assertEqual(c.status, FAIL)
        self.assertIn("model retired", c.detail)
        for code in (400, 401, 403):
            with mock.patch.object(sc, "_get", return_value=FakeResp({"error": {"message": "API key not valid"}}, status=code)):
                (c,) = sc.check_gemini("k" * 10, "m", True)
            self.assertEqual(c.status, FAIL)
            self.assertIn("aistudio", c.fix)

    def test_network_problem_is_only_a_warning(self):
        with mock.patch.object(sc, "_get", side_effect=OSError("zaman aşımı")):
            self.assertEqual(statuses(sc.check_gemini("k" * 10, "m", True)), [WARN])

    def test_offline_mode_makes_no_request(self):
        with mock.patch.object(sc, "_get", side_effect=AssertionError("ağa çıkılmamalı")):
            (c,) = sc.check_gemini("k" * 10, "m", False)
        self.assertEqual(c.status, INFO)


class VoiceTests(unittest.TestCase):
    CFG = {"voice_enabled": True, "voice_stt": "whisper", "voice_whisper_model": "small", "voice_tts": "system",
           "voice_language": "tr", "gemini_api_key": "k" * 10, "gemini_model": "m",
           "voice_gemini_tts_model": "tts-m", "voice_wake_enabled": False}

    def fake_sd(self, device=None, fail=None):
        def query(kind=None):
            if fail:
                raise fail
            return device or {"name": "USB Mikrofon"}
        return {"sounddevice": mock.Mock(query_devices=query)}

    def run_voice(self, cfg=None, sd=None, whisper=True, platform="linux", voices=None, network=False,
                  onecore=None, dry=(True, "Microsoft Tolga · 48 KB ses üretildi")):
        cfg = {**self.CFG, **(cfg or {})}
        spec = (lambda n: object() if (n != "faster_whisper" or whisper) else None)
        with mock.patch.dict(sys.modules, sd or self.fake_sd()), \
                mock.patch.object(sc.importlib.util, "find_spec", spec), \
                mock.patch.object(sc.sys, "platform", platform), \
                mock.patch.object(sc, "_windows_voices", return_value=voices or []), \
                mock.patch.object(sc, "_windows_onecore_voices", return_value=onecore or []) as onecore_list, \
                mock.patch.object(sc, "_onecore_dry_run", return_value=dry) as dry_run, \
                mock.patch.object(sc, "check_whisper_import", return_value=Check(OK, "faster-whisper içe aktarıldı")), \
                mock.patch.object(sc.shutil, "which", lambda n: "/usr/bin/espeak-ng" if n == "espeak-ng" else None):
            self.dry_run, self.onecore_list = dry_run, onecore_list
            return sc.check_voice(cfg, network=network)

    def test_disabled(self):
        self.assertEqual(statuses(self.run_voice({"voice_enabled": False})), [INFO])

    def test_everything_present(self):
        checks = self.run_voice()
        self.assertEqual([c.status for c in checks if c.status in (FAIL, WARN)], [])
        self.assertIn("USB Mikrofon", checks[0].detail)

    def test_no_microphone_and_missing_libraries(self):
        checks = self.run_voice(sd=self.fake_sd(fail=RuntimeError("No input device")), whisper=False)
        self.assertEqual(checks[0].status, FAIL)
        self.assertIn("Gizlilik", checks[0].fix)
        self.assertTrue(any(c.status == FAIL and "faster-whisper" in c.title for c in checks))

    def test_missing_sounddevice_and_portaudio(self):
        checks = self.run_voice(sd={"sounddevice": None})
        self.assertEqual(checks[0].status, FAIL)
        self.assertIn("pip install sounddevice", checks[0].fix)

    def test_whisper_model_cache_detection(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "hub" / "models--Systran--faster-whisper-small").mkdir(parents=True)
            with mock.patch.dict(os.environ, {"HF_HOME": d}):
                self.assertTrue(sc.whisper_cached("small"))
                self.assertFalse(sc.whisper_cached("medium"))
                checks = self.run_voice()
        self.assertTrue(any("model bilgisayarda" in c.detail for c in checks))

    def test_windows_voice_lookup(self):
        ok = self.run_voice(platform="win32", voices=[("Microsoft Tolga", "tr-TR", True)])
        self.assertTrue(any(c.status == OK and "Tolga" in c.title for c in ok))
        missing = self.run_voice(platform="win32", voices=[("Microsoft David", "en-US", True)])
        warn = [c for c in missing if c.status == WARN][0]
        self.assertIn("Konuşma", warn.fix)
        self.assertIn("David", warn.detail)

    def test_cloud_engines_check_the_key_and_both_models(self):
        with mock.patch.object(sc, "_get", return_value=FakeResp({"name": "x"})) as get:
            checks = self.run_voice({"voice_stt": "gemini", "voice_tts": "gemini"}, network=True)
        urls = [c.args[0] for c in get.call_args_list]
        self.assertEqual(len(urls), 2)
        self.assertTrue(urls[0].endswith("/models/m"), "ses tanıma modeli")
        self.assertTrue(urls[1].endswith("/models/tts-m"), "ses üretme modeli")
        self.assertEqual([c.status for c in checks if c.status in (FAIL, WARN)], [])
        self.assertTrue(any("ses tanıma" in c.title for c in checks))
        self.assertTrue(any("ses üretme" in c.title for c in checks))

    def test_cloud_tts_model_problem_is_reported(self):
        def get(url, headers=None):
            return FakeResp({"error": {"message": "retired"}}, status=404) if url.endswith("tts-m") else FakeResp({})
        with mock.patch.object(sc, "_get", side_effect=get):
            checks = self.run_voice({"voice_stt": "gemini", "voice_tts": "gemini"}, network=True)
        bad = [c for c in checks if c.status == FAIL]
        self.assertEqual(len(bad), 1)
        self.assertIn("ses üretme", bad[0].title)

    def test_wake_word_warning_with_cloud_stt(self):
        checks = self.run_voice({"voice_stt": "gemini", "voice_wake_enabled": True})
        self.assertTrue(any(c.status == WARN and "Hey Han" in c.title for c in checks))

    def test_sapi_output_parsing(self):
        out = "Microsoft Tolga|tr-TR|True\nMicrosoft Zira|en-US|False\n\nbozuk satır\n"
        self.assertEqual(sc.parse_sapi_voices(out), [("Microsoft Tolga", "tr-TR", True), ("Microsoft Zira", "en-US", False)])


class LiveGeminiTests(unittest.TestCase):
    CFG = {"gemini_api_key": "k" * 10, "gemini_model": "ana", "gemini_fallback_models": "yedek1, yedek2"}

    def run_live(self, behaviour):
        def post(url, headers, body, timeout):
            model = url.split("/models/")[1].split(":")[0]
            result = behaviour[model]
            if isinstance(result, Exception):
                raise result
            return result
        with mock.patch.object(sc, "_post", post):
            return sc.check_gemini_live(self.CFG)

    def test_reports_each_model_and_recommends_a_working_one(self):
        import requests
        checks = self.run_live({"ana": FakeResp({}, status=503), "yedek1": FakeResp({}),
                                "yedek2": requests.exceptions.ReadTimeout("zaman aşımı")})
        titles = [c.title for c in checks]
        self.assertTrue(any(t.startswith("ana (ana)") and "yoğun" in t for t in titles), titles)
        self.assertTrue(any(t.startswith("yedek1 (yedek)") and "yanıt verdi" in t for t in titles), titles)
        self.assertTrue(any(t.startswith("yedek2 (yedek)") and "zaman aşımı" in t for t in titles), titles)
        self.assertTrue(any("Öneri" in t and "'yedek1'" in t for t in titles), titles)
        statuses_ = [c.status for c in checks]
        self.assertEqual(statuses_[:3], [FAIL, OK, WARN])

    def test_everything_healthy_gives_no_recommendation(self):
        checks = self.run_live({"ana": FakeResp({}), "yedek1": FakeResp({}), "yedek2": FakeResp({})})
        self.assertEqual([c.status for c in checks], [OK, OK, OK])

    def test_nothing_responding(self):
        checks = self.run_live({"ana": FakeResp({}, status=503), "yedek1": FakeResp({}, status=429),
                                "yedek2": FakeResp({}, status=404)})
        self.assertEqual([c.status for c in checks[:3]], [FAIL, FAIL, WARN])
        self.assertIn("Ollama", checks[-1].fix)

    def test_missing_primary_model_is_a_failure_and_missing_key_skips(self):
        checks = self.run_live({"ana": FakeResp({}, status=404), "yedek1": FakeResp({}), "yedek2": FakeResp({})})
        self.assertEqual(checks[0].status, FAIL)
        self.assertIn("güncel model adını", checks[0].fix)
        (skipped,) = sc.check_gemini_live({"gemini_api_key": ""})
        self.assertEqual(skipped.status, INFO)

    def test_live_section_only_with_flag_and_network(self):
        with mock.patch.object(sc, "check_gemini_live", return_value=[Check(OK, "x")]) as live, \
                mock.patch.object(sc, "check_backend", return_value=[]), mock.patch.object(sc, "check_voice", return_value=[]):
            titles = lambda secs: [t for t, _ in secs]  # noqa: E731
            self.assertFalse(any("canlı" in t for t in titles(sc.collect(network=True, live=False))))
            self.assertFalse(any("canlı" in t for t in titles(sc.collect(network=False, live=True))))
            self.assertTrue(any("canlı" in t for t in titles(sc.collect(network=True, live=True))))
        live.assert_called_once()


class WhisperImportAndCrashLogTests(unittest.TestCase):
    def run_import(self, returncode=0, stdout="tamam\n", stderr="", exc=None):
        result = mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)
        with mock.patch.object(sc.subprocess, "run", side_effect=exc, return_value=result) as run:
            return sc.check_whisper_import(), run

    def test_import_ok_runs_in_a_separate_process(self):
        check, run = self.run_import()
        self.assertEqual(check.status, OK)
        argv = run.call_args.args[0]
        self.assertEqual(argv[0], sys.executable)
        self.assertIn("faster_whisper", argv[-1])
        self.assertIn("ctranslate2", argv[-1])

    def test_native_crash_during_import_is_diagnosed(self):
        check, _ = self.run_import(returncode=3221225477, stdout="", stderr="")
        self.assertEqual(check.status, FAIL)
        self.assertIn("0xC0000005", check.title)
        self.assertIn("bellek erişim", check.title)
        self.assertIn("Redistributable", check.fix)
        self.assertIn("Gemini", check.fix)

    def test_import_error_shows_the_last_stderr_lines(self):
        check, _ = self.run_import(returncode=1, stdout="", stderr="Traceback...\nImportError: DLL load failed while importing onnxruntime_pybind11_state\n")
        self.assertEqual(check.status, FAIL)
        self.assertIn("DLL load failed", check.detail)

    def test_timeout_and_spawn_problems_are_warnings(self):
        check, _ = self.run_import(exc=sc.subprocess.TimeoutExpired(cmd="x", timeout=120))
        self.assertEqual(check.status, WARN)
        check, _ = self.run_import(exc=OSError("başlatılamadı"))
        self.assertEqual(check.status, WARN)

    def test_isolation_state_is_reported(self):
        on = VoiceTests().run_voice({"voice_whisper_isolated": True})
        off = VoiceTests().run_voice({"voice_whisper_isolated": False})
        self.assertTrue(any("ayrı süreçte çalışır" in c.title for c in on))
        bad = [c for c in off if c.status == WARN and "ana süreçte" in c.title]
        self.assertEqual(len(bad), 1)
        self.assertIn("Ayarlar > Ses", bad[0].fix)

    def test_crash_summary_picks_the_last_fatal_record(self):
        text = ("Fatal Python error: Segmentation fault\n\nCurrent thread 0x1 (most recent call first):\n  File \"eski.py\", line 1\n\n"
                "Windows fatal exception: access violation\n\nCurrent thread 0x2 (most recent call first):\n"
                "  File \"C:\\maskot\\maskot\\voice\\stt.py\", line 99 in transcribe\n")
        summary = sc.crash_summary(text)
        self.assertTrue(summary.startswith("Windows fatal exception: access violation"))
        self.assertIn("stt.py", summary)
        self.assertNotIn("eski.py", summary)
        self.assertEqual(sc.crash_summary(""), "")

    def test_check_log_reports_a_previous_crash_and_worker_log(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / ".ai_maskot"
            home.mkdir()
            (home / "crash.log").write_text("Windows fatal exception: access violation\n\nCurrent thread 0x1\n  File x.py\n", encoding="utf-8")
            (home / "whisper_worker.log").write_text("--- oturum ---\nsatır bir\nsatır iki\n", encoding="utf-8")
            (home / "maskot.log").write_text("2026-11-08 10:00:00,000 INFO ai_maskot: tamam\n", encoding="utf-8")
            with mock.patch.object(sc, "_app_dir", return_value=home):
                checks = sc.check_log()
        titles = [c.title for c in checks]
        self.assertTrue(any("crash.log'da kayıt var" in t for t in titles), titles)
        crash = [c for c in checks if "crash.log" in c.title][0]
        self.assertEqual(crash.status, WARN)
        self.assertIn("access violation", crash.detail)
        worker = [c for c in checks if "işçi günlüğü" in c.title][0]
        self.assertIn("satır iki", worker.detail)
        self.assertNotIn("--- oturum", worker.detail)

    def test_check_log_without_any_logs(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(sc, "_app_dir", return_value=Path(d)):
                (c,) = sc.check_log()
        self.assertEqual(c.status, INFO)


class OneCoreVoiceCheckTests(unittest.TestCase):
    def check(self, **kw):
        vt = VoiceTests()
        checks = vt.run_voice(platform="win32", **kw)
        return checks, vt

    def test_turkish_onecore_voice_is_preferred_and_synthesis_is_tested(self):
        checks, vt = self.check(onecore=[("Microsoft Tolga", "tr-TR", True)], voices=[("Microsoft David", "en-US", True)])
        titles = [c.title for c in checks]
        self.assertTrue(any("Tolga" in t and "OneCore" in t for t in titles), titles)
        self.assertTrue(any("OneCore ile ses sentezi çalışıyor" in t for t in titles), titles)
        vt.dry_run.assert_called_once_with("tr")
        self.assertEqual([c.status for c in checks if c.status in (FAIL, WARN)], [])

    def test_failing_synthesis_is_a_failure_with_details(self):
        checks, _ = self.check(onecore=[("Microsoft Tolga", "tr-TR", True)],
                               dry=(False, "çıkış kodu 1: Exception calling Wait"))
        bad = [c for c in checks if c.status == FAIL]
        self.assertEqual(len(bad), 1)
        self.assertIn("BAŞARISIZ", bad[0].title)
        self.assertIn("Exception calling Wait", bad[0].detail)
        self.assertIn("Gemini", bad[0].fix)

    def test_sapi_only_turkish_voice_does_not_run_the_onecore_test(self):
        checks, vt = self.check(voices=[("Microsoft Tolga Desktop", "tr-TR", True)])
        self.assertTrue(any("SAPI" in c.title and "Tolga" in c.title for c in checks))
        vt.dry_run.assert_not_called()

    def test_no_turkish_voice_anywhere_explains_why_the_robot_speaks_english(self):
        checks, _ = self.check(onecore=[("Microsoft Zira", "en-US", True)], voices=[("Microsoft David", "en-US", True)])
        warn = [c for c in checks if c.status == WARN and "Windows sesi yok" in c.title]
        self.assertEqual(len(warn), 1)
        self.assertIn("İngilizce", warn[0].title)
        self.assertIn("Zira", warn[0].detail)
        self.assertIn("David", warn[0].detail)
        self.assertIn("Dil ve bölge", warn[0].fix)
        self.assertIn("Gemini", warn[0].fix)

    def test_enumeration_errors_do_not_crash_the_report(self):
        with mock.patch.object(sc, "_windows_voices", side_effect=OSError("powershell yok")), \
                mock.patch.object(sc, "_windows_onecore_voices", side_effect=OSError("powershell yok")):
            (c,) = sc.check_windows_voices("tr")
        self.assertEqual(c.status, WARN)
        self.assertIn("hiç ses bulunamadı", c.detail)

    def test_dry_run_parses_the_script_output(self):
        ok = mock.Mock(returncode=0, stdout="OK:Microsoft Tolga:48123", stderr="")
        with mock.patch.object(sc.subprocess, "run", return_value=ok) as run:
            success, detail = sc._onecore_dry_run("tr")
        self.assertTrue(success)
        self.assertIn("Microsoft Tolga", detail)
        self.assertIn("46 KB", detail)
        self.assertEqual(run.call_args.kwargs["env"]["MASKOT_SPEAK_DRYRUN"], "1")
        bad = mock.Mock(returncode=1, stdout="", stderr="At line:1\nException calling Wait\n")
        with mock.patch.object(sc.subprocess, "run", return_value=bad):
            success, detail = sc._onecore_dry_run("tr")
        self.assertFalse(success)
        self.assertIn("çıkış kodu 1", detail)
        self.assertIn("Exception calling Wait", detail)


class RedirectedOutputTests(unittest.TestCase):
    def test_redirected_stdout_is_switched_to_utf8(self):
        legacy = io.TextIOWrapper(io.BytesIO(), encoding="cp1254", errors="strict")
        with mock.patch.object(sys, "stdout", legacy):
            sc._utf8_when_redirected()
            print("✅ Özet: şğıİ")
            legacy.flush()
            self.assertEqual(legacy.encoding, "utf-8")
            self.assertIn("✅ Özet".encode("utf-8"), legacy.buffer.getvalue())


class EntryPointTests(unittest.TestCase):
    def test_run_prints_saves_and_stays_offline(self):
        buf = io.StringIO()
        with mock.patch.object(sc, "_get", side_effect=AssertionError("ağa çıkılmamalı")):
            code = sc.run(["--kontrol", "--cevrimdisi"], stream=buf)
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("kurulum denetimi", text)
        self.assertIn("Özet:", text)
        saved = (Path.home() / ".ai_maskot" / "kontrol.txt").read_text(encoding="utf-8")
        self.assertIn("Özet:", saved)

    def test_app_main_runs_the_check_without_creating_a_window(self):
        from maskot import app
        with mock.patch.object(app, "QApplication", side_effect=AssertionError("pencere açılmamalı")), \
                mock.patch.object(sc, "run", return_value=0) as run:
            self.assertEqual(app.main(["--kontrol", "--cevrimdisi"]), 0)
        run.assert_called_once()

    def test_launcher_reports_even_when_pyqt5_is_broken(self):
        with tempfile.TemporaryDirectory() as stub, tempfile.TemporaryDirectory() as home:
            (Path(stub) / "PyQt5").mkdir()
            (Path(stub) / "PyQt5" / "__init__.py").write_text('raise ImportError("PyQt5 bozuk (test)")\n')
            # PYTHONIOENCODING/PYTHONUTF8 verilmiyor: rapor yönlendirilince bile UTF-8 olmalı (Windows'ta cp1254 değil)
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
            env.update(PYTHONPATH=stub, HOME=home, USERPROFILE=home)
            for entry in (["ai_maskot.py", "--kontrol", "--cevrimdisi"], ["-m", "maskot", "--kontrol", "--cevrimdisi"]):
                with self.subTest(entry=entry):
                    res = subprocess.run([sys.executable, *entry], cwd=ROOT, env=env, capture_output=True,
                                         text=True, encoding="utf-8", errors="replace", timeout=90)
                    self.assertEqual(res.returncode, 0, res.stderr[-400:])
                    self.assertIsNotNone(res.stdout, "çıktı UTF-8 olarak çözülebilmeli")
                    self.assertIn("PyQt5 yüklenemedi", res.stdout)
                    self.assertIn("pip install PyQt5", res.stdout)
                    self.assertIn("Özet:", res.stdout)


if __name__ == "__main__":
    unittest.main()
