"""Mode-hop stress test: hops between modes while notes are held, a chord is queued and Band parts sound.

Run from the project root:   python tools/sim_test_mode_hops.py

The REAL main loop runs against fakes: fake millisecond clock, recording synth,
recording OLED, scripted keypad pads and OLED buttons. Real .sev files from
assets/songs are used. Mock-only: it proves the wiring and ordering rules, not
real VS1053 sound or SoftI2C/SoftSPI timing on the Pico.
"""
import gc
import os
import sys
import time
import types

gc.mem_free = lambda: 200000
gc.mem_alloc = lambda: 100000

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

# ---- fake MicroPython clock -------------------------------------------------
_now = [100000]
time.ticks_ms = lambda: _now[0] & 0x3FFFFFFF
time.ticks_add = lambda a, b: (a + b) & 0x3FFFFFFF
time.ticks_diff = lambda a, b: ((a - b + 0x20000000) & 0x3FFFFFFF) - 0x20000000


class StopSim(Exception):
    pass


END = [0]


def _sleep_ms(ms):
    _now[0] += max(1, ms)
    if _now[0] > END[0]:
        raise StopSim()


time.sleep_ms = _sleep_ms

# ---- stub hardware modules --------------------------------------------------
machine = types.ModuleType("machine")
machine.Pin = type("Pin", (), {"OUT": 1, "IN": 0, "PULL_UP": 2, "__init__": lambda s, *a, **k: None})
machine.SoftSPI = type("SoftSPI", (), {"__init__": lambda s, *a, **k: None})
machine.WDT = type("WDT", (), {"__init__": lambda s, *a, **k: None, "feed": lambda s: None})
machine.reset = lambda: None
sys.modules["machine"] = machine
for name in ("sd_reader", "midi_parser", "toy_anims"):
    sys.modules[name] = None  # optional features absent on the desktop
_ow = types.ModuleType("oled_watch")
_ow.__getattr__ = lambda n: (lambda *a, **k: None)
sys.modules["oled_watch"] = _ow

import config  # noqa: E402

config.SONGS_ROOT = os.path.join(ROOT, "assets", "songs").replace("\\", "/")
import song_engine as _SE  # noqa: E402

_SE.set_pool(bytearray(_SE.POOL_SIZE))  # same as main.py at boot

# ---- scripted input ---------------------------------------------------------
T0 = _now[0]
pad_events = []   # (t_start, t_end, pad)
btn_events = []   # (t_start, t_end, name)


def pad(t, dur, p):
    pad_events.append((T0 + t, T0 + t + dur, p))


def btn(t, dur, name):
    btn_events.append((T0 + t, T0 + t + dur, name))


class Keypad:
    def __init__(self):
        self.rgb = [(0, 0, 0)] * 16
        self.bright = 0.5
        self.frames = []

    def get_num_pads(self):
        return 16

    def illuminate(self, i, r, g, b):
        self.rgb[i] = (r, g, b)

    def update(self):
        self.frames.append((_now[0], list(self.rgb)))

    def set_brightness(self, b):
        self.bright = b

    def get_button_states(self):
        m = 0
        for a, b, p in pad_events:
            if a <= _now[0] < b:
                m |= 1 << p
        if m != getattr(self, "_lm", 0):
            LOGGED.append((_now[0] - T0, "padmask", (bin(m),)))
            self._lm = m
        return m


kp = Keypad()
sys.modules["picokeypad"] = types.SimpleNamespace(PicoKeypad=lambda: kp)


class FakeOLED:
    def __init__(self):
        self.shows = []

    def show(self):
        self.shows.append(_now[0])

    def __getattr__(self, n):
        return lambda *a, **k: None


DISP = []


class Display:
    def __init__(self):
        self.oled = FakeOLED()
        self.i2c = None
        DISP.append(self)

    def read_buttons(self):
        d = {"UP": False, "DOWN": False, "*": False, "#": False, "LEFT": False, "RIGHT": False}
        for a, b, name in btn_events:
            if a <= _now[0] < b:
                d[name] = True
        return d

    def keep_alive(self):
        pass

    def revive_oled(self):
        return True


sys.modules["display"] = types.SimpleNamespace(Display=Display)
sys.modules["hw_startup_test"] = types.SimpleNamespace(
    run=lambda: (True, 0, ""), fatal_hold=lambda *a: None)
log_mod = types.ModuleType("toy_log")
LOGGED = []  # (t_since_T0, tag, args)
log_mod.event = lambda tag, *a: LOGGED.append((_now[0] - T0, tag, a))
log_mod.exc = lambda *a, **k: LOGGED.append((_now[0] - T0, "EXC", a))
log_mod.err = lambda *a, **k: LOGGED.append((_now[0] - T0, "ERR", a))
sys.modules["toy_log"] = log_mod


class Player:
    """Recording VS1053. Log rows: (t, kind, ch, a, b)."""
    REG_VOL = 0x0B
    REG_STATUS = 1
    REG_AUDATA = 5

    class _Pin:
        def value(self, v=None):
            return 1

    def __init__(self):
        self.log = []
        self.dreq = self._Pin()
        self.xreset = self._Pin()
        self.xcs = self._Pin()
        self.xdcs = self._Pin()
        self.sd_cs = self._Pin()
        self.spi = None

    # toy_audio style (note, vel, ch)
    def note_on(self, note, vel=110, ch=0):
        self.log.append((_now[0], "on", ch, note, vel))

    def note_off(self, note, ch=0):
        self.log.append((_now[0], "off", ch, note, 0))

    def program_change(self, p, ch=0):
        self.log.append((_now[0], "prog", ch, p, 0))

    # SongEngine style (ch, ...)
    def midi_note_on(self, ch, n, v):
        self.log.append((_now[0], "on", ch, n, v))

    def midi_note_off(self, ch, n):
        self.log.append((_now[0], "off", ch, n, 0))

    def midi_program_change(self, ch, p):
        self.log.append((_now[0], "prog", ch, p, 0))

    def midi_control_change(self, ch, c, v):
        self.log.append((_now[0], "cc", ch, c, v))

    def midi_bytes(self, *v):
        st = v[0] if v else 0
        d1 = v[1] if len(v) > 1 else 0
        self.log.append((_now[0], "raw", st & 0x0F, d1, st & 0xF0))

    def write_reg(self, r, v):
        pass

    def read_reg(self, r):
        return 0x40

    def wait_ready(self, timeout_ms=0):
        return True

    def load_rtmidi(self):
        pass

    def reset(self):
        pass


player = Player()
import kid_midi_toy as K  # noqa: E402

K.init_player_retry = lambda **k: player
K._vs1053_ok = lambda p: True
K.startup_show = lambda *a, **k: None

_fails = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        _fails.append(msg)


def ev(kind=None, ch=None, t0=None, t1=None, note=None):
    out = []
    for e in player.log:
        if kind and e[1] != kind:
            continue
        if ch is not None and e[2] != ch:
            continue
        if note is not None and e[3] != note:
            continue
        if t0 is not None and e[0] < T0 + t0:
            continue
        if t1 is not None and e[0] >= T0 + t1:
            continue
        out.append(e)
    return out


def shows(t0, t1):
    return [s for s in DISP[0].oled.shows if T0 + t0 <= s < T0 + t1]


# =============================== the script ====================================
# Boot lands in Piano. Cycle (BAND_BUILDER on): Piano, Drums, Easy Loop, BAND, Songs, Simon
S = 1500
HOPS = []   # (time of the hop button, label)


def hop(t, name, label):
    btn(t, 60, name)
    HOPS.append((t, label))


# 1. key HELD in Piano, hop away while it is still down
pad(S + 0, 3000, 3)
hop(S + 1000, "DOWN", "Piano(held key) -> Drums")
# 2. drum hit then hop right away to Easy Loop
pad(S + 3600, 80, 0)
hop(S + 3700, "DOWN", "Drums(hit) -> Easy Loop")
# 3. Easy Loop: chord playing + a second chord QUEUED, hop immediately to Band
pad(S + 4600, 120, 8)
pad(S + 4900, 120, 9)
hop(S + 4950, "DOWN", "Easy Loop(queued chord) -> Band")
# 4. Band with two parts sounding (+ a tap just before the hop) -> Songs
pad(S + 6000, 80, 3)
pad(S + 6300, 80, 0)
pad(S + 7400, 80, 1)
hop(S + 7500, "DOWN", "Band(3 parts, tap just before) -> Songs")
# 5. leave the Songs list, then Piano held key -> Simon via UP (wrap)
btn(S + 9500, 60, "*")          # Songs -> Piano
pad(S + 10500, 1700, 3)
hop(S + 11000, "UP", "Piano(held key) -> Simon")
# 6. back around: Simon -> Piano -> Drums -> Easy Loop (groove) -> Band while looping
btn(S + 12500, 60, "DOWN")      # Simon -> Piano
btn(S + 13200, 60, "DOWN")      # -> Drums
btn(S + 13900, 60, "DOWN")      # -> Easy Loop
pad(S + 14600, 120, 8)
pad(S + 15600, 120, 11)         # another chord pad (groove pads need MidiBed: not on desktop)
hop(S + 16600, "DOWN", "Easy Loop(running) -> Band")
# 7. Band: all 8 parts hammered, then UP out again while all sound
for k in range(8):
    pad(S + 18000 + k * 120, 60, k)
hop(S + 19500, "UP", "Band(8 parts) -> Easy Loop")
# 8. final: prove the toy still plays after all that
btn(S + 21000, 60, "UP")        # Easy Loop -> Drums
btn(S + 21700, 60, "UP")        # Drums -> Piano
pad(S + 22600, 80, 4)
END[0] = T0 + S + 24000

try:
    K.main()
except StopSim:
    pass


def sounding_at(t):
    """(channel, note) pairs still ringing at time t (relative to T0)."""
    on = set()
    for (tt, kind, ch, a, b) in player.log:
        if tt - T0 > t:
            break
        if kind == "on" and b > 0:
            on.add((ch, a))
        elif kind in ("off", "on"):
            on.discard((ch, a))
        elif kind == "raw" and a in (120, 123):
            on = set(x for x in on if x[0] != ch)
    return on


# =============================== checks =======================================
print("Mode hops - real main loop, fake hardware")
print("   modes visited:", " > ".join("%s@%.1fs" % (a[0], (t - S) / 1000.0)
                                    for t, tag, a in LOGGED if tag == "mode"))
check(not [x for x in LOGGED if x[1] in ("EXC", "ERR")], "no exceptions/errors logged")
for i, (t, label) in enumerate(HOPS):
    nxt = HOPS[i + 1][0] if i + 1 < len(HOPS) else S + 24000
    ring = sounding_at(t + 500)
    check(not ring, "after '%s': nothing left ringing (%s)" % (label, sorted(ring)[:6]))
# nothing leaks out of Band Builder on its own while we sit in other modes
band_exit = S + 7500
leak = [e for e in ev("on", t0=band_exit + 600, t1=S + 9500)]
check(not leak, "silent in Songs list after leaving Band with parts on (%d stray notes)" % len(leak))
queued_leak = [e for e in ev("on", t0=S + 4950 + 600, t1=S + 6000)]
check(not queued_leak, "queued Easy Loop chord did not fire after the hop to Band (%d)" % len(queued_leak))
loop_leak = [e for e in ev("on", t0=S + 16600 + 600, t1=S + 18000)]
check(not loop_leak, "running Easy Loop groove stopped on hop to Band (%d stray notes)" % len(loop_leak))
band_leak = [e for e in ev("on", t0=S + 19500 + 600, t1=S + 21000) if e[2] in (1, 2, 3, 4, 5, 6) or e[2] == 9]
check(not band_leak, "Band parts stopped when leaving (%d stray notes)" % len(band_leak))
check(not K.band.loaded(), "Band SEVT buffer released after the final hop out")
check(bool(ev("on", ch=0, t0=S + 22600, t1=S + 23600)), "Piano still plays at the end")
final = sounding_at(S + 23900)
check(len(final) <= 1, "end state: at most the last piano note ringing %s" % sorted(final))

print()
print("ALL OK" if not _fails else "FAILED: %d\n - %s" % (len(_fails), "\n - ".join(_fails)))
sys.exit(1 if _fails else 0)
