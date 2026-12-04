# SD mount test — shield (GP13/14-16) or external module.
# Suite: python hw_tests/run.py sd
# Run: python -m mpremote connect COM3 run src/sd_mount_test.py

import gc
import time

import sd_reader
from config import config, SD_SHARED_BUS


def _list_tree(path, depth=0, max_depth=2):
    import os
    try:
        names = os.listdir(path)
    except OSError as e:
        print("  " * depth + "list fail", path, e)
        return
    for name in sorted(names)[:12]:
        if name.startswith("."):
            continue
        full = path + "/" + name
        print("  " * depth + repr(name))
        if depth + 1 < max_depth:
            try:
                st = os.stat(full)
                if st[0] & 0x4000:
                    _list_tree(full, depth + 1, max_depth)
            except OSError:
                pass


def run_test():
    import machine
    gc.collect()
    cs_pin = machine.Pin(config.sd.CS, machine.Pin.OUT, value=1)
    miso = machine.Pin(config.sd.MISO, machine.Pin.IN, machine.Pin.PULL_UP)
    mosi = machine.Pin(config.sd.MOSI, machine.Pin.IN, machine.Pin.PULL_UP)
    print("SD test shared=", SD_SHARED_BUS)
    print(
        "pins CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d baud=%d spi=%s"
        % (config.sd.CS, config.sd.SCK, config.sd.MOSI, config.sd.MISO,
           config.sd.BAUDRATE, getattr(config.sd, "SPI_ID", "soft"))
    )
    print("MISO GP%d idle=%d (expect 1; 0 = stuck low / wrong pin / swap MOSI)" % (
        config.sd.MISO, miso.value()))
    print("MOSI GP%d idle=%d (0 may mean MOSI/MISO swapped)" % (
        config.sd.MOSI, mosi.value()))
    if miso.value() == 0 and not SD_SHARED_BUS:
        cs_pin.value(0)
        time.sleep_ms(10)
        print("MISO with CS low=%d" % miso.value())
        cs_pin.value(1)
        print("SKIP mount — MISO stuck at 0 (fix DO->GP%d wire, reseat dupont)" % config.sd.MISO)
        print("FAIL")
        return False
    print("Power: HW-125 VCC -> Pico 3V3 (pin 36), not 5V VBUS")
    print("mounting (up to ~15s if card silent)...")
    player = None
    if SD_SHARED_BUS:
        from toy_audio import init_player, prepare_sd_bus, prime_audio
        player = init_player()
        prepare_sd_bus(player)
        ok = sd_reader.mount(shared_spi=player.spi, sd_cs=player.sd_cs)
    else:
        ok = sd_reader.mount()
    print("mount:", ok)
    if not ok:
        print("FAIL — check wiring, FAT32 card, 3V3/GND")
        return False
    import os
    try:
        root = os.listdir("/sd")
        print("root", len(root), "items:", [repr(n) for n in root[:8]])
        try:
            songs = os.listdir("/sd/songs")
            print("/sd/songs", len(songs), "items")
            sevs = [n for n in songs if n.lower().endswith(".sev")]
            print(".sev files", len(sevs))
            print("first", [repr(n) for n in sevs[:8]])
        except OSError as e:
            print("no /sd/songs:", e)
        except UnicodeError as e:
            print("songs list unicode:", e)
        print("--- tree ---")
        _list_tree("/sd")
    except (OSError, UnicodeError) as e:
        print("list fail", e)
        ok = False
    if SD_SHARED_BUS:
        sd_reader.unmount()
        if player is not None:
            from toy_audio import prime_audio
            prime_audio(player, hard=True)
    else:
        print("left mounted (dedicated SPI — safe with VS1053)")
    print("done ok=", ok)
    return ok


run_test()
