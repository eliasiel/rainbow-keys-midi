"""Desktop regression tests for the real boot SEV, RGB, OLBM and SongEngine.

Run: python tools/test_startup.py
Fake clock and hardware: these checks do not certify VS1053 sound or bus timing.
"""
import contextlib
import gc
import io
from pathlib import Path
import struct
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "intro"
sys.path[:0] = [str(ROOT / "src"), str(ASSETS)]

# Only the FrameBuffer wrapper is replaced; OlbmStream still reads real frames.
sys.modules["framebuf"] = types.SimpleNamespace(
    MONO_VLSB=0, FrameBuffer=lambda buf, w, h, fmt: (bytes(buf), w, h))
import song_engine as E
import toy_anims as A
import toy_startup as S


class Clock:
    PERIOD = 1 << 30

    def __init__(self):
        self.now = 100000
        self.stall = False
        self.audio_start = None

    def ticks_ms(self):
        return self.now % self.PERIOD

    def sleep_ms(self, ms):
        self.now += ms
        if self.stall and self.audio_start is not None and self.now - self.audio_start >= 5100:
            self.now += 900
            self.stall = False

    @classmethod
    def ticks_diff(cls, a, b):
        return (a - b + cls.PERIOD // 2) % cls.PERIOD - cls.PERIOD // 2


class Watchdog:
    def __init__(self, clock):
        self.clock = clock
        self.feeds = [clock.now]

    def feed(self):
        if self.clock.now - self.feeds[-1] >= 8000:
            raise RuntimeError("watchdog expired")
        self.feeds.append(self.clock.now)


class Synth:
    REG_VOL = 11

    def __init__(self, clock):
        self.clock = clock
        self.events = []
        self.held = set()
        self.cost = 0

    def record(self, kind, ch, a, b=0):
        self.events.append((self.clock.now, kind, ch, a, b))
        self.clock.now += self.cost

    def midi_note_on(self, ch, n, v):
        self.record("on", ch, n, v)
        self.held.add((ch, n))

    def midi_note_off(self, ch, n):
        self.record("off", ch, n)
        self.held.discard((ch, n))

    def midi_program_change(self, ch, p):
        self.record("prog", ch, p)

    def midi_control_change(self, ch, c, v):
        self.record("cc", ch, c, v)

    def midi_bytes(self, st, a=0, b=0):
        ch = st & 15
        self.record("raw", ch, a, b)
        if st & 0xF0 == 0xB0 and a == 123:
            self.held = {key for key in self.held if key[0] != ch}

    def write_reg(self, *args):
        pass


class Keypad:
    def __init__(self, clock):
        self.clock = clock
        self.colors = [None] * 16
        self.updates = 0
        self.fail_after = None

    def illuminate(self, pad, r, g, b):
        self.colors[pad] = (r, g, b)

    def update(self):
        self.updates += 1
        if self.fail_after == self.updates:
            raise OSError("keypad SPI interrupted")
        self.clock.now += 2  # force elapsed-time scheduling, not sleep counting


class I2C:
    """Emulate SSD1306 address windows and physical RAM at the measured bus rate."""
    def __init__(self, clock):
        self.clock = clock
        self.ram = bytearray(1024)
        self.writes = []
        self.x = 0
        self.page = 0
        self.fail_after = None

    def writeto(self, addr, data):
        data = bytes(data)
        if self.fail_after == len(self.writes) + 1:
            raise OSError("OLED disconnected")
        self.writes.append((self.clock.now, data))
        if data[0] == 0:
            assert len(data) == 7 and data[1] == 0x21 and data[4] == 0x22
            assert data[5] == data[6]
            self.x, self.page = data[2], data[5]
            assert data[3] - data[2] + 1 <= 16
            self.clock.now += 2
        else:
            assert data[0] == 0x40 and len(data) <= 17
            offset = self.page * 128 + self.x
            self.ram[offset:offset + len(data) - 1] = data[1:]
            self.clock.now += max(1, (len(data) + 3) // 4)


class OLED:
    width = 128
    height = 64

    def __init__(self, clock):
        self.buffer = bytearray(1024)
        self.image = None
        self.i2c = I2C(clock)
        self.addr = 0x3C

    def fill(self, value):
        self.buffer[:] = bytes([255 if value else 0]) * len(self.buffer)

    def blit(self, fb, x, y):
        data, w, h = fb
        self.image = data
        for sy in range(h):
            for sx in range(w):
                if data[(sy // 8) * w + sx] & (1 << (sy % 8)):
                    dy = sy + y
                    self.buffer[(dy // 8) * self.width + x + sx] |= 1 << (dy % 8)


class Engine(E.SongEngine):
    def __init__(self, synth, clock):
        super().__init__(synth)
        self.clock = clock
        self.started = None
        self.polls = []

    def set_pad(self, pad, on):
        result = super().set_pad(pad, on)
        if on and self.started is None:
            self.started = self.play_start
            self.clock.audio_start = self.clock.now
        return result

    def poll(self, budget=64):
        self.polls.append(self.clock.now)
        return super().poll(budget)


class StartupTests(unittest.TestCase):
    def setUp(self):
        # Other host suites reuse the fake clock/display without intro assets.
        import startup_rgb
        self.rgb = startup_rgb
        self.clock = Clock()
        self.synth = Synth(self.clock)
        self.keypad = Keypad(self.clock)
        self.oled = OLED(self.clock)
        self.engine = Engine(self.synth, self.clock)
        self.watchdog = Watchdog(self.clock)
        self.shows = []
        self.frames = []
        self.streams = []
        self.logs = []
        self.prepared = []
        self.guard = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patches = [
            patch.object(time, "ticks_ms", self.clock.ticks_ms, create=True),
            patch.object(time, "ticks_diff", self.clock.ticks_diff, create=True),
            patch.object(time, "ticks_add", lambda a, b: (a + b) % Clock.PERIOD, create=True),
            patch.object(time, "sleep_ms", self.clock.sleep_ms, create=True),
            patch.object(gc, "mem_free", lambda: 200000, create=True),
            patch.object(S, "INTRO_SEV", str(ASSETS / "rainbow_keys_intro.sev")),
            patch.object(S, "INTRO_OLBM", str(ASSETS / "rainbow_keys_intro.olbm")),
            patch.dict(sys.modules, {"toy_log": types.SimpleNamespace(event=self.log)}),
        ]
        original_open = A.open_stream_path
        original_draw = self.rgb.draw_frame

        def open_stream(*args, **kwargs):
            stream = original_open(*args, **kwargs)
            self.streams.append(stream)
            return stream

        def draw_frame(keypad, frame):
            self.frames.append((self.clock.now, frame))
            return original_draw(keypad, frame)

        patches += [patch.object(A, "open_stream_path", open_stream),
                    patch.object(self.rgb, "draw_frame", draw_frame)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        E.set_pool(bytearray(E.POOL_SIZE))
        self.addCleanup(E.set_pool, None)

    def log(self, *args):
        self.assertFalse(self.engine.any_active(), "flash logging during music")
        self.logs.append(args)

    def show(self):
        self.assertFalse(self.engine.any_active(), "OLED push during music")
        self.shows.append(self.clock.now)
        self.clock.now += 5
        return True

    def prepare(self):
        self.assertFalse(self.engine.any_active())
        self.prepared.append(self.clock.now)

    def audio_guard(self, fn):
        self.guard.append("pause")
        try:
            fn()
        finally:
            self.guard.append("resume")

    def run_intro(self, oled=True):
        with contextlib.redirect_stdout(io.StringIO()):
            return S.run(self.engine, self.keypad, A,
                         self.oled if oled else None, self.show, self.watchdog,
                         prepare_audio=self.prepare, audio_guard=self.audio_guard)

    def assert_clean(self):
        self.assertIsNone(self.engine.buf)
        self.assertIsNone(self.engine.play_start)
        self.assertFalse(self.engine.any_active())
        self.assertFalse(self.synth.held)
        self.assertTrue(self.engine.loop, "default looping restored for Songs/Band")
        self.assertTrue(all(s._f.closed for s in self.streams))

    def test_real_assets_share_5220ms_clock_with_chunked_oled(self):
        start = self.clock.now
        self.assertTrue(self.run_intro())
        self.assertEqual(Counter(e[2] for e in self.synth.events if e[1] == "on"),
                         {0: 17, 1: 14, 2: 15, 3: 13})
        self.assertEqual([f for _, f in self.frames], list(range(87)))
        self.assertEqual(self.shows, [], "full-screen show must never block music")
        self.assertEqual(self.clock.now - start, 5220)
        self.assertGreater(S.LAST_TIMING["oled_frames"], 10)
        self.assertEqual(S.LAST_TIMING["oled_last_frame"], 86)
        self.assertEqual(S.LAST_TIMING["presentation_ms"], 5220)
        self.assertEqual(S.LAST_TIMING["music_rgb_ms"], 5220)
        self.assertEqual(S.LAST_TIMING["startup_total_ms"], 5220)
        self.assertEqual(S.LAST_TIMING["midi_note_ons"], 59)
        self.assertEqual(S.LAST_TIMING["midi_note_offs"], 59)
        self.assertEqual(S.LAST_TIMING["midi_errors"], 0)
        self.assertEqual(S.LAST_TIMING["midi_skipped"], 0)
        self.assertLess(S.LAST_TIMING["midi_max_lag_ms"], 10)
        self.assertNotIn("oled_disabled", S.LAST_TIMING)
        self.assertEqual(self.clock.ticks_diff(self.clock.ticks_ms(), self.engine.started), 5220)
        self.assertLess(self.oled.i2c.writes[0][0] - self.engine.started, 60)
        self.assertTrue(all(start <= t < start + 5220 for t, _ in self.oled.i2c.writes))
        self.assertEqual(self.guard, ["pause", "resume"])
        last = (ASSETS / "rainbow_keys_intro.olbm").read_bytes()[-714:]
        self.assertEqual(self.oled.image, last)
        self.assertEqual(self.oled.i2c.ram, self.oled.buffer, "final picture reached physical display")
        packed = self.rgb.FRAMES[-8:]
        expected = [self.rgb.PALETTE[(b >> shift) & 15] for b in packed for shift in (4, 0)]
        self.assertEqual(self.keypad.colors, expected)
        self.assertGreater(len(self.watchdog.feeds), 500)
        self.assertLess(max(b - a for a, b in zip(self.watchdog.feeds, self.watchdog.feeds[1:])), 20)
        self.assert_clean()

    def test_shortened_opening_and_finale_fit_inside_shared_timeline(self):
        self.assertEqual(S._oled_frame(0), 0)
        self.assertEqual(S._oled_frame(180), 11)
        self.assertEqual(S._oled_frame(S.OLED_FINAL_MS), 86)
        self.assertEqual(S._oled_frame(5219), 86)

    def test_incremental_display_crosses_page_boundaries_and_sends_only_differences(self):
        pump = S.OledPump(self.oled)
        self.oled.buffer[126:132] = b"\x11\x22\x33\x44\x55\x66"
        self.oled.buffer[1023] = 99
        pump.begin()
        while pump.busy:
            pump.step()
        self.assertEqual(self.oled.i2c.ram, self.oled.buffer)
        self.assertEqual(pump.bytes_sent, 7)
        count = len(self.oled.i2c.writes)
        pump.begin()
        pump.step()
        self.assertFalse(pump.busy)
        self.assertEqual(len(self.oled.i2c.writes), count)

    def test_oled_failure_parks_display_and_music_still_finishes_on_time(self):
        self.oled.i2c.fail_after = 10
        self.assertTrue(self.run_intro())
        self.assertIn("oled_disabled", S.LAST_TIMING)
        self.assertEqual(S.LAST_TIMING["music_rgb_ms"], 5220)
        self.assertEqual(S.LAST_TIMING["midi_note_ons"], 59)
        self.assert_clean()

    def test_rgb_uses_first_activation_clock_even_with_midi_io_cost(self):
        self.synth.cost = 1
        self.assertTrue(self.run_intro())
        for timestamp, frame in self.frames:
            elapsed = self.clock.ticks_diff(timestamp % Clock.PERIOD, self.engine.started)
            self.assertEqual(frame, elapsed // 60)
        self.assertEqual(sum(e[1] == "on" for e in self.synth.events), 59)
        self.assert_clean()

    def test_ticks_wrap_during_soundtrack(self):
        self.clock.now = Clock.PERIOD - 2000
        self.watchdog.feeds = [self.clock.now]
        self.assertTrue(self.run_intro())
        self.assertEqual([f for _, f in self.frames], list(range(87)))
        self.assertEqual(sum(e[1] == "on" for e in self.synth.events), 59)
        self.assert_clean()

    def test_stall_skips_frames_and_never_restarts_or_bursts_at_endpoint(self):
        self.clock.stall = True
        self.assertTrue(self.run_intro())
        self.assertEqual([f for _, f in self.frames], sorted({f for _, f in self.frames}))
        self.assertEqual(self.frames[-1][1], 86)
        self.assertFalse([e for e in self.synth.events if e[1] == "on"
                          and self.clock.ticks_diff(e[0] % Clock.PERIOD, self.engine.started) >= 5220])
        self.assert_clean()

    def test_engine_stops_instead_of_wrapping_when_poll_crosses_deadline(self):
        self.assertTrue(self.engine.load([], {}, song_path=S.INTRO_SEV))
        self.engine.loop = False
        self.engine.arm_all_parts()
        self.engine.poll()
        count = sum(e[1] == "on" for e in self.synth.events)
        self.clock.now += 5221
        self.assertFalse(self.engine.poll())
        self.assertEqual(sum(e[1] == "on" for e in self.synth.events), count)
        self.engine.clear()
        self.assert_clean()

    def test_existing_song_loop_remains_enabled(self):
        self.assertTrue(self.engine.load([], {}, song_path=S.INTRO_SEV))
        self.engine.arm_all_parts()
        self.engine.poll()
        count = sum(e[1] == "on" for e in self.synth.events)
        self.clock.now += 5221
        self.assertTrue(self.engine.poll())
        self.assertGreater(sum(e[1] == "on" for e in self.synth.events), count)
        self.engine.clear()
        self.assert_clean()

    def test_missing_soundtrack_requests_fallback_before_video_or_audio(self):
        with patch.object(S, "INTRO_SEV", str(Path(self.tmp.name) / "missing.sev")):
            self.assertFalse(self.run_intro())
        self.assertEqual(self.shows, [])
        self.assertEqual(self.synth.events, [])
        self.assertTrue(self.logs)
        self.assert_clean()

    def test_missing_oled_pack_requests_fallback(self):
        with patch.object(S, "INTRO_OLBM", str(Path(self.tmp.name) / "missing.olbm")):
            self.assertFalse(self.run_intro())
        self.assertEqual(self.frames, [])
        self.assert_clean()

    def test_missing_rgb_module_requests_fallback(self):
        with patch.dict(sys.modules, {"startup_rgb": None}):
            self.assertFalse(self.run_intro())
        self.assertEqual(self.synth.events, [])
        self.assert_clean()

    def test_bad_duration_or_part_count_requests_fallback(self):
        for offset, fmt, value in ((8, "<I", 5000), (6, "<H", 3)):
            with self.subTest(value=value):
                blob = bytearray((ASSETS / "rainbow_keys_intro.sev").read_bytes())
                struct.pack_into(fmt, blob, offset, value)
                path = Path(self.tmp.name) / "invalid.sev"
                path.write_bytes(blob)
                with patch.object(S, "INTRO_SEV", str(path)):
                    self.assertFalse(self.run_intro())
                self.assert_clean()

    def test_truncated_oled_frame_parks_display_without_replaying_tune(self):
        path = Path(self.tmp.name) / "truncated.olbm"
        path.write_bytes((ASSETS / "rainbow_keys_intro.olbm").read_bytes()[:15 + 714])
        with patch.object(S, "INTRO_OLBM", str(path)):
            self.assertTrue(self.run_intro())
        self.assertIn("oled_disabled", S.LAST_TIMING)
        self.assertEqual(S.LAST_TIMING["midi_note_ons"], 59)
        self.assert_clean()

    def test_keypad_failure_silences_tune_before_logging_and_fallback(self):
        self.keypad.fail_after = 30
        self.assertFalse(self.run_intro())
        self.assertTrue(self.logs)
        self.assertEqual(self.guard, ["pause", "resume"])
        self.assert_clean()

    def test_missing_display_still_allows_sound_and_rgb(self):
        self.assertTrue(self.run_intro(oled=False))
        self.assertEqual(self.shows, [])
        self.assertEqual(sum(e[1] == "on" for e in self.synth.events), 59)
        self.assert_clean()


if __name__ == "__main__":
    unittest.main(verbosity=2)
