"""Konuşma balonu bileşeni (kayan, kopyalama düğmeli)."""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import pyqtSignal, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QLinearGradient
from PyQt5.QtWidgets import (
    QApplication, QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from ..constants import IS_WIN


class BubbleLabel(QWidget):
    """Altında küçük bir kuyruğu olan konuşma balonu.

    Uzun metinde kaydırma çubuğu çıkar; copyable=True ise altta 'Kopyala' düğmesi gösterilir.
    """
    TAIL = 10
    MAX_W = 326
    MAX_TEXT_H = 190            # bundan uzun metin kaydırılır
    PAD_X = 12
    SB_W = 9                    # kaydırma çubuğu için ayrılan genişlik
    hovered = pyqtSignal(bool)

    COPY_STYLE = ("QPushButton{background:rgba(29,190,224,22);color:#8cecff;border:1px solid rgba(91,220,255,105);"
                  "border-radius:9px;font-size:10px;font-weight:600;padding:2px 9px;}"
                  "QPushButton:hover{background:rgba(39,205,238,48);border:1px solid #65eaff;}"
                  "QPushButton:pressed{background:rgba(39,205,238,75);}")
    SCROLL_STYLE = ("QScrollArea{background:transparent;border:none;}"
                    "QScrollArea > QWidget > QWidget{background:transparent;}"
                    "QScrollBar:vertical{background:transparent;width:6px;margin:0;}"
                    "QScrollBar::handle:vertical{background:#b9c6ee;border-radius:3px;min-height:24px;}"
                    "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
                    "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}")

    def __init__(self) -> None:
        super().__init__()
        self._font = QFont("Segoe UI" if IS_WIN else "Sans Serif", 10)
        self._text = ""

        self.label = QLabel()
        self.label.setFont(self._font)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)               # model çıktısı HTML olarak yorumlanmasın
        self.label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.label.setStyleSheet("color:#e4f7ff; background:transparent;")
        self.label.setTextInteractionFlags(Qt.NoTextInteraction)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(self.SCROLL_STYLE)
        self.scroll.setWidget(self.label)
        self.scroll.viewport().setAutoFillBackground(False)

        self.copy_btn = QPushButton("⧉  KOPYALA")
        self.copy_btn.setStyleSheet(self.COPY_STYLE)
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setFocusPolicy(Qt.NoFocus)
        self.copy_btn.setFixedSize(91, 23)
        self.copy_btn.clicked.connect(self._copy)
        self.copy_btn.hide()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(self.PAD_X, 9, self.PAD_X, 7 + self.TAIL)
        lay.setSpacing(4)
        lay.addWidget(self.scroll)
        lay.addWidget(self.copy_btn, 0, Qt.AlignRight)

    @staticmethod
    def _wrapped_h(fm: QFontMetrics, text: str, width: int) -> int:
        return fm.boundingRect(0, 0, max(20, width), 100000, Qt.TextWordWrap, text).height() + 2

    def set_text(self, text: str, copyable: bool = False, follow: bool = False,
                 copy_text: Optional[str] = None) -> None:
        """follow=True: metin uzunsa en alta kaydır (akış sırasında); aksi halde en üstten başla.
        copy_text: 'Kopyala' düğmesinin panoya alacağı (kısaltılmamış) metin."""
        self.ensurePolished()
        self._text = text if copy_text is None else copy_text
        fm = QFontMetrics(self._font)
        advance = getattr(fm, "horizontalAdvance", fm.width)
        widest = max((advance(line) for line in text.split("\n")), default=0)
        width = max(90, min(self.MAX_W, widest + 2 * self.PAD_X + 8))
        inner = width - 2 * self.PAD_X

        text_w = inner
        text_h = self._wrapped_h(fm, text, text_w)
        view_h = text_h
        if text_h > self.MAX_TEXT_H:                         # kaydırma gerekiyor: çubuğa yer aç
            text_w = inner - self.SB_W
            text_h = self._wrapped_h(fm, text, text_w)
            view_h = self.MAX_TEXT_H

        self.label.setText(text)
        self.label.setFixedSize(text_w, text_h)
        self.scroll.setFixedSize(inner, view_h)
        self.copy_btn.setText("⧉  KOPYALA")
        self.copy_btn.setVisible(copyable)
        self.layout().invalidate()
        self.setFixedSize(self.layout().sizeHint())

        bar = self.scroll.verticalScrollBar()
        # kaydırma aralığı pencere gösterilince güncellenir; bu yüzden olay döngüsüne bırak
        def _scroll() -> None:
            try:
                bar.setValue(bar.maximum() if follow else 0)
            except RuntimeError:       # pencere kapanırken kaydırma çubuğu zaten silinmiş olabilir
                pass

        QTimer.singleShot(0, _scroll)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self._text)
        self.copy_btn.setText("✓ Kopyalandı")

        def _restore() -> None:
            try:
                self.copy_btn.setText("⧉  KOPYALA")
            except RuntimeError:       # pencere kapanmış olabilir
                pass

        QTimer.singleShot(1500, _restore)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(False)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        body = QRectF(2.0, 2.0, w - 4, h - self.TAIL - 4)
        path = QPainterPath()
        path.addRoundedRect(body, 15, 15)
        tail = QPainterPath()
        cx = w / 2.0
        tail.moveTo(cx - 10, body.bottom() - 1)
        tail.lineTo(cx, h - 2)
        tail.lineTo(cx + 10, body.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)

        # Soft cyan HUD glow, kept subtle so the text remains the focus.
        p.setBrush(Qt.NoBrush)
        for width, alpha in ((5.0, 16), (2.5, 24)):
            glow = QColor(54, 211, 245, alpha)
            p.setPen(QPen(glow, width))
            p.drawPath(path)

        fill = QLinearGradient(0, body.top(), 0, body.bottom())
        fill.setColorAt(0.0, QColor(12, 30, 43, 247))
        fill.setColorAt(1.0, QColor(5, 16, 27, 250))
        p.setPen(QPen(QColor(91, 220, 255, 190), 1.25))
        p.setBrush(fill)
        p.drawPath(path)

        # Fine inner highlight gives the panel a glass-like edge.
        p.setPen(QPen(QColor(190, 246, 255, 35), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(body.adjusted(2, 2, -2, -2), 12, 12)
        p.end()
