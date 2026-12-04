"""Offline checks: the proposed profile preserves levels and sends legal MIDI."""
from pathlib import Path
import sys
import time
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import audio_quality_test as A

time.ticks_ms = lambda: 0
time.ticks_diff = lambda a, b: a - b


class Player:
    REG_VOL = 11
    REG_WRAM = 6
    REG_WRAMADDR = 7
    SPI_BAUDRATE = 1000000

    def __init__(self):
        self.regs = {11: 0, 2: 0x0200}
        self.config1 = 0xA5A0
        self.calls = []
        self.ready = True
        self.pin = []
        self.spi = types.SimpleNamespace(write=lambda data: self.calls.append(bytes(data)))
        self.xdcs = types.SimpleNamespace(value=lambda v: self.pin.append(v))

    def _prepare_bus(self):
        pass

    def wait_ready(self, timeout_ms):
        return self.ready

    def write_reg(self, reg, value):
        if reg == 6:
            self.config1 = value
        else:
            self.regs[reg] = value

    def read_reg(self, reg):
        return self.config1 if reg == 6 else self.regs[reg]


class ProfileTests(unittest.TestCase):
    def test_dry_profile_preserves_gain_and_unrelated_config_bits(self):
        p = Player()
        saved = {"spi_hz": 1000000, "bass": 0x0200, "config1": 0xA5A0, "volume": 0}
        A.apply_profile(p, saved, True)
        self.assertEqual(p.config1, 0xA5A1)
        self.assertEqual(p.regs[11], 0)
        self.assertEqual(p.SPI_BAUDRATE, 500000)
        self.assertEqual(p.regs[2], 0)
        A.apply_profile(p, saved, False)
        self.assertEqual(p.config1, 0xA5A0)
        self.assertEqual(p.SPI_BAUDRATE, 1000000)
        self.assertEqual(p.regs[2], 0x0200)
        self.assertEqual(p.regs[11], 0)

    def test_midi_bytes_keep_velocity_and_channel_volume_values(self):
        p = Player()
        clean = A.CleanMidi(p)
        clean.midi_note_on(2, 72, 101)
        clean.midi_control_change(2, 7, 127)
        clean.midi_control_change(2, 11, 127)
        clean.midi_program_change(2, 46)
        self.assertEqual(p.calls, [b"\x00\x92\x00\x48\x00\x65",
                                  b"\x00\xb2\x00\x07\x00\x7f",
                                  b"\x00\xb2\x00\x0b\x00\x7f",
                                  b"\x00\xc2\x00\x2e"])
        self.assertEqual(p.pin, [0, 1] * 4)

    def test_not_ready_never_sends_corrupt_data(self):
        p = Player()
        p.ready = False
        clean = A.CleanMidi(p)
        with self.assertRaises(OSError):
            clean.midi_note_on(0, 60, 100)
        self.assertEqual(clean.timeouts, 1)
        self.assertEqual(p.calls, [])
        self.assertEqual(p.pin, [])

    def test_failed_spi_write_always_releases_chip_select(self):
        p = Player()
        def fail(data):
            raise OSError("SPI interrupted")
        p.spi.write = fail
        with self.assertRaises(OSError):
            A.CleanMidi(p).midi_note_on(0, 60, 100)
        self.assertEqual(p.pin, [0, 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
