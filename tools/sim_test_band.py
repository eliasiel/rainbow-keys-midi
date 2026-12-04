"""Desktop (CPython) test of Band Builder: real SongEngine + real .sev files.

Mock-only: a fake millisecond clock and a recording synth stand in for the Pico
and the VS1053. Run:  python tools/sim_test_band.py
Hardware behaviour (SoftSPI stalls, real sound) is NOT covered here.
"""
import contextlib
import gc
import io
import os
import sys
import time

gc.mem_free = lambda: 200000
gc.mem_alloc = lambda: 100000
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

T = [1_000_000]
time.ticks_ms = lambda: T[0]
time.ticks_diff = lambda a, b: a - b
time.ticks_add = lambda a, b: a + b
time.sleep_ms = lambda n: None

import config  # noqa: E402

config.SONGS_ROOT = os.path.join(HERE, "..", "assets", "songs").replace("\\", "/")
import song_engine as E  # noqa: E402
import toy_band as B  # noqa: E402

B.SONGS_ROOT = config.SONGS_ROOT
# Same as main.py at boot: songs load into one permanent buffer.
E.set_pool(bytearray(E.POOL_SIZE))

FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


class VS:
    REG_VOL = 0x0B

    def __init__(self):
        self.ev = []

    def midi_note_on(self, ch, n, v):
        self.ev.append((T[0], "on", ch, n, v))

    def midi_note_off(self, ch, n):
        self.ev.append((T[0], "off", ch, n, 0))

    def midi_program_change(self, ch, p):
        self.ev.append((T[0], "prog", ch, p, 0))

    def midi_control_change(self, ch, c, v):
        self.ev.append((T[0], "cc", ch, c, v))

    def midi_bytes(self, status, d1=0, d2=0):
        self.ev.append((T[0], "raw", status & 0x0F, d1, status & 0xF0))

    def write_reg(self, *a):
        pass


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def new_engine(idx=0):
    vs = VS()
    eng = E.SongEngine(vs)
    ok = quiet(B._load, eng, idx)
    assert ok, "song failed to load"
    return eng, vs


def run(eng, ms, script=None, step=5):
    """Advance the fake clock ms, polling every `step`; script = {t_offset: fn}."""
    script = dict(script or {})
    t0 = T[0]
    end = t0 + ms
    while T[0] < end:
        off = T[0] - t0
        for k in sorted([k for k in script if k <= off]):
            quiet(script.pop(k))
        quiet(eng.poll, 200)
        eng.consume_hit_pads()
        T[0] += step


CH = {0: 9, 1: 1, 2: 2, 3: 0, 4: 3, 5: 4, 6: 5, 7: 6}  # pad -> MIDI channel


def pad_events(vs, pad, kinds=("on", "off", "prog", "cc")):
    return [(t, k, c, a, b) for (t, k, c, a, b) in vs.ev if c == CH[pad] and k in kinds]


def song_ms_of_notes(eng, pad):
    out = []
    for i in range(eng.n_events):
        ms, kind, ch, a, b, p = eng._event_at(i)
        if p == pad and kind == E.KIND_ON and b > 0:
            out.append(ms)
    return out


# ---------------------------------------------------------------------------
print("1. Schema / files (real load_sev)")
for idx, (lab, fn) in enumerate(B.SONGS):
    eng, vs = new_engine(idx)
    exp = 8 * 240000.0 / eng.bpm        # 8 bars of 4/4 at the song's BPM
    check(eng.n_parts == 8, "%s: 8 parts" % lab)
    check(abs(eng.length_ms - exp) <= 3, "%s: loop = 8 bars exactly (%d ms @ %d bpm)" % (lab, eng.length_ms, eng.bpm))
    held = {}
    for i in range(eng.n_events):
        ms, kind, ch, a, b, p = eng._event_at(i)
        k = (ch, a, p)
        if kind == E.KIND_ON and b > 0:
            held[k] = held.get(k, 0) + 1
        elif kind == E.KIND_OFF:
            held[k] = held.get(k, 0) - 1
    check(all(v == 0 for v in held.values()), "%s: every note-on has its note-off" % lab)
    check(all(first >= 0 for first in eng.first_ms), "%s: all 8 parts have notes" % lab)
    check(eng.loop_exact and eng.setup_fallback, "%s: band flags set after load" % lab)
    chans = {}
    for i in range(eng.n_events):
        ms, kind, ch, a, b, p = eng._event_at(i)
        chans.setdefault(p, set()).add(ch)
    check(all(len(v) == 1 for v in chans.values()) and len(chans) == 8,
          "%s: every pad has its own single MIDI channel" % lab)

print("2. Silent on entry")
eng, vs = new_engine(0)
run(eng, 3000)
check(len(vs.ev) == 0 and not eng.any_active(), "no MIDI at all until a pad is pressed")

print("3. First press is audible at once, starting at bar 1 (no count-in)")
eng, vs = new_engine(0)
run(eng, 500)
T_press = T[0]
quiet(B.press, eng, 3, T[0])
run(eng, 400)
first_on = [t for (t, k, c, a, b) in pad_events(vs, 3, ("on",)) if b > 0]
check(first_on and first_on[0] - T_press <= 10,
      "first note %d ms after the tap" % ((first_on[0] - T_press) if first_on else -1))
check(any(k == "prog" and c == 0 for (_, k, c, a, b) in vs.ev), "piano program sent")

print("4. Independent mute/unmute; joining does not retrigger or move other parts")


def scenario(join_pad0):
    e, v = new_engine(0)
    run(e, 200)
    start = T[0]
    quiet(B.press, e, 3, T[0])
    sc = {}
    if join_pad0:
        sc[6000] = lambda: B.press(e, 0, T[0])
        sc[9000] = lambda: B.press(e, 1, T[0])
    run(e, 12000, sc)
    return e, v, start


eng_a, vs_a, st_a = scenario(False)
eng_b, vs_b, st_b = scenario(True)
pa = [(t - st_a, k, c, a, b) for (t, k, c, a, b) in pad_events(vs_a, 3)]
pb = [(t - st_b, k, c, a, b) for (t, k, c, a, b) in pad_events(vs_b, 3)]
check(pa == pb, "piano events identical with/without drums+bass joining (%d events)" % len(pa))
drums = pad_events(vs_b, 0, ("on",))
check(len(drums) > 20, "drums joined and play (%d hits)" % len(drums))
j = 6000
d_first = [t - st_b for (t, k, c, a, b) in drums if b > 0][0]
check(d_first >= j - 10, "drums only start when joined (first hit at %d ms)" % d_first)
# drum hits stay on the song grid (no restart): song_ms + k*L == real offset
L = eng_b.length_ms
grid = sorted(song_ms_of_notes(eng_b, 0))
errs = []
for (t, k, c, a, b) in drums:
    if b == 0:
        continue
    off = (t - st_b) % L
    errs.append(min(abs(off - g) for g in grid))
check(max(errs) <= 10, "drum hits stay locked to the original clock (max error %d ms)" % max(errs))

print("5. Turning one part off mutes only that part")
e, v = new_engine(0)
run(e, 200)
quiet(B.press, e, 3, T[0])
quiet(B.press, e, 0, T[0])
quiet(B.press, e, 2, T[0])
run(e, 3000)
mark = len(v.ev)
t_off = T[0]
quiet(B.press, e, 3, T[0])  # piano off
run(e, 4000)
after = v.ev[mark:]
piano_after = [x for x in after if x[2] == 0 and x[1] in ("on", "prog")]
check(not piano_after, "piano silent after being turned off")
check(any(x[1] == "raw" and x[2] == 0 and x[3] == 123 for x in after),
      "piano got all-notes-off (CC123) on its own channel")
check(not any(x[1] == "raw" and x[2] != 0 for x in after), "no CC123 on any other channel")
check(any(x[1] == "on" and x[2] == 9 for x in after) and any(x[1] == "on" and x[2] == 2 for x in after),
      "drums and guitar keep playing")
check(not e.active[3] and e.active[0] and e.active[2], "active flags independent")
quiet(B.press, e, 3, T[0])
run(e, 2500)
check(any(x[1] == "on" and x[2] == 0 for x in v.ev[mark:]), "piano can be switched back on")

print("6. Seamless loop boundary (3 loops, drums + bass + piano)")
e, v = new_engine(0)
run(e, 100)
t0 = T[0]
for p in (0, 1, 3):
    quiet(B.press, e, p, T[0])
L = e.length_ms
run(e, int(L * 3.05))
raw_wrap = [x for x in v.ev if x[1] == "raw"]
check(not raw_wrap, "no all-notes-off at the wrap (no cut notes, no click)")
worst = 0
for p in (0, 1, 3):
    grid = sorted(song_ms_of_notes(e, p))
    for (t, k, c, a, b) in pad_events(v, p, ("on",)):
        if b == 0:
            continue
        off = (t - t0) % L
        worst = max(worst, min(abs(off - g) for g in grid))
check(worst <= 10, "all note-ons within %d ms of the grid across 3 loops (no drift)" % worst)
cnt = [sum(1 for (t, k, c, a, b) in pad_events(v, 0, ("on",)) if b > 0 and t0 + i * L <= t < t0 + (i + 1) * L)
       for i in range(3)]
check(len(set(cnt)) == 1, "same number of drum hits every loop %s" % cnt)
bal = {}
for (t, k, c, a, b) in v.ev:
    if k == "on" and b > 0:
        bal[(c, a)] = bal.get((c, a), 0) + 1
    elif k == "off" or (k == "on" and b == 0):
        bal[(c, a)] = bal.get((c, a), 0) - 1
# the clock is stopped at ~3.05 loops; notes in flight at that instant are fine
at_wrap = {}
for (t, k, c, a, b) in v.ev:
    if t > t0 + 2 * L + 30:
        break
    if k == "on" and b > 0:
        at_wrap[(c, a)] = at_wrap.get((c, a), 0) + 1
    elif k == "off":
        at_wrap[(c, a)] = at_wrap.get((c, a), 0) - 1
# at 2*L+30 ms into the 3rd loop, only notes legitimately sounding may remain on
stuck = [k for k, v2 in at_wrap.items() if v2 < 0 or v2 > 1]
check(not stuck, "no stuck/negative note state across wraps %s" % stuck[:3])

print("7. Late join still gets its instrument (program/CC fetched from t=0)")
for flag in (True, False):
    e, v = new_engine(0)
    e.setup_fallback = flag
    run(e, 100)
    quiet(B.press, e, 0, T[0])
    run(e, 11000)  # well past the 400-event lookback
    mark = len(v.ev)
    quiet(B.press, e, 4, T[0])  # lead, ch3
    run(e, 200)
    progs = [x for x in v.ev[mark:] if x[1] == "prog" and x[2] == 3]
    if flag:
        check(bool(progs), "joined at ~11 s: lead program %s sent" % (progs[0][3] if progs else "-"))
    else:
        print("       (control: without the fix a late joiner gets %d program change)" % len(progs))

print("8. Song switch while playing")
e, v = new_engine(0)
run(e, 100)
for p in (1, 2, 4):
    quiet(B.press, e, p, T[0])
run(e, 2500)
mark = len(v.ev)
quiet(B.change, e, None, 1)
check(B.song_label() == "Funk" and e.length_ms > 18000, "next song loaded (Funk %d ms)" % e.length_ms)
check(not e.any_active() and e.play_start is None, "stopped + silent after the switch")
raws = {x[2] for x in v.ev[mark:] if x[1] == "raw" and x[3] == 123}
check({1, 2, 3} <= raws, "all-notes-off on every channel that was sounding %s" % sorted(raws))
n_after = len(v.ev)
run(e, 2000)
check(len(v.ev) == n_after, "nothing sounds until a pad is tapped")
quiet(B.press, e, 0, T[0])
run(e, 300)
check(any(x[1] == "on" and x[2] == 9 for x in v.ev[n_after:]), "new song plays from the first tap")
quiet(B.change, e, None, 1)
quiet(B.change, e, None, 1)
seen = [B.song_label()]
for _ in range(len(B.SONGS) - 1):
    quiet(B.change, e, None, 1)
    seen.append(B.song_label())
quiet(B.change, e, None, 1)
check(len(set(seen)) == len(B.SONGS) and B.song_label() == seen[0],
      "# visits all %d songs then wraps (%s)" % (len(B.SONGS), " > ".join(seen)))
quiet(B.change, e, None, -1)
check(B.song_label() == seen[-1], "* goes back one song (wraps backwards)")
check(all(B.loaded() for _ in [0]) and e.n_parts == 8, "every switch left a loaded 8-part song")

print("9. Mode exit frees everything")
e, v = new_engine(0)
run(e, 100)
quiet(B.press, e, 0, T[0])
quiet(B.press, e, 5, T[0])
run(e, 1500)
mark = len(v.ev)
quiet(B.leave, e, None)
check(e.buf is None and e.n_events == 0 and not e.any_active(), "SEVT buffer released, nothing active")
check(not e.loop_exact and not e.setup_fallback, "engine flags reset (Songs mode behaves as before)")
check(any(x[1] == "raw" for x in v.ev[mark:]), "parts silenced on exit")
check(B.press(e, 0, T[0]) == 0, "taps ignored after leaving")

print("10. Songs mode untouched (legacy loop behaviour with flags off)")
vs = VS()
e = E.SongEngine(vs)
quiet(e.load, [], {}, song_path=config.SONGS_ROOT + "/rock_builder.sev")
check(not e.loop_exact and not e.setup_fallback, "plain SongEngine.load leaves flags off")
quiet(e.set_pad, 0, True)
t_start = T[0]
run(e, int(e.length_ms) + 400)
check(any(x[1] == "raw" and x[3] == 123 for x in vs.ev), "legacy wrap still silences (old behaviour kept)")

print("11. LED language")
dim = B.pad_color(0, False, False)
on = B.pad_color(0, True, False)
fl = B.pad_color(0, True, True)
check(max(dim) >= B.DIM_FLOOR and sum(dim) > 0, "inactive pad is dim, never black %s" % (dim,))
check(sum(on) > 2 * sum(dim), "active pad clearly brighter than dim %s" % (on,))
check(sum(fl) > sum(on), "note-on flash brighter than active %s" % (fl,))
check(all(sum(B.pad_color(i, False, False)) > 0 for i in range(16)), "no pad is ever fully black")
check(len({B.pad_color(i, False, False) for i in range(8)}) == 8, "eight distinct dim colours")


class KP:
    def __init__(self):
        self.led = {}

    def get_num_pads(self):
        return 16

    def illuminate(self, i, r, g, b):
        self.led[i] = (r, g, b)

    def update(self):
        pass


kp = KP()
e, v = new_engine(0)
fu = [0] * 16
B.draw_leds(kp, e, T[0], fu)
check(all(kp.led[i] == B.pad_color(i, False, False) for i in range(16)), "entry: all pads dim, silent")
quiet(B.press, e, 2, T[0])
B.draw_leds(kp, e, T[0], fu)
check(kp.led[2] == B.pad_color(2, True, False) and kp.led[3] == B.pad_color(3, False, False),
      "pressed pad lit, others stay dim")
fu[2] = T[0] + 50
B.draw_leds(kp, e, T[0], fu)
check(kp.led[2] == B.pad_color(2, True, True), "flash on note-on")
check(all(kp.led[i] == B.IDLE_RGB for i in range(8, 16)), "equalizer rows rest dim while no note has played")

print("12. Bar equalizer on pads 8-15")
BOTTOM = (12, 13, 14, 15)
TOP = (8, 9, 10, 11)
e, v = new_engine(0)
fu = [0] * 16
for p in (0, 1, 2, 3, 4, 5, 6, 7):
    quiet(B.press, e, p, T[0])
B.eq_reset()


def lit(pads):
    return [i for i in pads if kp.led[i] != B.IDLE_RGB]


# drums hit -> column 0 jumps to full height, other columns stay down
B.on_hits(e, [0], T[0], fu)
B.draw_leds(kp, e, T[0], fu)
check(kp.led[12] != B.IDLE_RGB and kp.led[8] != B.IDLE_RGB, "drum hit lights both LEDs of column 0")
check(not lit([13, 14, 15, 9, 10, 11]), "other columns stay down")
check(kp.led[12] == B._scale(B.PAD_RGB[0], B.EQ_MAX_FRAC), "bottom LED wears pad 0's colour at full")
check(kp.led[8] == B._scale(B.PAD_RGB[4], B.EQ_MAX_FRAC), "top LED wears pad 4's colour at full")
check(B.flash_ms(e) > 0 and fu[0] > T[0], "the hit still flashes pad 0 itself")
# a soft bell (pad 7) reaches only the bottom LED of column 3
B.eq_reset()
B.on_hits(e, [7], T[0], fu)
B.draw_leds(kp, e, T[0], fu)
check(kp.led[15] != B.IDLE_RGB and kp.led[11] == B.IDLE_RGB, "soft note = short bar (bottom LED only)")
# column mapping: pad c and pad c+4 share column c
col_ok = True
for pad in range(8):
    B.eq_reset()
    B.on_hits(e, [pad], T[0], fu)
    B.draw_leds(kp, e, T[0], fu)
    want = {12 + pad % 4}
    got = {i for i in range(8, 16) if kp.led[i] != B.IDLE_RGB}
    col_ok = col_ok and want <= got and all(i % 4 == pad % 4 for i in got)
check(col_ok, "pad c and pad c+4 both drive column c (and only that column)")
# bars fall with real time, independent of the redraw rate
B.eq_reset()
B.on_hits(e, [0], T[0], fu)
levels = []
for step in range(8):
    T[0] += 100
    B.draw_leds(kp, e, T[0], fu)
    levels.append(sum(kp.led[12]) + sum(kp.led[8]))
check(levels == sorted(levels, reverse=True) and levels[-1] <= 3 * 8 + 3 * 8 + 1,
      "bar decays smoothly to rest in ~%d ms" % B.EQ_DECAY_MS)
check(not B.eq_busy(), "eq_busy() false once the bars are down")
# more notes in a column stack up (arpeggio -> taller than one soft note)
B.eq_reset()
B.on_hits(e, [3], T[0], fu)
one = B._eq[3]
B.on_hits(e, [3], T[0], fu)
check(B._eq[3] > one, "repeated notes build the bar up")
# silence resets bars at once; pressing 8-15 does nothing
B.eq_reset()
B.on_hits(e, [0], T[0], fu)
quiet(e.stop_all)
B.draw_leds(kp, e, T[0], fu)
check(all(kp.led[i] == B.IDLE_RGB for i in range(8, 16)), "everything off -> bars rest immediately")
n_before = len(v.ev)
check(all(B.press(e, p, T[0]) == 0 for p in range(8, 16)), "pressing pads 8-15 is ignored")
check(len(v.ev) == n_before and not e.any_active(), "pads 8-15 trigger no sound and start nothing")
# live: real playback drives the bars from real note-ons
e, v = new_engine(0)
fu = [0] * 16
quiet(B.press, e, 0, T[0])
quiet(B.press, e, 3, T[0])
seen_lit = 0
col0 = set()
for _ in range(400):
    quiet(e.poll, 200)
    B.on_hits(e, e.consume_hit_pads(), T[0], fu)
    B.draw_leds(kp, e, T[0], fu)
    if any(kp.led[i] != B.IDLE_RGB for i in range(8, 16)):
        seen_lit += 1
    col0.add((kp.led[12], kp.led[8]))
    T[0] += 10
check(seen_lit > 20, "equalizer moves while a real song plays (%d of 400 frames lit)" % seen_lit)
tops = [sum(c[1]) for c in col0]
check(len(col0) >= 4 and min(tops) < 0.4 * max(tops),
      "column 0 pulses with the music: top LED swings %d..%d (%d distinct states)" % (min(tops), max(tops), len(col0)))
check(all(kp.led[i] != (0, 0, 0) for i in range(16)), "no pad ever fully black while playing")

print()
print("ALL OK" if not FAILS else "FAILED: %d\n - %s" % (len(FAILS), "\n - ".join(FAILS)))
sys.exit(1 if FAILS else 0)
