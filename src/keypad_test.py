# RGB keypad only — no OLED / VS1053 / SD.
# Suite: python hw_tests/run.py keypad
#   python -m mpremote connect COM3 run src/keypad_test.py
#
# HAT uses GP4/GP5 I2C (TCA9555 @ 0x20) and GP17-19 APA102 LEDs.
# Press pads for ~25s. Each pad should light; serial prints the index.

from machine import Pin, I2C
import time
import picokeypad

SECONDS = 25
ADDR = 0x20
COLORS = (
    (255, 40, 40), (40, 255, 40), (40, 40, 255), (255, 220, 40),
    (255, 40, 220), (40, 255, 220), (255, 140, 40), (180, 40, 255),
    (40, 180, 255), (220, 255, 40), (255, 80, 120), (80, 255, 120),
    (120, 80, 255), (255, 180, 80), (80, 255, 180), (255, 255, 255),
)


def _scan():
    i2c = I2C(0, sda=Pin(4), scl=Pin(5), freq=100_000)
    time.sleep_ms(20)
    return i2c.scan()


print("RGB keypad test")
print("I2C GP4/GP5  LEDs GP17-19  INT GP3")
scan = _scan()
print("I2C scan:", [hex(a) for a in scan])
if ADDR not in scan:
    print("FAIL — no 0x20 (keypad expander). Seat the HAT; check GP4/GP5.")
    raise SystemExit

k = picokeypad.PicoKeypad()
k.set_brightness(1.0)
n = k.get_num_pads()
print("pads:", n, "spi:", type(k._spi).__name__)

for i in range(n):
    r, g, b = COLORS[i % len(COLORS)]
    k.illuminate(i, r, g, b)
k.update()
print("LEDs on — all 16 should be lit. Press pads for %ds." % SECONDS)

seen = set()
last = 0
t0 = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), t0) < SECONDS * 1000:
    st = k.get_button_states()
    if st != last:
        last = st
        for i in range(n):
            if st & (1 << i):
                if i not in seen:
                    seen.add(i)
                    print("PRESS pad", i)
                k.illuminate(i, 255, 255, 255)
            else:
                r, g, b = COLORS[i % len(COLORS)]
                k.illuminate(i, r, g, b)
        k.update()
    time.sleep_ms(40)

k.clear()
k.update()
print("")
print("pads seen:", sorted(seen), "(%d/%d)" % (len(seen), n))
if len(seen) == 0:
    print("LEDs/I2C OK but no presses — mash pads and rerun")
elif len(seen) < n:
    print("PASS I2C+LEDs — try the pads that did not print")
else:
    print("PASS — all 16 pads")
