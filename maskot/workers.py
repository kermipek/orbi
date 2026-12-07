"""Arka plan iş parçacıkları: LLM sohbeti (LLMWorker) ve slash komutları (CommandWorker)."""

from __future__ import annotations

import threading
from typing import List

from PyQt5.QtCore import pyqtSignal, QThread

from .agent import Agent, AgentError
from .constants import log
from .slash import format_tool_result
from .tools.registry import run_tool


class LLMWorker(QThread):
    """LLM çağrısını arayüzü dondurmadan arka planda yürütür."""
    reply = pyqtSignal(str)
    failed = pyqtSignal(str)
    tool_called = pyqtSignal(str)
    confirm_requested = pyqtSignal(str)
    partial = pyqtSignal(str)                 # akan yanıt parçası
    stream_reset = pyqtSignal()               # akan metni sil (araç çağrısı geliyor)
    status = pyqtSignal(str)                  # bekleme durumu (yeniden deneme, yedek modele geçiş)

    def __init__(self, agent: Agent, history: List[dict], parent=None) -> None:
        super().__init__(parent)
        self._agent = agent
        self._history = history
        self._answer_event = threading.Event()
        self._answer = False
        self.cancelled = False

    def cancel(self) -> None:
        """İsteği bırakır: yeniden denemeler durur, sonuç yayılmaz. Onay bekliyorsa onu da reddeder."""
        self.cancelled = True
        self.answer(False)

    def ask_user(self, text: str) -> bool:
        """Arka plan thread'inden çağrılır; kullanıcı arayüzde yanıtlayana kadar (en çok 60 sn) bekler."""
        self._answer = False
        self._answer_event.clear()
        self.confirm_requested.emit(text)
        self._answer_event.wait(timeout=60)
        return self._answer

    def answer(self, ok: bool) -> None:
        self._answer = bool(ok)
        self._answer_event.set()

    def run(self) -> None:
        try:
            text = self._agent.ask(self._history, on_tool=self.tool_called.emit, confirm=self.ask_user,
                                   on_text=self.partial.emit, on_reset=self.stream_reset.emit,
                                   on_status=self.status.emit, cancelled=lambda: self.cancelled)
            if not self.cancelled:
                self.reply.emit(text)
        except AgentError as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
        except Exception as exc:  # beklenmeyen her şey
            log.exception("LLM çalışırken hata")
            if not self.cancelled:
                self.failed.emit(f"Beklenmeyen hata: {exc}")


class CommandWorker(QThread):
    """Slash komutuyla istenen aracı (model olmadan) arka planda çalıştırır; ses gibi COM işleri GUI thread'inde yapılmasın."""
    done = pyqtSignal(str)

    def __init__(self, name: str, args: dict, parent=None) -> None:
        super().__init__(parent)
        self._name = name
        self._args = args

    def run(self) -> None:
        try:
            self.done.emit(format_tool_result(self._name, run_tool(self._name, self._args)))
        except Exception as exc:  # noqa: BLE001
            log.exception("Komut çalışırken hata")
            self.done.emit(f"⚠ Komut başarısız: {exc}")
