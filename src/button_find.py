# Mash ONE unknown button. Reports which GP goes 1->0.
# Suite: python hw_tests/run.py button-find
#   python -m mpremote connect COM3 run src/button_find.py
from machine import Pin
import time

SKIP = {0, 1}  # OLED I2C
SECONDS = 25

print("Mash the dead button for %ds" % SECONDS)
print("Skipping OLED GP0/GP1")

pins = []
for gp in range(30):
    if gp in SKIP:
        continue
    try:
        p = Pin(gp, Pin.IN, Pin.PULL_UP)
        v = p.value()
        pins.append([p, gp, v])
        if v == 0:
            print("idle LOW GP%d (shorted to GND or held)" % gp)
    except Exception:
        pass

print("watching %d pins..." % len(pins))
seen = {}
t0 = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), t0) < SECONDS * 1000:
    for rec in pins:
        p, gp, last = rec
        v = p.value()
        if v != last:
            rec[2] = v
            if v == 0:
                seen[gp] = seen.get(gp, 0) + 1
                print("PRESS GP%d  (count %d)" % (gp, seen[gp]))
            else:
                print("release GP%d" % gp)
    time.sleep_ms(20)

print("")
if seen:
    print("button is on:", ", ".join("GP%d x%d" % (g, n) for g, n in sorted(seen.items())))
    print("Firmware: UP=GP6 DOWN=GP2 #=GP8 *=GP9")
else:
    print("No GPIO went low.")
    print("Check the button: one leg to its GPIO, other leg to GND.")
