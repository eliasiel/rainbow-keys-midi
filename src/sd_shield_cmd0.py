# Raw CMD0 to the shield SD slot on the shared VS1053 bus.
# Suite: python hw_tests/run.py sd-cmd0
#
# 0x01 = card alive (idle state)   0xFF = no reply (card unseated / no power)
# 0x00 = bus held low (CS or MISO wire)
import machine
import time

from config import config

CS = config.sd.CS
SCK = config.sd.SCK
MOSI = config.sd.MOSI
MISO = config.sd.MISO

# Park the VS1053 so it cannot drive MISO.
xreset = machine.Pin(config.audio.XRESET, machine.Pin.OUT)
machine.Pin(config.audio.XCS, machine.Pin.OUT, value=1)
machine.Pin(config.audio.XDCS, machine.Pin.OUT, value=1)
xreset.value(0)
time.sleep_ms(50)

cs = machine.Pin(CS, machine.Pin.OUT, value=1)
spi = machine.SoftSPI(
    baudrate=100_000, polarity=0, phase=0,
    sck=machine.Pin(SCK), mosi=machine.Pin(MOSI), miso=machine.Pin(MISO),
)

print("shield SD CMD0  CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (CS, SCK, MOSI, MISO))
print("VS1053 parked in reset")

# 80+ idle clocks with CS high
cs.value(1)
for _ in range(16):
    spi.write(b"\xff")

cs.value(0)
spi.write(b"\x40\x00\x00\x00\x00\x95")  # CMD0 + CRC
buf = bytearray(1)
samples = []
for _ in range(12):
    spi.readinto(buf, 0xFF)
    samples.append(buf[0])
cs.value(1)
spi.write(b"\xff")

print("replies:", ["0x%02x" % b for b in samples])
uniq = set(samples)
if 0x01 in uniq:
    print("PASS — card answered CMD0 (idle). SD hardware is alive.")
elif uniq == {0xFF}:
    print("FAIL — silence. Card unseated, shield 5V sagging, or CS not on GP%d" % CS)
elif uniq == {0x00}:
    print("FAIL — line stuck low. Check GP%d CS wire and MISO GP%d" % (CS, MISO))
else:
    print("FAIL — noise. Loose SPI dupont or power dip")

xreset.value(1)
