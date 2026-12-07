"""Yapılacaklar listesi: araçlar, hatırlatıcı bağlantısı, /yapilacak komutu, çıktı metinleri."""
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import reset_state

from maskot.slash import _split_due, format_tool_result, resolve_slash
from maskot.tools import ACTION_TOOLS, run_tool
from maskot.tools.todos import day_label, todo_stats

TODAY = datetime.now().date()
YESTERDAY, TOMORROW = TODAY - timedelta(days=1), TODAY + timedelta(days=1)
iso = lambda d: d.isoformat()  # noqa: E731


def add(text, **kw):
    return run_tool("add_todo", {"text": text, **kw})


def titles(scope="open"):
    return [g["metin"] for g in run_tool("list_todos", {"scope": scope})["gorevler"]]


class TodoToolTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_add_list_complete_delete_cycle(self):
        a, b = add("rapor yaz"), add("fatura öde")
        self.assertEqual((a["durum"], a["id"], b["id"]), ("başarılı", 1, 2))
        self.assertEqual(titles(), ["rapor yaz", "fatura öde"])
        done = run_tool("complete_todo", {"query": "fatura"})
        self.assertEqual((done["id"], done["kalan_acik"], done["bugun_tamamlanan"]), (2, 1, 1))
        self.assertEqual(titles(), ["rapor yaz"])
        self.assertEqual(titles("done"), ["fatura öde"])
        self.assertEqual(titles("all"), ["rapor yaz", "fatura öde"])
        self.assertEqual(run_tool("delete_todo", {"query": "1"})["silinen_sayisi"], 1)
        self.assertEqual(titles("all"), ["fatura öde"])

    def test_validation(self):
        self.assertIn("hata", add("   "))
        self.assertIn("hata", add("x", due_date="yarın"))
        self.assertIn("hata", add("x", due_date="2026-13-45"))
        self.assertEqual(run_tool("list_todos", {})["adet"], 0)

    def test_due_dates_overdue_first_and_labels(self):
        add("tarihsiz")
        add("gelecek", due_date=iso(TOMORROW))
        add("geciken", due_date=iso(YESTERDAY))
        add("bugünkü", due_date=iso(TODAY))
        res = run_tool("list_todos", {})
        self.assertEqual([g["metin"] for g in res["gorevler"]], ["geciken", "bugünkü", "gelecek", "tarihsiz"])
        by_name = {g["metin"]: g for g in res["gorevler"]}
        self.assertTrue(by_name["geciken"]["gecikmis"])
        self.assertEqual((by_name["geciken"]["son_tarih"], by_name["bugünkü"]["son_tarih"],
                          by_name["gelecek"]["son_tarih"]), ("dün", "bugün", "yarın"))
        self.assertNotIn("son_tarih", by_name["tarihsiz"])
        self.assertEqual((res["acik_toplam"], res["bugun_icin"], res["geciken"]), (4, 1, 1))

    def test_today_scope_includes_overdue_but_not_future_or_undated(self):
        for text, d in (("tarihsiz", None), ("gelecek", TOMORROW), ("geciken", YESTERDAY), ("bugünkü", TODAY)):
            add(text, **({"due_date": iso(d)} if d else {}))
        self.assertEqual(titles("today"), ["geciken", "bugünkü"])

    def test_ambiguous_match_asks_for_id(self):
        add("rapor yaz")
        add("rapor gönder")
        r = run_tool("complete_todo", {"query": "rapor"})
        self.assertIn("Birden fazla", r["hata"])
        self.assertIn("#1", r["hata"])
        self.assertEqual(run_tool("complete_todo", {"query": "2"})["id"], 2)
        self.assertIn("zaten tamamlanmış", run_tool("complete_todo", {"query": "2"})["hata"])
        self.assertIn("Eşleşen", run_tool("complete_todo", {"query": "yokböyle"})["hata"])
        self.assertIn("hata", run_tool("complete_todo", {"query": " "}))

    def test_delete_special_queries(self):
        for t in ("a", "b", "c"):
            add(t)
        run_tool("complete_todo", {"query": "1"})
        self.assertEqual(run_tool("delete_todo", {"query": "tamamlananlar"})["silinen_sayisi"], 1)
        self.assertEqual(titles("all"), ["b", "c"])
        self.assertEqual(run_tool("delete_todo", {"query": "hepsi"})["silinen_sayisi"], 2)
        self.assertIn("hata", run_tool("delete_todo", {"query": "hepsi"}))

    def test_open_limit(self):
        with mock.patch("maskot.tools.todos.MAX_OPEN_TODOS", 2):
            add("a")
            add("b")
            self.assertIn("En fazla 2", add("c")["hata"])
            run_tool("complete_todo", {"query": "a"})
            self.assertEqual(add("c")["durum"], "başarılı")        # biten iş sınırı düşürür

    def test_list_limit_reports_remaining(self):
        with mock.patch("maskot.tools.todos.LIST_LIMIT", 2):
            for t in ("a", "b", "c", "d"):
                add(t)
            res = run_tool("list_todos", {})
        self.assertEqual((len(res["gorevler"]), res["daha_fazla"]), (2, 2))

    def test_stats(self):
        add("geciken", due_date=iso(YESTERDAY))
        add("bugünkü", due_date=iso(TODAY))
        add("x")
        run_tool("complete_todo", {"query": "x"})
        self.assertEqual(todo_stats(), {"open": 2, "due_today": 1, "overdue": 1, "done_today": 1})
        self.assertEqual(todo_stats(TODAY + timedelta(days=3))["overdue"], 2)

    def test_day_label(self):
        self.assertIsNone(day_label(None))
        self.assertEqual(day_label(date(2026, 11, 5), date(2026, 10, 27)), "5 Kasım")
        self.assertEqual(day_label(date(2026, 10, 28), date(2026, 10, 27)), "yarın")


class TodoReminderLinkTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def reminders(self):
        return run_tool("list_reminders", {})

    def test_remind_time_creates_linked_reminder_and_complete_cancels_it(self):
        r = add("sunumu hazırla", due_date=iso(TOMORROW), remind_time="09:30")
        self.assertIn("hatirlatici", r)
        rem = self.reminders()
        self.assertEqual(rem["adet"], 1)
        self.assertEqual(rem["hatirlaticilar"][0]["mesaj"], "Yapılacak: sunumu hazırla")
        run_tool("complete_todo", {"query": "sunum"})
        self.assertEqual(self.reminders()["adet"], 0)

    def test_delete_cancels_reminder_too(self):
        add("toplantı notları", due_date=iso(TOMORROW), remind_time="10:00")
        run_tool("delete_todo", {"query": "toplantı"})
        self.assertEqual(self.reminders()["adet"], 0)

    def test_bad_remind_time_still_adds_todo_and_reports_error(self):
        r = add("x", remind_time="25:99")
        self.assertEqual(r["durum"], "başarılı")
        self.assertIn("hatirlatici_hata", r)
        self.assertEqual(self.reminders()["adet"], 0)
        self.assertEqual(titles(), ["x"])


class TodoSlashTests(unittest.TestCase):
    def test_commands(self):
        tool = lambda n, a: {"type": "tool", "name": n, "args": a}  # noqa: E731
        cases = {
            "/yapilacak": tool("list_todos", {"scope": "open"}),
            "/yapilacak bugun": tool("list_todos", {"scope": "today"}),
            "/yapilacak tumu": tool("list_todos", {"scope": "all"}),
            "/yapilacak biten": tool("list_todos", {"scope": "done"}),
            "/gorev ekle rapor yaz": tool("add_todo", {"text": "rapor yaz"}),
            "/yapilacak ekle rapor yaz yarın": tool("add_todo", {"text": "rapor yaz", "due_date": iso(TOMORROW)}),
            "/yapilacak ekle fatura bugün": tool("add_todo", {"text": "fatura", "due_date": iso(TODAY)}),
            "/yapilacak ekle yedek al 05.11.2026": tool("add_todo", {"text": "yedek al", "due_date": "2026-11-05"}),
            "/yapilacak bitti 3": tool("complete_todo", {"query": "3"}),
            "/yapilacak sil rapor": tool("delete_todo", {"query": "rapor"}),
            "/yapilacak temizle": tool("delete_todo", {"query": "tamamlananlar"}),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(resolve_slash(text), expected)

    def test_errors_and_edge_cases(self):
        for text in ("/yapilacak ekle", "/yapilacak bitti", "/yapilacak sil", "/yapilacak abc"):
            with self.subTest(text=text):
                self.assertEqual(resolve_slash(text)["type"], "error")
        self.assertEqual(resolve_slash("/yapilacak ekle yarın")["args"], {"text": "yarın"},
                         "yalnızca tarih sözcüğü varsa iş metni olarak kalır")
        self.assertEqual(_split_due("iş 31.02.2026"), ("iş 31.02.2026", None))        # geçersiz tarih metinde kalır

    def test_new_local_commands(self):
        for text, name in (("/sabah", "sabah"), ("/aksam", "gunsonu"), ("/gunluk", "gunluk"), ("/log", "gunluk")):
            self.assertEqual(resolve_slash(text), {"type": "local", "name": name, "arg": ""})


class TodoFormatTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def fmt(self, name, **kw):
        return format_tool_result(name, {"durum": "başarılı", **kw})

    def test_list_texts(self):
        add("geciken", due_date=iso(YESTERDAY))
        add("normal")
        run_tool("complete_todo", {"query": "normal"})
        add("açık")
        text = format_tool_result("list_todos", run_tool("list_todos", {}))
        self.assertIn("2 açık", text)
        self.assertIn("1 gecikmiş", text)
        self.assertIn("⚠ #1 geciken · dün", text)
        self.assertIn("• #3 açık", text)
        self.assertIn("/yapilacak bitti", text)
        done = format_tool_result("list_todos", run_tool("list_todos", {"scope": "done"}))
        self.assertIn("✓ #2 normal", done)
        self.assertNotIn("/yapilacak bitti", done)

    def test_empty_lists(self):
        for scope, expected in (("open", "Açık işin yok"), ("today", "Bugün için"), ("done", "Henüz tamamlanmış"),
                                ("all", "hiç iş yok")):
            self.assertIn(expected, format_tool_result("list_todos", run_tool("list_todos", {"scope": scope})))

    def test_long_list_is_trimmed(self):
        for i in range(11):
            add(f"iş {i}")
        text = format_tool_result("list_todos", run_tool("list_todos", {}))
        self.assertEqual(text.count("#"), 8)
        self.assertIn("… ve 3 iş daha", text)

    def test_other_results(self):
        self.assertIn("Eklendi: #4 rapor · yarın", self.fmt("add_todo", id=4, metin="rapor", son_tarih="yarın"))
        self.assertIn("Hatırlatıcı: 09:30", self.fmt("add_todo", id=1, metin="x", hatirlatici="09:30"))
        self.assertIn("kurulamadı", self.fmt("add_todo", id=1, metin="x", hatirlatici_hata="hata"))
        self.assertIn("2 iş kaldı", self.fmt("complete_todo", id=1, metin="x", kalan_acik=2))
        self.assertIn("hepsi bitti", self.fmt("complete_todo", id=1, metin="x", kalan_acik=0))
        self.assertIn("3 kayıt silindi", self.fmt("delete_todo", silinen_sayisi=3))


class TodoRegistryTests(unittest.TestCase):
    def test_state_changing_tools_are_actions_but_listing_is_not(self):
        self.assertTrue({"add_todo", "complete_todo", "delete_todo"} <= ACTION_TOOLS)
        self.assertNotIn("list_todos", ACTION_TOOLS)


if __name__ == "__main__":
    unittest.main()
