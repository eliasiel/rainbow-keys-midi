# What is actually in /sd/songs: .sev vs .mid, and which songs lack a .sev.
# Suite: python hw_tests/run.py songs-dump
import os

import sd_reader
from config import SD_SHARED_BUS
from toy_audio import init_player, prepare_sd_bus

ROOT = "/sd/songs"

kw = {}
if SD_SHARED_BUS:
    player = init_player(settle_ms=150)
    prepare_sd_bus(player)
    kw = {"shared_spi": player.spi, "sd_cs": player.sd_cs}

if not sd_reader.mount(**kw):
    print("FAIL — no /sd")
    raise SystemExit

names = os.listdir(ROOT)
sev = sorted(n[:-4] for n in names if n.lower().endswith(".sev"))
mid = sorted(n.rsplit(".", 1)[0] for n in names if n.lower().endswith((".mid", ".midi")))

print("entries", len(names), " sev", len(sev), " mid", len(mid))
print("")
print("playable (.sev):")
for s in sev:
    try:
        size = os.stat(ROOT + "/" + s + ".sev")[6]
    except OSError as e:
        size = "stat fail %s" % e
    print("   %-32s %s" % (s, size))

missing = [m for m in mid if m not in sev]
print("")
print("MIDI without .sev (will fail to load):", len(missing))
for m in missing:
    print("   ", m)
if missing:
    print("")
    print("Fix on PC: python tools/prep_song.py  (or tools/deploy_songs.py)")
