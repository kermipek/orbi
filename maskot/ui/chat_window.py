"""Orbi için geniş sohbet penceresi."""
from __future__ import annotations

from datetime import datetime

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QPlainTextEdit, QVBoxLayout, QInputDialog, QMessageBox)


class ChatWindow(QDialog):
    def __init__(self, owner):
        super().__init__(owner, Qt.Window)
        self.owner = owner
        self.setWindowTitle("Orbi | Sohbet")
        self.resize(620, 680)
        self.setMinimumSize(460, 420)
        self.setStyleSheet("""
            QDialog { background:#07131f; color:#e6f8ff; }
            QLabel { color:#8deaff; font-size:12px; font-weight:600; }
            QComboBox, QLineEdit { background:#0d2232; color:#e9faff; border:1px solid #24566b; border-radius:10px; padding:10px; }
            QPushButton { background:#10384b; color:#b9f4ff; border:1px solid #287c96; border-radius:10px; padding:9px 14px; }
            QPushButton:hover { background:#16516a; }
            QPlainTextEdit { background:#091b29; color:#e4f6ff; border:1px solid #1b465b; border-radius:12px; padding:12px; selection-background-color:#17617a; font-size:13px; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        top = QHBoxLayout()
        title = QLabel("ORBI  /  CHAT INTERFACE")
        self.sessions = QComboBox()
        self.sessions.addItem("Aktif sohbet")
        self.sessions.currentIndexChanged.connect(self._show_session)
        self.plan_btn = QPushButton("✦ Görev Planla")
        self.plan_btn.clicked.connect(self._plan_task)
        self.tasks_btn = QPushButton("▤ Görev Merkezi")
        self.tasks_btn.clicked.connect(self._open_tasks)
        self.new_btn = QPushButton("＋ Yeni sohbet")
        self.new_btn.clicked.connect(self._new_chat)
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(self.sessions)
        top.addWidget(self.plan_btn)
        top.addWidget(self.tasks_btn)
        top.addWidget(self.new_btn)
        root.addLayout(top)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText("Orbi ile sohbetin burada görünecek…")
        root.addWidget(self.transcript, 1)
        bottom = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Orbi'ye bir mesaj yaz…")
        self.entry.returnPressed.connect(self._send)
        self.send_btn = QPushButton("Gönder  ➤")
        self.send_btn.clicked.connect(self._send)
        bottom.addWidget(self.entry, 1)
        bottom.addWidget(self.send_btn)
        root.addLayout(bottom)
        self.status = QLabel("HAZIR")
        root.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(250)
        self.refresh()

    def _open_tasks(self):
        from .task_center import TaskCenter
        dlg = TaskCenter(self.owner.task_engine, self)
        dlg.exec_()

    def _plan_task(self):
        if self.owner._busy:
            QMessageBox.information(self, "Orbi", "Önce devam eden işlemin tamamlanmasını bekle.")
            return
        task, ok = QInputDialog.getMultiLineText(self, "Yeni görev", "Orbi'den ne yapmasını istiyorsun?", self.entry.text())
        if not ok or not task.strip():
            return
        self.plan_btn.setEnabled(False)
        self.status.setText("GÖREV PLANI HAZIRLANIYOR…")
        from .task_planner import PlanWorker, PlanPreviewDialog
        self._plan_worker = PlanWorker(self.owner.cfg, task.strip(), self)
        def failed(message):
            self.plan_btn.setEnabled(True); self.status.setText("ÇEVRİM İÇİ")
            QMessageBox.warning(self, "Görev planı oluşturulamadı", message)
        def ready(summary, steps):
            self.plan_btn.setEnabled(True); self.status.setText("ÇEVRİM İÇİ")
            dlg = PlanPreviewDialog(summary, steps, self)
            if dlg.exec_() == QDialog.Accepted and dlg.approved:
                self.owner._next_task_plan = steps
                self.entry.setText(task.strip())
                self._send()
        self._plan_worker.failed.connect(failed)
        self._plan_worker.ready.connect(ready)
        self._plan_worker.start()

    def _send(self):
        text = self.entry.text().strip()
        if not text or self.owner._busy:
            return
        self.entry.clear()
        self.owner.input.setText(text)
        self.owner._send()
        self.entry.setFocus()
        self.refresh()

    def refresh(self):
        if self.sessions.currentIndex() != 0:
            return
        rows = []
        for msg in self.owner.history:
            role = "SEN" if msg.get("role") == "user" else "ORBI"
            rows.append(f"{role}\n{msg.get('content', '')}\n")
        if self.owner._busy and self.owner._stream_buf:
            rows.append("ORBI  /  YANITLIYOR\n" + self.owner._stream_buf)
        content = "\n────────────────────────────────────────\n".join(rows)
        if self.transcript.toPlainText() != content:
            bar = self.transcript.verticalScrollBar()
            at_bottom = bar.value() >= bar.maximum() - 8
            self.transcript.setPlainText(content)
            if at_bottom:
                bar.setValue(bar.maximum())
        self.status.setText("YANIT HAZIRLANIYOR…" if self.owner._busy else "ÇEVRİM İÇİ")
        self.send_btn.setEnabled(not self.owner._busy)
        self.entry.setEnabled(not self.owner._busy)

    def _new_chat(self):
        if self.owner._busy:
            self.status.setText("Önce devam eden yanıtın tamamlanmasını bekle.")
            return
        self.owner.archive_current_chat()
        self.owner.clear_history(silent=True)
        self.sessions.setCurrentIndex(0)
        self.refresh()
        self.entry.setFocus()

    def reload_sessions(self):
        self.sessions.blockSignals(True)
        self.sessions.clear()
        self.sessions.addItem("Aktif sohbet")
        for item in reversed(self.owner.chat_sessions):
            self.sessions.addItem(item.get("title", "Önceki sohbet"))
        self.sessions.blockSignals(False)

    def _show_session(self, index):
        if index == 0:
            self.refresh()
            return
        item = list(reversed(self.owner.chat_sessions))[index - 1]
        lines = []
        for msg in item.get("messages", []):
            role = "SEN" if msg.get("role") == "user" else "ORBI"
            lines.append(f"{role}\n{msg.get('content', '')}")
        self.transcript.setPlainText("\n\n────────────────────────────────────────\n\n".join(lines))
        self.status.setText("ÖNCEKİ SOHBET  /  SALT OKUNUR")
