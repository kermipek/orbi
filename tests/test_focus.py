"""Odak modu / Pomodoro: süre mantığı, araç, slash komutu ve çıktı biçimi."""
import unittest
from datetime import datetime, timedelta

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import fresh_cfg, reset_state

from maskot import focus
from maskot.slash import format_tool_result, resolve_slash
from maskot.tools import run_tool

T0 = datetime(2026, 10, 27, 10, 0, 0)


def minutes(n):
    return T0 + timedelta(minutes=n)


class FocusLogicTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_start_and_status(self):
        s = focus.start_focus(25, T0)
        self.assertEqual(s["phase"], "focus")
        st = focus.status(minutes(10))
        self.assertTrue(st["active"])
        self.assertEqual(st["phase"], "focus")
        self.assertAlmostEqual(st["remaining_sec"], 15 * 60, delta=1)
        self.assertTrue(focus.is_focus_active(minutes(10)))

    def test_nothing_happens_before_the_end(self):
        focus.start_focus(25, T0)
        self.assertIsNone(focus.pop_finished(minutes(24), 5, 15))

    def test_focus_done_starts_break_automatically(self):
        focus.start_focus(25, T0)
        ev = focus.pop_finished(minutes(26), 5, 15)
        self.assertEqual((ev["event"], ev["completed"], ev["long"], ev["break_minutes"]), ("focus_done", 1, False, 5))
        st = focus.status(minutes(26))
        self.assertEqual(st["phase"], "break")
        self.assertFalse(focus.is_focus_active(minutes(26)), "mola odak sayılmaz; uyarılar açılır")
        self.assertIsNone(focus.pop_finished(minutes(27), 5, 15), "olay yalnızca bir kez üretilmeli")

    def test_break_done_clears_session(self):
        focus.start_focus(25, T0)
        focus.pop_finished(minutes(26), 5, 15)
        ev = focus.pop_finished(minutes(32), 5, 15)
        self.assertEqual(ev["event"], "break_done")
        self.assertFalse(focus.status(minutes(33))["active"])

    def test_without_auto_break_session_ends(self):
        focus.start_focus(25, T0)
        ev = focus.pop_finished(minutes(26), 5, 15, auto_break=False)
        self.assertEqual(ev["event"], "focus_done")
        self.assertFalse(ev["auto_break"])
        self.assertFalse(focus.status(minutes(26))["active"])

    def test_long_break_after_n_rounds_and_counter_reset(self):
        t = T0
        for expected_long, n in ((False, 1), (True, 2)):
            focus.start_focus(10, t)
            t += timedelta(minutes=11)
            ev = focus.pop_finished(t, 5, 15, rounds_before_long=2)
            self.assertEqual((ev["completed"], ev["long"]), (n, expected_long))
            if expected_long:
                self.assertEqual(ev["break_minutes"], 15)
            else:
                t += timedelta(minutes=6)
                focus.pop_finished(t, 5, 15, rounds_before_long=2)        # kısa mola biter
        t += timedelta(minutes=16)
        self.assertEqual(focus.pop_finished(t, 5, 15, rounds_before_long=2)["event"], "break_done")
        self.assertEqual(focus.status(t)["completed"], 0, "uzun molayla sayaç sıfırlanır")

    def test_stop_resets_everything(self):
        focus.start_focus(25, T0)
        self.assertIsNotNone(focus.stop(minutes(1)))
        self.assertFalse(focus.status(minutes(1))["active"])
        self.assertIsNone(focus.stop(minutes(2)), "ikinci kez durdurulacak bir şey yok")

    def test_stale_counter_is_reset(self):
        focus.start_focus(1, T0)
        focus.pop_finished(minutes(2), 5, 15, auto_break=False)
        self.assertEqual(focus.status(minutes(2))["completed"], 1)
        focus.start_focus(25, T0 + timedelta(hours=6))
        self.assertEqual(focus.status(T0 + timedelta(hours=6))["completed"], 0)

    def test_corrupt_session_is_discarded(self):
        from maskot.constants import FOCUS_PATH
        FOCUS_PATH.write_text('{"session": {"phase": "focus", "ends": "bozuk"}, "completed": 0}', encoding="utf-8")
        self.assertIsNone(focus.pop_finished(T0, 5, 15))
        self.assertFalse(focus.status(T0)["active"])


class FocusToolTests(unittest.TestCase):
    def setUp(self):
        fresh_cfg()

    def test_start_status_stop(self):
        r = run_tool("focus_mode", {"action": "start", "minutes": 25})
        self.assertEqual((r["durum"], r["islem"], r["sure_dk"]), ("başarılı", "odak_basladi", 25.0))
        st = run_tool("focus_mode", {"action": "status"})
        self.assertTrue(st["aktif"])
        self.assertEqual(st["faz"], "odak")
        self.assertLessEqual(st["kalan_dk"], 25)
        self.assertEqual(run_tool("focus_mode", {"action": "stop"})["islem"], "bitirildi")
        self.assertEqual(run_tool("focus_mode", {"action": "stop"})["islem"], "zaten_kapali")
        self.assertFalse(run_tool("focus_mode", {"action": "status"})["aktif"])

    def test_default_minutes_come_from_config(self):
        fresh_cfg(focus_default_minutes=40, focus_break_minutes=7)
        self.assertEqual(run_tool("focus_mode", {"action": "start"})["sure_dk"], 40.0)
        self.assertEqual(run_tool("focus_mode", {"action": "break"})["sure_dk"], 7.0)

    def test_break_phase_reported(self):
        run_tool("focus_mode", {"action": "break", "minutes": 3})
        st = run_tool("focus_mode", {"action": "status"})
        self.assertEqual(st["faz"], "mola")

    def test_turkish_action_synonyms(self):
        self.assertEqual(run_tool("focus_mode", {"action": "baslat", "minutes": 5})["islem"], "odak_basladi")
        self.assertEqual(run_tool("focus_mode", {"action": "bitir"})["islem"], "bitirildi")

    def test_invalid_input(self):
        for bad in ({"action": "start", "minutes": 0}, {"action": "start", "minutes": 500},
                    {"action": "start", "minutes": "abc"}, {"action": "uc"}):
            with self.subTest(args=bad):
                self.assertIn("hata", run_tool("focus_mode", bad))


class FocusSlashTests(unittest.TestCase):
    def test_commands(self):
        cases = {
            "/odak": {"action": "start"},
            "/odak 45": {"action": "start", "minutes": 45},
            "/odak 45 dk": {"action": "start", "minutes": 45},
            "/odak mola": {"action": "break"},
            "/odak mola 10": {"action": "break", "minutes": 10},
            "/odak durum": {"action": "status"},
            "/odak bitir": {"action": "stop"},
            "/pomodoro 30": {"action": "start", "minutes": 30},
        }
        for text, args in cases.items():
            with self.subTest(text=text):
                r = resolve_slash(text)
                self.assertEqual((r["type"], r["name"], r["args"]), ("tool", "focus_mode", args))

    def test_errors(self):
        self.assertEqual(resolve_slash("/odak 999")["type"], "error")
        self.assertEqual(resolve_slash("/odak 0")["type"], "error")
        self.assertIn("Kullanım", resolve_slash("/odak abc")["message"])

    def test_result_texts(self):
        fmt = lambda **kw: format_tool_result("focus_mode", {"durum": "başarılı", **kw})
        self.assertIn("Odak başladı: 25 dk", fmt(islem="odak_basladi", sure_dk=25.0, bitis="10:25"))
        self.assertIn("Mola başladı", fmt(islem="mola_basladi", sure_dk=5.0, bitis="10:30"))
        self.assertIn("bitirdim", fmt(islem="bitirildi"))
        self.assertIn("zaten kapalı", fmt(islem="zaten_kapali"))
        self.assertIn("12.5 dk kaldı", fmt(aktif=True, faz="odak", kalan_dk=12.5, bitis="10:25", tamamlanan_tur=1))
        self.assertIn("Mola:", fmt(aktif=True, faz="mola", kalan_dk=3.0, bitis="10:30", tamamlanan_tur=1))
        self.assertIn("kapalı", fmt(aktif=False, tamamlanan_tur=2))
        self.assertTrue(format_tool_result("focus_mode", {"hata": "x"}).startswith("⚠"))


if __name__ == "__main__":
    unittest.main()
