"""Song Maker timing, editing and note cleanup; no attached hardware required."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))
time.ticks_add = lambda a, b: (a + b) & 0x3FFFFFFF
time.ticks_diff = lambda a, b: ((a - b + 0x20000000) & 0x3FFFFFFF) - 0x20000000
from toy_maker import SongMaker, STEP_MS, GATE_MS, ROW_NOTES, ROW_CHANNELS


class Synth:
    def __init__(self):
        self.events = []
        self.active = set()

    def note_on(self, note, velocity, channel):
        self.events.append(("on", note, channel))
        self.active.add((note, channel))

    def note_off(self, note, channel):
        self.events.append(("off", note, channel))
        self.active.discard((note, channel))

    def program_change(self, *args):
        pass


class MakerTest(unittest.TestCase):
    def setUp(self):
        self.m = SongMaker()
        self.p = Synth()

    def test_every_pad_maps_to_its_row_and_column(self):
        for pad in range(16):
            m, p = SongMaker(), Synth()
            m.press(pad, 0, p)
            self.assertEqual(p.events, [("on", ROW_NOTES[pad % 4], ROW_CHANNELS[pad % 4])])
            m.pause(p)
            p.events.clear()
            m.start(1000, p)
            for col in range(4):
                m.tick(1000 + col * STEP_MS, p)
                self.assertEqual(m.column, col)
                self.assertEqual(len([e for e in p.events if e[0] == "on"]), int(col >= pad // 4))

    def test_chords_drums_and_repeat_share_one_clock(self):
        self.m.pattern = 0x000F  # all four instruments on beat zero
        self.m.start(1000, self.p)
        self.m.tick(1000, self.p)
        self.assertEqual(len(self.p.active), 4)
        self.m.tick(1000 + GATE_MS, self.p)
        self.assertFalse(self.p.active)
        for col in range(1, 5):
            self.m.tick(1000 + col * STEP_MS, self.p)
        self.assertEqual(self.m.column, 0)
        self.assertEqual(len([e for e in self.p.events if e[0] == "on"]), 8)

    def test_toggle_remove_live_edit_and_pause(self):
        self.m.press(0, 0, self.p)
        self.m.press(0, 1, self.p)
        self.assertEqual(self.m.pattern, 0)
        self.assertFalse(self.p.active)
        self.m.start(10, self.p)
        self.m.tick(10, self.p)
        self.m.press(6, 100, self.p)  # kick on beat two (pad 6)
        self.assertFalse(self.p.active)  # live edit does not fire off-beat
        self.m.tick(10 + STEP_MS, self.p)
        self.assertEqual(self.p.active, {(36, 9)})
        self.m.pause(self.p)
        self.assertFalse(self.p.active)
        self.assertEqual(self.m.pattern, 1 << 6)
        self.m.tick(10000, self.p)
        self.assertFalse(self.p.active)

    def test_retrigger_cancels_previous_deadline(self):
        self.m.press(0, 0, self.p)
        self.m.press(1, 100, self.p)
        self.m.tick(GATE_MS, self.p)
        self.assertTrue(self.p.active)
        self.m.tick(100 + GATE_MS, self.p)
        self.assertFalse(self.p.active)

    def test_leave_preserves_pattern_clear_erases_and_no_notes_leak(self):
        self.m.pattern = 0xFFFF
        self.m.start(0, self.p)
        self.m.tick(0, self.p)
        self.m.leave(self.p)
        self.assertFalse(self.p.active)
        self.m.enter(self.p)
        self.assertEqual(self.m.pattern, 0xFFFF)
        self.m.start(1, self.p)
        self.m.tick(1, self.p)
        self.m.clear(self.p)
        self.assertFalse(self.p.active)
        self.assertEqual(self.m.pattern, 0)
        self.assertTrue(self.m.running)
        self.m.press(6, 100, self.p)
        self.m.tick(1 + STEP_MS, self.p)
        self.assertEqual(self.p.active, {(36, 9)})

    def test_clock_wrap_and_stall_do_not_burst(self):
        self.m.pattern = 0xFFFF
        start = 0x3FFFFFFF - 200
        self.m.start(start, self.p)
        self.m.tick(start, self.p)
        self.m.tick(time.ticks_add(start, STEP_MS), self.p)
        self.assertEqual(self.m.column, 1)
        self.p.events.clear()
        self.m.tick(time.ticks_add(start, STEP_MS * 21), self.p)
        self.assertEqual(self.m.column, 1)
        self.assertEqual(len([e for e in self.p.events if e[0] == "on"]), 4)
        self.m.tick(time.ticks_add(start, STEP_MS * 21), self.p)
        self.assertEqual(len([e for e in self.p.events if e[0] == "on"]), 4)

    def test_empty_pads_are_white_selected_pads_gain_color_and_erase_restores_white(self):
        class Pads:
            def __init__(self): self.rgb = {}
            def get_num_pads(self): return 16
            def illuminate(self, pad, r, g, b): self.rgb[pad] = (r, g, b)
            def update(self): pass
        pads = Pads()
        self.m.draw_leds(pads)
        self.assertEqual(list(pads.rgb.values()), [(32,32,32)] * 16)
        for pad in range(16):
            self.m.press(pad, 0, self.p)
        self.m.draw_leds(pads)
        self.assertTrue(all(len(set(rgb)) > 1 for rgb in pads.rgb.values()))
        for pad in range(16):
            self.m.press(pad, 1, self.p)
        self.m.draw_leds(pads)
        self.assertEqual(list(pads.rgb.values()), [(32,32,32)] * 16)
        self.m.pattern = (1 << 0) | (1 << 1)
        self.m.start(0, self.p)
        self.m.tick(0, self.p)
        self.m.draw_leds(pads)
        self.assertGreater(sum(pads.rgb[0]), sum(pads.rgb[4]))  # beat 0 lit vs beat 1
        self.assertGreater(sum(pads.rgb[1]), sum(pads.rgb[5]))
        self.assertEqual(pads.rgb[8], (32,32,32))   # beat 2, not the playhead column
        self.assertEqual(pads.rgb[9], (32,32,32))
        self.assertTrue(all(max(rgb) > 0 for rgb in pads.rgb.values()))


if __name__ == "__main__":
    unittest.main()
