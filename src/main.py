# Boot: Kid MIDI toy (auto-runs on reset / power-up).
import time
import sys

try:
    from config import AUDIO_BOOT_SETTLE_MS
except ImportError:
    AUDIO_BOOT_SETTLE_MS = 200

if AUDIO_BOOT_SETTLE_MS > 0:
    time.sleep_ms(AUDIO_BOOT_SETTLE_MS)

# Grab the biggest contiguous block FIRST (song buffer, 72 KB), before the
# imports fragment the heap. song_engine reuses it for every song.
_song_pool = None
try:
    import gc
    gc.collect()
    _song_pool = bytearray(72058)  # = song_engine.POOL_SIZE
except Exception:
    _song_pool = None

import toy_log

toy_log.event("boot", "main")
try:
    import song_engine
    if _song_pool is not None and len(_song_pool) >= song_engine.POOL_SIZE:
        song_engine.set_pool(_song_pool)
    toy_log.event("boot", "song_pool", "ok" if song_engine.pool_ready() else "none")
except Exception as e:
    toy_log.event("boot", "song_pool", "err", e)
try:
    import kid_midi_toy
    kid_midi_toy.main()
except Exception as e:
    toy_log.exc("main", e)
    print("CRASH logged to /crash.txt — run src/log_dump.py")
    time.sleep_ms(4000)
