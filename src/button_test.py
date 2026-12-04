# Button Debug Test - find which GPIO each OLED button is on.
#
# Run alone (not while kid_midi_toy is running).
# Wiring: button between GPIO and GND. Idle=1, pressed=0.
#
# Header pin vs GPIO (common mix-up):
#   header pin  4 = GP2   (K2/UP in config now)
#   header pin  7 = GP5   (keypad SCL - do NOT probe here)
#   header pin  9 = GP6   (K1/DOWN)
#   header pin 10 = GP7   (old K2 wire)
#   header pin 11 = GP8   (K3/#)
#   header pin 12 = GP9   (K4/*)

from machine import Pin
import time

try:
    from config import config
    K1 = config.oled.K1
    K2 = config.oled.K2
    K3 = config.oled.K3
    K4 = config.oled.K4
except ImportError:
    K1, K2, K3, K4 = 6, 2, 8, 9

# GP5 omitted - it is keypad I2C SCL; reconfiguring it can hang the Pico.
CANDIDATES = (
    (K1, "K1 DOWN", 9),
    (K2, "K2 UP  ", 4),
    (K3, "K3 #   ", 11),
    (K4, "K4 *   ", 12),
    (7, "GP7 old K2", 10),
)

print("=" * 40)
print("Button Debug Test")
print("=" * 40)
print("Press each button. Matching GP goes 1 -> 0.")
print("K1=GP%d K2=GP%d K3=GP%d K4=GP%d" % (K1, K2, K3, K4))
print("header pin 4=GP2  pin 9=GP6  pin 10=GP7")
print("=" * 40)

pins = {}
last = {}
for gp, label, phys in CANDIDATES:
    try:
        p = Pin(gp, Pin.IN, Pin.PULL_UP)
        v = p.value()
        pins[gp] = (p, label, phys)
        last[gp] = v
        extra = " STUCK-LOW" if v == 0 else ""
        print("GP%2d pin%2d %s = %d%s" % (gp, phys, label, v, extra))
    except Exception as e:
        print("GP%d fail: %s" % (gp, e))

print("")
print("Live loop - Ctrl+C to stop")
print("")

try:
    while True:
        for gp, (p, label, phys) in pins.items():
            v = p.value()
            if v != last[gp]:
                if v == 0:
                    print("PRESS  GP%d pin%d %s" % (gp, phys, label))
                else:
                    print("release GP%d pin%d %s" % (gp, phys, label))
                last[gp] = v
        time.sleep_ms(50)
except KeyboardInterrupt:
    print("Done")
