# Watch GP8 only. Touch a jumper from GP8 to GND to bypass the # button.
#   python -m mpremote connect COM3 run src/pin8_probe.py
from machine import Pin
import time

GP = 8
SECONDS = 20

p = Pin(GP, Pin.IN, Pin.PULL_UP)
print("GP%d idle=%d (expect 1)" % (GP, p.value()))
print("Short GP%d (header pin 11) to GND now - %ds" % (GP, SECONDS))

last = p.value()
n = 0
t0 = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), t0) < SECONDS * 1000:
    v = p.value()
    if v != last:
        last = v
        if v == 0:
            n += 1
            print("LOW  GP%d (count %d)" % (GP, n))
        else:
            print("high GP%d" % GP)
    time.sleep_ms(20)

print("")
if n:
    print("GP%d WORKS - the pin is fine, the # button or its GND leg is bad" % GP)
else:
    print("GP%d never went low - wire is not on header pin 11, or no GND" % GP)
