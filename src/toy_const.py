# Kid MIDI toy — shared constants (modes, pads, drums, timing)
"""Modes and kit constants. No hardware imports."""

MODE_PLAY = 0
MODE_DRUMS = 1
MODE_LOOP = 2       # Easy Looper — bar-quantized chord packs
MODE_MANUAL = 3     # Manual Looper — record piano into a bar + drum bed
MODE_SONG = 4
MODE_SIMON = 5

MODE_BAND = 6       # Band Builder (experimental) — progressive 8-part arrangement
MODE_MAKER = 7      # Four-step melody + kick/snare grid

try:
    from config import BAND_BUILDER, BAND_REPLACES_EASY_LOOP
except ImportError:
    BAND_BUILDER = False
    BAND_REPLACES_EASY_LOOP = False

if BAND_BUILDER and BAND_REPLACES_EASY_LOOP:
    MODE_CYCLE = (MODE_PLAY, MODE_DRUMS, MODE_BAND, MODE_SONG, MODE_MAKER, MODE_SIMON)
elif BAND_BUILDER:
    MODE_CYCLE = (MODE_PLAY, MODE_DRUMS, MODE_LOOP, MODE_BAND, MODE_SONG, MODE_MAKER, MODE_SIMON)
else:
    MODE_CYCLE = (MODE_PLAY, MODE_DRUMS, MODE_LOOP, MODE_SONG, MODE_MAKER, MODE_SIMON)
# Indexed by mode id (0..7). Manual kept at slot 3 though not in MODE_CYCLE.
MODE_NAMES = ("Piano", "Drums", "Easy Loop", "Manual", "Songs", "Simon", "Band Builder", "Song Maker")

USE_MODE_PADS = False
PAD_SONG = 11
PAD_PLAY = 12
PAD_DRUMS = 13
PAD_LOOP = 14
PAD_METRO = 15
METRO_NOTE = 76
METRO_CH = 9
METRO_CLICKS = 3

MODE_COLOR = {
    MODE_PLAY: (0, 40, 180),
    MODE_DRUMS: (180, 140, 0),
    MODE_LOOP: (0, 140, 40),
    MODE_MANUAL: (0, 90, 120),
    MODE_SONG: (140, 0, 180),
    MODE_SIMON: (200, 60, 220),
    MODE_BAND: (255, 120, 0),
    MODE_MAKER: (0, 180, 220),
}

NOTES = [60, 62, 64, 65, 67, 69, 71, 72]
VELOCITY = 110
CHANNEL = 0
INSTRUMENT = 0

DRUM_CH = 9
DRUM_HITS = [
    36, 38, 42, 46,
    41, 45, 48, 49,
    51, 37, 39, 54,
    56, 63, 69, 70,
]
# Percussion sets for Drums mode (OLED # = next, * = previous). All notes are
# standard GM percussion (35-81). DRUM_HITS is edited IN PLACE by
# cycle_drum_set, so every module that imported it sees the active set.
DRUM_SETS = (
    ("Standard Kit", (
        36, 38, 42, 46,
        41, 45, 48, 49,
        51, 37, 39, 54,
        56, 63, 69, 70,
    )),
    ("Latin Perc", (            # bongos, congas, timbales, agogo, shakers
        60, 61, 62, 63,
        64, 65, 66, 67,
        68, 69, 70, 73,
        74, 75, 76, 77,
    )),
    ("Toms+Cymbals", (          # toms low->high, crashes, rides, hats
        41, 43, 45, 47,
        48, 50, 49, 57,
        51, 59, 53, 55,
        52, 42, 44, 46,
    )),
    ("World & Fun", (           # claps, blocks, triangle, whistles, cuica
        39, 37, 75, 76,
        77, 56, 54, 81,
        80, 71, 72, 78,
        79, 58, 69, 70,
    )),
)
_drum_set_i = 0


def drum_set_name():
    return DRUM_SETS[_drum_set_i][0]


def drum_set_index():
    return _drum_set_i


def apply_drum_set(i):
    """Make set i the active pad->note map (in place)."""
    global _drum_set_i
    _drum_set_i = int(i) % len(DRUM_SETS)
    DRUM_HITS[:] = list(DRUM_SETS[_drum_set_i][1])
    return DRUM_SETS[_drum_set_i][0]


def cycle_drum_set(delta=1):
    return apply_drum_set(_drum_set_i + delta)


NUM_DRUM_PADS = 16
LOOP_DRUM_PADS = 8
LOOP_PIANO_NOTES = [60, 62, 64, 65, 67, 69, 71, 72]
_DRUM_NOTE_PAD = {
    35: 0, 36: 0,
    37: 9, 38: 1, 40: 1,
    42: 2, 44: 2,
    46: 3,
    41: 4, 43: 4,
    45: 5, 47: 5,
    48: 6, 50: 6,
    49: 7, 51: 8, 52: 7, 55: 7, 57: 7, 59: 7,
    39: 10, 54: 11, 56: 12, 63: 13, 69: 14, 70: 15,
}

BEAT_FLASH_MS = 100
SONG_FLASH_MS = 70

_PATTERN_BASE = (
    "/sd/drums/patterns/basic_rock/basic_rock.mid",
    "/sd/drums/patterns/four_on_floor/four_on_floor.mid",
    "/sd/drums/patterns/hiphop_boombap/hiphop_boombap.mid",
    "/sd/drums/patterns/funk_groove/funk_groove.mid",
    "/sd/drums/patterns/trap_basic/trap_basic.mid",
    "/sd/drums/patterns/reggae_onedrop/reggae_onedrop.mid",
    "/sd/drums/patterns/jazz_swing/jazz_swing.mid",
    "/sd/drums/patterns/fill_tom_roll/fill_tom_roll.mid",
)
PATTERN_PATHS = list(_PATTERN_BASE) + list(_PATTERN_BASE)

HOLD_MS = 450
STAR_RESTART_MS = 2500  # long-press OLED * → reboot (fixes stuck audio)
BPM = 100
BEATS = 4
NOTE_MS = 160
BAR_MS = (60000 * BEATS) // BPM
MAX_EVENTS = 48

MODE_SPLASH_MS = 300
NUM_CHORD_PADS = 16
CHORD_MS = 420


def drum_note_to_pad(note):
    """Map a GM drum note to pad index (or -1)."""
    if _drum_set_i:
        # Non-standard set: flash the pad that really plays this note, if any.
        try:
            return DRUM_HITS.index(note)
        except ValueError:
            pass
    if note in _DRUM_NOTE_PAD:
        return _DRUM_NOTE_PAD[note]
    try:
        return DRUM_HITS.index(note)
    except ValueError:
        if 35 <= note <= 59:
            return (note - 35) % 8
        return -1
