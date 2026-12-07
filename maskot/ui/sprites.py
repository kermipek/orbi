"""Orbi holographic HUD: robot/karakter yerine animasyonlu dairesel AI arayuzu."""
from __future__ import annotations

import math
import random
import time
from typing import Optional

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QRadialGradient
from PyQt5.QtWidgets import QLabel, QWidget

from ..config import Config


class MascotView(QLabel):
    """Jarvis esintili, karakter icermeyen dairesel holografik arayuz.

    MascotView API'si korunur; pencere/ajan tarafinda degisiklik gerekmez.
    """
    def __init__(self, cfg: Config) -> None:
        super().__init__()
        configured = max(150, int(cfg.get("mascot_size") or 170))
        self._diameter = max(218, min(270, int(configured * 1.42)))
        self._w = self._diameter + 24
        self._h = self._diameter + 24
        self._state = "idle"
        self._asleep = False
        self._held = False
        self._react = ""
        self._t0 = time.monotonic()
        self._tick = 0
        rng = random.Random(27)
        self._particles = [(rng.uniform(0, math.tau), rng.uniform(.38, .64), rng.uniform(1.0, 2.5), rng.uniform(.25, 1.0)) for _ in range(115)]
        self.setFixedSize(self._w, self._h)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setToolTip("Orbi holografik arayuzu")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(33)
        self._advance()

    def _advance(self) -> None:
        self._tick += 1
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state or "idle"
        if self._state != "idle":
            self._asleep = False
        self.update()

    def sleep(self) -> None:
        self._asleep = True
        self.update()

    def wake(self) -> None:
        self._asleep = False
        self.update()

    def react(self, kind: str, duration: float = .9) -> None:
        self._react = kind
        self.update()

    def set_held(self, held: bool) -> None:
        self._held = bool(held)

    def drop(self) -> None:
        self._held = False

    def snapshot(self) -> QPixmap:
        pix = QPixmap(self.size())
        pix.fill(Qt.transparent)
        self.render(pix)
        return pix

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        r = self._diameter * .445
        t = time.monotonic() - self._t0
        state = self._state.lower()
        asleep = self._asleep
        palette = {
            "thinking": "#ffbd68", "searching": "#9c9bff", "working": "#63f0c5",
            "listening": "#ff718b", "error": "#ff6677", "talking": "#65eaff",
        }
        base = QColor(palette.get(state, "#65eaff"))
        if asleep:
            base = QColor("#557b91")
        active = state not in ("idle", "") and not asleep
        speed = 2.8 if state in ("thinking", "searching", "working") else (4.2 if state == "talking" else 1.35)
        pulse = .5 + .5 * math.sin(t * speed)
        if asleep:
            pulse *= .22

        # Dark glass backing keeps the hologram readable on bright wallpapers.
        backing = QRadialGradient(QPointF(cx, cy), r * 1.12)
        backing.setColorAt(0, QColor(2, 13, 25, 155))
        backing.setColorAt(.72, QColor(3, 18, 31, 125))
        backing.setColorAt(1, QColor(3, 18, 31, 5))
        p.setPen(Qt.NoPen); p.setBrush(backing)
        p.drawEllipse(QRectF(cx-r*1.12, cy-r*1.12, r*2.24, r*2.24))

        def arc(radius, start, span, width, color, style=Qt.SolidLine):
            pen=QPen(color, width, style); pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen); p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(cx-radius, cy-radius, radius*2, radius*2), int(start*16), int(span*16))

        # Outer scan halo and independently rotating segmented rings.
        halo = QRadialGradient(QPointF(cx, cy), r*1.18)
        halo.setColorAt(0, QColor(base.red(),base.green(),base.blue(),42+int(35*pulse)))
        halo.setColorAt(.72, QColor(base.red(),base.green(),base.blue(),18+int(20*pulse)))
        halo.setColorAt(1, QColor(base.red(),base.green(),base.blue(),0))
        p.setPen(Qt.NoPen); p.setBrush(halo)
        p.drawEllipse(QRectF(cx-r*1.18,cy-r*1.18,r*2.36,r*2.36))
        arc(r*.99, 0, 360, 1.35, QColor(base.red(),base.green(),base.blue(),125 if not asleep else 45))
        arc(r*.93, t*22%360, 104, 4.0, QColor(base.red(),base.green(),base.blue(),245))
        arc(r*.93, (t*22+178)%360, 42, 2.2, QColor("#e8fdff"))
        arc(r*.82, -t*34%360, 74, 4.5, QColor(base.red(),base.green(),base.blue(),235))
        arc(r*.82, (-t*34+145)%360, 26, 2.0, QColor(base.red(),base.green(),base.blue(),190))
        arc(r*.72, t*13%360, 235, 1.5, QColor(base.red(),base.green(),base.blue(),160), Qt.DashLine)
        arc(r*.61, -t*17%360, 88, 1.2, QColor(180,245,255,120), Qt.DashLine)

        # Fine radial calibration ticks and cardinal markers.
        for i in range(96):
            a=math.tau*i/96 + t*.055
            major = i % 8 == 0
            inner=r*(.84 if major else .875); outer=r*(.965 if major else .915)
            p.setPen(QPen(QColor(base.red(),base.green(),base.blue(),220 if major else 105), 1.5 if major else .8))
            p.drawLine(QPointF(cx+math.cos(a)*inner,cy+math.sin(a)*inner),QPointF(cx+math.cos(a)*outer,cy+math.sin(a)*outer))
        for i, label in enumerate(("N", "E", "S", "W")):
            a=-math.pi/2+i*math.pi/2
            p.setFont(QFont("Segoe UI",6,QFont.Bold)); p.setPen(QColor(190,245,255,165))
            p.drawText(QRectF(cx+math.cos(a)*r*.77-7,cy+math.sin(a)*r*.77-6,14,12),Qt.AlignCenter,label)

        # Floating data particles and sweep line.
        p.setPen(Qt.NoPen)
        for a0, rad, sz, speed0 in self._particles:
            a=a0+t*speed0*(.1 if asleep else .23)
            rr=r*rad*(1+.018*math.sin(t*1.7+a0*3))
            alpha=int((65+155*(.5+.5*math.sin(t*1.8+a0*4)))*(.25 if asleep else 1))
            p.setBrush(QColor(base.red(),base.green(),base.blue(),alpha))
            p.drawEllipse(QPointF(cx+math.cos(a)*rr,cy+math.sin(a)*rr),sz,sz)
        scan_angle=t*(65 if active else 22)
        scan=QPen(QColor(base.red(),base.green(),base.blue(),45 if asleep else 95),1.0)
        p.setPen(scan)
        p.drawLine(QPointF(cx,cy),QPointF(cx+math.cos(scan_angle)*r*.7,cy+math.sin(scan_angle)*r*.7))

        # Energy core: abstract data field, never a face or character.
        core_r=r*(.47+.025*pulse)
        core=QRadialGradient(QPointF(cx,cy),core_r)
        core.setColorAt(0,QColor(base.red(),base.green(),base.blue(),55+int(30*pulse)))
        core.setColorAt(.68,QColor(base.red(),base.green(),base.blue(),18))
        core.setColorAt(1,QColor(base.red(),base.green(),base.blue(),0))
        p.setPen(Qt.NoPen); p.setBrush(core)
        p.drawEllipse(QRectF(cx-core_r,cy-core_r,core_r*2,core_r*2))
        arc(core_r*.76,t*42%360,205,1.4,QColor(base.red(),base.green(),base.blue(),180))
        arc(core_r*.55,-t*57%360,118,2.1,QColor("#e7fcff"))
        for row in range(-8,9):
            yy=row*core_r*.095
            half=math.sqrt(max(0,1-(yy/(core_r*.78))**2))*core_r*.78
            count=max(2,int(half/5))
            for j in range(-count,count+1):
                xx=(j/max(1,count))*half
                shimmer=.5+.5*math.sin(t*2.4+row*.7+j*.31)
                p.setBrush(QColor(base.red(),base.green(),base.blue(),int((85+150*shimmer)*(.25 if asleep else 1))))
                p.drawEllipse(QPointF(cx+xx,cy+yy),1.15,1.15)
        p.setBrush(QColor("#f4ffff")); p.drawEllipse(QPointF(cx,cy),2.7+1.3*pulse,2.7+1.3*pulse)

        labels={"thinking":"ANALIZ EDILIYOR","searching":"WEB TARAMASI","working":"GOREV YURUTULUYOR",
                "talking":"YANITLIYOR","listening":"DINLIYOR","error":"SISTEM UYARISI"}
        label="UYKU MODU" if asleep else labels.get(state,"ORBI / ONLINE")
        p.setFont(QFont("Segoe UI",7,QFont.Bold))
        p.setPen(QColor(base.red(),base.green(),base.blue(),245 if not asleep else 150))
        p.drawText(QRectF(0,self.height()-18,self.width(),12),Qt.AlignCenter,label)
        p.end()
