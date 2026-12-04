# Kid MIDI toy — Easy Looper: safe chord packs (impossible to play wrong)
"""Bar-quantized software drums + sustained/retrigged chords.

Drum grooves are baked in at 100 BPM / 1 bar so they always lock to chords.
No SD patterns required for Easy Looper (SD MidiBed is stopped on enter).
"""

import time
import toy_log

_last_error_ms = None


def _audio_error(where, error):
    global _last_error_ms
    now = time.ticks_ms()
    if _last_error_ms is None or time.ticks_diff(now, _last_error_ms) >= 2000:
        _last_error_ms = now
        toy_log.event("audio", "loop_midi_error", where, type(error).__name__, error)


from midi_keypad_demo import hsv_to_rgb
from toy_const import (
    NUM_CHORD_PADS, LOOP_DRUM_PADS, BEATS,
    CHANNEL, VELOCITY, INSTRUMENT, DRUM_CH,
)

# --- Musical constants ---
BPM = 100
BAR_MS = (60000 * BEATS) // BPM  # 2400 ms @ 100 BPM, 4/4
NOTE_MS = BAR_MS
STEPS = 16  # 16th notes per bar → 150 ms @ 100 BPM
STEP_MS = BAR_MS // STEPS

# Chord packs: (name, hue, 8 chord names, 8 voicings)
# Same layout every pack: I / V / vi / IV / ii / iii / Isus2 / V7-soft
# — every combo stays kid-safe within that key.
LOOP_PACKS = (
    (
        "C Maj",
        40,
        ("C", "G", "Am", "F", "Dm", "Em", "Csus2", "G7"),
        (
            (48, 55, 60, 64),  # C
            (43, 50, 55, 59),  # G
            (45, 52, 57, 60),  # Am
            (41, 48, 53, 57),  # F
            (50, 57, 62, 65),  # Dm
            (52, 59, 64, 67),  # Em
            (48, 55, 60, 62),  # Csus2
            (43, 50, 55, 58),  # G7
        ),
    ),
    (
        "A Min",
        200,
        ("Am", "Em", "F", "C", "Dm", "G", "Asus2", "E7"),
        (
            (45, 52, 57, 60),  # Am
            (40, 47, 52, 55),  # Em
            (41, 48, 53, 57),  # F
            (48, 55, 60, 64),  # C
            (50, 57, 62, 65),  # Dm
            (43, 50, 55, 59),  # G
            (45, 52, 57, 59),  # Asus2
            (40, 47, 52, 56),  # E7 soft
        ),
    ),
    (
        "G Maj",
        110,
        ("G", "D", "Em", "C", "Am", "Bm", "Gsus2", "D7"),
        (
            (43, 50, 55, 59),  # G
            (50, 57, 62, 66),  # D
            (40, 47, 52, 55),  # Em
            (48, 55, 60, 64),  # C
            (45, 52, 57, 60),  # Am
            (47, 54, 59, 62),  # Bm
            (43, 50, 55, 57),  # Gsus2
            (50, 57, 62, 65),  # D7 soft (F natural)
        ),
    ),
    (
        "F Maj",
        28,
        ("F", "C", "Dm", "Bb", "Am", "Gm", "Fsus2", "C7"),
        (
            (41, 48, 53, 57),  # F
            (48, 55, 60, 64),  # C
            (50, 57, 62, 65),  # Dm
            (46, 53, 58, 62),  # Bb
            (45, 52, 57, 60),  # Am
            (43, 50, 55, 58),  # Gm
            (41, 48, 53, 55),  # Fsus2
            (48, 55, 60, 63),  # C7 soft
        ),
    ),
    (
        "D Maj",
        55,
        ("D", "A", "Bm", "G", "Em", "F#m", "Dsus2", "A7"),
        (
            (50, 57, 62, 66),  # D
            (45, 52, 57, 61),  # A
            (47, 54, 59, 62),  # Bm
            (43, 50, 55, 59),  # G
            (40, 47, 52, 55),  # Em
            (42, 49, 54, 57),  # F#m
            (50, 57, 62, 64),  # Dsus2
            (45, 52, 57, 60),  # A7 soft
        ),
    ),
    (
        "E Min",
        265,
        ("Em", "Bm", "C", "G", "Am", "D", "Esus2", "B7"),
        (
            (40, 47, 52, 55),  # Em
            (47, 54, 59, 62),  # Bm
            (48, 55, 60, 64),  # C
            (43, 50, 55, 59),  # G
            (45, 52, 57, 60),  # Am
            (50, 57, 62, 66),  # D
            (40, 47, 52, 54),  # Esus2
            (47, 54, 59, 63),  # B7 soft
        ),
    ),
)

_pack_i = 0
LOOP_CHORD_NAMES = list(LOOP_PACKS[0][2])
LOOP_CHORDS = [list(c) for c in LOOP_PACKS[0][3]]

# GM drum notes
_K = 36   # kick
_S = 38   # snare
_C = 39   # clap
_H = 42   # closed hat
_O = 46   # open hat
_T = 45   # low tom
_M = 47   # mid tom
_HI = 50  # high tom

# Each groove: tuple of (step_0..15, note, velocity) — one bar, loops forever
# All share the same 16th grid @ 100 BPM so every chord+drum combo locks.
def _g(*hits):
    return hits


LOOP_GROOVES = (
    # 0 Heart — kick 1+3, soft hats
    _g(
        (0, _K, 110), (2, _H, 55), (4, _H, 70), (6, _H, 55),
        (8, _K, 100), (10, _H, 55), (12, _H, 70), (14, _H, 55),
    ),
    # 1 March — soft kick every beat, light snare 2+4
    _g(
        (0, _K, 95), (4, _S, 70), (4, _H, 50),
        (8, _K, 90), (12, _S, 75), (12, _H, 50),
        (2, _H, 40), (6, _H, 40), (10, _H, 40), (14, _H, 40),
    ),
    # 2 Train — kick 1+3, snare 2+4, hats 8ths
    _g(
        (0, _K, 115), (2, _H, 60), (4, _S, 100), (6, _H, 60),
        (8, _K, 110), (10, _H, 60), (12, _S, 100), (14, _H, 60),
    ),
    # 3 Clap pop — kick 1+3, clap 2+4
    _g(
        (0, _K, 110), (2, _H, 45), (4, _C, 105), (6, _H, 45),
        (8, _K, 105), (10, _H, 45), (12, _C, 105), (14, _H, 45),
    ),
    # 4 Soft shuffle — kick 1+3, snare 2+4, swung-ish late hats
    _g(
        (0, _K, 100), (3, _H, 55), (4, _S, 85), (7, _H, 50),
        (8, _K, 95), (11, _H, 55), (12, _S, 85), (15, _H, 50),
    ),
    # 5 Tom story — kick on 1, toms mid-bar, snare 2+4
    _g(
        (0, _K, 110), (4, _S, 80), (6, _T, 75),
        (8, _M, 80), (10, _HI, 70), (12, _S, 85), (14, _H, 50),
    ),
    # 6 Dance kids — four-on-floor + snare 2+4
    _g(
        (0, _K, 115), (2, _H, 65), (4, _K, 100), (4, _S, 95), (6, _H, 65),
        (8, _K, 110), (10, _H, 65), (12, _K, 100), (12, _S, 95), (14, _H, 65),
    ),
    # 7 Fill sparkle — train + tom fill on last beats
    _g(
        (0, _K, 115), (2, _H, 55), (4, _S, 95), (6, _H, 55),
        (8, _K, 105), (10, _H, 55),
        (12, _T, 90), (13, _M, 85), (14, _HI, 90), (15, _S, 100),
    ),
)

LOOP_DRUM_NAMES = (
    "Heart", "March", "Train", "Clap", "Shuffle", "Toms", "Dance", "Fill",
)

# Back-compat
LOOP_PIANO_CHORDS = LOOP_CHORDS
LOOP_PIANO_NOTES = LOOP_CHORDS
LOOP_DRUM_PATHS = [None] * 8  # software drums — no SD paths
LOOP_JAM_KITS = LOOP_PACKS  # alias for UI that counted kits

PAD_COLORS = [hsv_to_rgb(i * 22.5, 1.0, 1.0) for i in range(NUM_CHORD_PADS)]

# --- Runtime state ---
_active_chord = 0
_active_drum = 0
_pending_chord = None
_pending_drum = None
_q_step = -1   # last 16th step seen by tick (queued chord quantize)
_q_beat = -1   # last beat seen by tick (queued groove quantize)
_bar_start = 0
_chord_on = []
_running = False
_drums_on = False  # False until kid presses a drum pad
_chords_on = False  # False until kid presses a chord pad
_last_step = -1
_hit_pads = []  # drum pad flashes this tick


def _recolor_pads(hue=40):
    """Two clear families: top = drums (one hue), bottom = chords (offset hue)."""
    drum_h = float(hue % 360)
    chord_h = (drum_h + 150.0) % 360.0  # opposite family, still pack-tinted
    cols = []
    for i in range(NUM_CHORD_PADS):
        if i < LOOP_DRUM_PADS:
            # Same drum hue; tiny value steps so pads stay readable
            v = 0.58 + (i % 4) * 0.10
            cols.append(hsv_to_rgb(drum_h, 0.92, min(1.0, v)))
        else:
            j = i - LOOP_DRUM_PADS
            v = 0.58 + (j % 4) * 0.10
            cols.append(hsv_to_rgb(chord_h, 0.95, min(1.0, v)))
    PAD_COLORS[:] = cols


def jam_kit_name(idx=None):
    if idx is None:
        idx = _pack_i
    return LOOP_PACKS[idx % len(LOOP_PACKS)][0]


def jam_kit_index():
    return _pack_i


def jam_pattern_path():
    return None


def apply_jam_kit(idx=0, player=None):
    """Switch chord pack. Keeps same pad index sounding if chords already on."""
    global _pack_i
    n = len(LOOP_PACKS)
    _pack_i = int(idx) % n
    name, hue, names, chords = LOOP_PACKS[_pack_i]
    LOOP_CHORD_NAMES[:] = list(names)
    LOOP_CHORDS[:] = [list(c) for c in chords]
    _recolor_pads(hue)
    if player is not None and _chords_on:
        _start_chord(player, _active_chord)
    return name


def cycle_jam_kit(delta, player=None):
    return apply_jam_kit(_pack_i + delta, player=player)


def chord_name(idx=None):
    if idx is None:
        idx = _active_chord
    if 0 <= idx < len(LOOP_CHORD_NAMES):
        return LOOP_CHORD_NAMES[idx]
    return "?"


def drum_name(idx=None):
    if idx is None:
        idx = _active_drum
    if 0 <= idx < len(LOOP_DRUM_NAMES):
        return LOOP_DRUM_NAMES[idx]
    return "?"


def active_chord_pad():
    if not _chords_on:
        return -1
    return LOOP_DRUM_PADS + _active_chord


def active_drum_pad():
    if not _drums_on:
        return -1
    return _active_drum


def drums_on():
    return _drums_on


def chords_on():
    return _chords_on


def pending_chord_pad():
    if _pending_chord is None:
        return -1
    return LOOP_DRUM_PADS + _pending_chord


def pending_drum_pad():
    return -1 if _pending_drum is None else _pending_drum


def led_masks(now_ms=0):
    recorded = 0
    if _chords_on:
        recorded |= 1 << (LOOP_DRUM_PADS + _active_chord)
    if _drums_on:
        recorded |= 1 << _active_drum
    invite = 0
    if ((now_ms // 250) & 1) == 0:
        if _chords_on:
            if _pending_chord is not None and _pending_chord != _active_chord:
                invite |= 1 << (LOOP_DRUM_PADS + _pending_chord)
        else:
            for j in range(8):
                invite |= 1 << (LOOP_DRUM_PADS + j)
        if _drums_on:
            if _pending_drum is not None and _pending_drum != _active_drum:
                invite |= 1 << _pending_drum
        else:
            for i in range(LOOP_DRUM_PADS):
                invite |= 1 << i
    return recorded, invite


def priority_chord_from_buttons(buttons):
    for j in range(8):
        if buttons & (1 << (LOOP_DRUM_PADS + j)):
            return j
    return None


def _stop_chord(player):
    global _chord_on
    for note in _chord_on:
        try:
            player.note_off(note, CHANNEL)
        except Exception as e:
            _audio_error("note_off", e)
    _chord_on = []


def silence_chords(player):
    """Turn sustained chord off (Easy Loop long-press)."""
    global _chords_on, _pending_chord
    _stop_chord(player)
    _chords_on = False
    _pending_chord = None
    toy_log.event("audio", "loop_chord_muted", "hold_450ms")


def _start_chord(player, idx):
    """Start/retrigger chord with no silent gap."""
    global _active_chord, _chord_on, _chords_on
    idx = int(idx) % 8
    notes = LOOP_CHORDS[idx]
    # Release the previous voices before retriggering shared pitches.
    _stop_chord(player)
    for note in notes:
        try:
            player.note_on(note, VELOCITY, CHANNEL)
        except Exception as e:
            _audio_error("chord_on", e)
    _chord_on = list(notes)
    _active_chord = idx
    _chords_on = True


def _start_clock():
    global _bar_start, _last_step, _q_step, _q_beat
    _bar_start = time.ticks_ms()
    _last_step = -1
    _q_step = 0
    _q_beat = 0


def queue_chord(player, idx):
    """Start an idle loop immediately; otherwise change on the next beat."""
    global _pending_chord
    if idx is None:
        return
    idx = int(idx) % 8
    if not _chords_on and not _drums_on:
        _start_clock()
        _start_chord(player, idx)
        _pending_chord = None
        toy_log.event("audio", "loop_chord_start", chord_name(idx))
        return
    _pending_chord = idx if not _chords_on or idx != _active_chord else None


def queue_drum(idx):
    global _pending_drum, _drums_on, _active_drum, _last_step
    if idx is None:
        return
    idx = int(idx) % 8
    if not _drums_on:
        # The first pad establishes the shared musical clock.
        if not _chords_on:
            _start_clock()
            _drums_on = True
            _active_drum = idx
            _pending_drum = None
            return
        _drums_on = True
        _active_drum = idx
        _pending_drum = None
        elapsed = time.ticks_diff(time.ticks_ms(), _bar_start)
        if elapsed < 0:
            elapsed = 0
        step = (elapsed * STEPS) // BAR_MS
        if step >= STEPS:
            step = STEPS - 1
        _last_step = step
        print("loop drum start", drum_name(idx))
        return
    if idx != _active_drum:
        _pending_drum = idx
    else:
        _pending_drum = None


def _play_step(player, step):
    """Fire all drum hits for this 16th-note step."""
    global _hit_pads
    if not _drums_on:
        return
    groove = LOOP_GROOVES[_active_drum % len(LOOP_GROOVES)]
    for s, note, vel in groove:
        if s == step:
            try:
                player.note_on(note, vel, DRUM_CH)
            except Exception as e:
                _audio_error("drum_on", e)
            _hit_pads.append(_active_drum)


def poll_drums(player, now):
    """Advance software drum grid; call every frame while LOOP runs."""
    global _last_step, _hit_pads
    _hit_pads = []
    if not _running or not _drums_on:
        return _hit_pads
    elapsed = time.ticks_diff(now, _bar_start)
    if elapsed < 0:
        elapsed = 0
    step = (elapsed * STEPS) // BAR_MS
    if step >= STEPS:
        step = STEPS - 1
    if _last_step < step:
        _last_step = step
        _play_step(player, step)
    return _hit_pads


def enter_loop(player, bed, sd_ok=False, start_bed_fn=None):
    """Silent start — chords and drums wait for a pad press."""
    global _active_chord, _active_drum, _pending_chord, _pending_drum
    global _bar_start, _running, _last_step, _drums_on, _chords_on
    apply_jam_kit(_pack_i)
    _pending_chord = None
    _pending_drum = None
    _active_chord = 0
    _active_drum = 0
    _drums_on = False
    _chords_on = False
    _last_step = -1
    _running = True
    if bed is not None:
        try:
            bed.stop()
        except Exception:
            pass
    try:
        player.program_change(INSTRUMENT, CHANNEL)
    except Exception:
        pass
    try:
        player.midi_bytes(0xB0 | DRUM_CH, 123, 0)
    except Exception:
        pass
    _stop_chord(player)
    _start_clock()
    toy_log.event("audio", "loop_enter", "waiting_for_pad")
    return True


def exit_loop(player, bed):
    global _running, _pending_chord, _pending_drum, _last_step, _drums_on, _chords_on
    _running = False
    _drums_on = False
    _chords_on = False
    _pending_chord = None
    _pending_drum = None
    _last_step = -1
    _stop_chord(player)
    try:
        player.midi_bytes(0xB0 | DRUM_CH, 123, 0)
    except Exception:
        pass
    if bed is not None:
        try:
            bed.stop()
        except Exception:
            pass


def on_pad_press(player, pad):
    if not _running:
        return
    toy_log.event("audio", "loop_pad", pad, "chords", _chords_on, "drums", _drums_on)
    if pad < LOOP_DRUM_PADS:
        queue_drum(pad)
    elif pad < LOOP_DRUM_PADS + 8:
        queue_chord(player, pad - LOOP_DRUM_PADS)


def tick(player, bed, buttons, now, sd_ok=False, start_bed_fn=None):
    """Bar boundaries: retrigger chord + swap pending; then poll drum grid.

    Returns True if a bar boundary was crossed.
    """
    global _bar_start, _active_drum, _pending_chord, _pending_drum, _last_step
    global _q_step, _q_beat
    if not _running:
        return False
    elapsed = max(0, time.ticks_diff(now, _bar_start))
    bars = elapsed // BAR_MS
    crossed = bars > 0
    if crossed:
        # Skip missed bars rather than replaying their chord attacks in a burst.
        _bar_start = time.ticks_add(_bar_start, bars * BAR_MS)
        _last_step = -1
    elapsed %= BAR_MS
    step = min(STEPS - 1, elapsed // STEP_MS)
    beat = min(BEATS - 1, (elapsed * BEATS) // BAR_MS)
    if crossed or beat != _q_beat:
        # Pad press edges are the only source of selections. Held pads must
        # not restore an older chord after a new pad was pressed.
        if _pending_chord is not None:
            nxt = _pending_chord
            _pending_chord = None
            _start_chord(player, nxt)
            print("loop chord", chord_name(nxt))
        elif crossed and _chords_on:
            _start_chord(player, _active_chord)
        if _pending_drum is not None and _drums_on:
            _active_drum = _pending_drum
            _pending_drum = None
            print("loop drum", drum_name(_active_drum))
    _q_step = step
    _q_beat = beat

    poll_drums(player, now)
    return crossed


def consume_hit_pads():
    """Drum pad indices that hit this frame (for LED flash)."""
    global _hit_pads
    hits = _hit_pads
    _hit_pads = []
    return hits


def beat_index(now=None):
    if now is None:
        now = time.ticks_ms()
    if not _running:
        return 0
    elapsed = time.ticks_diff(now, _bar_start)
    if elapsed < 0:
        elapsed = 0
    return min(BEATS - 1, (elapsed * BEATS) // BAR_MS)


def is_running():
    return _running


_recolor_pads(LOOP_PACKS[0][1])
