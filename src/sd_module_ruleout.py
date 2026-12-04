# SD module — rule out wiring / power / card / module (step by step).
#
# Before run: VS1053 unplugged from GP10-16. Card inserted. GND + VCC wired.
# Hold * ~2.5s to reboot first if the toy was running (frees GPIO/SPI).
#   python -m mpremote connect COM3 run src/sd_module_ruleout.py

import gc
import sys
import time

import machine

CS = 13
SCK = 10
MOSI = 11
MISO = 12
ALT_CS = 7


def _say(msg):
    print(msg)
    try:
        sys.stdout.flush()
    except Exception:
        pass


def _hdr(n, title):
    _say("")
    _say("--- Step %d: %s ---" % (n, title))


def _release_pins(*gpios):
    for g in gpios:
        try:
            machine.Pin(g).init(machine.Pin.IN)
        except Exception:
            pass
    gc.collect()
    time.sleep_ms(20)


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


def _make_spi(sck, mosi, miso, baud=40_000):
    return machine.SoftSPI(
        baudrate=baud,
        polarity=0,
        phase=0,
        sck=machine.Pin(sck),
        mosi=machine.Pin(mosi),
        miso=machine.Pin(miso),
    )


def _summarize_cmd0(samples):
    uniq = sorted(set(samples))
    if 0x01 in samples:
        return "PASS", "card answered CMD0 (idle 0x01) - module + SPI wiring OK"
    if any(b != 0xFF for b in samples):
        return "PARTIAL", "MISO changed (%s) but not 0x01 - try swap DI/DO or reseat CS" % (
            ", ".join("0x%02x" % b for b in uniq)
        )
    return "FAIL", "all 0xff - no SPI reply (CS/CLK/DI/power/card/module)"


def _run_cmd0_step(label, sck, mosi, miso, cs_gpio, baud=40_000):
    _say("  SPI init %s (%d Hz)..." % (label, baud))
    _release_pins(SCK, MOSI, MISO, CS, ALT_CS)
    spi = _make_spi(sck, mosi, miso, baud=baud)
    cs = machine.Pin(cs_gpio, machine.Pin.OUT, value=1)
    time.sleep_ms(50)
    _say("  sending CMD0...")
    samples = _cmd0(spi, cs)
    try:
        spi.deinit()
    except Exception:
        pass
    _release_pins(SCK, MOSI, MISO, cs_gpio)
    return samples


def run():
    gc.collect()
    _say("SD module rule-out (GP7 CS, GP10 SCK, GP11 MOSI, GP12 MISO)")
    _say("Reboot Pico (* hold) if toy was running. VS1053 off GP10-16.")
    time.sleep_ms(100)

    ruled_out = []

    _hdr(1, "MISO line not shorted")
    miso_pin = machine.Pin(MISO, machine.Pin.IN, machine.Pin.PULL_UP)
    mosi_pin = machine.Pin(MOSI, machine.Pin.IN, machine.Pin.PULL_UP)
    cs_out = machine.Pin(CS, machine.Pin.OUT, value=1)
    idle_miso = miso_pin.value()
    idle_mosi = mosi_pin.value()
    _say("MISO GP%d idle=%d  MOSI GP%d idle=%d" % (MISO, idle_miso, MOSI, idle_mosi))
    if idle_miso == 0:
        cs_out.value(0)
        time.sleep_ms(5)
        low = miso_pin.value()
        cs_out.value(1)
        _say("MISO with CS low=%d" % low)
        _say("FAIL - DO pin shorted or wrong wire. Fix GP12 / dupont.")
        return
    del miso_pin, mosi_pin, cs_out
    _release_pins(MISO, MOSI, CS)
    _say("RULED OUT: MISO hard-shorted to GND")
    _say("PASS")

    _hdr(2, "CS pin toggles (GP7)")
    cs_out = machine.Pin(CS, machine.Pin.OUT, value=1)
    miso_pin = machine.Pin(MISO, machine.Pin.IN, machine.Pin.PULL_UP)
    cs_out.value(1)
    m_hi = miso_pin.value()
    cs_out.value(0)
    time.sleep_ms(2)
    m_lo = miso_pin.value()
    cs_out.value(1)
    _say("MISO CS high=%d  CS low=%d" % (m_hi, m_lo))
    if m_hi == 1 and m_lo == 1:
        _say("OK - MISO high (normal before init). GP7 CS toggles.")
    else:
        _say("NOTE - MISO changed when CS low (socket may be driving).")
    del miso_pin, cs_out
    _release_pins(MISO, CS)

    _hdr(3, "CMD0 normal wiring (DI=GP11, DO=GP12)")
    samples = _run_cmd0_step("normal", SCK, MOSI, MISO, CS)
    status, msg = _summarize_cmd0(samples)
    _say("bytes: " + str(["0x%02x" % b for b in samples]))
    _say(status + " - " + msg)
    if status == "PASS":
        _say("")
        _say("=== VERDICT ===")
        _say("Module is ALIVE. Run sd_module_alone_test.py for mount/list.")
        return

    _hdr(4, "CMD0 MOSI/MISO swapped (DI/DO reversed?)")
    samples = _run_cmd0_step("swap", SCK, MISO, MOSI, CS)
    status2, msg2 = _summarize_cmd0(samples)
    _say("bytes: " + str(["0x%02x" % b for b in samples]))
    _say(status2 + " - " + msg2)
    if status2 == "PASS":
        _say("")
        _say("=== VERDICT ===")
        _say("Module ALIVE - swap wires: DI->GP12, DO->GP11.")
        return

    _hdr(5, "CMD0 CS on GP13 (shield CS mistake)")
    samples = _run_cmd0_step("CS GP13", SCK, MOSI, MISO, ALT_CS)
    status3, msg3 = _summarize_cmd0(samples)
    _say("bytes: " + str(["0x%02x" % b for b in samples]))
    _say(status3 + " - " + msg3)
    if status3 == "PASS":
        _say("")
        _say("=== VERDICT ===")
        _say("Module ALIVE - CS wire is on GP13, not GP7.")
        return

    _hdr(6, "CMD0 at 20 kHz (long dupont wires)")
    samples = _run_cmd0_step("slow", SCK, MOSI, MISO, CS, baud=20_000)
    status4, msg4 = _summarize_cmd0(samples)
    _say("bytes: " + str(["0x%02x" % b for b in samples]))
    _say(status4 + " - " + msg4)
    if status4 == "PASS":
        _say("")
        _say("=== VERDICT ===")
        _say("Module ALIVE - use shorter wires or lower baud.")
        return

    _say("")
    _say("=== VERDICT - SPI still silent ===")
    _say("RULED OUT: MISO short, CS GPIO broken")
    _say("")
    _say("Try one at a time, rerun after each:")
    _say("  A. VCC -> 5V VBUS (regulated modules only)")
    _say("  B. Reseat CLK GP10, DI GP11, DO GP12, CS GP7")
    _say("  C. Another FAT32 card")
    _say("  D. Card in PC USB reader")
    _say("  E. Module on PC/Arduino - silent there = likely dead module")


run()
