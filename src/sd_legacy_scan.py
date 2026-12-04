# Last try: scan every SD pin layout ever used in this project.
#
# Setup A (how SD USED TO WORK - production):
#   VS1053 shield on GP14-16/20-22/26, card IN SHIELD SLOT, wire shield pin 10 -> GP13
#   Run section "shield+VS1053" at end (needs init_player).
#
# Setup B (standalone module on duponts):
#   CS=GP7, CLK=GP10, DI=GP11, DO=GP12, 5V+GND
#
#   python -m mpremote connect COM3 run src/sd_legacy_scan.py

import gc
import sys
import time

import machine
import sd_card as sdcard

# (label, cs, sck, mosi, miso) - from config, sd_cs_scan, old/sd/config, WORKING_SETUP_LOG
LEGACY_COMBOS = (
    ("PRODUCTION shield slot", 13, 14, 15, 16),
    ("external GP7/10/11/12", 7, 10, 11, 12),
    ("external DI/DO swapped", 7, 10, 12, 11),
    ("sd_cs_scan GP7/10/11/13", 7, 10, 11, 13),
    ("old/sd config GP13/10/11/12", 13, 10, 11, 12),
    ("CS7 + shield SPI 14-16", 7, 14, 15, 16),
    ("CS13 + ext SPI 10-12", 13, 10, 11, 12),
    ("CS13 + ext SPI swapped", 13, 10, 12, 11),
)

BAUD = 100_000


def _say(msg):
    print(msg)
    try:
        sys.stdout.flush()
    except Exception:
        pass


def _release(*pins):
    seen = set()
    for p in pins:
        if p in seen:
            continue
        seen.add(p)
        try:
            machine.Pin(p).init(machine.Pin.IN)
        except Exception:
            pass
    gc.collect()
    time.sleep_ms(15)


def _try_combo(label, cs_gpio, sck, mosi, miso):
    _release(cs_gpio, sck, mosi, miso)
    miso_idle = machine.Pin(miso, machine.Pin.IN, machine.Pin.PULL_UP).value()
    try:
        cs = machine.Pin(cs_gpio, machine.Pin.OUT, value=1)
        spi = machine.SoftSPI(
            baudrate=BAUD,
            polarity=0,
            phase=0,
            sck=machine.Pin(sck),
            mosi=machine.Pin(mosi),
            miso=machine.Pin(miso),
        )
        time.sleep_ms(50)
        sd = sdcard.SDCard(spi, cs, baudrate=250_000)
        sectors = sd.sectors
        try:
            spi.deinit()
        except Exception:
            pass
        return True, "sectors=%d MISO_idle=%d" % (sectors, miso_idle)
    except OSError as e:
        return False, "%s MISO_idle=%d" % (e, miso_idle)
    except Exception as e:
        return False, "%s MISO_idle=%d" % (e, miso_idle)


def _scan_combos():
    _say("=== SoftSPI legacy pin combos ===")
    _say("(tries each layout from config / old sd_cs_scan / old/sd/config)")
    _say("")
    hits = []
    for label, cs_gpio, sck, mosi, miso in LEGACY_COMBOS:
        _say("try: %s" % label)
        _say("     CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (cs_gpio, sck, mosi, miso))
        ok, detail = _try_combo(label, cs_gpio, sck, mosi, miso)
        if ok:
            _say("  OK  %s" % detail)
            hits.append((label, cs_gpio, sck, mosi, miso, detail))
        else:
            _say("  fail %s" % detail)
        _say("")
    return hits


def _try_production_shared():
    _say("=== PRODUCTION path (shield + VS1053 init) ===")
    _say("Needs: shield wired, card IN SHIELD SLOT, pin10->GP13, SD_SHARED_BUS=True")
    _say("")
    try:
        from config import SD_SHARED_BUS, config
        if not SD_SHARED_BUS:
            _say("skip: config SD_SHARED_BUS is False")
            return None
        _say(
            "config CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d"
            % (config.sd.CS, config.sd.SCK, config.sd.MOSI, config.sd.MISO)
        )
        from toy_audio import init_player, prepare_sd_bus, prime_audio
        import sd_reader
        player = init_player()
        prepare_sd_bus(player)
        ok = sd_reader.remount(shared_spi=player.spi, sd_cs=player.sd_cs)
        if ok:
            import os
            root = os.listdir("/sd")
            _say("OK  mount /sd root=%s" % str(root[:6]))
            sd_reader.unmount()
            prime_audio(player, hard=True)
            return "production shared bus GP13/14/15/16 + init_player"
        _say("fail mount via init_player + remount")
        prime_audio(player, hard=True)
    except Exception as e:
        _say("fail %s" % e)
    return None


def run():
    gc.collect()
    _say("SD legacy scan - last try for how it used to work")
    _say("Reboot Pico (* hold) before run if toy was on COM port.")
    _say("")

    hits = _scan_combos()
    prod = _try_production_shared()

    _say("=== RESULT ===")
    if prod:
        _say("PASS production: %s" % prod)
        _say("Use shield SD slot + GP13 CS wire (current config.py).")
        return
    if hits:
        label, cs_gpio, sck, mosi, miso, detail = hits[0]
        _say("PASS: %s" % label)
        _say("  CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (cs_gpio, sck, mosi, miso))
        _say("  %s" % detail)
        if label.startswith("PRODUCTION"):
            _say("Wire shield that way; card goes in shield slot.")
        else:
            _say("Wire standalone module to those GPIOs.")
        return

    _say("FAIL - no legacy layout worked.")
    _say("")
    _say("If external module: CLK/DI wires or dead module (4.5V + card OK on PC).")
    _say("If shield not connected: reconnect shield + card in slot + GP13, rerun.")
    _say("Production wiring (WORKING_SETUP_LOG):")
    _say("  shield SCK/MOSI/MISO -> GP14/15/16")
    _say("  shield pin 10 SD CS -> GP13")
    _say("  microSD in shield slot (not dupont module)")


run()
