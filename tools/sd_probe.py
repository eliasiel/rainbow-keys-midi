# Raw SD CMD0 probe over shared SPI (VS1053 shield).
# Prints the raw R1 bytes so we can tell "no card" from "bad init".
import machine
import time
from config import config


def _crc7(data):
    crc = 0
    for b in data:
        for _ in range(8):
            crc <<= 1
            if (b ^ crc) & 0x80:
                crc ^= 0x09
            b <<= 1
    return ((crc << 1) | 1) & 0xFF


def cmd(spi, cs, index, arg):
    buf = bytearray(6)
    buf[0] = 0x40 | index
    buf[1] = (arg >> 24) & 0xFF
    buf[2] = (arg >> 16) & 0xFF
    buf[3] = (arg >> 8) & 0xFF
    buf[4] = arg & 0xFF
    buf[5] = _crc7(buf[:5])
    cs.value(0)
    spi.write(buf)
    resp = []
    for _ in range(10):
        r = bytearray(1)
        spi.readinto(r, 0xFF)
        resp.append(r[0])
        if not (r[0] & 0x80):
            break
    cs.value(1)
    spi.write(b"\xff")
    return resp


def main():
    print("SD probe: CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (
        config.sd.CS, config.sd.SCK, config.sd.MOSI, config.sd.MISO))

    # Fully take VS1053 off the bus: hold in reset + deselect.
    xreset = machine.Pin(config.audio.XRESET, machine.Pin.OUT, value=0)
    machine.Pin(config.audio.XCS, machine.Pin.OUT, value=1)
    machine.Pin(config.audio.XDCS, machine.Pin.OUT, value=1)
    time.sleep_ms(20)

    spi = machine.SoftSPI(
        baudrate=100_000, polarity=0, phase=0,
        sck=machine.Pin(config.sd.SCK),
        mosi=machine.Pin(config.sd.MOSI),
        miso=machine.Pin(config.sd.MISO),
    )
    cs = machine.Pin(config.sd.CS, machine.Pin.OUT, value=1)

    # >74 warm-up clocks with CS high and MOSI high
    for _ in range(20):
        spi.write(b"\xff")
    time.sleep_ms(2)

    for attempt in range(5):
        resp = cmd(spi, cs, 0, 0)  # CMD0
        print("CMD0 attempt %d -> %s" % (attempt, [hex(x) for x in resp]))
        if resp and resp[-1] == 0x01:
            print("CARD RESPONDED (idle). Trying CMD8...")
            r8 = cmd(spi, cs, 8, 0x1AA)
            print("CMD8 -> %s" % [hex(x) for x in r8])
            break
        time.sleep_ms(10)
    else:
        print("No valid R1 from CMD0 -> card not answering (absent/unseated/bad SPI).")

    # release reset back to normal high
    xreset.value(1)


main()
