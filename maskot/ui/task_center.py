"""Orbi görev merkezi: geçmiş görevler ve adım günlükleri."""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout


class TaskCenter(QDialog):
    def __init__(self, engine, parent=None):
        super().__init__(parent, Qt.Window)
        self.engine = engine
        self.setWindowTitle("Orbi | Görev Merkezi")
        self.resize(760, 520)
        self.setMinimumSize(620, 420)
        self.setStyleSheet("""
            QDialog { background:#07131f; color:#e6f8ff; }
            QLabel { color:#8deaff; font-size:12px; font-weight:600; }
            QListWidget, QPlainTextEdit { background:#091b29; color:#e4f6ff; border:1px solid #1b465b; border-radius:10px; padding:9px; }
            QPushButton { background:#10384b; color:#b9f4ff; border:1px solid #287c96; border-radius:9px; padding:8px 13px; }
            QPushButton:hover { background:#16516a; }
        """)
        root = QVBoxLayout(self)
        head = QHBoxLayout()
        head.addWidget(QLabel("ORBI  /  TASK CONTROL"))
        head.addStretch(1)
        refresh = QPushButton("↻ Yenile")
        refresh.clicked.connect(self.reload)
        head.addWidget(refresh)
        root.addLayout(head)
        split = QSplitter(Qt.Horizontal)
        self.items = QListWidget()
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("Bir görev seç…")
        split.addWidget(self.items)
        split.addWidget(self.details)
        split.setSizes([270, 460])
        root.addWidget(split, 1)
        foot = QLabel("Görevler ve araç adımları bu bilgisayarda yerel olarak saklanır.")
        root.addWidget(foot)
        self.items.currentRowChanged.connect(self.show_task)
        self.reload()

    def reload(self):
        self.tasks = self.engine.all()
        self.items.clear()
        for task in self.tasks:
            status = {"running": "● ÇALIŞIYOR", "completed": "✓ TAMAMLANDI", "failed": "! HATA", "cancelled": "Ⅱ İPTAL"}.get(task.get("status"), task.get("status", ""))
            self.items.addItem(f"{status}  ·  {task.get('title', 'Görev')[:42]}")
        if self.tasks:
            self.items.setCurrentRow(0)
        else:
            self.details.setPlainText("Henüz görev kaydı yok. Orbi'ye bir iş verdiğinde burada adımlarını takip edebilirsin.")

    def show_task(self, row):
        if row < 0 or row >= len(self.tasks):
            return
        task = self.tasks[row]
        lines = [task.get("title", "Görev"), "=" * 48,
                 f"Durum: {task.get('status', '-')}",
                 f"Başlangıç: {task.get('created_at', '-')}", "", "İŞLEM ADIMLARI"]
        for i, step in enumerate(task.get("steps", []), 1):
            mark = "✓" if step.get("status") == "completed" else ("●" if step.get("status") == "running" else ("○" if step.get("status") == "planned" else "!"))
            suffix = " (planlandı)" if step.get("status") == "planned" else ""
            lines.append(f"{i}. {mark} {step.get('label', '')}{suffix}")
            if step.get("detail"):
                lines.append(f"   {step['detail']}")
        if not task.get("steps"):
            lines.append("Bu istekte araç adımı kaydedilmedi; Orbi doğrudan yanıt verdi.")
        if task.get("summary"):
            lines += ["", "SONUÇ", task["summary"]]
        self.details.setPlainText("\n".join(lines))
