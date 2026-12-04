# Standalone SD module test — no VS1053, no shared shield bus.
#
# Wire a separate microSD breakout ONLY to these pins, then run:
#   python -m mpremote connect COM3 run src/sd_module_alone_test.py
#
# Unplug VS1053 SPI wires (GP13–16, GP20–22, GP26) so nothing else drives the bus.

import gc
import os
import time

import machine
import sd_card as sdcard

# Dedicated SPI — does not touch config.py / shield pins (GP13–16).
CS = 7
SCK = 10
MOSI = 11
MISO = 12
BAUD = 250_000


def _probe_cmd0(spi, cs):
    """Send CMD0 once; print raw MISO bytes (0xFF = no card answering)."""
    cs.value(1)
    for _ in range(16):
        spi.write(b"\xff")
    cs.value(0)
    spi.write(b"\x40\x00\x00\x00\x00\x95")
    samples = []
    for _ in range(10):
        buf = bytearray(1)
        spi.readinto(buf, 0xFF)
        samples.append(buf[0])
    cs.value(1)
    spi.write(b"\xff")
    print("CMD0 MISO bytes:", ["0x%02x" % b for b in samples])
    print("  expect 0x01 (idle); all 0xff = CS/SCK/MOSI/power/card")


def _print_wiring():
    print("")
    print("=== Standalone SD module wiring ===")
    print("  Unplug VS1053 shield SPI/CS wires first (avoid bus fight).")
    print("")
    print("  SD module     ->  Pico")
    print("  -------------     -----")
    print("  GND           ->  GND")
    print("  VCC           ->  3V3  (most modules; 5V VBUS OK if module has regulator)")
    print("  CS            ->  GP7   (header pin 10)")
    print("  MOSI / DI     ->  GP11  (header pin 15)")
    print("  MISO / DO     ->  GP12  (header pin 16)")
    print("  SCK / CLK     ->  GP10  (header pin 14)")
    print("")
    print("  Card: FAT32, inserted fully. MOSI and MISO must not be swapped.")
    print("===================================")
    print("")


def _list_tree(path, depth=0, max_depth=2):
    try:
        names = os.listdir(path)
    except OSError as e:
        print("  " * depth + "list fail", path, e)
        return
    for name in sorted(names)[:12]:
        if name.startswith("."):
            continue
        full = path + "/" + name
        print("  " * depth + name)
        if depth + 1 < max_depth:
            try:
                st = os.stat(full)
                if st[0] & 0x4000:
                    _list_tree(full, depth + 1, max_depth)
            except OSError:
                pass


def run():
    gc.collect()
    _print_wiring()

    cs_pin = machine.Pin(CS, machine.Pin.OUT, value=1)
    miso = machine.Pin(MISO, machine.Pin.IN, machine.Pin.PULL_UP)
    mosi = machine.Pin(MOSI, machine.Pin.IN, machine.Pin.PULL_UP)

    print(
        "pins CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d baud=%d (SoftSPI)"
        % (CS, SCK, MOSI, MISO, BAUD)
    )
    print("MISO GP%d idle=%d (expect 1; 0 = wrong DO pin or MOSI/MISO swap)" % (MISO, miso.value()))
    print("MOSI GP%d idle=%d" % (MOSI, mosi.value()))

    if miso.value() == 0:
        cs_pin.value(0)
        time.sleep_ms(10)
        low = miso.value()
        cs_pin.value(1)
        print("MISO with CS low=%d" % low)
        print("FAIL — MISO stuck at 0. Check DO -> GP12, reseat duponts.")
        return False

    try:
        os.umount("/sd")
    except OSError:
        pass

    spi = machine.SoftSPI(
        baudrate=100_000,
        polarity=0,
        phase=0,
        sck=machine.Pin(SCK),
        mosi=machine.Pin(MOSI),
        miso=machine.Pin(MISO),
    )
    cs = machine.Pin(CS, machine.Pin.OUT, value=1)

    time.sleep_ms(200)  # let module/card power up after USB connect
    print("init card (up to ~15s)...")
    try:
        sd = sdcard.SDCard(spi, cs, baudrate=BAUD)
    except OSError as e:
        print("SDCard init fail:", e)
        _probe_cmd0(spi, cs)
        print("")
        print("MISO idle=1 only means the line is not stuck LOW.")
        print("Card still must answer on SPI — this error means CMD0 got no reply.")
        print("")
        print("Check:")
        print("  1. CS  -> GP7 (not GP13 — that is the shield)")
        print("  2. CLK -> GP10, DI -> GP11, DO -> GP12 (swap DI/DO if unsure)")
        print("  3. VCC -> try 5V VBUS if 3V3 fails (regulated modules only)")
        print("  4. GND firm; card clicked in; VS1053 unplugged from GP10-16")
        print("  5. FAT32 card; try another card")
        print("FAIL")
        return False

    print("sectors:", sd.sectors)
    try:
        os.mount(os.VfsFat(sd), "/sd")
    except OSError as e:
        print("mount fail:", e)
        print("FAIL")
        return False

    ok = True
    try:
        root = os.listdir("/sd")
        print("root", len(root), "items:", root[:8])
        try:
            songs = os.listdir("/sd/songs")
            print("/sd/songs", len(songs), "items")
            sevs = [n for n in songs if n.lower().endswith(".sev")]
            print(".sev files", len(sevs))
        except OSError as e:
            print("no /sd/songs (optional):", e)
        print("--- tree ---")
        _list_tree("/sd")
    except OSError as e:
        print("list fail:", e)
        ok = False

    try:
        os.umount("/sd")
    except OSError:
        pass

    print("")
    if ok:
        print("PASS — standalone SD module OK on GP7/10/11/12")
    else:
        print("FAIL — mounted but could not read files")
    return ok


run()
