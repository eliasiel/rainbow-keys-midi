# Scan CS pins AND SPI bus pin sets (standalone GP10-12 vs shield GP14-16).
# Power 5V, card inserted, VS1053 unplugged if testing standalone wires.
#   python -m mpremote connect COM3 run src/sd_cs_wide_scan.py

import gc
import sys
import time

import machine

BAUD = 40_000

# (label, sck, mosi, miso, cs_list)
BUS_SETS = (
    ("standalone GP10/11/12", 10, 11, 12, (2, 6, 7, 8, 9, 13)),
    ("shield GP14/15/16", 14, 15, 16, (7, 13)),
)


def _say(msg):
    print(msg)
    try:
        sys.stdout.flush()
    except Exception:
        pass


def _cmd0(spi, cs):
    cs.value(1)
    for _ in range(16):
        spi.write(b"\xff")
    cs.value(0)
    spi.write(b"\x40\x00\x00\x00\x00\x95")
    samples = []
    for _ in range(12):
        buf = bytearray(1)
        spi.readinto(buf, 0xFF)
        samples.append(buf[0])
    cs.value(1)
    spi.write(b"\xff")
    return samples


def _release(*pins):
    for p in pins:
        try:
            machine.Pin(p).init(machine.Pin.IN)
        except Exception:
            pass
    gc.collect()
    time.sleep_ms(10)


def _try_bus(label, sck, mosi, miso, cs_gpio):
    _release(sck, mosi, miso, cs_gpio)
    spi = machine.SoftSPI(
        baudrate=BAUD,
        polarity=0,
        phase=0,
        sck=machine.Pin(sck),
        mosi=machine.Pin(mosi),
        miso=machine.Pin(miso),
    )
    cs = machine.Pin(cs_gpio, machine.Pin.OUT, value=1)
    time.sleep_ms(20)
    samples = _cmd0(spi, cs)
    try:
        spi.deinit()
    except Exception:
        pass
    return samples


def run():
    gc.collect()
    _say("SD SPI scan - tries standalone AND shield pin sets")
    _say("")

    hits = []
    for label, sck, mosi, miso, cs_list in BUS_SETS:
        _say("=== %s  SCK=GP%d MOSI=GP%d MISO=GP%d ===" % (label, sck, mosi, miso))
        for cs_gpio in cs_list:
            samples = _try_bus(label, sck, mosi, miso, cs_gpio)
            if 0x01 in samples:
                _say("HIT  CS=GP%d  bytes=%s" % (cs_gpio, str(["0x%02x" % b for b in samples])))
                hits.append((label, sck, mosi, miso, cs_gpio))
            elif any(b != 0xFF for b in samples):
                uniq = sorted(set(samples))
                _say("partial CS=GP%d  bytes=%s" % (cs_gpio, str(["0x%02x" % b for b in uniq])))
            else:
                _say("miss  CS=GP%d  all 0xff" % cs_gpio)
        _say("")

    if hits:
        label, sck, mosi, miso, cs_gpio = hits[0]
        _say("PASS - card answered on:")
        _say("  %s" % label)
        _say("  CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (cs_gpio, sck, mosi, miso))
        return

    _say("=== VERDICT - no pin combo worked ===")
    _say("Ruled out: bad card, wrong CS pin alone, MOSI/MISO swap (run ruleout)")
    _say("")
    _say("Most likely:")
    _say("  1. CLK/DI/DO duponts loose or on wrong module pins (not CS)")
    _say("  2. Module SPI dead (4.5V OK, card OK on PC, zero SPI reply)")
    _say("")
    _say("Check continuity: Pico -> module header on CLK, DI, DO, CS")
    _say("Or replace module (~$1) - card and Pico are probably fine.")


run()
