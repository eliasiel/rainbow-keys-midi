# Kid MIDI toy — PLAY chord packs + pad colors
from midi_keypad_demo import hsv_to_rgb
from toy_audio import dbg
from toy_const import NUM_CHORD_PADS, CHORD_MS  # noqa: F401 — re-export callers may use

CHORD_SD_ROOT = "/sd/chords"
CHORD_PAD_FILES = (
    ("c_major", "C_major"),
    ("g_major", "G_major"),
    ("f_major", "F_major"),
    ("a_minor", "A_minor"),
    ("d_minor", "D_minor"),
    ("e_minor", "E_minor"),
    ("c_major7", "C_major7"),
    ("g_dom7", "G_dom7"),
    ("f_major7", "F_major7"),
    ("a_minor7", "A_minor7"),
    ("d_minor7", "D_minor7"),
    ("e_minor7", "E_minor7"),
    ("c_sus4", "C_sus4"),
    ("f_sus2", "F_sus2"),
    ("g_sus4", "G_sus4"),
    ("c_sus2", "C_sus2"),
)

# Piano is single notes in one scale (16 pads ≈ two octaves). * / # cycles key.
_MAJ = (0, 2, 4, 5, 7, 9, 11)
_MIN = (0, 2, 3, 5, 7, 8, 10)
_BLUES = (0, 3, 5, 6, 7, 10)


def _scale(root, steps, n=16):
    return tuple(
        (root + steps[i % len(steps)] + 12 * (i // len(steps)),)
        for i in range(n)
    )


# (name, hue degrees, 16 one-note tuples)
CHORD_SETS = (
    ("C Maj", 0, _scale(60, _MAJ)),
    ("A Minor", 200, _scale(57, _MIN)),
    ("G Maj", 28, _scale(55, _MAJ)),
    ("Blues", 265, _scale(60, _BLUES)),
    ("C High", 110, _scale(72, _MAJ)),
    ("D Maj", 330, _scale(62, _MAJ)),
)
CHORDS_DEFAULT = CHORD_SETS[0][2]
CHORDS = [list(c) for c in CHORDS_DEFAULT]
_chords_from_sd = False
_chords_load_tried = False
_chord_set_i = 0
_chord_bg_i = 0  # next pad index for idle SD load
_chord_bg_ok = 0

# Mutate in place so other modules sharing this list stay in sync
PAD_COLORS = [
    hsv_to_rgb(i * 22.5, 1.0, 1.0) for i in range(NUM_CHORD_PADS)
]


def _notes_from_mid_bytes(data):
    notes = []
    i = 0
    n = len(data)
    while i < n - 2:
        b = data[i]
        if (b & 0xF0) == 0x90 and data[i + 2] > 0:
            note = data[i + 1]
            if note not in notes:
                notes.append(note)
            i += 3
        else:
            i += 1
    return notes


def _find_chord_mid(folder, stem):
    import os
    base = CHORD_SD_ROOT + "/" + folder
    preferred = base + "/" + stem + ".mid"
    try:
        os.stat(preferred)
        return preferred
    except OSError:
        pass
    try:
        names = os.listdir(base)
    except OSError:
        return None
    best = None
    for name in names:
        low = name.lower()
        if not low.endswith(".mid") or low.startswith("note_"):
            continue
        full = base + "/" + name
        if stem.lower() in low:
            return full
        if best is None:
            best = full
    return best


def _load_one_chord(i):
    """Load chord pad i from SD into CHORDS[i]. Returns True if SD notes used."""
    folder, stem = CHORD_PAD_FILES[i]
    path = _find_chord_mid(folder, stem)
    if not path:
        return False
    try:
        with open(path, "rb") as f:
            notes = _notes_from_mid_bytes(f.read())
    except OSError as e:
        dbg("chord read fail", path, e)
        return False
    if notes:
        CHORDS[i] = notes
        return True
    return False


def load_play_chords(force=False, on_progress=None):
    """Blocking full load for boot / pack reset. Prefer this over idle step.

    on_progress(frac) optional — frac 0.0..1.0 for boot UI.
    """
    global _chords_from_sd, _chords_load_tried, _chord_bg_i, _chord_bg_ok
    if _chords_from_sd and not force:
        if on_progress:
            on_progress(1.0)
        return NUM_CHORD_PADS, True
    if _chords_load_tried and not force:
        if on_progress:
            on_progress(1.0)
        return 0, False
    _chords_load_tried = True
    ok = 0
    n = NUM_CHORD_PADS
    if on_progress:
        on_progress(0.0)
    for i in range(n):
        if _load_one_chord(i):
            ok += 1
        else:
            CHORDS[i] = list(CHORDS_DEFAULT[i])
        if on_progress:
            on_progress((i + 1) / n)
    _chords_from_sd = ok > 0
    _chord_bg_i = NUM_CHORD_PADS
    _chord_bg_ok = ok
    dbg("play chords from SD", ok, "/", NUM_CHORD_PADS)
    return ok, _chords_from_sd


def load_play_chords_step():
    """Idle helper: load at most one SD chord. Returns True if more remain.

    Piano stays playable the whole time (baked-in chords until each pad upgrades).
    """
    global _chords_from_sd, _chords_load_tried, _chord_bg_i, _chord_bg_ok
    if _chord_set_i != 0:
        return False
    if _chord_bg_i >= NUM_CHORD_PADS:
        return False
    i = _chord_bg_i
    _chord_bg_i += 1
    if _load_one_chord(i):
        _chord_bg_ok += 1
    if _chord_bg_i >= NUM_CHORD_PADS:
        _chords_load_tried = True
        _chords_from_sd = _chord_bg_ok > 0
        dbg("play chords from SD", _chord_bg_ok, "/", NUM_CHORD_PADS)
        return False
    return True


def reset_chord_bg_load():
    """Restart idle SD load for pack 0 (after cycling back)."""
    global _chords_from_sd, _chords_load_tried, _chord_bg_i, _chord_bg_ok
    _chords_from_sd = False
    _chords_load_tried = False
    _chord_bg_i = 0
    _chord_bg_ok = 0


def chord_set_name(idx=None):
    if idx is None:
        idx = _chord_set_i
    return CHORD_SETS[idx % len(CHORD_SETS)][0]


def apply_chord_set(idx, keep_sd=False):
    """Switch PLAY pack: notes + full-board colors. Returns set name."""
    global _chord_set_i, _chords_from_sd
    nsets = len(CHORD_SETS)
    _chord_set_i = idx % nsets
    name, hue, chords = CHORD_SETS[_chord_set_i]
    step = 18.0 + (_chord_set_i * 3.5)
    new_cols = [
        hsv_to_rgb((hue + i * step) % 360.0, 1.0, 1.0)
        for i in range(NUM_CHORD_PADS)
    ]
    PAD_COLORS[:] = new_cols
    if keep_sd and _chord_set_i == 0 and _chords_from_sd:
        return name
    for i in range(NUM_CHORD_PADS):
        CHORDS[i] = list(chords[i])
    if _chord_set_i != 0:
        _chords_from_sd = False
    return name


def cycle_play_chord_set(delta, sd_ok=False, player=None):
    """Next/prev chord pack (baked-in note tuples only)."""
    return apply_chord_set(_chord_set_i + delta)


# Init pack 0 palette
apply_chord_set(0, keep_sd=False)
