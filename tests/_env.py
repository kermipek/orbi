"""Test ortamı: gerçek kullanıcı klasörüne dokunmadan, geçici bir HOME ile çalışır.

Bu dosya, `maskot` paketinden ÖNCE içe aktarılmalıdır (APP_DIR içe aktarma anında hesaplanır).
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

if "MASKOT_TEST_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="maskot_test_")
    os.environ["MASKOT_TEST_HOME"] = _home
    atexit.register(shutil.rmtree, _home, ignore_errors=True)
HOME = os.environ["MASKOT_TEST_HOME"]
os.environ["HOME"] = HOME
os.environ["USERPROFILE"] = HOME
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for _k in ("GEMINI_API_KEY", "OLLAMA_MODEL", "OLLAMA_HOST", "AI_MASKOT_BACKEND"):
    os.environ.pop(_k, None)

from maskot import constants  # noqa: E402
from maskot.config import Config  # noqa: E402


_APP = None   # QApplication'ı yaşatır (yerel değişken olursa çöp toplayıcı siler)


def qapp():
    global _APP
    from PyQt5.QtWidgets import QApplication
    _APP = QApplication.instance() or QApplication([])
    return _APP


def stop_timers(widget=None) -> None:
    """Bir pencerenin (veya tüm açık pencerelerin) zamanlayıcılarını durdurur; kapanışta silinmiş nesne hatasını önler."""
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QApplication
    targets = [widget] if widget is not None else list(QApplication.topLevelWidgets())
    for w in targets:
        try:
            for t in w.findChildren(QTimer):
                t.stop()
        except RuntimeError:
            pass


def _shutdown_qt() -> None:
    if _APP is not None:
        stop_timers()
        for w in list(_APP.topLevelWidgets()):
            try:
                w.close()
            except RuntimeError:
                pass
        _APP.processEvents()


atexit.register(_shutdown_qt)


def pump(cond, timeout: float = 8.0) -> bool:
    """Olay döngüsünü işleterek koşul sağlanana kadar bekler."""
    app = qapp()
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)
        if cond():
            return True
    app.processEvents()
    return bool(cond())


def reset_state() -> None:
    """Kalıcı dosyaları (ayar, hafıza, hatırlatıcı, geçmiş) sıfırlar."""
    for p in (constants.CONFIG_PATH, constants.MEMORY_PATH, constants.REMINDERS_PATH, constants.HISTORY_PATH,
              constants.FOCUS_PATH, constants.TODOS_PATH, constants.DAILY_STATE_PATH):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def fresh_cfg(**overrides) -> Config:
    reset_state()
    cfg = Config()
    if overrides:
        cfg.update(overrides)
    constants.RUNTIME["cfg"] = cfg
    return cfg


class FakeResp:
    """requests.Response benzeri sahte yanıt (hem json() hem iter_lines() destekler)."""

    def __init__(self, payload=None, status: int = 200, lines=None, text: str = ""):
        self._payload = payload
        self.status_code = status
        self._lines = lines or []
        self.text = text or json.dumps(payload if payload is not None else {})

    def json(self):
        return self._payload

    def iter_lines(self):
        yield from self._lines

    def close(self):
        pass


def ollama_msg(content: str = "", calls=None) -> dict:
    msg = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = [{"function": {"name": n, "arguments": a}} for n, a in calls]
    return msg


def ollama_resp(msg: dict, chunks=None) -> FakeResp:
    """Akışsız (json) ve akışlı (NDJSON) kullanımı birlikte karşılayan Ollama yanıtı."""
    if chunks:
        lines = [json.dumps({"message": {"role": "assistant", "content": c}}).encode() for c in chunks]
        lines.append(json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}).encode())
    else:
        lines = [json.dumps({"message": msg, "done": True}).encode()]
    return FakeResp({"message": msg}, lines=lines)


def gemini_resp(parts: list) -> FakeResp:
    data = {"candidates": [{"content": {"role": "model", "parts": parts}}]}
    sse = ("data: " + json.dumps(data)).encode()
    return FakeResp(data, lines=[sse])


class Sequence:
    """requests.post yerine geçen, yanıtları sırayla veren ve istekleri kaydeden çağrılabilir."""

    def __init__(self, *responses):
        self._it = iter(responses)
        self.calls = []

    def __call__(self, url, **kwargs):
        self.calls.append({"url": url, **kwargs})
        try:
            r = next(self._it)
        except StopIteration:
            raise AssertionError("Beklenenden fazla HTTP isteği yapıldı: " + url)
        if isinstance(r, Exception):
            raise r
        return r
