"""Physical framebuffer and simulated bus-cost checks for Maker's animated OLED."""
import time
import unittest
from unittest.mock import patch

from test_startup import Clock, OLED
from toy_maker import SongMaker, SPLASH_MS, STEP_MS


class DrawingOLED(OLED):
    def pixel(self, x, y, color):
        if 0 <= x < 128 and 0 <= y < 64:
            index, bit = (y // 8) * 128 + x, 1 << (y % 8)
            if color:
                self.buffer[index] |= bit
            else:
                self.buffer[index] &= 255 ^ bit

    def fill_rect(self, x, y, w, h, color):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.pixel(xx, yy, color)

    def rect(self, x, y, w, h, color):
        self.fill_rect(x, y, w, 1, color)
        self.fill_rect(x, y+h-1, w, 1, color)
        self.fill_rect(x, y, 1, h, color)
        self.fill_rect(x+w-1, y, 1, h, color)

    def line(self, x0, y0, x1, y1, color):
        n = max(abs(x1-x0), abs(y1-y0), 1)
        for i in range(n+1):
            self.pixel(x0 + (x1-x0)*i//n, y0 + (y1-y0)*i//n, color)

    def text(self, *args):
        pass  # static control labels are irrelevant to animation differences


class Player:
    def __init__(self, clock):
        self.clock, self.ons, self.active = clock, [], set()

    def note_on(self, note, velocity, channel):
        self.ons.append(self.clock.now)
        self.active.add((note, channel))

    def note_off(self, note, channel):
        self.active.discard((note, channel))

    def program_change(self, *args):
        pass


class DisplayTest(unittest.TestCase):
    def setUp(self):
        for name, fn in (("ticks_diff", Clock.ticks_diff),
                         ("ticks_add", lambda a,b: (a+b) % Clock.PERIOD)):
            replacement = patch.object(time, name, fn, create=True)
            replacement.start()
            self.addCleanup(replacement.stop)

    def test_splash_expires_and_physical_animation_keeps_notes_on_time(self):
        clock = Clock()
        m, p, oled = SongMaker(), Player(clock), DrawingOLED(clock)
        with patch.object(time, "ticks_ms", clock.ticks_ms, create=True), \
                patch.object(time, "ticks_diff", Clock.ticks_diff, create=True), \
                patch.object(time, "ticks_add", lambda a,b: (a+b) % Clock.PERIOD, create=True):
            m.enter(p, clock.now)
            m.paint(oled, clock.now)
            splash = bytes(oled.buffer)
            m.display_synced(oled, clock.now)
            clock.now += SPLASH_MS
            m.display_tick(oled, clock.now)
            self.assertFalse(m.splash_active(clock.now))
            self.assertTrue(m.oled_dirty)
            m.paint(oled, clock.now)
            self.assertNotEqual(bytes(oled.buffer), splash)
            m.display_synced(oled, clock.now)
            oled.i2c.ram[:] = oled.buffer
            m.pattern = 0xFFFF
            start = clock.now
            m.start(start, p)
            completed_columns = set()
            while clock.now - start < 5000:
                m.tick(clock.now, p)
                m.display_tick(oled, clock.now)
                if not m._pump.busy:
                    self.assertEqual(oled.i2c.ram, oled.buffer)
                    completed_columns.add(m.column)
                clock.now += 1
            m.pause(p)
            self.assertFalse(p.active)
            self.assertEqual(completed_columns, {0,1,2,3})
            self.assertGreater(len(oled.i2c.writes), 20)
            self.assertEqual(len(p.ons), ((5000 - 1) // STEP_MS + 1) * 4)
            self.assertLessEqual(max(abs(t - start - (i//4)*STEP_MS)
                                     for i,t in enumerate(p.ons)), 5)
            # The emulator rejects data over 16 bytes and any cross-page write.
            self.assertTrue(all(len(data) <= 17 for _,data in oled.i2c.writes))

    def test_display_disconnect_does_not_stop_the_sequencer(self):
        clock = Clock()
        m, p, oled = SongMaker(), Player(clock), DrawingOLED(clock)
        m.display_synced(oled, clock.now)
        m.pattern = 1
        m.start(clock.now, p)
        m.tick(clock.now, p)
        m.display_tick(oled, clock.now)
        oled.i2c.fail_after = 1
        clock.now += 10
        m.display_tick(oled, clock.now)
        self.assertIsNone(m._pump)
        for _ in range(4):
            clock.now += STEP_MS
            m.tick(clock.now, p)
        self.assertEqual(len(p.ons), 2)
        m.pause(p)
        self.assertFalse(p.active)


if __name__ == "__main__":
    unittest.main()
