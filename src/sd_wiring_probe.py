# SD wiring probe — run when mount fails.
# python -m mpremote connect COM3 run src/sd_wiring_probe.py

import machine
import time

from config import config

CS = config.sd.CS
SCK = config.sd.SCK
MOSI = config.sd.MOSI
MISO = config.sd.MISO

print("SD probe GP%d CS GP%d SCK GP%d MOSI GP%d MISO" % (CS, SCK, MOSI, MISO))

cs = machine.Pin(CS, machine.Pin.OUT, value=1)
miso = machine.Pin(MISO, machine.Pin.IN, machine.Pin.PULL_UP)
print("MISO idle (pull-up):", miso.value(), "(0=card driving, 1=floating/wrong)")

# SoftSPI bit-bang on same pins (works even if HW SPI1 is wrong)
spi = machine.SoftSPI(
    baudrate=100_000, polarity=0, phase=0,
    sck=machine.Pin(SCK), mosi=machine.Pin(MOSI), miso=machine.Pin(MISO),
)
cs.value(1)
for _ in range(20):
    spi.write(b"\xff")

print("try SoftSPI mount...")
import sd_card as sdcard
try:
    sd = sdcard.SDCard(spi, cs, baudrate=100_000)
    print("OK sectors", sd.sectors)
except OSError as e:
    print("SoftSPI fail:", e)
    print("")
    print("Checklist:")
    print("  MISO -> GP%d (DO on module — not DI/MOSI)" % MISO)
    print("  VCC  -> 5V (VBUS)   GND -> GND")
    print("  CS   -> GP7   SCK -> GP10")
    print("  MOSI -> GP11")
    print("  Card inserted, FAT32")
    raise SystemExit

import os
try:
    os.umount("/sd")
except OSError:
    pass
vfs = os.VfsFat(sd)
os.mount(vfs, "/sd")
print("mounted /sd")
print("root:", os.listdir("/sd")[:8])
try:
    print("songs:", len(os.listdir("/sd/songs")))
except OSError as e:
    print("no songs dir", e)
print("SoftSPI OK — wiring good; if HW SPI fails, use SoftSPI in config")
