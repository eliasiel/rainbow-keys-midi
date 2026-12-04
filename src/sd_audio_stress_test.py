# Repeatedly alternate full SD reads and VS1053 MIDI without resetting either.
# Suite: python hw_tests/run.py sd-audio-stress
# pylint: disable=broad-exception-caught,no-member
import gc
import os
import time

import sd_reader
from song_engine import load_sev
from toy_audio import init_player, prepare_sd_bus, prime_audio, _vs1053_ok

ROUNDS = 12
SONG = "/sd/songs/AllMyLife.sev"

print("SD/audio shared-SPI stress test:", ROUNDS, "rounds")
player = init_player(settle_ms=150)
prepare_sd_bus(player)
if not sd_reader.mount(shared_spi=player.spi, sd_cs=player.sd_cs):
    print("FAIL: initial SD mount")
    raise SystemExit

failures = 0
for i in range(ROUNDS):
    ok = sd_reader.ensure_mounted(shared_spi=player.spi, sd_cs=player.sd_cs)
    names = []
    loaded = None
    if ok:
        try:
            names = os.listdir("/sd/songs")
            loaded = load_sev(SONG)
        except Exception as e:
            print("%02d SD exception %s" % (i + 1, e))

    sd_ok = ok and len(names) >= 1 and loaded is not None
    if loaded is not None:
        loaded = None
    gc.collect()

    prime_audio(player)
    audio_ok = _vs1053_ok(player)
    if audio_ok:
        try:
            player.note_on(72 + (i % 3) * 4, 40)
            time.sleep_ms(20)
            player.note_off(72 + (i % 3) * 4)
        except Exception:
            audio_ok = False

    good = sd_ok and audio_ok
    if not good:
        failures += 1
    print(
        "%02d SD=%s files=%d AUDIO=%s free=%d %s"
        % (
            i + 1,
            "ok" if sd_ok else "FAIL",
            len(names),
            "ok" if audio_ok else "FAIL",
            gc.mem_free(),
            "PASS" if good else "FAIL",
        )
    )

print("")
if failures:
    print("FAIL: %d/%d ownership cycles failed" % (failures, ROUNDS))
else:
    print("PASS: %d/%d SD/audio ownership cycles" % (ROUNDS, ROUNDS))
