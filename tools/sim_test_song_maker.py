"""Exercise the real mode loop with scripted pads/OLED buttons and recording hardware."""
import os
from pathlib import Path

# Reuse the established fake hardware without running its Band Builder scenario.
root = Path(__file__).resolve().parent.parent
harness = root / "tools" / "sim_test_band_main_loop.py"
source = harness.read_text(encoding="utf-8").split("# =============================== the script")[0]
env = {"__file__": str(harness), "__name__": "maker_harness"}
exec(compile(source, str(harness), "exec"), env)
K, btn, pad = env["K"], env["btn"], env["pad"]
ui_frames = []
paint = K.maker.paint


def record_paint(oled, now=None):
    now = env["_now"][0] if now is None else now
    ui_frames.append((now - env["T0"], K.maker.splash_active(now),
                      K.maker.running, K.maker.column))
    return paint(oled, now)


K.maker.paint = record_paint
starts, clears = [], []
real_start, real_clear = K.maker.start, K.maker.clear


def record_start(now, player, **kwargs):
    starts.append(now)
    return real_start(now, player, **kwargs)


def record_clear(player):
    before = K.maker._start
    real_clear(player)
    clears.append((K.maker.running, before == K.maker._start, K.maker.pattern))


K.maker.start, K.maker.clear = record_start, record_clear
S = 1500
# Piano -> Simon -> Song Maker. This bypasses the song browser.
btn(S, 60, "UP")
btn(S + 700, 60, "UP")
E = S + 2100  # leave more than a second to observe the automatic splash end
pad(E, 60, 0)         # upper melody, beat 1
pad(E + 400, 60, 5)   # lower melody, beat 2
pad(E + 800, 60, 2)   # kick, beat 1
pad(E + 1200, 60, 11) # snare, beat 3
P = E + 1800
btn(P, 60, "#")    # unused: must not pause or restart
pad(P + 200, 60, 14)  # add kick on beat 4 while playing
pad(P + 400, 60, 5) # erase lower melody before beat 2
btn(P + 3100, 60, "#")  # must not pause
btn(P + 3600, 60, "#")  # must not restart
btn(P + 4900, 60, "DOWN") # leave while music is playing -> Simon
btn(P + 5600, 60, "UP")   # return, auto-running, pattern retained
btn(P + 6200, 60, "*")    # clear on release
pad(P + 6800, 60, 0)       # rebuild after clearing, without pressing play
env["END"][0] = env["T0"] + P + 8000
try:
    K.main()
except env["StopSim"]:
    pass

ev, check = env["ev"], env["check"]
print("Song Maker - real main loop, fake hardware")
check(not [x for x in env["LOGGED"] if x[1] in ("EXC", "ERR")], "no logged exceptions")
check(any(tag == "mode" and args[0] == "Song Maker" for _, tag, args in env["LOGGED"]),
      "Song Maker selectable using OLED mode buttons")
check(any(splash for _, splash, _, _ in ui_frames), "entry shows the supplied artwork")
check(any(not splash and S+1700 <= t < E for t, splash, _, _ in ui_frames),
      "artwork automatically gives way to the editor after one second")
check(bool(ev("on", note=76, t0=E, t1=P)), "upper melody plays automatically after adding it")
check(bool(ev("on", note=72, t0=E+400, t1=P)), "lower melody plays on the loop")
check(bool(ev("on", note=36, ch=9, t0=E+800, t1=P+3000)), "third row is kick")
check(bool(ev("on", note=38, ch=9, t0=E+1200, t1=P+3000)), "bottom row is snare")
melody = ev("on", note=76, t0=P, t1=P+3000)
check(len(melody) == 2 and abs(melody[1][0] - melody[0][0] - 2000) <= 5,
      "120 BPM: four-beat loop repeats after 2000ms")
check(not ev("on", note=72, t0=P+500, t1=P+3000), "erased upcoming melody does not play")
check(bool(ev("on", note=36, t0=P+250, t1=P+500)), "live-added beat 4 plays in time")
check(not env["shows"](P+100, P+3000), "no blocking full-screen OLED pushes during playback")
check({col for t, _, running, col in ui_frames if running and P <= t < P+3000} == {0,1,2,3},
      "animated OLED editor follows all four beat columns during playback")
check(len(starts) == 2, "only mode entries start the clock; # never pauses or restarts it")
check(bool(ev("on", note=76, t0=P+4500, t1=P+4900)), "music continues through # presses")
check(not ev("on", note=76, t0=P+4950, t1=P+5600), "leaving silences playback")
check(bool(ev("on", note=76, t0=P+5600, t1=P+6100)), "re-entry auto-starts the retained pattern")
check(clears == [(True, True, 0)], "clear removes all cells without stopping or resetting the clock")
check(not ev("on", t0=P+6350, t1=P+6800), "empty pattern stays silent")
check(bool(ev("on", note=76, t0=P+6800, t1=P+7900)), "new notes play after clear without a play button")
active = set()
for _, kind, ch, note, _ in env["player"].log:
    if kind == "on":
        active.add((ch, note))
    elif kind == "off":
        active.discard((ch, note))
    elif kind == "cc" and note in (120, 123):
        active = {n for n in active if n[0] != ch}
check(not active, "no stuck notes at end")
if env["_fails"]:
    raise SystemExit("FAILED: " + "; ".join(env["_fails"]))
print("ALL OK")
