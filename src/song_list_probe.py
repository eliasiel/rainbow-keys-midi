# Reproduce the Songs-mode load path: VS1053 up -> SD handoff -> list_songs().
# Suite: python hw_tests/run.py songs
import os
import time

from config import config, SD_SHARED_BUS
import sd_reader
from toy_audio import init_player, prepare_sd_bus, prime_audio

print("SD_SHARED_BUS =", SD_SHARED_BUS)
print("CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (
    config.sd.CS, config.sd.SCK, config.sd.MOSI, config.sd.MISO))

print("init VS1053...")
player = init_player(settle_ms=150)
status = player.read_reg(player.REG_STATUS)
print("STATUS", hex(status), "ver", (status >> 4) & 0x0F)

kw = {}
if SD_SHARED_BUS:
    prepare_sd_bus(player)
    kw = {"shared_spi": player.spi, "sd_cs": player.sd_cs}

ok = sd_reader.mount(**kw)
print("mount:", ok)
if not ok:
    print("FAIL — SD did not mount on the shared bus")
    raise SystemExit

try:
    print("/sd:", os.listdir("/sd")[:8])
except OSError as e:
    print("/sd list fail:", e)

try:
    names = os.listdir("/sd/songs")
    print("/sd/songs:", len(names), "entries")
    print("  sample:", sorted(names)[:6])
    print("  catalog.cat present:", "catalog.cat" in names)
except OSError as e:
    print("/sd/songs list fail:", e)
    names = []

import song_mode
cat = song_mode.load_catalog()
print("load_catalog ->", None if cat is None else len(cat))
scan = song_mode._list_songs_scan()
print("_list_songs_scan ->", len(scan))
songs = song_mode.list_songs()
print("list_songs ->", len(songs))
for entry in songs[:5]:
    print("   ", entry)

prime_audio(player, hard=True)
print("")
print("PASS" if songs else "FAIL — /sd mounted but no playable songs found")
