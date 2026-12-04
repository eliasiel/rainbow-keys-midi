# OLED wiring check — scans all likely pin pairs and paints the screen.
# Suite: python hw_tests/run.py oled
# Close other COM3 sessions first:
#   python -m mpremote connect COM3 run src/oled_wiring_test.py
import time
from machine import Pin, SoftI2C

ADDR = 0x3C
ALT_ADDR = 0x3D
FREQ = 50_000
# Real SSD1306 scan is 0x3c (sometimes 0x3d). Dozens of addresses = floating SDA/SCL.
MAX_VALID_DEVICES = 3


def _scan_ok(devices):
    if not devices:
        return False, "empty"
    if len(devices) > MAX_VALID_DEVICES:
        return False, "ghost bus (%d addrs — loose SDA/SCL or missing VCC)" % len(devices)
    addrs = set(devices)
    if ADDR in addrs or ALT_ADDR in addrs:
        extras = addrs - {ADDR, ALT_ADDR}
        if len(extras) > 1:
            return False, "noisy (extra %s)" % [hex(a) for a in extras]
        return True, "ok"
    return False, "no 0x3c"
# (sda_gp, scl_gp, label)
CANDIDATES = (
    (10, 11, "GP10/GP11 (header pins 14/15)"),
    (0, 1, "GP0/GP1 (header pins 1/2)"),
    (11, 10, "SWAPPED? GP11/GP10"),
    (1, 0, "SWAPPED? GP1/GP0"),
)

print("OLED wiring scan...")
found = None
for sda, scl, label in CANDIDATES:
    try:
        i2c = SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=FREQ)
        time.sleep_ms(15)
        scan = i2c.scan()
        ok, why = _scan_ok(scan)
        if ok:
            summary = [hex(d) for d in scan]
        elif len(scan) > MAX_VALID_DEVICES:
            summary = "GHOST %d addrs (0x%x..0x%x)" % (len(scan), scan[0], scan[-1])
        else:
            summary = [hex(d) for d in scan] or "empty"
        print("  %s -> %s (%s)" % (label, summary, why))
        if ok and found is None:
            found = (i2c, sda, scl, label)
        else:
            try:
                i2c.stop()
            except OSError:
                pass
    except Exception as e:
        print("  %s -> err %s" % (label, e))

if found is None:
    print("")
    print("FAIL — no clean 0x3c scan.")
    print("")
    print("What this means:")
    print("  GP0/GP1 empty  -> SDA/SCL are NOT on header pins 1 & 2 together.")
    print("  GP10/GP11 GHOST -> stray wires on pins 14/15 — pull them out.")
    print("")
    print("Run full scan: python -m mpremote connect COM3 run src/oled_find.py")
    raise SystemExit

i2c, sda, scl, label = found
print("")
print("PASS using", label)

import ssd1306
oled = ssd1306.SSD1306_I2C(128, 64, i2c, addr=ADDR)
oled.fill(0)
oled.text("OLED OK", 24, 20, 1)
oled.text("SDA GP%d" % sda, 0, 36, 1)
oled.text("SCL GP%d" % scl, 0, 48, 1)
oled.show()
print("Screen should show OLED OK for 8s")
time.sleep(8)
oled.fill(0)
oled.show()
print("DONE")
