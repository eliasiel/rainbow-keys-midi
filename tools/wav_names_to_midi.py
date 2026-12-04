"""Generate .mid files from the note names encoded in the assets WAV filenames.

WAV audio cannot be reverse-engineered into MIDI, but this sample library names
every file by its musical content (e.g. note_01_As4.wav, 04_Ds5.wav, kick.wav,
chord folders like as_aug). This script parses those names and writes a matching
.mid next to each .wav.

  - single note files  (note_01_As4, 01_A4)      -> one note
  - chord aggregate     (As_aug.wav)              -> chord tones stacked
  - scale aggregate     (full_scale.wav)          -> sibling notes in sequence
  - drum single hits    (kick, snare, ...)        -> GM percussion (channel 10)
  - drum patterns       (basic_rock.wav, ...)     -> skipped (no note data)

Usage:  python tools/wav_names_to_midi.py [assets_dir]
"""

import os
import re
import struct
import sys

TICKS_PER_BEAT = 480
DEFAULT_TEMPO = 500000  # microseconds per quarter note (120 BPM)
PIANO_PROGRAM = 0
VELOCITY = 100

PITCH_CLASS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# General MIDI percussion (channel 10 / index 9)
DRUM_MAP = {
    "kick": 36,
    "snare": 38,
    "rimshot": 37,
    "clap": 39,
    "hihat_closed": 42,
    "hihat_open": 46,
    "crash": 49,
    "ride": 51,
    "cowbell": 56,
    "tom": 45,
    "tom_low": 41,
    "tom_mid": 47,
    "tom_high": 50,
}

NOTE_RE = re.compile(r"([A-Ga-g])(s?)(\d)$")
# Ordering prefix like "01_" or "note_01_"
ORDER_RE = re.compile(r"(?:note_)?(\d+)_")


def note_to_midi(stem):
    """Return the MIDI note number encoded at the end of a filename stem."""
    m = NOTE_RE.search(stem)
    if not m:
        return None
    letter, sharp, octave = m.group(1).upper(), m.group(2), int(m.group(3))
    value = (octave + 1) * 12 + PITCH_CLASS[letter] + (1 if sharp else 0)
    if 0 <= value <= 127:
        return value
    return None


def _vlq(value):
    """Encode an integer as a MIDI variable-length quantity."""
    buf = bytearray([value & 0x7F])
    value >>= 7
    while value:
        buf.insert(0, (value & 0x7F) | 0x80)
        value >>= 7
    return bytes(buf)


def build_midi(timed_events, program=None, channel=0):
    """timed_events: list of (abs_tick, status, note, velocity), status 'on'/'off'.

    Returns bytes for a complete Standard MIDI File (format 0).
    """
    track = bytearray()
    # Tempo meta event at tick 0.
    track += _vlq(0) + b"\xff\x51\x03" + struct.pack(">I", DEFAULT_TEMPO)[1:]
    if program is not None:
        track += _vlq(0) + bytes([0xC0 | (channel & 0x0F), program & 0x7F])

    ordered = sorted(timed_events, key=lambda e: (e[0], 0 if e[1] == "off" else 1))
    last_tick = 0
    for abs_tick, status, note, vel in ordered:
        delta = abs_tick - last_tick
        last_tick = abs_tick
        cmd = 0x90 if status == "on" else 0x80
        track += _vlq(delta) + bytes([cmd | (channel & 0x0F), note & 0x7F, vel & 0x7F])

    track += _vlq(0) + b"\xff\x2f\x00"  # End of track

    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, TICKS_PER_BEAT)
    return header + b"MTrk" + struct.pack(">I", len(track)) + bytes(track)


def note_events(note, start=0, length=TICKS_PER_BEAT, channel=0):
    return [
        (start, "on", note, VELOCITY),
        (start + length, "off", note, 0),
    ]


def write_midi(path, data):
    with open(path, "wb") as f:
        f.write(data)


def collect_note_files(files):
    """Return [(order, midi_note, stem)] for files whose name encodes a note."""
    result = []
    for name in files:
        stem = os.path.splitext(name)[0]
        midi = note_to_midi(stem)
        if midi is None:
            continue
        om = ORDER_RE.match(stem)
        order = int(om.group(1)) if om else 0
        result.append((order, midi, stem))
    result.sort(key=lambda x: x[0])
    return result


def process_dir(dirpath, files, stats):
    wavs = [f for f in files if f.lower().endswith(".wav")]
    if not wavs:
        return

    note_files = collect_note_files(wavs)
    note_stems = {stem for _, _, stem in note_files}

    parent = os.path.basename(os.path.dirname(dirpath))
    is_drums_hits = parent == "single_hits" or os.path.basename(dirpath) == "single_hits"
    is_drums_pattern = "patterns" in dirpath.replace("\\", "/").split("/")

    # 1) Single-note MIDI for each note-named file.
    for _, midi, stem in note_files:
        out = os.path.join(dirpath, stem + ".mid")
        write_midi(out, build_midi(note_events(midi), program=PIANO_PROGRAM))
        stats["notes"] += 1

    for name in wavs:
        stem = os.path.splitext(name)[0]
        if stem in note_stems:
            continue

        out = os.path.join(dirpath, stem + ".mid")

        # 2) Drum single hits -> GM percussion on channel 10.
        if is_drums_hits:
            drum = DRUM_MAP.get(stem.lower())
            if drum is not None:
                write_midi(
                    out,
                    build_midi(
                        note_events(drum, length=TICKS_PER_BEAT // 4, channel=9),
                        channel=9,
                    ),
                )
                stats["drums"] += 1
            else:
                stats["skipped"].append(os.path.join(dirpath, name))
            continue

        # 3) Drum patterns -> no note data in the name, skip.
        if is_drums_pattern:
            stats["skipped"].append(os.path.join(dirpath, name))
            continue

        # 4) Scale aggregate (full_scale) -> sibling notes in ascending sequence.
        if stem.lower() == "full_scale" and note_files:
            events = []
            t = 0
            for _, midi, _ in note_files:
                events += note_events(midi, start=t)
                t += TICKS_PER_BEAT
            write_midi(out, build_midi(events, program=PIANO_PROGRAM))
            stats["scales"] += 1
            continue

        # 5) Chord aggregate -> stack the sibling note tones simultaneously.
        if note_files:
            events = []
            for _, midi, _ in note_files:
                events += note_events(midi, start=0, length=TICKS_PER_BEAT * 2)
            write_midi(out, build_midi(events, program=PIANO_PROGRAM))
            stats["chords"] += 1
        else:
            stats["skipped"].append(os.path.join(dirpath, name))


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "assets"
    if not os.path.isdir(root):
        print("Not a directory:", root)
        return 1

    stats = {"notes": 0, "chords": 0, "scales": 0, "drums": 0, "skipped": []}
    for dirpath, _dirs, files in os.walk(root):
        process_dir(dirpath, files, stats)

    total = stats["notes"] + stats["chords"] + stats["scales"] + stats["drums"]
    print("MIDI files written: %d" % total)
    print("  single notes : %d" % stats["notes"])
    print("  chords       : %d" % stats["chords"])
    print("  scales       : %d" % stats["scales"])
    print("  drum hits    : %d" % stats["drums"])
    print("  skipped      : %d" % len(stats["skipped"]))
    for s in stats["skipped"][:40]:
        print("    skip:", s)
    if len(stats["skipped"]) > 40:
        print("    ... and %d more" % (len(stats["skipped"]) - 40))
    return 0


if __name__ == "__main__":
    sys.exit(main())
