# Derived from Pimoroni code; see LICENSES/Pimoroni.txt.
# Pure-Python Pico RGB Keypad driver (TCA9555 + APA102)
# Port of Pimoroni pico_rgb_keypad C++ for vanilla MicroPython UF2s.
#
# https://github.com/pimoroni/pimoroni-pico/blob/main/libraries/pico_rgb_keypad/pico_rgb_keypad.cpp

from machine import Pin, I2C, SPI, SoftSPI

WIDTH = 4
HEIGHT = 4
NUM_PADS = WIDTH * HEIGHT

_KEYPAD_ADDR = 0x20
_DEFAULT_BRIGHTNESS = 0.5

_SDA = 4
_SCL = 5
_CS = 17
_SCK = 18
_MOSI = 19
_MISO_DUMMY = 3  # keypad INT pin; input-only, fine as unused MISO


class PicoKeypad:
    WIDTH = WIDTH
    HEIGHT = HEIGHT
    NUM_PADS = NUM_PADS

    def __init__(self):
        # APA102: 4-byte start (0) + 16 LEDs * 4 + end frame
        self._buf = bytearray((NUM_PADS * 4) + 8)
        # end frame must be 0xFF so LEDs latch (zeros often show nothing on SoftSPI)
        for i in range(4):
            self._buf[-4 + i] = 0xFF

        self._i2c = I2C(0, sda=Pin(_SDA), scl=Pin(_SCL), freq=400000)

        self._cs = Pin(_CS, Pin.OUT, value=1)
        self._spi = None
        try:
            self._spi = SPI(
                0,
                baudrate=4_000_000,
                polarity=0,
                phase=0,
                sck=Pin(_SCK),
                mosi=Pin(_MOSI),
                miso=Pin(_MISO_DUMMY),
            )
        except Exception:
            self._spi = SoftSPI(
                baudrate=1_000_000,
                polarity=0,
                phase=0,
                sck=Pin(_SCK),
                mosi=Pin(_MOSI),
                miso=Pin(_MISO_DUMMY),
            )

        self.set_brightness(_DEFAULT_BRIGHTNESS)
        self.clear()
        self.update()

    def get_width(self):
        return WIDTH

    def get_height(self):
        return HEIGHT

    def get_num_pads(self):
        return NUM_PADS

    def set_brightness(self, brightness):
        if brightness < 0.0:
            brightness = 0.0
        if brightness > 1.0:
            brightness = 1.0
        level = int(brightness * 0b11111) & 0b11111
        hdr = 0b11100000 | level
        for i in range(NUM_PADS):
            self._buf[4 + i * 4] = hdr

    def illuminate(self, i, r, g, b):
        if i < 0 or i >= NUM_PADS:
            return
        base = 4 + i * 4
        # APA102 order: brightness, B, G, R (matches Pimoroni C++)
        self._buf[base + 1] = b & 0xFF
        self._buf[base + 2] = g & 0xFF
        self._buf[base + 3] = r & 0xFF

    def illuminate_xy(self, x, y, r, g, b):
        if x < 0 or x >= WIDTH or y < 0 or y >= HEIGHT:
            return
        self.illuminate(x + y * WIDTH, r, g, b)

    def clear(self):
        for i in range(NUM_PADS):
            self.illuminate(i, 0, 0, 0)

    def update(self):
        self._cs(0)
        self._spi.write(self._buf)
        self._cs(1)

    def get_button_states(self):
        data = self._i2c.readfrom_mem(_KEYPAD_ADDR, 0, 2)
        return (~(data[0] | (data[1] << 8))) & 0xFFFF


def _selftest():
    """Run from Thonny: import picokeypad; picokeypad._selftest()"""
    import time

    print("I2C scan:", [hex(a) for a in I2C(0, sda=Pin(_SDA), scl=Pin(_SCL), freq=100000).scan()])
    k = PicoKeypad()
    print("spi", type(k._spi))
    print("all red...")
    for i in range(NUM_PADS):
        k.illuminate(i, 80, 0, 0)
    k.set_brightness(1.0)
    k.update()
    time.sleep(1)
    print("pad0 green...")
    k.clear()
    k.illuminate(0, 0, 80, 0)
    k.update()
    print("buttons (press pads):")
    for _ in range(40):
        s = k.get_button_states()
        if s:
            print("  ", hex(s))
        time.sleep(0.1)
    k.clear()
    k.update()
    print("done")
