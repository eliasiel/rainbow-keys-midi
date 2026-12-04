# Where does song-load time actually go? Times each stage on the current bus.
# Suite: python hw_tests/run.py sd-speed
# pylint: disable=broad-exception-caught,no-member
import gc
import os
import time

import sd_reader
from config import config, SD_SHARED_BUS
from song_engine import load_sev
from toy_audio import init_player, prepare_sd_bus, prime_audio

SONG = "/sd/songs/AllMyLife.sev"
BAUDRATES = (100_000, 400_000, 1_000_000, 2_000_000)


def _ms(t0):
    return time.ticks_diff(time.ticks_ms(), t0)


print("SD speed bench  shared=%s  SoftSPI=%s" % (
    SD_SHARED_BUS, getattr(config.sd, "SPI_ID", None) is None))

player = init_player(settle_ms=150)
kw = {}
if SD_SHARED_BUS:
    prepare_sd_bus(player)
    kw = {"shared_spi": player.spi, "sd_cs": player.sd_cs}

if not sd_reader.mount(**kw):
    print("FAIL: initial mount")
    raise SystemExit

try:
    size = os.stat(SONG)[6]
except OSError as e:
    print("FAIL: no test song:", e)
    raise SystemExit
print("test song %s = %d bytes" % (SONG, size))
print("")

original = config.sd.BAUDRATE
results = []
for baud in BAUDRATES:
    config.sd.BAUDRATE = baud
    t0 = time.ticks_ms()
    ok = sd_reader.sd.force_remount(**kw)
    mount_ms = _ms(t0)
    if not ok:
        print("%9d  MOUNT FAILED (too fast for this wiring)" % baud)
        continue

    t0 = time.ticks_ms()
    try:
        names = os.listdir("/sd/songs")
    except Exception as e:
        print("%9d  listdir fail %s" % (baud, e))
        continue
    list_ms = _ms(t0)

    gc.collect()
    t0 = time.ticks_ms()
    loaded = load_sev(SONG)
    read_ms = _ms(t0)
    if loaded is None:
        print("%9d  READ FAILED after mount ok" % baud)
        continue
    loaded = None
    gc.collect()

    kbps = (size / 1024) / (read_ms / 1000) if read_ms else 0
    results.append((baud, mount_ms, list_ms, read_ms, kbps))
    print("%9d  mount %5dms  listdir(%d) %4dms  read %6dms  %6.1f KB/s"
          % (baud, mount_ms, len(names), list_ms, read_ms, kbps))

config.sd.BAUDRATE = original

t0 = time.ticks_ms()
prime_audio(player, hard=True)
audio_ms = _ms(t0)
print("")
print("audio handoff + RT-MIDI reload: %dms per SD access" % audio_ms)

if results:
    slow = results[0]
    fast = min(results, key=lambda r: r[3])
    print("")
    print("fastest working baud: %d (read %dms vs %dms at %d)"
          % (fast[0], fast[3], slow[3], slow[0]))
    if fast[0] != slow[0]:
        saved = slow[3] - fast[3] + (slow[1] - fast[1])
        print("raising config.sd.BAUDRATE would save ~%dms per song load" % saved)
    print("shared-bus overhead a dedicated SD module removes: ~%dms" % audio_ms)
else:
    print("no baud rate succeeded - wiring or card issue, not speed")
