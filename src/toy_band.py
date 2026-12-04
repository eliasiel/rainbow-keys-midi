# Band Builder (experimental) - build a whole song one instrument at a time.
#
# One looping 8-bar arrangement (.sev on flash, 8 parts = pads 0-7) is loaded
# silent. Tapping a pad turns that instrument on; the first one starts the
# clock at bar 1, later ones join the SAME clock (SongEngine.set_pad never
# restarts the timeline). Tapping an active pad turns only that part off.
#
# Pads 0-7 are the 8 instruments. Pads 8-15 (the two bottom rows) are NOT
# controls: they show a 4-column bar equalizer that dances to the music. They
# do nothing when pressed (reserved for future variation/fill controls).
#
# Real-time rules (see kid_midi_toy.py):
#   * no OLED push while any part is sounding (SoftI2C stalls SoftSPI MIDI)
#   * no flash writes (logging) while music plays
#   * no blocking sleeps; the main loop keeps polling SongEngine
#
# This module has no hardware imports so it can be unit-tested on a PC.

import gc
import time

# Band arrangements are private assets, not entries in the Song picker.
SONGS_ROOT = "/band_songs"

# (label, file) - files live in SONGS_ROOT on flash, built by
# tools/prep_song.py --loop-end (bar-exact loop length).
SONGS = (
    ("Rock", "Rock Builder"),
    ("Funk", "Funk Factory"),
    ("Space", "Space Quest"),
    ("Jungle", "Jungle Parade"),
    ("Pirate", "Pirate Adventure"),
    ("Reggae", "Sunny Reggae"),
)
# Same 8 roles in every pack (pad 0..7).
PART_NAMES = ("Drm", "Bas", "Gtr", "Pno", "Led", "Str", "Key", "Bel")

PAD_RGB = (
    (255, 0, 0),      # 0 red
    (255, 191, 0),    # 1 orange
    (127, 255, 0),    # 2 yellow-green
    (0, 255, 63),     # 3 green
    (0, 255, 255),    # 4 cyan
    (0, 63, 255),     # 5 blue
    (127, 0, 255),    # 6 violet
    (255, 0, 191),    # 7 magenta
)

DIM_FRAC = 0.10      # available, off
ON_FRAC = 0.50       # on, between notes
DIM_FLOOR = 14       # never fully black
IDLE_RGB = (5, 5, 8)  # equalizer pads at rest
PRESS_FLASH_MS = 140

# Equalizer on pads 8-15: 4 columns x 2 LEDs (bottom row = pads 12-15, top row
# = pads 8-11). Column c listens to the two instrument pads above it (pad c and
# pad c+4), so the bar under a pad bounces when that instrument plays. The
# bottom LED wears pad c's colour, the top LED pad c+4's colour.
EQ_COLS = 4
EQ_DECAY_MS = 300    # a full bar falls to empty in this long (beats read as pulses)
EQ_MIN_FRAC = 0.08   # a barely-lit LED
EQ_MAX_FRAC = 0.60   # a full LED
# How hard a note from each pad kicks its bar (drums punch, bells tinkle).
EQ_KICK = (1.0, 0.85, 0.7, 0.7, 0.7, 0.6, 0.6, 0.5)

_idx = 0
_ok = False
_eq = [0.0] * EQ_COLS
_eq_t = 0


def song_count():
    return len(SONGS)


def song_index():
    return _idx


def song_label(i=None):
    return SONGS[_idx if i is None else i][0]


def song_path(i=None):
    return SONGS_ROOT + "/" + SONGS[_idx if i is None else i][1] + ".sev"


def loaded():
    return _ok


def _load(engine, idx):
    """Load song idx silently. Leaves the engine stopped. Returns ok."""
    global _idx, _ok
    _idx = idx % len(SONGS)
    _ok = False
    eq_reset()
    if engine is None:
        return False
    engine.stop_all()
    gc.collect()
    try:
        ok = engine.load([], {}, song_path=song_path())
    except MemoryError:
        gc.collect()
        ok = False
    if ok:
        # Seamless loop clock + late-join program/volume setup (see song_engine).
        engine.loop_exact = True
        engine.setup_fallback = True
    _ok = bool(ok)
    try:
        import toy_log
        toy_log.event("song", "band", song_label(), "ok" if ok else "FAIL",
                      engine.n_events if ok else 0)
    except Exception:
        pass
    return _ok


def enter(engine, player=None):
    """Mode entry: Rock Builder by default, loaded and SILENT."""
    return _load(engine, 0)


def change(engine, player, delta):
    """Switch song (OLED */#). Stops everything safely first."""
    if engine is not None:
        engine.stop_all()  # CC123 on every channel a part used
    return _load(engine, _idx + delta)


def leave(engine, player=None):
    """Mode exit: silence all parts and free the SEVT buffer."""
    global _ok
    _ok = False
    eq_reset()
    if engine is not None:
        engine.stop_all()
        engine.clear()
    gc.collect()


def press(engine, pad, now):
    """Pad tap. Returns +1 (part on), -1 (part off) or 0 (ignored)."""
    if not _ok or engine is None or pad < 0 or pad >= 8 or pad >= engine.n_parts:
        return 0
    if engine.active[pad]:
        engine.set_pad(pad, False)
        return -1
    engine.set_pad(pad, True)
    return 1


def flash_ms(engine):
    """Length of a note-on flash: ~1/4 beat, clamped so busy parts still read."""
    bpm = getattr(engine, "bpm", 0) or 0
    if bpm >= 40:
        return max(45, min(90, 15000 // bpm))
    return 70


def playing(engine):
    return bool(_ok and engine is not None and engine.any_active())


def _scale(rgb, frac, floor=0):
    r, g, b = rgb
    r = r * frac
    g = g * frac
    b = b * frac
    m = max(r, g, b)
    if floor and m < floor:
        k = floor / m if m > 0 else 0
        r, g, b = r * k, g * k, b * k
    return min(255, int(r)), min(255, int(g)), min(255, int(b))


def pad_color(pad, is_on, flashing):
    """Light language: dim = available, bright = on, flash = just played."""
    if pad >= 8:
        return IDLE_RGB
    base = PAD_RGB[pad]
    if flashing:
        # toward white so a hit reads even on a full-bright colour
        r, g, b = base
        return (min(255, r + (255 - r) // 2),
                min(255, g + (255 - g) // 2),
                min(255, b + (255 - b) // 2))
    if is_on:
        return _scale(base, ON_FRAC)
    return _scale(base, DIM_FRAC, DIM_FLOOR)


def eq_reset():
    for c in range(EQ_COLS):
        _eq[c] = 0.0


def _eq_decay(now):
    """Let every bar fall with real time (independent of the redraw rate)."""
    global _eq_t
    dt = time.ticks_diff(now, _eq_t)
    _eq_t = now
    if dt <= 0:
        return
    if dt > EQ_DECAY_MS:
        dt = EQ_DECAY_MS
    drop = dt / EQ_DECAY_MS
    for c in range(EQ_COLS):
        v = _eq[c] - drop
        _eq[c] = v if v > 0.0 else 0.0


def eq_busy():
    """True while any bar is still up (keeps the LED refresh fast)."""
    for c in range(EQ_COLS):
        if _eq[c] > 0.0:
            return True
    return False


def on_hits(engine, pads, now, flash_until):
    """Note-ons just played (from engine.consume_hit_pads): flash + kick bars."""
    if not pads:
        return
    fl = flash_ms(engine)
    _eq_decay(now)
    for pad in pads:
        if pad < 0 or pad > 7:
            continue
        flash_until[pad] = time.ticks_add(now, fl)
        c = pad % EQ_COLS
        k = EQ_KICK[pad] * 0.5
        v = _eq[c]
        if v < k:
            v = k
        v += k
        _eq[c] = v if v < 1.0 else 1.0


def eq_color(pad):
    """Colour of equalizer pad 8..15 from the current bar levels."""
    top = pad < 12                       # pads 8-11 = upper LED, 12-15 = lower
    c = pad % EQ_COLS
    h = _eq[c] * 2.0
    frac = (h - 1.0) if top else h
    if frac <= 0.04:
        return IDLE_RGB
    if frac > 1.0:
        frac = 1.0
    base = PAD_RGB[c + 4] if top else PAD_RGB[c]
    return _scale(base, EQ_MIN_FRAC + (EQ_MAX_FRAC - EQ_MIN_FRAC) * frac)


def draw_leds(keypad, engine, now, flash_until):
    """Paint all pads. flash_until[i] is a ticks_ms deadline (note-on / press)."""
    n = keypad.get_num_pads()
    parts = engine.n_parts if (_ok and engine is not None) else 0
    on_mask = engine.active_mask() if parts else 0
    if not on_mask:
        eq_reset()                       # nothing playing: bars rest at once
    else:
        _eq_decay(now)
    for i in range(n):
        if i >= 8:
            r, g, b = eq_color(i)
        elif i >= parts:
            r, g, b = IDLE_RGB if parts else (30, 0, 0)  # red glow = songs missing
        else:
            is_on = bool(on_mask & (1 << i))
            fl = time.ticks_diff(flash_until[i], now) > 0
            r, g, b = pad_color(i, is_on, fl)
        keypad.illuminate(i, r, g, b)
    keypad.update()


def draw_screen(oled, engine=None):
    """Static OLED page. Drawn only while silent (entry / song change)."""
    oled.text("Band Builder", 0, 0, 1)
    if not _ok:
        oled.text(song_label()[:10], 0, 12, 1)
        oled.text("song file missing", 0, 24, 1)
        oled.text("upload /songs", 0, 36, 1)
        return
    oled.text("%s %d/%d" % (song_label(), _idx + 1, len(SONGS)), 0, 11, 1)
    oled.text(" ".join(PART_NAMES[:4]), 0, 23, 1)
    oled.text(" ".join(PART_NAMES[4:]), 0, 33, 1)
    oled.text("*/# = song", 0, 45, 1)
