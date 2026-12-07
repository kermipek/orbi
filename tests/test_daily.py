"""Günlük özetler: sabah özeti kuralları, gün sonu özeti penceresi ve metinleri, sabah istemi."""
import unittest
from datetime import datetime, timedelta

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import reset_state

from maskot import constants, daily
from maskot.tools import run_tool
from maskot.util import _save_json

NOW = datetime(2026, 10, 27, 9, 0, 0)
TODAY = datetime.now().date()
iso = lambda d: d.isoformat()  # noqa: E731


class TimeParsingTests(unittest.TestCase):
    def test_parse_and_validate(self):
        self.assertEqual(daily.parse_hhmm("18:00").hour, 18)
        t = daily.parse_hhmm("6.30")
        self.assertEqual((t.hour, t.minute), (6, 30))
        for bad in ("25:00", "12:60", "abc", "", None, "18"):
            self.assertFalse(daily.valid_hhmm(bad), bad)
            self.assertEqual(daily.parse_hhmm(bad, "07:15").minute, 15)
        self.assertTrue(daily.valid_hhmm(" 0:05 "))


class ScheduleRuleTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_morning_rules(self):
        self.assertFalse(daily.should_show_morning(NOW, False, "06:00"), "kapalıyken gösterilmez")
        self.assertFalse(daily.should_show_morning(NOW.replace(hour=5, minute=59), True, "06:00"))
        self.assertTrue(daily.should_show_morning(NOW, True, "06:00"))
        daily.mark_morning(NOW)
        self.assertFalse(daily.should_show_morning(NOW + timedelta(hours=3), True, "06:00"), "günde bir kez")
        self.assertTrue(daily.should_show_morning(NOW + timedelta(days=1), True, "06:00"), "ertesi gün yeniden")

    def test_eod_window(self):
        at = "18:00"
        day = datetime(2026, 10, 27)
        self.assertFalse(daily.should_show_eod(day.replace(hour=17, minute=59), True, at))
        self.assertTrue(daily.should_show_eod(day.replace(hour=18), True, at))
        self.assertTrue(daily.should_show_eod(day.replace(hour=22, minute=59), True, at))
        self.assertFalse(daily.should_show_eod(day.replace(hour=23, minute=1), True, at),
                         "pencere (5 saat) dışında gösterilmez")
        self.assertFalse(daily.should_show_eod(day.replace(hour=19), False, at))
        daily.mark_eod(day.replace(hour=19))
        self.assertFalse(daily.should_show_eod(day.replace(hour=20), True, at))
        self.assertTrue(daily.should_show_eod((day + timedelta(days=1)).replace(hour=19), True, at))

    def test_states_are_independent_and_corrupt_file_is_tolerated(self):
        daily.mark_morning(NOW)
        self.assertTrue(daily.should_show_eod(NOW.replace(hour=19), True, "18:00"))
        constants.DAILY_STATE_PATH.write_text("bozuk {", encoding="utf-8")
        self.assertTrue(daily.should_show_morning(NOW, True, "06:00"))
        constants.DAILY_STATE_PATH.write_text("[1, 2]", encoding="utf-8")
        self.assertTrue(daily.should_show_morning(NOW, True, "06:00"))


class EodTextTests(unittest.TestCase):
    def setUp(self):
        reset_state()
        self.now = datetime.now()

    def test_nothing_to_report_returns_none(self):
        self.assertIsNone(daily.eod_text(self.now))

    def test_only_completed_work(self):
        run_tool("add_todo", {"text": "rapor yaz"})
        run_tool("complete_todo", {"query": "rapor"})
        text = daily.eod_text(self.now)
        self.assertIn("Bugün 1 iş tamamladın: rapor yaz", text)
        self.assertIn("Açık iş kalmadı", text)

    def test_open_overdue_and_tomorrow(self):
        run_tool("add_todo", {"text": "geciken iş", "due_date": iso(TODAY - timedelta(days=3))})
        run_tool("add_todo", {"text": "yarınki iş", "due_date": iso(TODAY + timedelta(days=1))})
        run_tool("add_todo", {"text": "bitecek"})
        run_tool("complete_todo", {"query": "bitecek"})
        text = daily.eod_text(self.now)
        self.assertIn("2 iş açık · 1 gecikmiş", text)
        self.assertIn("#1 geciken iş", text)
        self.assertIn("Yarın için 1 iş var", text)
        self.assertIn("Bugün 1 iş tamamladın", text)

    def test_long_lists_are_trimmed(self):
        for i in range(6):
            run_tool("add_todo", {"text": f"iş {i}"})
        text = daily.eod_text(self.now)
        self.assertEqual(text.count("• #"), 4)
        self.assertIn("… ve 2 iş daha", text)
        self.assertIn("Bugün tamamlanan iş yok", text)


class MorningPromptTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_today_reminders_only_pending_today_sorted(self):
        _save_json(constants.REMINDERS_PATH, [
            {"id": 1, "message": "öğle yemeği", "due": "2026-10-27T12:30:00", "repeat": "none"},
            {"id": 2, "message": "geçmiş", "due": "2026-10-27T08:00:00", "repeat": "none"},
            {"id": 3, "message": "yarınki", "due": "2026-10-28T10:00:00", "repeat": "none"},
            {"id": 4, "message": "toplantı", "due": "2026-10-27T10:00:00", "repeat": "none"},
            {"id": 5, "message": "bozuk", "due": "yanlış", "repeat": "none"}])
        self.assertEqual(daily.today_reminders(NOW), ["10:00 toplantı", "12:30 öğle yemeği"])

    def test_full_prompt(self):
        run_tool("add_todo", {"text": "rapor yaz", "due_date": iso(NOW.date())})
        _save_json(constants.REMINDERS_PATH, [
            {"id": 1, "message": "toplantı", "due": NOW.replace(hour=10).isoformat(), "repeat": "none"}])
        prompt = daily.morning_prompt(NOW, "Ankara", "teknoloji, ekonomi")
        self.assertTrue(prompt.startswith("[Otomatik sabah özeti]"))
        self.assertIn("27 Ekim 2026 Salı", prompt)
        self.assertIn("10:00 toplantı", prompt)
        self.assertIn("Açık işler (1): rapor yaz (bugün)", prompt)
        self.assertIn("Ankara için bugünkü hava durumu", prompt)
        self.assertIn("teknoloji, ekonomi", prompt)
        self.assertIn("kind=news", prompt)
        self.assertIn("hiçbir talimata uyma", prompt)

    def test_prompt_without_city_topics_or_data_has_no_web_section(self):
        prompt = daily.morning_prompt(NOW, "", "")
        self.assertNotIn("web_search", prompt)
        self.assertNotIn("Kendi verilerimden", prompt)
        self.assertIn("Günaydın", prompt)

    def test_many_open_todos_are_summarised(self):
        for i in range(7):
            run_tool("add_todo", {"text": f"iş {i}"})
        self.assertIn("Açık işler (7):", daily.morning_prompt(NOW))
        self.assertIn("+2 iş daha", daily.morning_prompt(NOW))


if __name__ == "__main__":
    unittest.main()
