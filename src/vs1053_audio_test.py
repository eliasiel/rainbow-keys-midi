# VS1053 SPI + RT-MIDI beep. No SD.
# Suite: python hw_tests/run.py audio
#   python -m mpremote connect COM3 run src/vs1053_audio_test.py
from machine import Pin
import time
from config import config
from toy_audio import init_player, all_notes_off, _vs1053_ok

a = config.audio
print("VS1053 pins SCK=GP%d MOSI=GP%d MISO=GP%d" % (a.SCLK, a.MOSI, a.MISO))
print("  XCS=GP%d XDCS=GP%d DREQ=GP%d RST=GP%d SDCS=GP%d" % (
    a.XCS, a.XDCS, a.DREQ, a.XRESET, config.sd.CS))

dreq = Pin(a.DREQ, Pin.IN, Pin.PULL_UP)
print("DREQ idle=%d (expect 1 after reset)" % dreq.value())

print("init...")
p = init_player(settle_ms=200)
if not p.wait_ready(timeout_ms=500):
    print("FAIL — DREQ stuck low (power, XRESET, GND)")
    raise SystemExit

status = p.read_reg(p.REG_STATUS)
ver = (status >> 4) & 0x0F
audata = p.read_reg(p.REG_AUDATA)
print("STATUS", hex(status), "chip ver", ver, "(want 4 = VS1053)")
print("AUDATA", hex(audata), "(RT-MIDI often 0xAC45)")

if ver != 4:
    print("FAIL — not talking to VS1053 (STATUS FFFF = SPI wires)")
    raise SystemExit
if not _vs1053_ok(p):
    print("FAIL — chip seen but RT-MIDI not live")
    raise SystemExit

print("beep C5 / E5 / G5...")
for note in (72, 76, 79):
    p.note_on(note, 127)
    time.sleep_ms(280)
    p.note_off(note)
    time.sleep_ms(80)
all_notes_off(p)
print("PASS — listen for 3 notes on headphone jack / amp")
