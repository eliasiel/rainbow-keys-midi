"""Real SSD1306 driver: enforce zero display I/O while MIDI is active and safe rollback."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from toy_song_anim import SongAnimation
from test_maker_display import DrawingOLED


class FrameBuffer:
    MONO_VLSB = 0
    pixel = DrawingOLED.pixel
    fill_rect = DrawingOLED.fill_rect
    rect = DrawingOLED.rect
    line = DrawingOLED.line

    def __init__(self, buffer, width, height, fmt):
        self.buffer, self.width, self.height = buffer, width, height

    def fill(self, color):
        self.buffer[:] = bytes([255 if color else 0]) * len(self.buffer)


spec = importlib.util.spec_from_file_location("tested_ssd1306", ROOT / "src/ssd1306.py")
driver = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"micropython": types.SimpleNamespace(const=lambda x:x),
                              "framebuf": types.SimpleNamespace(FrameBuffer=FrameBuffer, MONO_VLSB=0)}):
    spec.loader.exec_module(driver)


class Bus:
    def __init__(self):
        self.writes, self.music, self.fail = [], False, False

    def writeto(self, addr, data):
        if self.music:
            raise AssertionError("Display bus touched during MIDI playback")
        if self.fail:
            raise OSError(5)
        self.writes.append(bytes(data))


class AnimationTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pending, self.disabled = str(Path(folder.name)/"pending"), str(Path(folder.name)/"disable")
        self.bus = Bus()
        self.oled = driver.SSD1306_I2C(128,64,self.bus)
        self.disp = types.SimpleNamespace(oled=self.oled)
        self.playing = False
        self.engine = types.SimpleNamespace(any_active=lambda:self.playing)
        self.anim = SongAnimation(True, self.disabled, self.pending)
        replacement = patch.object(time, "sleep_ms", lambda ms:None, create=True)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_controller_animates_without_any_host_work_or_display_access(self):
        self.assertTrue(self.anim.prepare(self.disp,self.engine))
        self.assertEqual([packet[1] for packet in self.bus.writes[-8:]],
                         [0x27,0,2,0,7,0,255,0x2F])
        self.assertTrue(Path(self.pending).exists())
        self.playing = self.bus.music = True
        before = len(self.bus.writes)
        for _ in range(100):
            self.oled.show()
            self.oled.write_cmd(0xAF)
            self.oled.write_data(self.oled.buffer)
            self.oled.contrast(255)
        self.assertFalse(self.anim.stop(self.engine))
        self.assertFalse(self.anim.prepare(self.disp,self.engine))
        self.assertEqual(len(self.bus.writes),before)
        self.playing = self.bus.music = False
        self.assertTrue(self.anim.stop(self.engine))
        self.assertEqual(self.bus.writes[before],b"\x00\x2e")
        self.assertTrue(any(packet[0] == 0x40 for packet in self.bus.writes[before+1:]))
        self.assertFalse(Path(self.pending).exists())
        self.assertFalse(self.oled._song_scroll_active)

    def test_reset_leaves_marker_and_disables_next_session(self):
        self.assertTrue(self.anim.prepare(self.disp,self.engine))
        before = len(self.bus.writes)
        self.oled.init_display()
        self.assertEqual(self.bus.writes[before],b"\x80\x2e")
        self.assertFalse(self.oled._song_scroll_active)
        rebooted = SongAnimation(True,self.disabled,self.pending)
        before = len(self.bus.writes)
        self.assertFalse(rebooted.prepare(self.disp,self.engine))
        self.assertEqual(len(self.bus.writes),before)

    def test_rollback_and_flag_restore_original_static_behavior(self):
        before = len(self.bus.writes)
        Path(self.disabled).touch()
        self.assertFalse(self.anim.prepare(self.disp,self.engine))
        Path(self.disabled).unlink()
        self.anim.enabled = False
        self.assertFalse(self.anim.prepare(self.disp,self.engine))
        self.assertEqual(len(self.bus.writes),before)
        self.assertFalse(Path(self.pending).exists())

    def test_failure_falls_back_without_touching_the_song_engine(self):
        self.bus.fail = True
        self.assertFalse(self.anim.prepare(self.disp,self.engine))
        self.assertTrue(self.anim.blocked)
        self.assertFalse(self.anim.active)
        self.assertIsNone(self.disp.oled)
        self.assertTrue(Path(self.pending).exists())

    def test_cleanup_failure_keeps_recovery_marker(self):
        self.assertTrue(self.anim.prepare(self.disp,self.engine))
        self.bus.fail = True
        self.assertFalse(self.anim.stop(self.engine))
        self.assertTrue(Path(self.pending).exists())
        self.assertIsNone(self.disp.oled)

    def test_old_driver_is_not_allowed_to_start_unguarded_scroll(self):
        self.oled.SONG_SCROLL_GUARD = False
        before = len(self.bus.writes)
        self.assertFalse(self.anim.prepare(self.disp,self.engine))
        self.assertEqual(len(self.bus.writes),before)


if __name__ == "__main__":
    unittest.main()
