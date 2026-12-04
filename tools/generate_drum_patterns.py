"""Generate GM drum-pattern .mid files for assets/drums/patterns/*.

Each pattern is one 4/4 bar on MIDI channel 10 (percussion).
Files are written next to the matching .wav (e.g. basic_rock/basic_rock.mid).

Usage:  python tools/generate_drum_patterns.py [assets_dir]
"""

import os
import struct
import sys

TICKS = 480  # per quarter
TEMPO = 500000  # 120 BPM
CH = 9  # GM channel 10
S16 = TICKS // 4  # sixteenth
S8 = TICKS // 2  # eighth
Q = TICKS  # quarter

KICK = 36
SNARE = 38
CLAP = 39
HH_C = 42
HH_P = 44  # pedal / foot
HH_O = 46
TOM_L = 41
TOM_M = 47
TOM_H = 50
CRASH = 49
RIDE = 51


def _vlq(value):
    buf = bytearray([value & 0x7F])
    value >>= 7
    while value:
        buf.insert(0, (value & 0x7F) | 0x80)
        value >>= 7
    return bytes(buf)


def hit(events, tick, note, vel=100, length=S16):
    events.append((tick, "on", note, vel))
    events.append((tick + length, "off", note, 0))


def build_midi(events, tempo=TEMPO):
    track = bytearray()
    track += _vlq(0) + b"\xff\x51\x03" + struct.pack(">I", tempo)[1:]
    ordered = sorted(events, key=lambda e: (e[0], 0 if e[1] == "off" else 1))
    last = 0
    for tick, status, note, vel in ordered:
        delta = tick - last
        last = tick
        cmd = 0x90 if status == "on" else 0x80
        track += _vlq(delta) + bytes([cmd | CH, note & 0x7F, vel & 0x7F])
    track += _vlq(0) + b"\xff\x2f\x00"
    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, TICKS)
    return header + b"MTrk" + struct.pack(">I", len(track)) + bytes(track)


def pattern_basic_rock():
    e = []
    for t in range(0, 4 * Q, S8):
        hit(e, t, HH_C, 80 if (t // S8) % 2 == 0 else 55)
    for t in (0, 2 * Q):
        hit(e, t, KICK, 110)
    for t in (Q, 3 * Q):
        hit(e, t, SNARE, 105)
    return e


def pattern_four_on_floor():
    e = []
    for t in range(0, 4 * Q, Q):
        hit(e, t, KICK, 115)
    for t in (Q, 3 * Q):
        hit(e, t, SNARE, 105)
    for t in range(0, 4 * Q, S8):
        hit(e, t, HH_C, 70)
    return e


def pattern_rock_open_hihat():
    e = []
    for t in range(0, 4 * Q, S8):
        note = HH_O if (t // S8) % 2 == 1 else HH_C
        hit(e, t, note, 85 if note == HH_O else 65, length=S8 if note == HH_O else S16)
    for t in (0, 2 * Q):
        hit(e, t, KICK, 110)
    for t in (Q, 3 * Q):
        hit(e, t, SNARE, 105)
    return e


def pattern_halftime():
    e = []
    hit(e, 0, KICK, 115)
    hit(e, 2 * Q, SNARE, 110)
    for t in range(0, 4 * Q, S8):
        hit(e, t, HH_C, 60)
    return e


def pattern_hiphop_boombap():
    e = []
    # Kick on 1 and "and" of 2
    hit(e, 0, KICK, 120)
    hit(e, Q + S8, KICK, 100)
    # Snare on 2 and 4
    hit(e, Q, SNARE, 110)
    hit(e, 3 * Q, SNARE, 110)
    # Closed hats on 8ths, open on last "and"
    for t in range(0, 4 * Q, S8):
        hit(e, t, HH_C, 70)
    hit(e, 3 * Q + S8, HH_O, 90, length=S8)
    return e


def pattern_funk_groove():
    e = []
    # Syncopated kick
    for t, v in ((0, 115), (Q + S8, 95), (2 * Q, 110), (3 * Q + S16 * 3, 90)):
        hit(e, t, KICK, v)
    # Snare 2 + 4 with ghost 16ths
    hit(e, Q, SNARE, 110)
    hit(e, 3 * Q, SNARE, 110)
    hit(e, Q + S16 * 3, SNARE, 40)
    hit(e, 2 * Q + S16 * 3, SNARE, 35)
    # Busy closed hats
    for t in range(0, 4 * Q, S16):
        hit(e, t, HH_C, 75 if (t // S16) % 2 == 0 else 50)
    hit(e, 3 * Q + S8, HH_O, 95, length=S8)
    return e


def pattern_trap_basic():
    e = []
    # Halftime snare/clap on 3
    hit(e, 0, KICK, 120)
    hit(e, Q + S8, KICK, 95)
    hit(e, 2 * Q, SNARE, 105)
    hit(e, 2 * Q, CLAP, 90)
    hit(e, 3 * Q + S8, KICK, 100)
    # Rapid hi-hats
    for t in range(0, 4 * Q, S16):
        hit(e, t, HH_C, 55 if (t // S16) % 4 else 80)
    # Short roll into bar end
    for i, t in enumerate(range(3 * Q + S8, 4 * Q, S16)):
        hit(e, t, HH_C, 60 + i * 10)
    return e


def pattern_reggae_onedrop():
    e = []
    # One-drop: kick+snare together on beat 3
    hit(e, 2 * Q, KICK, 115)
    hit(e, 2 * Q, SNARE, 110)
    # Skank: open/closed hat on offbeats
    for t in (S8, Q + S8, 2 * Q + S8, 3 * Q + S8):
        hit(e, t, HH_O if t == Q + S8 else HH_C, 85, length=S8)
    # Soft rim/ghost feel on 1
    hit(e, 0, HH_P, 50)
    return e


def pattern_jazz_swing():
    e = []
    # Ride: swing (quarter + swung "and")
    swing = int(S8 * 1.5)  # longer first eighth of the pair
    short = S8 // 2
    t = 0
    while t < 4 * Q:
        hit(e, t, RIDE, 85, length=swing)
        t2 = t + swing
        if t2 < 4 * Q:
            hit(e, t2, RIDE, 60, length=short)
        t += Q
    # Light kick on 1 and 3
    hit(e, 0, KICK, 70)
    hit(e, 2 * Q, KICK, 55)
    # Cross-stick-ish snare on 2 and 4 (rim)
    hit(e, Q, 37, 75)  # side stick
    hit(e, 3 * Q, 37, 75)
    # Hi-hat foot on 2 and 4
    hit(e, Q, HH_P, 60)
    hit(e, 3 * Q, HH_P, 60)
    return e


def pattern_metal_double_kick():
    e = []
    # Double-kick 8ths
    for t in range(0, 4 * Q, S8):
        hit(e, t, KICK, 115 if t % Q == 0 else 100)
    # Snare 2 and 4
    hit(e, Q, SNARE, 120)
    hit(e, 3 * Q, SNARE, 120)
    # Crash on 1, closed hats elsewhere
    hit(e, 0, CRASH, 110, length=Q)
    for t in range(S8, 4 * Q, S8):
        hit(e, t, HH_C, 70)
    return e


def pattern_fill_tom_roll():
    e = []
    # Lead-in kick, then descending tom roll, crash on 1 of next feel (end)
    hit(e, 0, KICK, 100)
    # 16th tom roll: high -> mid -> low across beats 2-4
    toms = [TOM_H, TOM_H, TOM_M, TOM_M, TOM_M, TOM_L, TOM_L, TOM_L]
    start = Q
    for i, note in enumerate(toms):
        hit(e, start + i * S16, note, 85 + i * 4)
    # Extra low tom punches + crash finish
    hit(e, 3 * Q, TOM_L, 110)
    hit(e, 3 * Q + S8, TOM_L, 115)
    hit(e, 3 * Q + S8 + S16, KICK, 120)
    hit(e, 3 * Q + S8 + S16, CRASH, 120, length=Q)
    return e


PATTERNS = {
    "basic_rock": (pattern_basic_rock, TEMPO),
    "four_on_floor": (pattern_four_on_floor, TEMPO),
    "rock_open_hihat": (pattern_rock_open_hihat, TEMPO),
    "halftime": (pattern_halftime, TEMPO),
    "hiphop_boombap": (pattern_hiphop_boombap, 545454),  # ~110 BPM
    "funk_groove": (pattern_funk_groove, TEMPO),
    "trap_basic": (pattern_trap_basic, 428571),  # ~140 BPM
    "reggae_onedrop": (pattern_reggae_onedrop, 800000),  # ~75 BPM
    "jazz_swing": (pattern_jazz_swing, 545454),  # ~110 BPM
    "metal_double_kick": (pattern_metal_double_kick, 400000),  # ~150 BPM
    "fill_tom_roll": (pattern_fill_tom_roll, TEMPO),
}


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "assets"
    patterns_dir = os.path.join(root, "drums", "patterns")
    if not os.path.isdir(patterns_dir):
        print("Missing:", patterns_dir)
        return 1

    written = 0
    for name, (fn, tempo) in PATTERNS.items():
        folder = os.path.join(patterns_dir, name)
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(folder, name + ".mid")
        data = build_midi(fn(), tempo=tempo)
        with open(out, "wb") as f:
            f.write(data)
        print("wrote", out, "(%d bytes)" % len(data))
        written += 1

    print("Done: %d drum pattern MIDI files" % written)
    return 0


if __name__ == "__main__":
    sys.exit(main())
