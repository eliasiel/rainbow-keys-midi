# Bit-bang each VS1053 jumper. No SD, no OLED.
#   python -m mpremote connect COM3 run src/vs1053_jumper_test.py
from machine import Pin
import time
from config import config

a = config.audio
print("pins SCK=GP%d MOSI=GP%d MISO=GP%d XCS=GP%d XDCS=GP%d DREQ=GP%d RST=GP%d"
      % (a.SCLK, a.MOSI, a.MISO, a.XCS, a.XDCS, a.DREQ, a.XRESET))

sck = Pin(a.SCLK, Pin.OUT, value=0)
mosi = Pin(a.MOSI, Pin.OUT, value=1)
miso = Pin(a.MISO, Pin.IN)
xcs = Pin(a.XCS, Pin.OUT, value=1)
xdcs = Pin(a.XDCS, Pin.OUT, value=1)
dreq = Pin(a.DREQ, Pin.IN, Pin.PULL_UP)
rst = Pin(a.XRESET, Pin.OUT, value=1)


def clock_byte(b):
    bits = []
    for _ in range(8):
        mosi.value(1 if (b & 0x80) else 0)
        b = (b << 1) & 0xFF
        sck.value(1)
        bits.append(miso.value())
        sck.value(0)
    return bits


def flips(seq):
    n = 0
    for i in range(1, len(seq)):
        if seq[i] != seq[i - 1]:
            n += 1
    return n


def bits_to_int(seq):
    v = 0
    for b in seq:
        v = (v << 1) | (b & 1)
    return v


rst.value(0)
time.sleep_ms(10)
dreq_rst = dreq.value()
rst.value(1)
time.sleep_ms(80)
dreq_ok = dreq.value()
print("XRESET GP26 / DREQ GP22: during RST DREQ=%d (want 0), after DREQ=%d (want 1)"
      % (dreq_rst, dreq_ok))
if dreq_rst != 0 or dreq_ok != 1:
    print("  -> reseat XRESET (shield 9 -> GP26) and DREQ (shield 1 -> GP22)")
else:
    print("  -> those two jumpers are OK")

print("MISO GP16 idle=%d" % miso.value())

xcs.value(1)
xdcs.value(1)
hi = []
for _ in range(4):
    hi += clock_byte(0xFF)
print("clock with XCS+XDCS high: MISO flips=%d ones=%d/32 (want ~0 flips, chip off bus)"
      % (flips(hi), sum(hi)))

# SCI READ STATUS (reg 1): cmd 0x03, reg 0x01, then 16 data clocks
xcs.value(0)
time.sleep_us(20)
clock_byte(0x03)
clock_byte(0x01)
data = clock_byte(0xFF) + clock_byte(0xFF)
xcs.value(1)
status = bits_to_int(data)
print("clock with XCS low (SCI read STATUS): %s flips=%d bits=%s"
      % (hex(status), flips(data), "".join(str(b) for b in data)))

ver = (status >> 4) & 0x0F
if ver == 4:
    print("PASS — SCK GP14, MOSI GP15, MISO GP16, XCS GP20 all talking")
elif flips(data) == 0 and flips(hi) == 0:
    idle = miso.value()
    if idle == 0:
        print("FAIL — MISO stuck 0. Reseat MISO first (shield 12 -> GP16), then XCS (shield 7 -> GP20)")
    else:
        print("FAIL — MISO stuck 1. Reseat MISO (shield 12 -> GP16) and XCS (shield 7 -> GP20)")
elif flips(hi) > 0 and flips(data) == flips(hi):
    print("FAIL — chip never selected. Reseat XCS (shield 7 -> GP20)")
elif status in (0, 0xFFFF):
    print("FAIL — selected but no STATUS. Reseat SCK (shield 13 -> GP14) and MOSI (shield 11 -> GP15)")
else:
    print("FAIL — garbage STATUS. Reseat SCK/MOSI/MISO/XCS (GP14/15/16/20)")

# XDCS: leave XCS high, drop XDCS, clock 0x00 — MISO usually stays quiet for MIDI
xdcs.value(0)
time.sleep_us(20)
midi = clock_byte(0x00) + clock_byte(0x90)
xdcs.value(1)
print("XDCS GP21 clock: flips=%d (informational; MIDI is write-only)" % flips(midi))
print("done")
