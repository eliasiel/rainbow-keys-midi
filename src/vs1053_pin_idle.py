# Idle levels on VS1053 SPI pins.
# Suite: python hw_tests/run.py audio-pins
from machine import Pin
import time

PINS = (
    (14, "SCK"),
    (15, "MOSI"),
    (16, "MISO"),
    (20, "XCS"),
    (21, "XDCS"),
    (22, "DREQ"),
    (26, "XRESET"),
    (13, "SDCS"),
)

print("VS1053 pin idle (IN + pull-up)")
for gp, name in PINS:
    p = Pin(gp, Pin.IN, Pin.PULL_UP)
    time.sleep_ms(5)
    v = p.value()
    note = ""
    if name == "MISO" and v == 0:
        note = "  STUCK LOW — check shield pin 12 -> GP16"
    if name == "DREQ" and v == 0:
        note = "  LOW — chip not ready / missing wire"
    print("  GP%2d %s = %d%s" % (gp, name, v, note))
