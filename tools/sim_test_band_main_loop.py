"""End-to-end desktop simulation of kid_midi_toy.main() with Band Builder.

Run from the project root:   python tools/sim_test_band_main_loop.py
Include the real Rainbow Keys boot: python tools/sim_test_band_main_loop.py --startup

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
WITH_STARTUP = "--startup" in sys.argv
if WITH_STARTUP:
    sys.path.insert(0, os.path.join(ROOT, "assets", "intro"))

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
WATCHDOGS = []


class Watchdog:
    def __init__(self, timeout):
        self.timeout = timeout
        self.feeds = [_now[0]]
        WATCHDOGS.append(self)

    def feed(self):
        assert _now[0] - self.feeds[-1] < self.timeout, "watchdog expired"
        self.feeds.append(_now[0])


machine.WDT = Watchdog
machine.reset = lambda: None
sys.modules["machine"] = machine
# framebuf only exists on MicroPython: a stub that remembers the bitmap size, so
# icons.py imports and the OLED records which icon page is drawn.
_fbm = types.ModuleType("framebuf")
_fbm.MONO_VLSB = 0
_fbm.FrameBuffer = type("FrameBuffer", (), {
    "__init__": lambda s, buf, w, h, fmt=0: (setattr(s, "w", w), setattr(s, "h", h)) and None,
})
sys.modules["framebuf"] = _fbm
for name in (("sd_reader", "midi_parser") if WITH_STARTUP else ("sd_reader", "midi_parser", "toy_anims")):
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
        return m


kp = Keypad()
sys.modules["picokeypad"] = types.SimpleNamespace(PicoKeypad=lambda: kp)


class FakeOLED:
    width = 128
    height = 64

    def __init__(self):
        self.buffer = bytearray(1024)
        self.addr = 0x3C
        self.i2c = types.SimpleNamespace(writeto=lambda *args: _now.__setitem__(0, _now[0] + 1))
        self.shows = []
        self.texts = []   # (t, text)   - every oled.text() call
        self.blits = []   # (t, w, h, x, y) - every icon bitmap

    def show(self):
        self.shows.append(_now[0])

    def text(self, s, x=0, y=0, c=1):
        self.texts.append((_now[0], str(s)))

    def blit(self, fb, x=0, y=0):
        self.blits.append((_now[0], fb.w, fb.h, x, y))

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
STARTUP_STATE = {}
if WITH_STARTUP:
    import toy_startup as startup
    startup.INTRO_SEV = os.path.join(ROOT, "assets", "intro", "rainbow_keys_intro.sev")
    startup.INTRO_OLBM = os.path.join(ROOT, "assets", "intro", "rainbow_keys_intro.olbm")
    _real_startup = K.startup_show

    def startup_show(*args, **kwargs):
        global T0
        before = _now[0]
        event_start = len(player.log)
        show_start = len(args[0].oled.shows)
        STARTUP_STATE["ok"] = _real_startup(*args, **kwargs)
        STARTUP_STATE["video_frames"] = len(args[0].oled.shows) - show_start
        STARTUP_STATE["timing"] = dict(startup.LAST_TIMING or {})
        eng = kwargs["engine"]
        STARTUP_STATE["clean"] = eng.buf is None and not eng.any_active() and eng.loop
        STARTUP_STATE["events"] = player.log[event_start:]
        delta = _now[0] - before
        STARTUP_STATE["duration"] = delta
        # Inputs are scheduled relative to READY, so enabling the real boot
        # intro must shift them rather than consume them during boot.
        pad_events[:] = [(a + delta, b + delta, p) for a, b, p in pad_events]
        btn_events[:] = [(a + delta, b + delta, p) for a, b, p in btn_events]
        T0 += delta
        END[0] += delta

    K.startup_show = startup_show
else:
    K.startup_show = lambda *a, **k: None

DRAW_REQUESTS = []
_real_draw_mode_icon = K.draw_mode_icon


def record_mode_icon(disp, mode, *args, **kwargs):
    DRAW_REQUESTS.append((_now[0], mode))
    return _real_draw_mode_icon(disp, mode, *args, **kwargs)


K.draw_mode_icon = record_mode_icon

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
btn(S + 0, 60, "DOWN")         # -> Drums
pad(S + 600, 60, 0)            # a drum hit (old mode still works)
btn(S + 900, 60, "#")          # drum set 2
btn(S + 1500, 60, "DOWN")      # -> Easy Loop (old code intact)
pad(S + 2200, 120, 8)          # Easy Loop chord
btn(S + 3200, 60, "DOWN")      # -> Band Builder  (entry at S+3200)

B0 = S + 3300                  # silence window starts
P1 = S + 5000                  # first tap: piano
pad(P1, 80, 3)
pad(S + 8000, 80, 0)           # drums join
pad(S + 10000, 80, 1)          # bass joins
pad(S + 12000, 80, 3)          # piano OFF
pad(S + 14000, 80, 3)          # piano ON again
pad(S + 14500, 80, 10)         # pad 10 (reserved): crash/no-op smoke only, not asserted
# one full wrap of the 17143 ms Rock loop happens at P1 + 17143
SW = P1 + 19000
btn(SW, 60, "#")               # next song (Funk) while playing
pad(SW + 2000, 80, 2)          # Funk guitar (GM 27 on ch 2)
pad(SW + 3000, 80, 0)          # drums
LV = SW + 6000
btn(LV, 60, "UP")              # leave Band Builder -> Easy Loop
pad(LV + 1500, 120, 9)         # Easy Loop chord still works afterwards
btn(LV + 3000, 60, "DOWN")     # Band again
btn(LV + 3600, 60, "DOWN")     # Songs
btn(LV + 5500, 60, "*")        # Songs list: * leaves to Piano (Up/Down scroll songs there)
btn(LV + 7000, 60, "UP")       # Piano -> Simon (wraps)
btn(LV + 8500, 60, "DOWN")     # Simon -> Piano
pad(LV + 9500, 80, 4)          # piano note
END[0] = T0 + LV + 11500

try:
    K.main()
except StopSim:
    pass

# =============================== checks =======================================
print("Band Builder - real main loop, fake hardware")
print("   modes visited:", " > ".join("%s@%.1fs" % (a[0], (t - S) / 1000.0)
                                    for t, tag, a in LOGGED if tag == "mode"))
check(not [x for x in LOGGED if x[1] in ("EXC", "ERR")], "no exceptions/errors logged")
band_entry = S + 3200
check(K.band is not None, "toy_band imported by kid_midi_toy")

print("1. Silent entry, no count-in clicks")
check(not ev("on", t0=band_entry, t1=P1 - 5), "no note-on between mode entry and first tap")
check(not ev("on", ch=9, note=76), "no metronome/count-in click anywhere in the session")

print("2. First tap")
first = [e for e in ev("on", ch=0, t0=P1, t1=P1 + 400)]
lat = (first[0][0] - (T0 + P1)) if first else -1
check(bool(first) and lat <= 40, "piano note sounds %d ms after the tap (no count-in)" % lat)

print("3. Independent parts on one clock")
d_on = ev("on", ch=9, t0=8000 + S, t1=S + 9500)
b_on = ev("on", ch=1, t0=S + 10000, t1=S + 11500)
check(bool(d_on) and bool(b_on), "drums join at 8 s, bass at 10 s (%d drum hits, %d bass notes)" % (len(d_on), len(b_on)))
check(not ev("on", ch=9, t0=P1, t1=S + 7950), "drums silent until their pad is tapped")
off_t = S + 12000
check(not ev("on", ch=0, t0=off_t + 150, t1=S + 13900), "piano silent after its pad is tapped off")
check(bool(ev("raw", ch=0, t0=off_t, t1=off_t + 300)), "piano got CC123 on its own channel")
check(bool(ev("on", ch=9, t0=off_t + 200, t1=S + 13900)) and bool(ev("on", ch=1, t0=off_t + 200, t1=S + 13900)),
      "drums and bass kept playing while piano was off")
check(bool(ev("on", ch=0, t0=S + 14000, t1=S + 15500)), "piano can be turned back on")
check(not [e for e in ev("raw", t0=P1, t1=SW - 50) if e[2] != 0], "no all-notes-off on other channels")
print("4. Seamless wrap of the 17143 ms loop")
wrap = P1 + 17143
drums = [e[0] - T0 for e in ev("on", ch=9) if P1 <= e[0] - T0 < SW and e[4] > 0]
check(not [e for e in ev("raw", t0=wrap - 200, t1=wrap + 400)], "no all-notes-off around the wrap")
import song_engine as E  # noqa: E402
eng_check = E.SongEngine(Player())  # separate engine: do NOT touch toy_band's state
eng_check.load([], {}, song_path=config.SONGS_ROOT + "/rock_builder.sev")
L = eng_check.length_ms
grid = sorted(
    eng_check._event_at(i)[0] for i in range(eng_check.n_events)
    if eng_check._event_at(i)[5] == 0 and eng_check._event_at(i)[1] == E.KIND_ON and eng_check._event_at(i)[4] > 0
)
worst = max(min(abs(((t - P1) % L) - g) for g in grid) for t in drums if t >= 8000 + S)
check(worst <= 25, "drum hits stay on the clock across the wrap (worst %d ms)" % worst)
check(any(t > P1 + L for t in drums), "loop actually wrapped and kept playing (%d hits total)" % len(drums))

print("5. OLED is never pushed while parts sound")
play_start = P1
play_end = SW - 80          # '#' stops everything at SW
check(not shows(play_start, play_end),
      "0 OLED pushes during playback (%d)" % len(shows(play_start, play_end)))
check(bool(shows(band_entry, P1)), "OLED drawn on entry while silent")

print("5b. Equalizer on pads 8-15 (real LED frames)")
import toy_band as _tb  # noqa: E402


def eq_frames(t0, t1):
    return [rgb for (t, rgb) in kp.frames if T0 + t0 <= t < T0 + t1]


quiet_frames = eq_frames(band_entry + 200, P1 - 50)
check(bool(quiet_frames) and all(all(f[i] == _tb.IDLE_RGB for i in range(8, 16)) for f in quiet_frames),
      "bars at rest while silent (%d frames)" % len(quiet_frames))
play_frames = eq_frames(P1 + 50, SW - 80)
moving = [f for f in play_frames if any(f[i] != _tb.IDLE_RGB for i in range(8, 16))]
check(len(moving) > 20, "bars move while parts play (%d of %d frames lit)" % (len(moving), len(play_frames)))
check(len({tuple(f[8:16]) for f in play_frames}) > 10, "bars take many different heights over time")
check(all(f[i] != (0, 0, 0) for f in play_frames for i in range(16)), "no pad ever fully black during playback")

print("6. Song switch with * / #")
check(bool(ev("raw", t0=SW, t1=SW + 400)), "# stopped the running parts (CC123)")
check(not ev("on", t0=SW + 120, t1=SW + 1900), "silent after the switch until a pad is tapped")
check(any(T0 + SW <= t < T0 + SW + 900 and m == K.MODE_BAND for t, m in DRAW_REQUESTS),
      "Band icon requested after song change (cached icon needs no new OLED push)")
g = ev("prog", ch=2, t0=SW + 1500, t1=SW + 2600)
check(bool(g) and g[0][3] == 27, "Funk loaded: guitar program %s (Funk=27, Rock=29)" % (g[0][3] if g else "-"))
check(bool(ev("on", ch=2, t0=SW + 2000, t1=SW + 3000)), "Funk guitar plays from the first tap")

print("7. Exit")
check(not K.band.loaded(), "SEVT buffer released on exit")
check(not ev("on", ch=2, t0=LV + 200, t1=LV + 1400) and not ev("on", ch=9, t0=LV + 300, t1=LV + 1400),
      "everything silent right after leaving")
check(bool(ev("raw", t0=LV, t1=LV + 400)), "parts silenced on exit (CC123)")

print("8. Other modes still work")
check(bool(ev("on", ch=9, t0=S + 500, t1=S + 900)), "Drums: pad hit")
check(bool(ev("on", ch=0, t0=S + 2000, t1=S + 3000)), "Easy Loop: chord (old code intact)")
check(bool(ev("on", ch=0, t0=LV + 1400, t1=LV + 2600)), "Easy Loop: chord again after leaving Band Builder")
check(bool(ev("on", ch=0, t0=LV + 9500, t1=LV + 10500)), "Piano: note after cycling through Band, Songs and Simon")
visited = [a[0] for t, tag, a in LOGGED if tag == "mode"]
check("Songs" in visited and "Simon" in visited and visited.count("Band Builder") == 2,
      "visited Songs, Simon and re-entered Band Builder cleanly")

print()
if WITH_STARTUP:
    from collections import Counter
    check(STARTUP_STATE.get("ok"), "real Rainbow Keys startup completed")
    check(STARTUP_STATE.get("clean"), "boot engine cleared and normal looping restored")
    check(Counter(e[2] for e in STARTUP_STATE["events"] if e[1] == "on") == {0: 17, 1: 14, 2: 15, 3: 13},
          "all four startup instruments played exactly once")
    check(STARTUP_STATE["video_frames"] == 0, "no blocking full-screen OLED pushes during boot music")
    check(STARTUP_STATE["timing"].get("oled_last_frame") == 86,
          "shared-clock OLED reaches the final frame")
    check(5220 <= STARTUP_STATE["duration"] < 5400,
          "OLED, RGB and music share one 5.22s presentation")
    check(len(WATCHDOGS) == 1 and len(WATCHDOGS[0].feeds) > 1000,
          "one watchdog fed through boot and the mode loop")
print("ALL OK" if not _fails else "FAILED: %d\n - %s" % (len(_fails), "\n - ".join(_fails)))
sys.exit(1 if _fails else 0)
