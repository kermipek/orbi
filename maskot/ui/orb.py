"""JARVIS tarzı holografik orb: parlayan çekirdek, dönen HUD halkaları ve etrafta yükselen baloncuklar.

Durumlar: idle (nefes alır), listening (mikrofon seviyesine göre dalgalanır), thinking (radar taraması, hızlı halkalar,
kehribar renk), talking (dairesel ekolayzır), asleep (loş ve yavaş). `OrbView`, `MascotView` ile aynı arayüzü sunar.
"""
from __future__ import annotations

import math
import random
import time
from typing import List, Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import (QBrush, QColor, QConicalGradient, QPainter, QPen, QPixmap, QRadialGradient)
from PyQt5.QtWidgets import QLabel

from ..config import _is_true, Config
from .sprites import MascotView, _paint_zzz

CYAN = (47, 208, 255)
STATE_COLORS = {
    "idle": CYAN,
    "listening": (110, 235, 255),
    "talking": (90, 225, 255),
    "thinking": (255, 179, 71),
}
BUBBLE_COUNT = 22
FPS_MS = 33


class Bubble:
    """Orb çevresinde yükselen tek bir baloncuk (merkeze göre piksel konumu)."""
    __slots__ = ("x", "y", "r", "speed", "drift", "phase", "age", "life")

    def __init__(self, rng: random.Random, size: float, scatter: bool = True) -> None:
        self.respawn(rng, size, scatter)

    def respawn(self, rng: random.Random, size: float, scatter: bool = False) -> None:
        angle = rng.uniform(0, math.tau)
        radius = rng.uniform(0.18, 0.40) * size
        self.x, self.y = math.cos(angle) * radius, math.sin(angle) * radius
        self.r = rng.uniform(2.0, 7.4) * size / 200.0
        self.speed = rng.uniform(6.0, 20.0) * size / 200.0
        self.drift = rng.uniform(2.0, 7.0) * size / 200.0
        self.phase = rng.uniform(0, math.tau)
        self.life = rng.uniform(4.0, 9.0)
        self.age = rng.uniform(0, self.life) if scatter else 0.0     # ilk karede dağınık olsunlar

    def step(self, dt: float, speed_mul: float) -> None:
        self.age += dt
        self.y -= self.speed * dt * speed_mul
        self.x += math.sin(self.age * 1.3 + self.phase) * self.drift * dt

    def alpha(self) -> float:
        return max(0.0, math.sin(math.pi * min(1.0, self.age / self.life)))


def _rgba(color: Tuple[int, int, int], alpha: float) -> QColor:
    return QColor(color[0], color[1], color[2], max(0, min(255, int(alpha))))


def _mix(a: Tuple[int, int, int], b: Tuple[int, int, int], k: float) -> Tuple[int, int, int]:
    return (int(a[0] + (b[0] - a[0]) * k), int(a[1] + (b[1] - a[1]) * k), int(a[2] + (b[2] - a[2]) * k))


def draw_orb_frame(size: int, t: float, rot: Tuple[float, float, float], state: str, level: float,
                   bubbles: List[Bubble], color: Tuple[int, int, int], asleep: bool = False,
                   react: Tuple[str, float] = ("", 0.0), held: bool = False, jitter: Tuple[float, float] = (0.0, 0.0)
                   ) -> QPixmap:
    """Tek kare çizer. `rot` = (dış yaylar, tik halkası, iç kesikli halka) dönüş açıları (derece)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = float(size)
    c = QPointF(s / 2 + jitter[0], s / 2 + jitter[1])
    w = max(1.0, s / 150.0)                                   # çizgi kalınlığı ölçeği
    dim = 0.38 if asleep else 1.0
    talking, thinking, listening = state == "talking", state == "thinking", state == "listening"
    p.setOpacity(dim)

    pulse = 1.0 + 0.05 * math.sin(t * 2.2) + 0.35 * level + (0.08 if held else 0.0)
    r_core, r_in, r_arc, r_tick, r_out = 0.095 * s, 0.185 * s, 0.255 * s, 0.315 * s, 0.375 * s

    def ring(radius: float, alpha: float, width: float = 1.0) -> None:
        p.setPen(QPen(_rgba(color, alpha), width * w))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, radius, radius)

    # 1) dış hale
    halo = QRadialGradient(c, s * 0.5)
    halo.setColorAt(0.0, _rgba(color, 70 + 90 * level))
    halo.setColorAt(0.45, _rgba(color, 28 + 40 * level))
    halo.setColorAt(1.0, _rgba(color, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(halo))
    p.drawEllipse(c, s * 0.5, s * 0.5)

    # 2) ince dış halka + tik işaretleri
    ring(r_out, 55)
    p.save()
    p.translate(c)
    p.rotate(rot[1])
    for i in range(72):
        long = i % 6 == 0
        a = math.radians(i * 5)
        r1, r2 = r_tick, r_tick + (0.03 if long else 0.014) * s
        p.setPen(QPen(_rgba(color, 150 if long else 75), (1.4 if long else 1.0) * w))
        p.drawLine(QPointF(math.cos(a) * r1, math.sin(a) * r1), QPointF(math.cos(a) * r2, math.sin(a) * r2))
    p.restore()

    # 3) düşünürken radar taraması
    if thinking and not asleep:
        cone = QConicalGradient(c, -rot[0] * 2.4)
        cone.setColorAt(0.0, _rgba(color, 150))
        cone.setColorAt(0.16, _rgba(color, 0))
        cone.setColorAt(1.0, _rgba(color, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(cone))
        p.drawEllipse(c, r_arc, r_arc)

    # 4) dönen kalın yaylar (HUD)
    p.save()
    p.translate(c)
    p.rotate(rot[0])
    arc_pen = QPen(_rgba(color, 225), 2.6 * w)
    arc_pen.setCapStyle(Qt.RoundCap)
    p.setPen(arc_pen)
    p.setBrush(Qt.NoBrush)
    rect = QRectF(-r_arc, -r_arc, 2 * r_arc, 2 * r_arc)
    for k in range(3):
        p.drawArc(rect, int((k * 120 + 5) * 16), int(78 * 16))
    p.setPen(QPen(_rgba(color, 90), 1.2 * w))
    inner = r_arc - 0.022 * s
    p.drawEllipse(QPointF(0, 0), inner, inner)
    p.restore()

    # 5) iç kesikli halka (ters yönde döner)
    p.save()
    p.translate(c)
    p.rotate(-rot[2])
    dash = QPen(_rgba(color, 170), 1.8 * w)
    dash.setDashPattern([2.2, 3.4])
    p.setPen(dash)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(0, 0), r_in, r_in)
    p.restore()

    # 6) dinlerken ses seviyesine tepki veren dalgalar
    if listening or level > 0.04:
        strength = min(1.0, level * 2.0 + 0.25)
        for k in range(3):
            phase = (t * 0.85 + k / 3.0) % 1.0
            ring(r_in + phase * (r_out - r_in), (1.0 - phase) * 170 * strength, 1.3)

    # 7) konuşurken dairesel ekolayzır
    if talking and not asleep:
        bars, r_eq = 56, r_core * 1.75
        for i in range(bars):
            a = math.tau * i / bars
            amp = 0.5 + 0.5 * math.sin(t * 9.0 + i * 0.7) * math.sin(t * 5.3 + i * 1.9)
            length = (0.012 + 0.05 * amp * amp) * s
            p.setPen(QPen(_rgba(color, 120 + 120 * amp), 1.9 * w, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(c.x() + math.cos(a) * r_eq, c.y() + math.sin(a) * r_eq),
                       QPointF(c.x() + math.cos(a) * (r_eq + length), c.y() + math.sin(a) * (r_eq + length)))

    # 8) tepki: şaşırma/konma dalgası
    kind, prog = react
    if kind and not asleep:
        radius = r_in + prog * (r_out * 1.18 - r_in)
        ring(radius, (1.0 - prog) * 230, 2.2)
        ring(radius * 0.8, (1.0 - prog) * 120, 1.4)

    # 9) baloncuklar (hafif parlayan, üstte beyaz yansıma)
    for b in bubbles:
        a = b.alpha()
        if a <= 0.02:
            continue
        pos = QPointF(c.x() + b.x, c.y() + b.y)
        fill = QRadialGradient(QPointF(pos.x() - b.r * 0.35, pos.y() - b.r * 0.4), b.r * 1.3)
        fill.setColorAt(0.0, QColor(255, 255, 255, int(150 * a)))
        fill.setColorAt(0.5, _rgba(color, 55 * a))
        fill.setColorAt(1.0, _rgba(color, 18 * a))
        p.setBrush(QBrush(fill))
        p.setPen(QPen(_rgba(color, 150 * a), max(0.8, 0.9 * w)))
        p.drawEllipse(pos, b.r, b.r)

    # 10) çekirdek
    core_r = r_core * pulse
    glow = QRadialGradient(c, core_r * 2.6)
    glow.setColorAt(0.0, QColor(255, 255, 255, 255))
    glow.setColorAt(0.22, _rgba(_mix(color, (255, 255, 255), 0.6), 245))
    glow.setColorAt(0.5, _rgba(color, 170))
    glow.setColorAt(1.0, _rgba(color, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(glow))
    p.drawEllipse(c, core_r * 2.6, core_r * 2.6)
    p.setBrush(QColor(255, 255, 255, 235))
    p.drawEllipse(c, core_r * 0.42, core_r * 0.42)

    p.setOpacity(1.0)
    if asleep:
        _paint_zzz(p, size, size, s, t)
    p.end()
    return pm


class OrbView(QLabel):
    """JARVIS tarzı orb maskotu. `MascotView` ile aynı arayüz: set_state / wake / sleep / react / set_held / drop /
    snapshot; ek olarak `set_level` (mikrofon seviyesi 0..1)."""

    SPEEDS = {"idle": (18.0, 7.0, 26.0), "listening": (26.0, 9.0, 34.0), "talking": (34.0, 11.0, 42.0),
              "thinking": (88.0, 24.0, 110.0)}

    def __init__(self, cfg: Config) -> None:
        super().__init__()
        self._size = max(120, int(cfg.get("mascot_size") or 220))
        self._live = _is_true(cfg.get("live_reactions"))
        self._state = "idle"
        self._asleep = False
        self._held = False
        self._react: Tuple[str, float, float] = ("", 0.0, 0.0)
        self._level = 0.0
        self._target = 0.0
        self._color = CYAN
        self._rot = [0.0, 0.0, 0.0]
        self._t0 = self._last = time.monotonic()
        self._rng = random.Random(7)
        self._bubbles = [Bubble(self._rng, self._size) for _ in range(BUBBLE_COUNT)]
        self.setFixedSize(self._size, self._size)
        self.setAlignment(Qt.AlignCenter)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(FPS_MS)
        self._advance()

    # ── MascotView ile ortak arayüz ─────────────────────────────────────────
    def set_state(self, state: str) -> None:
        self._state = state if state in STATE_COLORS else "idle"

    def set_level(self, value: float) -> None:
        self._target = max(0.0, min(1.0, float(value)))

    def react(self, kind: str, duration: float = 0.9) -> None:
        if self._live:
            self._react = (kind, time.monotonic(), max(0.1, duration))

    def set_held(self, held: bool) -> None:
        self._held = bool(held) and self._live

    def drop(self) -> None:
        if self._held:
            self._held = False
            self.react("land", 0.5)

    def sleep(self) -> None:
        if self._live:
            self._asleep = True

    def wake(self) -> None:
        self._asleep = False

    def snapshot(self) -> QPixmap:
        return draw_orb_frame(64, 0.0, (0.0, 0.0, 0.0), "idle", 0.0, [], CYAN)

    # ── animasyon ───────────────────────────────────────────────────────────
    def _react_now(self, now: float) -> Tuple[str, float]:
        kind, t0, dur = self._react
        if kind and now - t0 < dur:
            return kind, (now - t0) / dur
        return "", 0.0

    def _advance(self) -> None:
        now = time.monotonic()
        dt = min(0.1, now - self._last)
        self._last = now
        t = now - self._t0
        state = self._state
        speeds = self.SPEEDS.get(state, self.SPEEDS["idle"])
        factor = 0.15 if self._asleep else (1.6 if self._held else 1.0)
        for i in range(3):
            self._rot[i] = (self._rot[i] + speeds[i] * factor * dt) % 360.0
        self._level = max(self._target, self._level * 0.9)
        self._target *= 0.82
        self._color = _mix(self._color, STATE_COLORS.get(state, CYAN), 0.14)
        speed_mul = 0.25 if self._asleep else (2.4 if state == "thinking" else 1.0 + 0.5 * self._level + (1.2 if self._held else 0.0))
        limit = self._size * 0.5
        for b in self._bubbles:
            b.step(dt * (0.4 if self._asleep else 1.0), speed_mul)
            if b.age >= b.life or math.hypot(b.x, b.y) > limit:
                b.respawn(self._rng, self._size)
        jitter = (self._rng.uniform(-1.6, 1.6), self._rng.uniform(-1.6, 1.6)) if self._held else (0.0, 0.0)
        self.setPixmap(draw_orb_frame(self._size, t, (self._rot[0], self._rot[1], self._rot[2]), state, self._level,
                                      self._bubbles, self._color, self._asleep, self._react_now(now), self._held, jitter))


def make_mascot(cfg: Config):
    """Ayardaki görünüme göre maskotu üretir: 'jarvis' (orb, varsayılan) ya da 'robot' (PNG/GIF ya da çizilmiş robot)."""
    style = str(cfg.get("mascot_style") or "jarvis").strip().lower()
    return MascotView(cfg) if style == "robot" else OrbView(cfg)
