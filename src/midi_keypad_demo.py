# MIDI Keypad Demo - self-contained
# Pads 0-7: A4 C5 D5 D#5 E5 G5 A5 C6

import time
from machine import Pin, SoftSPI
import picokeypad
from config import config, AUDIO_MASTER_VOL

# RT-MIDI plugin (VS1053b official)
# Vendor data is a local deployment prerequisite; see docs/ASSETS.md.


CHANNEL = 0
VELOCITY = 110
INSTRUMENT = 0  # piano; try 24=guitar, 40=violin, 73=flute
NOTES = [69, 72, 74, 75, 76, 79, 81, 84]
NUM_NOTE_PADS = 8


class VS1053:
    REG_MODE = 0x00
    REG_STATUS = 0x01
    REG_CLOCKF = 0x03
    REG_VOL = 0x0B
    REG_AUDATA = 0x05
    REG_WRAM = 0x06
    REG_WRAMADDR = 0x07
    REG_AIADDR = 0x0A
    SPI_BAUDRATE = 1_000_000

    def __init__(self, spi, xcs, xdcs, dreq, xreset, sd_cs):
        self.spi = spi
        self.xcs = xcs
        self.xdcs = xdcs
        self.dreq = dreq
        self.xreset = xreset
        self.sd_cs = sd_cs
        try:
            import sd_reader
            self._bus_owner = sd_reader.bus_owner
        except ImportError:
            self._bus_owner = None
        xcs.value(1)
        xdcs.value(1)
        xreset.value(1)
        sd_cs.value(1)

    def _prepare_bus(self):
        """Restore codec SPI mode and deselect every device on the shared bus."""
        if self._bus_owner is not None and self._bus_owner() == "sd":
            raise OSError("VS1053 SPI used while SD owns bus; call prime_audio first")
        self.sd_cs.value(1)
        self.xcs.value(1)
        self.xdcs.value(1)
        try:
            self.spi.init(baudrate=self.SPI_BAUDRATE, polarity=0, phase=0)
        except Exception:
            pass

    def wait_ready(self, timeout_ms=200):
        start = time.ticks_ms()
        while self.dreq.value() == 0:
            if time.ticks_diff(time.ticks_ms(), start) > timeout_ms:
                return False
            time.sleep_us(50)
        return True

    def write_reg(self, reg, value):
        self._prepare_bus()
        self.wait_ready(timeout_ms=200)
        self.xcs.value(0)
        self.spi.write(bytes([0x02, reg, (value >> 8) & 0xFF, value & 0xFF]))
        self.xcs.value(1)

    def read_reg(self, reg):
        self._prepare_bus()
        self.wait_ready(timeout_ms=200)
        self.xcs.value(0)
        self.spi.write(bytes([0x03, reg]))
        result = self.spi.read(2)
        self.xcs.value(1)
        return (result[0] << 8) | result[1]

    def reset(self):
        self.sd_cs.value(1)
        self.xcs.value(1)
        self.xdcs.value(1)
        # Short XRESET pulse (long pulse can brown out weak USB ports)
        self.xreset.value(0)
        time.sleep_ms(5)
        self.xreset.value(1)
        time.sleep_ms(50)
        self.write_reg(self.REG_MODE, 0x0804)
        time.sleep_ms(50)
        self.write_reg(self.REG_CLOCKF, 0x8800)
        time.sleep_ms(10)
        self.write_reg(self.REG_VOL, AUDIO_MASTER_VOL)

    def _xdcs_write(self, data):
        self._prepare_bus()
        self.wait_ready()
        self.xdcs.value(0)
        self.spi.write(data)
        self.xdcs.value(1)

    def load_rtmidi(self):
        from vs1053_patch import RTMIDI_PLUGIN
        i = 0
        while i < len(RTMIDI_PLUGIN):
            addr = RTMIDI_PLUGIN[i]
            i += 1
            if i >= len(RTMIDI_PLUGIN):
                break
            n = RTMIDI_PLUGIN[i]
            i += 1
            if n & 0x8000:
                n &= 0x7FFF
                val = RTMIDI_PLUGIN[i]
                i += 1
                for _ in range(n):
                    self.write_reg(addr, val)
            else:
                for _ in range(n):
                    if i >= len(RTMIDI_PLUGIN):
                        break
                    self.write_reg(addr, RTMIDI_PLUGIN[i])
                    i += 1
        self.write_reg(self.REG_AIADDR, 0x0050)
        time.sleep_ms(50)
        self._xdcs_write(bytes([0x00] * 32))
        time.sleep_ms(100)
        self.write_reg(self.REG_VOL, AUDIO_MASTER_VOL)

    def midi_bytes(self, *vals):
        # Once adjusted by the user, song CC7 events must not undo the knob.
        if len(vals) == 3 and (vals[0] & 0xF0) == 0xB0 and vals[1] == 7:
            volume = getattr(self, "_user_midi_volume", None)
            if volume is not None:
                vals = (vals[0], 7, volume)
        # Reuse buffer — song mode sends thousands of short MIDI msgs
        n = len(vals)
        need = n * 2
        mb = getattr(self, "_midi_buf", None)
        if mb is None or len(mb) < need:
            mb = bytearray(need)
            self._midi_buf = mb
        for i, v in enumerate(vals):
            mb[i * 2] = 0x00
            mb[i * 2 + 1] = v & 0xFF
        self._prepare_bus()
        self.wait_ready()
        self.xdcs.value(0)
        # slice is tiny (usually 6 bytes) and avoids memoryview SoftSPI quirks
        self.spi.write(mb if need == len(mb) else mb[:need])
        self.xdcs.value(1)

    def note_on(self, note, velocity=VELOCITY, channel=CHANNEL):
        self.midi_bytes(0x90 | (channel & 0x0F), note, velocity)

    def set_midi_volume(self, value):
        self._user_midi_volume = max(0, min(127, int(value)))
        for ch in range(16):
            self.midi_bytes(0xB0 | ch, 7, self._user_midi_volume)
        return self._user_midi_volume

    def note_off(self, note, channel=CHANNEL):
        self.midi_bytes(0x80 | (channel & 0x0F), note, 0)

    def program_change(self, program, channel=CHANNEL):
        self.midi_bytes(0xC0 | (channel & 0x0F), program)

    # API used by midi_parser.play_midi_file (channel first)
    def midi_note_on(self, channel, note, velocity):
        self.note_on(note, velocity, channel)

    def midi_note_off(self, channel, note):
        self.note_off(note, channel)

    def midi_program_change(self, channel, program):
        self.program_change(program, channel)

    def midi_control_change(self, channel, control, value):
        self.midi_bytes(0xB0 | (channel & 0x0F), control, value)


def hsv_to_rgb(h, s, v):
    h = h % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    if h < 60:
        r, g, b = c, x, 0
    elif h < 120:
        r, g, b = x, c, 0
    elif h < 180:
        r, g, b = 0, c, x
    elif h < 240:
        r, g, b = 0, x, c
    elif h < 300:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return int((r + m) * 255), int((g + m) * 255), int((b + m) * 255)


def main():
    print("MIDI Keypad Demo")

    keypad = picokeypad.PicoKeypad()
    keypad.set_brightness(0.2)
    num_pads = keypad.get_num_pads()
    base_colors = []
    positions = [0, 1, 2, 3, 7, 6, 5, 4]
    for i in range(NUM_NOTE_PADS):
        base_colors.append(hsv_to_rgb((positions[i] * 22.5) % 360, 1.0, 1.0))

    a = config.audio
    sd_cs = Pin(config.sd.CS, Pin.OUT, value=1)
    spi = SoftSPI(
        baudrate=1000000,
        polarity=0,
        phase=0,
        sck=Pin(a.SCLK),
        mosi=Pin(a.MOSI),
        miso=Pin(a.MISO),
    )
    player = VS1053(
        spi,
        Pin(a.XCS, Pin.OUT, value=1),
        Pin(a.XDCS, Pin.OUT, value=1),
        Pin(a.DREQ, Pin.IN, Pin.PULL_UP),
        Pin(a.XRESET, Pin.OUT, value=1),
        sd_cs,
    )
    player.reset()
    player.load_rtmidi()
    player.program_change(INSTRUMENT)

    player.note_on(72, 100)
    time.sleep_ms(300)
    player.note_off(72)
    print("READY - press pads 0-7")

    last = 0
    while True:
        states = keypad.get_button_states()
        if states != last:
            for i in range(NUM_NOTE_PADS):
                bit = 1 << i
                if (states & bit) and not (last & bit):
                    player.note_on(NOTES[i])
                elif (last & bit) and not (states & bit):
                    player.note_off(NOTES[i])
            last = states
        for i in range(num_pads):
            if i >= NUM_NOTE_PADS:
                keypad.illuminate(i, 0, 0, 0)
                continue
            r, g, b = base_colors[i]
            if states & (1 << i):
                keypad.illuminate(i, r, g, b)
            else:
                keypad.illuminate(i, r >> 3, g >> 3, b >> 3)
        keypad.update()
        time.sleep(0.01)


if __name__ == "__main__":
    main()
