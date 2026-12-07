"""Agent: Ollama/Gemini araç döngüsü, onay ve güvenlik mantığı, akış, yeniden deneme."""
import json
import sys
import unittest
from unittest import mock

import requests

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import FakeResp, Sequence, fresh_cfg, gemini_resp, ollama_msg, ollama_resp

from maskot.agent import Agent, AgentError
from maskot.tools import run_tool


class FakeDDGS:
    def text(self, q, region=None, max_results=5):
        return [{"title": "t", "href": "https://a.com", "body": "b"}]


class OllamaTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg(backend="ollama")

    def test_tool_loop_returns_final_text(self):
        post = Sequence(ollama_resp(ollama_msg(calls=[("get_system_status", {})])),
                        ollama_resp(ollama_msg("RAM durumun iyi!")))
        seen = []
        with mock.patch("requests.post", post):
            out = Agent(self.cfg).ask([{"role": "user", "content": "RAM'e bak"}], on_tool=seen.append)
        self.assertEqual(out, "RAM durumun iyi!")
        self.assertEqual(seen, ["get_system_status"])
        tool_msgs = [m for m in post.calls[1]["json"]["messages"] if m["role"] == "tool"]
        self.assertIn("ram_yuzde", tool_msgs[0]["content"])

    def test_system_prompt_has_date_and_memory(self):
        run_tool("remember_fact", {"fact": "Adım Kerim"})
        prompt = Agent(self.cfg)._system_prompt()
        self.assertIn("Şu an yerel tarih", prompt)
        self.assertIn("Adım Kerim", prompt)

    def test_streaming_emits_pieces(self):
        pieces = []
        post = Sequence(ollama_resp(ollama_msg("Merhaba dünya"), chunks=["Mer", "haba ", "dünya"]))
        with mock.patch("requests.post", post):
            out = Agent(self.cfg).ask([{"role": "user", "content": "selam"}], on_text=pieces.append)
        self.assertEqual(out, "Merhaba dünya")
        self.assertEqual("".join(pieces), "Merhaba dünya")
        self.assertGreater(len(pieces), 1)
        self.assertTrue(post.calls[0]["json"]["stream"])

    def test_falls_back_to_prompt_mode_when_model_has_no_tools(self):
        post = Sequence(FakeResp({"error": "llama2 does not support tools"}, status=400),
                        ollama_resp(ollama_msg('{"tool": "get_system_status", "args": {}}')),
                        ollama_resp(ollama_msg("Her şey yolunda.")))
        agent = Agent(self.cfg)
        with mock.patch("requests.post", post):
            out = agent.ask([{"role": "user", "content": "durum"}])
        self.assertEqual(out, "Her şey yolunda.")
        self.assertTrue(agent._ollama_no_tools)

    def test_connection_error_is_user_friendly(self):
        with mock.patch("requests.post", Sequence(requests.exceptions.ConnectionError())):
            with self.assertRaises(AgentError) as cm:
                Agent(self.cfg).ask([{"role": "user", "content": "x"}])
        self.assertIn("ollama serve", str(cm.exception))

    def test_missing_model_hint(self):
        with mock.patch("requests.post", Sequence(FakeResp({"error": "yok"}, status=404))):
            with self.assertRaises(AgentError) as cm:
                Agent(self.cfg).ask([{"role": "user", "content": "x"}])
        self.assertIn("ollama pull", str(cm.exception))


class ConfirmationTests(unittest.TestCase):
    """Onay mekanizması platformdan bağımsız olsun diye set_reminder üzerinden denenir."""

    def _run(self, cfg, calls, confirm):
        seq = [ollama_resp(ollama_msg(calls=[c])) for c in calls] + [ollama_resp(ollama_msg("bitti"))]
        with mock.patch("requests.post", Sequence(*seq)):
            return Agent(cfg).ask([{"role": "user", "content": "x"}], confirm=confirm)

    def reminders(self):
        return run_tool("list_reminders", {})["adet"]

    def test_denied_action_does_not_run(self):
        cfg = fresh_cfg(confirm_tools=["set_reminder"])
        asked = []
        self._run(cfg, [("set_reminder", {"message": "x", "minutes_from_now": 5})],
                  lambda t: (asked.append(t), False)[1])
        self.assertEqual(len(asked), 1)
        self.assertEqual(self.reminders(), 0)

    def test_approved_action_runs(self):
        cfg = fresh_cfg(confirm_tools=["set_reminder"])
        self._run(cfg, [("set_reminder", {"message": "x", "minutes_from_now": 5})], lambda t: True)
        self.assertEqual(self.reminders(), 1)

    def test_no_callback_means_denied(self):
        cfg = fresh_cfg(confirm_tools=["set_reminder"])
        self._run(cfg, [("set_reminder", {"message": "x", "minutes_from_now": 5})], None)
        self.assertEqual(self.reminders(), 0)

    def test_unlisted_action_needs_no_confirmation(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []
        self._run(cfg, [("set_reminder", {"message": "x", "minutes_from_now": 5})],
                  lambda t: (asked.append(t), False)[1])
        self.assertEqual(asked, [])
        self.assertEqual(self.reminders(), 1)

    def test_action_after_web_content_requires_confirmation(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            self._run(cfg, [("web_search", {"query": "x"}),
                            ("set_reminder", {"message": "x", "minutes_from_now": 5})],
                      lambda t: (asked.append(t), False)[1])
        self.assertEqual(len(asked), 1)
        self.assertIn("İnternetten", asked[0])
        self.assertEqual(self.reminders(), 0)

    def test_untrusted_gate_can_be_disabled(self):
        cfg = fresh_cfg(confirm_tools=[], confirm_after_untrusted=False)
        asked = []
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            self._run(cfg, [("web_search", {"query": "x"}),
                            ("set_reminder", {"message": "x", "minutes_from_now": 5})],
                      lambda t: (asked.append(t), False)[1])
        self.assertEqual(asked, [])
        self.assertEqual(self.reminders(), 1)

    def test_taint_resets_between_questions(self):
        cfg = fresh_cfg(confirm_tools=[])
        agent = Agent(cfg)
        asked = []
        confirm = lambda t: (asked.append(t), False)[1]
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            with mock.patch("requests.post", Sequence(ollama_resp(ollama_msg(calls=[("web_search", {"query": "x"})])),
                                                      ollama_resp(ollama_msg("ok")))):
                agent.ask([{"role": "user", "content": "ara"}], confirm=confirm)
        with mock.patch("requests.post", Sequence(
                ollama_resp(ollama_msg(calls=[("set_reminder", {"message": "x", "minutes_from_now": 5})])),
                ollama_resp(ollama_msg("ok")))):
            agent.ask([{"role": "user", "content": "hatırlat"}], confirm=confirm)
        self.assertEqual(asked, [])                       # yeni soruda 'kirli' durum sıfırlanmış olmalı

    def test_focus_mode_after_web_content_requires_confirmation(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            self._run(cfg, [("web_search", {"query": "x"}),
                            ("focus_mode", {"action": "start", "minutes": 25})],
                      lambda t: (asked.append(t), False)[1])
        self.assertEqual(len(asked), 1)
        self.assertFalse(run_tool("focus_mode", {"action": "status"})["aktif"])

    def test_focus_mode_runs_without_confirmation_in_a_normal_turn(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []
        self._run(cfg, [("focus_mode", {"action": "start", "minutes": 25})],
                  lambda t: (asked.append(t), False)[1])
        self.assertEqual(asked, [])
        self.assertTrue(run_tool("focus_mode", {"action": "status"})["aktif"])

    def test_todo_changes_after_web_content_require_confirmation(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            self._run(cfg, [("web_search", {"query": "x"}), ("add_todo", {"text": "şüpheli iş"})],
                      lambda t: (asked.append(t), False)[1])
        self.assertEqual(len(asked), 1)
        self.assertIn("Yapılacaklara ekleyeyim mi", asked[0])
        self.assertEqual(run_tool("list_todos", {"scope": "all"})["adet"], 0)

    def test_listing_todos_after_web_content_needs_no_confirmation(self):
        cfg = fresh_cfg(confirm_tools=[])
        asked = []
        with mock.patch("maskot.tools.web._ddgs_client", lambda: FakeDDGS()):
            self._run(cfg, [("web_search", {"query": "x"}), ("list_todos", {"scope": "open"})],
                      lambda t: (asked.append(t), False)[1])
        self.assertEqual(asked, [])

    def test_todo_tools_run_in_a_normal_turn(self):
        cfg = fresh_cfg(confirm_tools=[])
        self._run(cfg, [("add_todo", {"text": "rapor yaz"}), ("complete_todo", {"query": "rapor"})], None)
        res = run_tool("list_todos", {"scope": "all"})
        self.assertEqual([(g["metin"], g["tamam"]) for g in res["gorevler"]], [("rapor yaz", True)])

    @unittest.skipIf(sys.platform.startswith("win"), "Linux/macOS 'sleep' süreciyle")
    def test_close_application_is_confirmed_by_default(self):
        import subprocess, time
        cfg = fresh_cfg()
        proc = subprocess.Popen(["sleep", "300"])
        time.sleep(0.4)
        try:
            self._run(cfg, [("close_application", {"name": "sleep"})], lambda t: False)
            self.assertIsNone(proc.poll(), "reddedildi, süreç çalışmaya devam etmeli")
            self._run(cfg, [("close_application", {"name": "sleep"})], lambda t: True)
            time.sleep(0.4)
            self.assertIsNotNone(proc.poll(), "onaylandı, süreç kapanmalı")
        finally:
            proc.kill()


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fresh_cfg(backend="gemini", gemini_api_key="anahtar")

    def test_tool_loop_and_headers(self):
        post = Sequence(gemini_resp([{"functionCall": {"name": "get_system_status", "args": {}}}]),
                        gemini_resp([{"text": "Gemini: her şey yolunda"}]))
        with mock.patch("requests.post", post):
            out = Agent(self.cfg).ask([{"role": "user", "content": "RAM"}])
        self.assertEqual(out, "Gemini: her şey yolunda")
        self.assertEqual(post.calls[0]["headers"]["x-goog-api-key"], "anahtar")
        self.assertIn("functionDeclarations", json.dumps(post.calls[0]["json"]["tools"]))
        last = post.calls[1]["json"]["contents"][-1]
        self.assertIn("functionResponse", last["parts"][0])

    def test_missing_key(self):
        cfg = fresh_cfg(backend="gemini", gemini_api_key="")
        with self.assertRaises(AgentError):
            Agent(cfg).ask([{"role": "user", "content": "x"}])

    def test_retries_on_503_then_succeeds(self):
        post = Sequence(FakeResp({"error": {"message": "overloaded"}}, status=503),
                        gemini_resp([{"text": "tamam"}]))
        with mock.patch("requests.post", post), mock.patch("time.sleep") as slept:
            out = Agent(self.cfg).ask([{"role": "user", "content": "x"}])
        self.assertEqual(out, "tamam")
        slept.assert_called()

    def test_persistent_503_gives_friendly_error(self):
        cfg = fresh_cfg(backend="gemini", gemini_api_key="anahtar", gemini_fallback_models="")
        post = Sequence(*[FakeResp({"error": {"message": "overloaded"}}, status=503)] * 3)
        with mock.patch("requests.post", post), mock.patch("time.sleep"):
            with self.assertRaises(AgentError) as cm:
                Agent(cfg).ask([{"role": "user", "content": "x"}])
        self.assertIn("yoğun", str(cm.exception))
        self.assertIn("Ollama", str(cm.exception), "kullanıcıya çıkış yolu söylenmeli")
        self.assertEqual(len(post.calls), 3)

    def test_streaming_sse_pieces(self):
        def sse(text):
            return ("data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]})).encode()
        post = Sequence(FakeResp({}, lines=[sse("Mer"), sse("haba "), sse("dünya")]))
        pieces = []
        with mock.patch("requests.post", post):
            out = Agent(self.cfg).ask([{"role": "user", "content": "selam"}], on_text=pieces.append)
        self.assertEqual(out, "Merhaba dünya")
        self.assertEqual("".join(pieces), "Merhaba dünya")
        self.assertIn("streamGenerateContent", post.calls[0]["url"])


class GeminiOverloadTests(unittest.TestCase):
    """Gemini yoğunken: yeniden deneme, yedek modele geçiş, durum bildirimi, iptal, zaman aşımları."""

    def setUp(self):
        self.cfg = fresh_cfg(backend="gemini", gemini_api_key="anahtar", gemini_model="ana",
                             gemini_fallback_models="yedek1, yedek2")
        self.statuses = []
        sleeper = mock.patch("time.sleep")
        sleeper.start()
        self.addCleanup(sleeper.stop)

    def busy(self, n=3):
        return [FakeResp({"error": {"message": "overloaded"}}, status=503) for _ in range(n)]

    def ask(self, *responses, **kw):
        post = Sequence(*responses)
        with mock.patch("requests.post", post):
            out = Agent(self.cfg).ask([{"role": "user", "content": "x"}], on_status=self.statuses.append, **kw)
        return out, post

    def test_switches_to_fallback_and_reports_progress(self):
        out, post = self.ask(*self.busy(), gemini_resp([{"text": "Yedek modelden merhaba"}]))
        self.assertEqual(out, "Yedek modelden merhaba")
        models = [c["url"].split("/models/")[1].split(":")[0] for c in post.calls]
        self.assertEqual(models, ["ana", "ana", "ana", "yedek1"])
        self.assertEqual(self.statuses, ["Gemini yoğun, yeniden deniyorum (2/3)…", "Gemini yoğun, yeniden deniyorum (3/3)…",
                                         "ana yanıt vermiyor, yedek1 modeline geçiyorum…"])

    def test_fallback_model_is_kept_for_the_following_tool_rounds(self):
        out, post = self.ask(*self.busy(), gemini_resp([{"functionCall": {"name": "get_system_status", "args": {}}}]),
                             gemini_resp([{"text": "Tamam"}]))
        self.assertEqual(out, "Tamam")
        models = [c["url"].split("/models/")[1].split(":")[0] for c in post.calls]
        self.assertEqual(models[3:], ["yedek1", "yedek1"], "ikinci tur yine bozuk ana modele gitmemeli")

    def test_unavailable_fallback_is_skipped_but_primary_404_is_an_error(self):
        out, post = self.ask(*self.busy(), FakeResp({"error": {"message": "not found"}}, status=404),
                             gemini_resp([{"text": "ikinci yedek"}]))
        self.assertEqual(out, "ikinci yedek")
        self.assertIn("/models/yedek2:", post.calls[-1]["url"])
        with self.assertRaises(AgentError) as cm:
            self.ask(FakeResp({"error": {"message": "model retired"}}, status=404))
        self.assertIn("404", str(cm.exception))
        self.assertIn("model retired", str(cm.exception))

    def test_all_models_failing_lists_them_and_suggests_ollama(self):
        with self.assertRaises(AgentError) as cm:
            self.ask(*self.busy(9))
        msg = str(cm.exception)
        for name in ("ana", "yedek1", "yedek2"):
            self.assertIn(name, msg)
        self.assertIn("Ollama", msg)

    def test_timeouts_are_retried_like_503(self):
        out, post = self.ask(requests.exceptions.ReadTimeout(), requests.exceptions.ReadTimeout(),
                             gemini_resp([{"text": "geç de olsa"}]))
        self.assertEqual(out, "geç de olsa")
        self.assertEqual(len(post.calls), 3)

    def test_connection_errors_are_not_retried(self):
        with mock.patch("requests.post", Sequence(requests.exceptions.ConnectionError("kopuk"))):
            with self.assertRaises(AgentError) as cm:
                Agent(self.cfg).ask([{"role": "user", "content": "x"}])
        self.assertIn("ulaşamadım", str(cm.exception))

    def test_cancelling_stops_the_retries(self):
        post = Sequence(*self.busy(9))
        with mock.patch("requests.post", post):
            with self.assertRaises(AgentError) as cm:
                Agent(self.cfg).ask([{"role": "user", "content": "x"}], cancelled=lambda: len(post.calls) >= 1)
        self.assertIn("iptal", str(cm.exception))
        self.assertEqual(len(post.calls), 1)

    def test_request_timeouts(self):
        _, post = self.ask(gemini_resp([{"text": "a"}]))
        self.assertEqual(post.calls[0]["timeout"], (10, 120.0))
        sse = ("data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "a"}]}}]})).encode()
        post2 = Sequence(FakeResp({}, lines=[sse]))
        with mock.patch("requests.post", post2):
            Agent(self.cfg).ask([{"role": "user", "content": "x"}], on_text=lambda t: None)
        self.assertEqual(post2.calls[0]["timeout"], (10, 45.0), "akışta ilk bayt için 45 sn yeter")

    def test_hanging_model_is_abandoned_within_its_budget(self):
        clock, calls = [0.0], []

        def post(url, **kw):
            calls.append((url, kw["timeout"]))
            if "/models/ana:" in url:
                clock[0] += kw["timeout"][1]                       # istek tüm süreyi bekleyip zaman aşımına uğradı
                raise requests.exceptions.ReadTimeout()
            return gemini_resp([{"text": "yedekten"}])
        with mock.patch("requests.post", post), mock.patch.object(Agent, "_now", staticmethod(lambda: clock[0])):
            out = Agent(self.cfg).ask([{"role": "user", "content": "x"}], on_status=self.statuses.append)
        self.assertEqual(out, "yedekten")
        ana = [c for c in calls if "/models/ana:" in c[0]]
        self.assertLessEqual(len(ana), 2, "donuk model 60 sn bütçesini aşmamalı")
        self.assertEqual(ana[0][1], (10, 120.0))
        if len(ana) > 1:
            self.assertLessEqual(ana[1][1][1], 15.0, "ikinci denemeye kalan süre verilir")
        self.assertLessEqual(clock[0], 125.0)
        self.assertIn("yedek1", calls[-1][0])

    def test_total_budget_stops_the_whole_chain(self):
        clock, calls = [0.0], []

        def post(url, **kw):
            calls.append(url)
            clock[0] += 70                                         # her istek çok uzun sürüyor
            raise requests.exceptions.ReadTimeout()
        with mock.patch("requests.post", post), mock.patch.object(Agent, "_now", staticmethod(lambda: clock[0])):
            with self.assertRaises(AgentError) as cm:
                Agent(self.cfg).ask([{"role": "user", "content": "x"}])
        self.assertIn("yoğun", str(cm.exception))
        self.assertLess(len(calls), 9, "toplam bütçe dolunca denemeler durmalı")
        self.assertLessEqual(clock[0], 150 + 70 * 2)

    def test_model_chain_helper(self):
        from maskot.config import gemini_models
        self.assertEqual(gemini_models("a", "b, c;d\ne, a, "), ["a", "b", "c", "d", "e"])
        self.assertEqual(gemini_models("a", ["b", "a", " c "]), ["a", "b", "c"])
        self.assertEqual(gemini_models("a", None), ["a"])
        self.assertEqual(gemini_models("", ""), [])


if __name__ == "__main__":
    unittest.main()
