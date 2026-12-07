"""Onay satırı bileşeni (Onayla / Reddet)."""

from __future__ import annotations

from PyQt5.QtCore import pyqtSignal, Qt
from PyQt5.QtWidgets import QHBoxLayout, QPushButton, QWidget


class ConfirmBar(QWidget):
    """Onay isteyen işlemler için 'Onayla / Reddet' düğmeleri (robot temasında)."""
    answered = pyqtSignal(bool)

    YES = ("QPushButton{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #6fe6ff,stop:1 #0a58d2);"
           "color:white;border:1px solid rgba(255,255,255,110);border-radius:16px;padding:6px 20px;"
           "font-size:13px;font-weight:600;}"
           "QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #9bf0ff,stop:1 #1a6cf0);}"
           "QPushButton:pressed{background:#0a4cb8;}")
    NO = ("QPushButton{background:#121c52;color:#d6e8ff;border:1px solid rgba(47,208,255,150);"
          "border-radius:16px;padding:6px 20px;font-size:13px;}"
          "QPushButton:hover{background:#1c2b78;}QPushButton:pressed{background:#0d1540;}")

    def __init__(self) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.setFixedHeight(40)                              # yükseklik sabit: pencere hesabı kayma yapmasın
        self.yes = QPushButton("✓  Onayla")
        self.no = QPushButton("✕  Reddet")
        for btn, style in ((self.yes, self.YES), (self.no, self.NO)):
            btn.setStyleSheet(style)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setFixedHeight(34)
            lay.addWidget(btn)
        self.yes.clicked.connect(lambda: self.answered.emit(True))
        self.no.clicked.connect(lambda: self.answered.emit(False))
