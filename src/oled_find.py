# Find which GPIO pair the OLED is actually wired to.
#   python -m mpremote connect COM3 run src/oled_find.py
#
# Before running: connect ONLY the OLED (SDA, SCL, VCC, GND). Pull duponts OUT of GP10/11 if unused.
import time
from machine import Pin, SoftI2C

ADDR = 0x3C
FREQ = 50_000
# Skip pins used by this project (keypad, VS1053, SD, buttons, reset)
SKIP = {4, 5, 6, 8, 9, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 26, 2}

print("OLED pin finder — scans GPIO pairs for 0x3c")
print("(empty = no device; GHOST = loose wire; ok = real OLED)")
print("")

hits = []
ghosts = []
for sda in range(28):
    if sda in SKIP:
        continue
    for scl in range(28):
        if scl in SKIP or scl == sda:
            continue
        try:
            i2c = SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=FREQ)
            time.sleep_ms(8)
            scan = i2c.scan()
            try:
                i2c.stop()
            except OSError:
                pass
        except Exception:
            continue
        if not scan:
            continue
        label = "SDA=GP%d SCL=GP%d" % (sda, scl)
        if ADDR in scan and len(scan) <= 3:
            hits.append((label, scan))
            print("  OK   ", label, [hex(x) for x in scan])
        elif len(scan) > 3:
            ghosts.append((label, len(scan)))
        elif len(scan) <= 3:
            print("  other", label, [hex(x) for x in scan])

print("")
if hits:
    print("Use in config.py: SDA=%d SCL=%d" % (
        int(hits[0][0].split("SDA=GP")[1].split()[0]),
        int(hits[0][0].split("SCL=GP")[1].split()[0]),
    ))
else:
    print("No clean 0x3c found.")
if ghosts:
    print("")
    print("GHOST buses (remove stray wires from these pins):")
    for label, n in ghosts[:6]:
        print(" ", label, n, "false addresses")
    if len(ghosts) > 6:
        print(" ... +%d more" % (len(ghosts) - 6))
if not hits and not ghosts:
    print("Nothing on any pin — check OLED VCC (3.3V) and GND.")
