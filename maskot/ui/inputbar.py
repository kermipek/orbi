"""Giriş çubuğu bileşenleri: yazı alanı, gönder düğmesi ve 'visor' çubuğu."""

from __future__ import annotations

import math

from PyQt5.QtCore import pyqtSignal, QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPalette, QPen, QPolygonF, QRadialGradient
from PyQt5.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QWidget


class VisorEdit(QLineEdit):
    """Odak durumunu dışarı bildiren, şeffaf zeminli yazı alanı."""
    focusChanged = pyqtSignal(bool)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.focusChanged.emit(True)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.focusChanged.emit(False)


class SendButton(QPushButton):
    """Robotun gözleri gibi parlayan yuvarlak gönder butonu."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(32, 32)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip("Gönder (Enter)")
        self._hover = False
        self._stop = False

    def set_stop(self, stop: bool) -> None:
        """Yanıt beklenirken düğme 'durdur' (■) olur; tıklayınca isteği iptal eder."""
        self._stop = bool(stop)
        self.setToolTip("İptal et (Esc)" if self._stop else "Gönder (Enter)")
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        enabled = self.isEnabled()
        radius = 12.0 if self.isDown() else 13.0

        if enabled:
            if self._hover or self.isDown():
                p.setPen(Qt.NoPen)
                for grow, alpha in ((4.0, 55), (2.2, 95)):
                    p.setBrush(QColor(47, 208, 255, alpha))
                    p.drawEllipse(c, radius + grow, radius + grow)
            grad = QRadialGradient(c.x() - 3, c.y() - 4, radius * 1.45)
            grad.setColorAt(0.0, QColor("#a6f6ff"))
            grad.setColorAt(0.45, QColor("#24b9ff"))
            grad.setColorAt(1.0, QColor("#0a58d2"))
            p.setBrush(QBrush(grad))
            p.setPen(QPen(QColor(255, 255, 255, 90), 1.0))
        else:
            p.setBrush(QColor("#38457a"))
            p.setPen(QPen(QColor(255, 255, 255, 25), 1.0))
        p.drawEllipse(c, radius, radius)

        arrow = QPen(QColor(255, 255, 255, 255 if enabled else 110), 2.3)
        arrow.setCapStyle(Qt.RoundCap)
        arrow.setJoinStyle(Qt.RoundJoin)
        p.setPen(arrow)
        x, y = c.x() + 0.5, c.y()
        if self._stop:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 255 if enabled else 110))
            p.drawRoundedRect(QRectF(c.x() - 4.5, c.y() - 4.5, 9.0, 9.0), 2.0, 2.0)
        else:
            p.drawLine(QPointF(x - 5, y), QPointF(x + 5, y))
            p.drawLine(QPointF(x + 0.5, y - 5), QPointF(x + 5.5, y))
            p.drawLine(QPointF(x + 0.5, y + 5), QPointF(x + 5.5, y))
        p.end()


class MicButton(QPushButton):
    """Mikrofon düğmesi: boşta camgöbeği halka, dinlerken kırmızı (ses seviyesiyle nabız atar),
    anlarken kehribar dönen halka, konuşurken hoparlör (tıklayınca susturur)."""
    CYAN = QColor(47, 208, 255)
    RED = QColor(255, 90, 90)
    AMBER = QColor(255, 179, 71)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(29, 29)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self._state = "idle"
        self._level = 0.0
        self._phase = 0.0
        self._hover = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._apply_tooltip()

    def _apply_tooltip(self) -> None:
        self.setToolTip({"idle": "Konuşarak sor (tıkla)", "listening": "Dinliyorum — bitirmek için tıkla",
                         "wake": "“Hey Han” dinleniyor — konuşmak için tıkla",
                         "transcribing": "Anlıyorum — iptal için tıkla",
                         "speaking": "Konuşuyorum — susturmak için tıkla"}.get(self._state, ""))

    def set_state(self, state: str) -> None:
        self._state = state
        self._level = 0.0
        if state in ("listening", "transcribing", "speaking"):
            self._timer.start(60)
        else:
            self._timer.stop()
        self._apply_tooltip()
        self.update()

    def set_level(self, value: float) -> None:
        self._level = max(0.0, min(1.0, float(value)))

    def _tick(self) -> None:
        self._phase += 0.3
        self._level *= 0.85
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        st = self._state
        icon = QColor(self.CYAN)
        if st == "listening":
            pulse = 1.0 + 0.25 * self._level + 0.08 * math.sin(self._phase * 1.6)
            radius = min(14.5, 13.0 * pulse)                # düğme sınırında kırpılmasın
            halo = QColor(self.RED)
            halo.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(c, radius, radius)
            p.setBrush(self.RED)
            p.drawEllipse(c, 11.0, 11.0)
            icon = QColor(255, 255, 255)
        elif st == "transcribing":
            ring = QPen(self.AMBER, 2.0)
            ring.setCapStyle(Qt.RoundCap)
            p.setPen(ring)
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(c.x() - 11, c.y() - 11, 22, 22), int(-self._phase * 60 * 16), 110 * 16)
            icon = QColor(self.AMBER)
        elif st == "speaking":
            p.setPen(Qt.NoPen)
            p.setBrush(self.CYAN)
            p.drawEllipse(c, 11.0, 11.0)
            icon = QColor(7, 18, 58)
        else:                                  # idle | wake
            ring_color = QColor(190, 130, 255) if st == "wake" else QColor(self.CYAN)
            ring_color.setAlpha(255 if self._hover else 170)
            p.setPen(QPen(ring_color, 1.5))
            fill = QColor(ring_color)
            fill.setAlpha(45 if self._hover else 0)
            p.setBrush(fill)
            p.drawEllipse(c, 11.0, 11.0)
            icon = ring_color

        pen = QPen(icon, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if st == "speaking":                   # hoparlör simgesi
            p.setBrush(icon)
            p.drawPolygon(QPolygonF([QPointF(c.x() - 6.5, c.y() - 2.5), QPointF(c.x() - 3.0, c.y() - 2.5),
                                     QPointF(c.x() + 1.5, c.y() - 6.0), QPointF(c.x() + 1.5, c.y() + 6.0),
                                     QPointF(c.x() - 3.0, c.y() + 2.5), QPointF(c.x() - 6.5, c.y() + 2.5)]))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(c.x() - 1.0, c.y() - 4.5, 9, 9), -55 * 16, 110 * 16)
            p.drawArc(QRectF(c.x() - 1.0, c.y() - 7.5, 15, 15), -55 * 16, 110 * 16)
        else:                                  # mikrofon simgesi
            p.drawRoundedRect(QRectF(c.x() - 2.8, c.y() - 8.0, 5.6, 9.5), 2.8, 2.8)
            p.drawArc(QRectF(c.x() - 5.8, c.y() - 7.0, 11.6, 11.6), 200 * 16, 140 * 16)
            p.drawLine(QPointF(c.x(), c.y() + 4.6), QPointF(c.x(), c.y() + 8.0))
            p.drawLine(QPointF(c.x() - 2.8, c.y() + 8.0), QPointF(c.x() + 2.8, c.y() + 8.0))
        p.end()


class VisorBar(QWidget):
    """Robotun gözlük camını andıran: koyu lacivert, camgöbeği parlayan çerçeveli giriş çubuğu."""
    GLOW = 4          # ince HUD çerçevesi için kenar boşluğu
    PILL_H = 38

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(self.PILL_H + 2 * self.GLOW)
        self._focused = False
        self._busy = False
        self._phase = 0.0
        self._voice = "idle"

        self.edit = VisorEdit()
        self.edit.setFrame(False)
        self.edit.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#e8f8ff;font-size:12px;"
            "selection-background-color:#2fd0ff;selection-color:#07123a;padding:0px 2px;}"
            "QLineEdit:disabled{color:#718b9d;}")
        pal = self.edit.palette()
        try:
            pal.setColor(QPalette.PlaceholderText, QColor(143, 183, 199, 175))
            self.edit.setPalette(pal)
        except Exception:
            pass
        self.edit.focusChanged.connect(self._on_focus)
        self.mic = MicButton()
        self.button = SendButton()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(self.GLOW + 27, self.GLOW, self.GLOW + 4, self.GLOW)
        lay.setSpacing(5)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.mic, 0, Qt.AlignVCenter)
        lay.addWidget(self.button, 0, Qt.AlignVCenter)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._pulse)

    def _on_focus(self, focused: bool) -> None:
        self._focused = focused
        self.update()

    def _sync_timer(self) -> None:
        if self._busy or self._voice in ("listening", "transcribing"):
            self._timer.start(60)
        else:
            self._timer.stop()
        self.update()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._sync_timer()

    def set_voice_state(self, state: str) -> None:
        """Ses durumu: dinlerken çerçeve kırmızı, anlarken kehribar, "Hey Han" beklerken LED mor yanar."""
        self._voice = state
        self._sync_timer()

    def _pulse(self) -> None:
        self._phase += 0.35
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = float(self.GLOW)
        pill = QRectF(self.rect()).adjusted(g, g, -g, -g)
        r = pill.height() / 2.0
        cyan = QColor(47, 208, 255)
        amber = QColor(255, 179, 71)

        accent = amber if (self._busy or self._voice == "transcribing") else cyan
        if self._voice == "listening":
            accent = QColor(255, 90, 90)
        led_base = QColor(190, 130, 255) if self._voice == "wake" else accent
        strength = 1.0 if self._focused else (0.75 if self._busy else 0.5)

        # dış parlama (göz parlaması gibi)
        p.setBrush(Qt.NoBrush)
        for grow, alpha in ((4.0, 18), (2.5, 34), (1.2, 58)):
            col = QColor(accent)
            col.setAlpha(int(alpha * strength))
            pen = QPen(col, 2.2)
            p.setPen(pen)
            p.drawRoundedRect(pill.adjusted(-grow, -grow, grow, grow), r + grow, r + grow)

        # lacivert "visor" gövde
        grad = QLinearGradient(0, pill.top(), 0, pill.bottom())
        grad.setColorAt(0.0, QColor(12, 34, 48, 248))
        grad.setColorAt(1.0, QColor(5, 17, 29, 252))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(pill, r, r)

        # üstte ince parlak yansıma
        p.setPen(QPen(QColor(190, 246, 255, 32), 1.0))
        p.drawLine(QPointF(pill.left() + r, pill.top() + 2.5), QPointF(pill.right() - r, pill.top() + 2.5))

        # çerçeve
        border = QColor(accent)
        border.setAlpha(255 if self._focused else 150)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(border, 1.15))
        p.drawRoundedRect(pill.adjusted(0.7, 0.7, -0.7, -0.7), r, r)

        # sol taraftaki durum LED'i: boşta camgöbeği, meşgulken kehribar renkte nabız atar
        led_alpha = 255
        if self._busy or self._voice in ("listening", "transcribing"):
            led_alpha = int(150 + 105 * (0.5 + 0.5 * math.sin(self._phase)))
        elif not self._focused:
            led_alpha = 190
        cx, cy = pill.left() + 15.0, pill.center().y()
        halo = QColor(led_base)
        halo.setAlpha(int(led_alpha * 0.28))
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), 7.5, 7.5)
        core = QColor(led_base)
        core.setAlpha(led_alpha)
        p.setBrush(core)
        p.drawEllipse(QPointF(cx, cy), 4.2, 4.2)
        p.setBrush(QColor(255, 255, 255, int(led_alpha * 0.8)))
        p.drawEllipse(QPointF(cx - 1.2, cy - 1.3), 1.3, 1.3)
        p.end()
