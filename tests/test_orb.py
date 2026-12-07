"""JARVIS orb maskotu: çizim, durumlar, animasyon, MascotView ile arayüz uyumu, pencere ve ayar entegrasyonu."""
import math
import random
import time
import unittest
from unittest import mock

from tests import _env  # noqa: F401  (ortamı hazırlar)
from tests._env import fresh_cfg, qapp
from tests.test_ui import WindowCase

from PyQt5.QtCore import QTimer

from maskot.ui.orb import BUBBLE_COUNT, CYAN, STATE_COLORS, Bubble, OrbView, draw_orb_frame, make_mascot
from maskot.ui.sprites import MascotView


def frame(**kw):
    args = dict(size=200, t=1.0, rot=(30.0, 60.0, 90.0), state="idle", level=0.0, bubbles=[], color=CYAN)
    args.update(kw)
    size = args.pop("size")
    return draw_orb_frame(size, args.pop("t"), args.pop("rot"), args.pop("state"), args.pop("level"),
                          args.pop("bubbles"), args.pop("color"), **args)


def pixel_bytes(pixmap):
    """Piksel verisi (görüntü okunurken canlı tutulur: geçici QImage'ın belleğini okumak çöp verir)."""
    img = pixmap.toImage()
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    return bytes(ptr)


def total_alpha(pixmap):
    img = pixmap.toImage()
    return sum(img.pixelColor(x, y).alpha() for y in range(0, img.height(), 2) for x in range(0, img.width(), 2))


def mean_brightness(pixmap):
    img = pixmap.toImage()
    total = n = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            total += (c.red() + c.green() + c.blue()) / 3 * c.alpha() / 255
            n += 1
    return total / n


def mean_color(pixmap, min_alpha=120):
    img = pixmap.toImage()
    rs = gs = bs = n = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            if c.alpha() >= min_alpha and not (c.red() > 235 and c.green() > 235 and c.blue() > 235):
                rs, gs, bs, n = rs + c.red(), gs + c.green(), bs + c.blue(), n + 1
    return (rs / n, gs / n, bs / n) if n else (0, 0, 0)


class OrbRenderTests(unittest.TestCase):
    def setUp(self):
        qapp()

    def test_background_is_transparent_and_core_is_bright(self):
        img = frame().toImage()
        for x, y in ((0, 0), (199, 0), (0, 199), (199, 199)):
            self.assertEqual(img.pixelColor(x, y).alpha(), 0, "köşeler şeffaf olmalı (kutu görünmesin)")
        c = img.pixelColor(100, 100)
        self.assertGreater(c.alpha(), 240)
        self.assertGreater(min(c.red(), c.green(), c.blue()), 230, "çekirdek beyaza yakın parlak olmalı")

    def test_every_state_renders_and_looks_different(self):
        looks = {}
        for state in ("idle", "listening", "thinking", "talking"):
            pm = frame(state=state, color=STATE_COLORS[state], level=0.7 if state == "listening" else 0.0)
            self.assertFalse(pm.isNull())
            looks[state] = pixel_bytes(pm)
        self.assertEqual(len(set(looks.values())), 4, "her durumun kendine özgü bir görünümü olmalı")

    def test_rendering_is_deterministic(self):
        self.assertEqual(pixel_bytes(frame(state="talking", level=0.4)), pixel_bytes(frame(state="talking", level=0.4)))

    def test_thinking_is_amber_and_idle_is_cyan(self):
        r, g, b = mean_color(frame(state="idle", color=STATE_COLORS["idle"]))
        self.assertGreater(b, r, "boşta mavi/camgöbeği")
        r, g, b = mean_color(frame(state="thinking", color=STATE_COLORS["thinking"]))
        self.assertGreater(r, b, "düşünürken kehribar")

    def test_microphone_level_makes_the_orb_glow_more(self):
        quiet, loud = total_alpha(frame(state="listening", level=0.0)), total_alpha(frame(state="listening", level=1.0))
        self.assertGreater(loud, quiet * 1.05)

    def test_asleep_is_dimmer(self):
        self.assertLess(mean_brightness(frame(asleep=True)), mean_brightness(frame()))

    def test_reaction_ring_appears_only_while_active(self):
        base, reacting = pixel_bytes(frame()), pixel_bytes(frame(react=("surprise", 0.3)))
        inactive = pixel_bytes(frame(react=("", 0.0)))
        self.assertNotEqual(base, reacting)
        self.assertEqual(base, inactive)

    def test_bubbles_are_drawn_with_a_fade_in_and_out(self):
        b = Bubble(random.Random(1), 200, scatter=False)
        self.assertEqual(b.alpha(), 0.0, "doğarken görünmez")
        b.age = b.life / 2
        self.assertGreater(b.alpha(), 0.95, "ömrün ortasında en belirgin")
        self.assertGreater(total_alpha(frame(bubbles=[b])), total_alpha(frame()))
        b.age = b.life
        self.assertLess(b.alpha(), 0.01, "sönerken görünmez")

    def test_sizes_and_cost(self):
        for size in (120, 260, 400):
            self.assertEqual(frame(size=size).width(), size)
        started = time.perf_counter()
        for i in range(10):
            frame(size=280, t=i * 0.1, state="talking", level=0.5)
        self.assertLess((time.perf_counter() - started) / 10, 0.08, "kare başına 80 ms'yi aşmamalı")


class OrbViewTests(unittest.TestCase):
    def setUp(self):
        qapp()
        self.cfg = fresh_cfg(mascot_size=200, live_reactions=True)
        self.orb = OrbView(self.cfg)
        self.keep(self.orb)

    def keep(self, view):
        """Nesneyi temizlik bitene kadar canlı tutar ve zamanlayıcılarını durdurur (çöp toplanan widget'a dokunulmasın)."""
        self.addCleanup(lambda v=view: [t.stop() for t in v.findChildren(QTimer)])

    def advance(self, frames, step=0.05):
        clock = [self.orb._last]
        with mock.patch("maskot.ui.orb.time.monotonic", lambda: clock[0]):
            for _ in range(frames):
                clock[0] += step
                self.orb._advance()

    def test_factory_picks_the_style(self):
        for style, kind in (("jarvis", OrbView), ("orb", OrbView), ("", OrbView), ("bilinmeyen", OrbView),
                            ("robot", MascotView), ("ROBOT", MascotView), (" robot ", MascotView)):
            with self.subTest(style=style):
                view = make_mascot(fresh_cfg(mascot_style=style))
                self.keep(view)
                self.assertIsInstance(view, kind)

    def test_interface_matches_the_robot(self):
        for name in ("set_state", "set_level", "react", "set_held", "drop", "sleep", "wake", "snapshot", "setToolTip"):
            self.assertTrue(callable(getattr(self.orb, name, None)), f"OrbView.{name}")
            self.assertTrue(callable(getattr(MascotView, name, None)), f"MascotView.{name}")
        robot = MascotView(fresh_cfg(mascot_style="robot"))
        self.keep(robot)
        robot.set_level(0.5)                                                 # hata vermemeli

    def test_fixed_square_size_and_snapshot(self):
        self.assertEqual((self.orb.width(), self.orb.height()), (200, 200))
        snap = self.orb.snapshot()
        self.assertEqual((snap.width(), snap.height()), (64, 64))
        self.assertFalse(snap.isNull())
        tiny = OrbView(fresh_cfg(mascot_size=10))
        self.keep(tiny)
        self.assertEqual(tiny.width(), 120, "çok küçük boyut alt sınıra çekilir")

    def test_unknown_state_falls_back_to_idle_and_color_eases_to_the_state(self):
        self.orb.set_state("uyuyor-gibi")
        self.assertEqual(self.orb._state, "idle")
        self.orb.set_state("thinking")
        self.advance(40)
        r, g, b = self.orb._color
        self.assertGreater(r, 220)
        self.assertLess(b, 110, "renk kehribara yumuşakça geçmeli")

    def test_microphone_level_rises_instantly_and_decays(self):
        self.orb.set_level(1.0)
        self.advance(1)
        self.assertGreater(self.orb._level, 0.9)
        self.advance(60)
        self.assertLess(self.orb._level, 0.05)
        self.orb.set_level(7)                                                # sınır dışı değerler kırpılır
        self.assertEqual(self.orb._target, 1.0)
        self.orb.set_level(-3)
        self.assertEqual(self.orb._target, 0.0)

    def test_bubbles_stay_inside_the_widget_and_keep_respawning(self):
        self.assertEqual(len(self.orb._bubbles), BUBBLE_COUNT)
        ages = [b.age for b in self.orb._bubbles]
        resets = 0
        for _ in range(40):
            self.advance(10, 0.1)
            for b in self.orb._bubbles:
                self.assertLessEqual(math.hypot(b.x, b.y), 100 + 1e-6)
            resets += sum(1 for b, before in zip(self.orb._bubbles, ages) if b.age < before)
            ages = [b.age for b in self.orb._bubbles]
        self.assertGreater(resets, 5, "baloncuklar ömrü dolunca yeniden doğmalı")
        self.assertEqual(len(self.orb._bubbles), BUBBLE_COUNT)

    def test_live_reactions_follow_the_setting(self):
        self.orb.sleep()
        self.assertTrue(self.orb._asleep)
        self.orb.wake()
        self.assertFalse(self.orb._asleep)
        self.orb.react("surprise", 0.5)
        self.assertEqual(self.orb._react[0], "surprise")
        self.orb.set_held(True)
        self.assertTrue(self.orb._held)
        self.orb.drop()
        self.assertFalse(self.orb._held)
        self.assertEqual(self.orb._react[0], "land")
        quiet = OrbView(fresh_cfg(mascot_size=200, live_reactions=False))
        self.keep(quiet)
        quiet.sleep()
        quiet.react("surprise")
        quiet.set_held(True)
        self.assertEqual((quiet._asleep, quiet._react[0], quiet._held), (False, "", False))

    def test_sleeping_orb_spins_slower_than_a_held_one(self):
        self.orb.set_held(True)
        before = list(self.orb._rot)
        self.advance(5)
        held = [(a - b) % 360 for a, b in zip(self.orb._rot, before)]
        self.orb.set_held(False)
        self.orb.sleep()
        before = list(self.orb._rot)
        self.advance(5)
        asleep = [(a - b) % 360 for a, b in zip(self.orb._rot, before)]
        self.assertTrue(all(s < h for s, h in zip(asleep, held)))


class OrbWindowTests(WindowCase):
    def test_default_look_is_the_orb_and_follows_state_changes(self):
        win = self.make()
        self.assertIsInstance(win.mascot, OrbView)
        win.show_bubble("düşünüyorum", persist=True, state="thinking")
        self.assertEqual(win.mascot._state, "thinking")
        win._on_voice_state("listening")
        self.assertEqual(win.mascot._state, "listening")
        self.assertIn("Dinliyorum", self.btext())
        win._on_voice_state("speaking")
        self.assertEqual(win.mascot._state, "talking")

    def test_microphone_level_reaches_the_orb(self):
        win = self.make()
        win.voice.level.emit(0.8)
        self.assertGreater(win.mascot._target, 0.7)

    def test_robot_look_still_works(self):
        win = self.make(mascot_style="robot")
        self.assertIsInstance(win.mascot, MascotView)
        win.voice.level.emit(0.5)
        win._on_voice_state("listening")
        win.show_bubble("merhaba")

    def test_orb_window_has_a_sensible_size(self):
        win = self.make(mascot_size=240)
        self.assertGreaterEqual(win.height(), 240)
        self.assertLess(win.width(), 400)


class OrbSettingsTests(unittest.TestCase):
    def setUp(self):
        qapp()
        self.cfg = fresh_cfg()
        patches = [mock.patch("maskot.autostart.is_enabled", return_value=False),
                   mock.patch("maskot.autostart.is_supported", return_value=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        from maskot.ui.settings import SettingsDialog
        self.dlg = SettingsDialog(self.cfg)
        self.addCleanup(self.dlg.close)

    def test_style_selector_defaults_to_the_orb_and_saves_the_choice(self):
        combo = self.dlg._w["mascot_style"]
        self.assertEqual(combo.currentData(), "jarvis")
        combo.setCurrentIndex(1)
        self.dlg._save()
        self.assertEqual(self.cfg.get("mascot_style"), "robot")
        self.assertTrue(self.dlg.restart_needed, "görünüm değişikliği yeniden başlatma ister")


if __name__ == "__main__":
    unittest.main()
