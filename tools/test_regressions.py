"""Regression tests for the MIDI parser / SongEngine bugs found in review.

Desktop (CPython), mock-only: fake clock + recording synth.  Run:
    python tools/test_regressions.py
Each section failed on the code before the fixes (see comments).
"""
import contextlib
import atexit
import gc
import io
import os
import struct
import sys
import tempfile
import time

gc.mem_free = lambda: 200000
gc.mem_alloc = lambda: 100000
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.environ.get("TEST_SRC") or os.path.join(ROOT, "src"))

T = [1_000_000]
time.ticks_ms = lambda: T[0]
time.ticks_diff = lambda a, b: a - b
time.ticks_add = lambda a, b: a + b
time.sleep_ms = lambda n: None

import config  # noqa: E402

_fixtures = tempfile.TemporaryDirectory(prefix="rainbow-regression-")
atexit.register(_fixtures.cleanup)
SONGS = _fixtures.name.replace("\\", "/")
config.SONGS_ROOT = SONGS
import midi_parser  # noqa: E402
import song_engine as E  # noqa: E402
import toy_band as B  # noqa: E402

B.SONGS_ROOT = SONGS
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class VS:
    REG_VOL = 0x0B

    def __init__(self):
        self.ev = []

    def midi_note_on(self, ch, n, v):
        self.ev.append(("on", ch, n, v))

    def midi_note_off(self, ch, n):
        self.ev.append(("off", ch, n, 0))

    def midi_program_change(self, ch, p):
        self.ev.append(("prog", ch, p, 0))

    def midi_control_change(self, ch, c, v):
        self.ev.append(("cc", ch, c, v))

    def midi_bytes(self, status, d1=0, d2=0):
        self.ev.append(("raw", status & 0x0F, d1, status & 0xF0))

    def write_reg(self, *a):
        pass


def midi_file(track_bytes, tpb=480):
    trk = track_bytes + b"\x00\xFF\x2F\x00"
    return (b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpb)
            + b"MTrk" + struct.pack(">I", len(trk)) + trk)


def poll_for(eng, ms, step=5):
    end = T[0] + ms
    while T[0] < end:
        quiet(eng.poll, 200)
        T[0] += step


def sev_engine(events, length_ms, tmpdir, name="t.sev", fallback=False):
    """events: [(ms, kind, ch, a, b, pad)] -> engine loaded from a real .sev file."""
    raw = E.write_sev_bytes(events, length_ms, 8)
    path = os.path.join(tmpdir, name)
    with open(path, "wb") as f:
        f.write(raw)
    vs = VS()
    eng = E.SongEngine(vs)
    assert quiet(eng.load, [], {}, song_path=path), "load failed"
    eng.loop_exact = True
    eng.setup_fallback = fallback
    return eng, vs


tmp = SONGS

# Deterministic original fixtures: eight independently voiced parts, enough
# events to exercise short reads and reuse of the full-size boot buffer.
for song_index, (_, filename) in enumerate(B.SONGS):
    events = []
    for pad in range(8):
        events.append((0, E.KIND_PROG, pad, pad + song_index, 0, pad))
        for beat in range(120):
            start = beat * 125
            pitch = 48 + pad + song_index
            events.append((start, E.KIND_ON, pad, pitch, 90, pad))
            events.append((start + 60, E.KIND_OFF, pad, pitch, 0, pad))
    events.sort(key=lambda event: event[0])
    with open(os.path.join(SONGS, filename + ".sev"), "wb") as stream:
        stream.write(E.write_sev_bytes(events, 16000, 8))

# --------------------------------------------------------------------------
print("1. SysEx must not swallow the following events (was: note lost)")
sysex = b"\x00\xF0\x05\x7E\x7F\x09\x01\xF7"          # GM reset
note = b"\x00\x90\x3C\x64" + b"\x10\x80\x3C\x00"
evs, _ = E._parse_midi_events(midi_file(sysex + note))
check([e[1] for e in evs] == [E.KIND_ON, E.KIND_OFF], "note on/off after SysEx kept: %r" % (evs,))
sysex7 = b"\x00\xF7\x02\x01\x02"                      # F7 continuation packet
evs, _ = E._parse_midi_events(midi_file(sysex7 + note))
check(len(evs) == 2, "F7 packet followed by note kept")
evs, _ = E._parse_midi_events(midi_file(note + sysex + b"\x10\x90\x40\x50"))
check(len(evs) == 3, "SysEx in the middle of a track keeps both neighbours")

# --------------------------------------------------------------------------
print("2. Timing: fractional ms carried (was: 480 ticks -> 480 ms)")
trk = b"".join((b"\x01\x90\x3C\x64" if i % 2 == 0 else b"\x01\x80\x3C\x00") for i in range(480))
evs, total = E._parse_midi_events(midi_file(trk))
check(total == 500, "480 one-tick steps @480tpb/120bpm = %d ms (want 500)" % total)
check(evs[-1][0] == 500, "last event at %d ms" % evs[-1][0])
# tempo change: 480 ticks @120bpm (500) + 480 ticks @60bpm (1000)
tempo60 = b"\x00\xFF\x51\x03\x0F\x42\x40"
trk = b"\x00\x90\x3C\x64" + b"\x83\x60\x80\x3C\x00" + tempo60 + b"\x83\x60\x90\x3C\x64" + b"\x00\x80\x3C\x00"
evs, _ = E._parse_midi_events(midi_file(trk))
check([e[0] for e in evs] == [0, 500, 1500, 1500], "tempo change timing %r" % [e[0] for e in evs])


def exact_ms(data):
    ntr = (data[10] << 8) | data[11]
    tpb = (data[12] << 8) | data[13]
    pos = 14
    streams = []
    for _ in range(ntr):
        ln = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        streams.append(midi_parser.TrackStream(data, pos + 8, pos + 8 + ln))
        pos += 8 + ln
    pend = [(s.next_event(), i) for i, s in enumerate(streams)]
    pend = [p for p in pend if p[0]]
    tempo, cur, ms, out = 500000, 0, 0.0, []
    while pend:
        bi = min(range(len(pend)), key=lambda k: pend[k][0][0])
        e, si = pend[bi]
        ms += (e[0] - cur) * tempo / (tpb * 1000.0)
        cur = e[0]
        if e[1] == "tempo":
            tempo = e[2]
        else:
            out.append(ms)
        n = streams[si].next_event()
        if n:
            pend[bi] = (n, si)
        else:
            pend.pop(bi)
    return out


for ticks in (1, 7, 31):
    name = "generated_%d_tick_steps" % ticks
    data = midi_file(b"".join(bytes((ticks, 0x90 if i % 2 == 0 else 0x80,
                                    60 + i % 5, 90 if i % 2 == 0 else 0))
                              for i in range(480)))
    evs, total = E._parse_midi_events(data)
    ex = exact_ms(data)
    worst = max(abs(a[0] - e) for a, e in zip(evs, ex))
    check(worst <= 0.51, "%s: every event within 0.5 ms of exact (worst %.2f)" % (name, worst))

# --------------------------------------------------------------------------
print("3. Late-joining part: newest controller value wins (was: oldest)")
K_ON, K_OFF, K_PROG, K_CC = E.KIND_ON, E.KIND_OFF, E.KIND_PROG, E.KIND_CC
ev = [(0, K_PROG, 0, 5, 0, 3), (0, K_CC, 0, 7, 100, 3), (0, K_CC, 0, 10, 20, 3),
      (1000, K_CC, 0, 7, 60, 3), (2000, K_CC, 0, 7, 90, 3)]
for i in range(120):                                  # pad 0 drums keep the clock running
    ev.append((i * 25, K_ON, 9, 36, 100, 0))
    ev.append((i * 25 + 10, K_OFF, 9, 36, 0, 0))
ev.append((2600, K_ON, 0, 60, 90, 3))
ev.sort(key=lambda e: e[0])
eng, vs = sev_engine(ev, 3000, tmp)
quiet(eng.set_pad, 0, True)
poll_for(eng, 2400)
vs.ev.clear()
quiet(eng.set_pad, 3, True)
vols = [e[3] for e in vs.ev if e[0] == "cc" and e[1] == 0 and e[2] == 7]
check(vols == [90], "volume restored once, newest value: %r" % vols)
check(("cc", 0, 10, 20) in vs.ev, "pan (only set at t=0) still restored")

# fallback: setup at t=0 is outside the 400-event lookback, recent CC inside it
ev2 = [(0, K_PROG, 0, 5, 0, 3), (0, K_CC, 0, 7, 100, 3), (0, K_CC, 0, 10, 20, 3),
       (2300, K_CC, 0, 7, 90, 3)]
for i in range(900):
    ev2.append((50 + i * 2, K_ON, 9, 36, 100, 0))
    ev2.append((51 + i * 2, K_OFF, 9, 36, 0, 0))
ev2.sort(key=lambda e: e[0])
eng, vs = sev_engine(ev2, 3000, tmp, "t2.sev", fallback=True)
quiet(eng.set_pad, 0, True)
poll_for(eng, 2400)
vs.ev.clear()
quiet(eng.set_pad, 3, True)
vols = [e[3] for e in vs.ev if e[0] == "cc" and e[2] == 7]
check(vols == [90], "fallback does not overwrite recent volume with t=0 value: %r" % vols)
check(("prog", 0, 5, 0) in vs.ev and ("cc", 0, 10, 20) in vs.ev,
      "fallback still supplies program + pan")

# --------------------------------------------------------------------------
print("4. Two pads sharing one MIDI channel mute independently (was: both cut)")
ev = [(0, K_ON, 1, 60, 90, 1), (0, K_ON, 1, 64, 90, 2),
      (4000, K_OFF, 1, 60, 0, 1), (4000, K_OFF, 1, 64, 0, 2)]
eng, vs = sev_engine(ev, 5000, tmp, "t3.sev")
quiet(eng.set_pad, 1, True)
quiet(eng.set_pad, 2, True)
poll_for(eng, 300)
vs.ev.clear()
quiet(eng.set_pad, 1, False)
check(("off", 1, 60, 0) in vs.ev, "pad 1's note released")
check(not any(e[0] == "raw" for e in vs.ev), "no CC123 while pad 2 still uses the channel")
check(("off", 1, 64, 0) not in vs.ev, "pad 2's note untouched")
vs.ev.clear()
quiet(eng.set_pad, 2, False)
check(any(e[0] == "raw" and e[1] == 1 and e[2] == 123 for e in vs.ev),
      "last pad on the channel gets the full all-notes-off")
quiet(eng.set_pad, 1, True)
quiet(eng.set_pad, 2, True)
poll_for(eng, 100)
vs.ev.clear()
quiet(eng.stop_all)
check(any(e[0] == "raw" for e in vs.ev) and ("off", 1, 60, 0) in vs.ev, "stop_all silences both")

# --------------------------------------------------------------------------
print("5. Short read is rejected, never mixed with the previous song")
pool = bytearray(E.POOL_SIZE)
E._POOL = None
E.set_pool(pool)
check(E.pool_ready(), "pool installed (as main.py does at boot)")
good_a = os.path.join(SONGS, B.SONGS[0][1] + ".sev")
good_b = os.path.join(SONGS, B.SONGS[1][1] + ".sev")
ra = quiet(E.load_sev, good_a)
check(ra is not None, "rock loads through the pool")
size_b = os.path.getsize(good_b)
cut = os.path.join(tmp, "cut.sev")
with open(good_b, "rb") as f, open(cut, "wb") as g:
    g.write(f.read(6000))                              # valid header, EOF far too early
real_stat = os.stat


class FakeStat:
    def __getitem__(self, i):
        return size_b if i == 6 else 0


def lying_stat(p, *a, **k):
    return FakeStat() if str(p) == cut else real_stat(p, *a, **k)


os.stat = lying_stat
try:
    rc = quiet(E.load_sev, cut)
finally:
    os.stat = real_stat
check(rc is None, "premature EOF -> clean load failure (got %r)" % (type(rc).__name__,))

# --------------------------------------------------------------------------
print("6. Real boot pool: repeated song changes, failed loads, recovery")
ref = {}
E._POOL = None
for lab, fn in B.SONGS:
    r = quiet(E.load_sev, os.path.join(SONGS, fn + ".sev"))
    ref[fn] = (r["n_events"], r["length_ms"], bytes(r["buf"][:r["ev_off"] + 9 * r["n_events"]]))
E._POOL = None
E.set_pool(bytearray(E.POOL_SIZE))
vs = VS()
eng = E.SongEngine(vs)
ok_all = True
for rnd in range(4):
    for idx, (lab, fn) in enumerate(B.SONGS):
        good = quiet(B._load, eng, idx)
        n, length, blob = ref[fn]
        same = (good and eng.n_events == n and eng.length_ms == length
                and bytes(eng.buf[:eng.ev_off + 9 * n]) == blob)
        ok_all = ok_all and bool(same)
        if rnd == 1:
            # failed loads between good ones
            bad = os.path.join(tmp, "garbage.sev")
            open(bad, "wb").write(b"NOPE" * 40)
            check(quiet(eng.load, [], {}, song_path=bad) in (False, None, 0) or not eng.n_events,
                  "garbage file rejected")
            check(quiet(eng.load, [], {}, song_path=os.path.join(tmp, "missing.sev")) in (False, None, 0)
                  or not eng.n_events, "missing file rejected")
check(ok_all, "12 loads through the pool are byte-identical to pool-less loads")
check(isinstance(eng.buf, memoryview), "engine really used the pool (memoryview buffer)")

# Band flow with pool: add parts, switch song twice, leave, then re-enter
vs = VS()
eng = E.SongEngine(vs)
quiet(B.enter, eng)
quiet(B.press, eng, 1, T[0])
poll_for(eng, 400)
quiet(B.change, eng, None, +1)
quiet(B.press, eng, 2, T[0])
poll_for(eng, 400)
quiet(B.change, eng, None, +1)
check(eng.n_parts == 8 and not eng.any_active(), "song switch with pool stops cleanly")
quiet(B.leave, eng, None)
check(eng.buf is None and not eng.any_active(), "leave frees the buffer reference")
quiet(B.enter, eng)
check(eng.n_events == ref[B.SONGS[0][1]][0], "re-enter reloads first song after a full cycle")

# --------------------------------------------------------------------------
print("7. Event-limit cut never leaves a hanging note")
many = []
for i in range(40):
    many.append((i * 10, K_ON, 1, 40 + (i % 5), 90, 1))
    many.append((i * 10 + 35, K_OFF, 1, 40 + (i % 5), 0, 1))
many.sort(key=lambda e: e[0])
kept, new_len = E.truncate_events(many, 30, 5000)
held = {}
for ms, kind, ch, a, b, pad in kept:
    k = (pad, ch, a)
    if kind == K_ON and b > 0:
        held[k] = held.get(k, 0) + 1
    else:
        held[k] = held.get(k, 0) - 1
check(len(kept) <= 30, "within the limit (%d <= 30)" % len(kept))
check(all(v <= 0 for v in held.values()), "every kept note-on has a note-off")
check(new_len < 5000, "loop length ends shortly after the cut (%d)" % new_len)
print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL OK")

