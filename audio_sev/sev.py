"""Adapter to the existing converter, with strict validation before success."""
from __future__ import annotations
from pathlib import Path
from collections import Counter
import struct
import sys
import gc
from types import SimpleNamespace
import mido

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
import prep_song
import song_engine
import song_mode

# Host-only adapter for MicroPython's heap diagnostics. Keep firmware unchanged
# and do not monkey-patch the process-global gc module.
if not hasattr(song_engine.gc, 'mem_free'):
    song_engine.gc = SimpleNamespace(collect=gc.collect, mem_free=lambda: 1024*1024*1024)


def validate(path: Path, expected: list | None = None) -> dict:
    raw = path.read_bytes()
    if len(raw) < 58:
        raise ValueError('Truncated SEV header/footer')
    magic, version, parts, duration, count = struct.unpack_from('<4sHHII', raw)
    if magic != b'SEVT' or version != 3 or not 1 <= parts <= 8:
        raise ValueError('Invalid SEV header')
    if count > song_engine.MAX_EVENTS or len(raw) != 58+count*9 or len(raw) > song_engine.POOL_SIZE:
        raise ValueError('Invalid SEV size/event count or firmware buffer overflow')
    active = Counter()
    first = [0xFFFFFFFF]*8
    events = []
    previous = 0
    for i in range(count):
        event = struct.unpack_from('<IBBBBB', raw, 48+i*9)
        ms, kind, ch, a, b, pad = event
        if ms < previous or ms > duration or kind > 3 or ch > 15 or a > 127 or b > 127 or pad >= parts:
            raise ValueError(f'Invalid SEV event {i}')
        previous = ms
        key = (ch, a)
        if kind == 0 and b:
            if active[key]:
                raise ValueError(f'Overlapping same-channel note at event {i}')
            active[key] += 1
            first[pad] = min(first[pad], ms)
        elif kind == 1 or (kind == 0 and not b):
            if active[key] <= 0:
                raise ValueError(f'Unmatched SEV note-off at event {i}')
            active[key] -= 1
        events.append(event)
    if any(active.values()):
        raise ValueError('SEV has stuck notes')
    if list(struct.unpack_from('<8I', raw, 16)) != first:
        raise ValueError('SEV first-note table mismatch')
    if any(k > 7 for k in raw[-10:-2]) or not 40 <= int.from_bytes(raw[-2:], 'little') <= 240:
        raise ValueError('Invalid SEV instrument/BPM footer')
    if expected is not None and events != [tuple(e) for e in expected]:
        raise ValueError('MIDI-to-SEV event round-trip mismatch')
    parsed = song_engine.load_sev(str(path))
    if parsed is None or parsed['n_events'] != count or parsed['length_ms'] != duration:
        raise ValueError('Firmware parser rejected or truncated SEV')
    return {'status': 'passed', 'events': count, 'parts': parts, 'bytes': len(raw),
            'duration_ms': duration, 'firmware_parser': 'song_engine.load_sev',
            'hardware_playback_tested': False}


def convert(mid: Path) -> dict:
    parsed = mido.MidiFile(mid)
    supported_count = sum(msg.type in ('note_on', 'note_off', 'program_change', 'control_change')
                          for track in parsed.tracks for msg in track)
    if supported_count > song_engine.MAX_EVENTS:
        raise ValueError('Refusing converter truncation: MIDI exceeds firmware event limit')
    parts = song_mode._parts_from_one_midi(str(mid).replace('\\', '/'))
    expected, _, _ = song_engine.build_timeline(parts, {})
    if len(expected) != supported_count:
        raise ValueError('Existing converter discarded MIDI events/parts')
    # Independently compare the existing firmware parser's millisecond events
    # against mido's tempo-aware seconds, rather than trusting a self-roundtrip.
    channel_pad = {}
    for pad, part in enumerate(parts):
        for ti, track in enumerate(parsed.tracks):
            if part.get('track') is not None and part['track'] != ti:
                continue
            for msg in track:
                if msg.type == 'note_on' and msg.velocity and (part.get('channel') is None or part['channel'] == msg.channel):
                    channel_pad[msg.channel] = pad
    independent = []
    seconds = 0.0
    for msg in parsed:
        seconds += msg.time
        if msg.type not in ('note_on', 'note_off', 'program_change', 'control_change'):
            continue
        if msg.type in ('note_on', 'note_off'):
            kind = 0 if msg.type == 'note_on' and msg.velocity else 1
            a, b = msg.note, msg.velocity if kind == 0 else 0
        elif msg.type == 'program_change':
            kind, a, b = 2, msg.program, 0
        else:
            kind, a, b = 3, msg.control, msg.value
        independent.append((int(seconds*1000+.5), kind, msg.channel, a, b, channel_pad[msg.channel]))
    independent.sort(key=lambda e: (e[0], e[5]))
    if len(independent) != len(expected) or any(a[1:] != b[1:] or abs(a[0]-b[0]) > 1 for a, b in zip(independent, expected)):
        raise ValueError('Firmware MIDI parser changed events or timing compared with mido')
    if not prep_song.prepare_one(mid, loop_end=True):
        raise ValueError('Existing MIDI-to-SEV conversion failed (possibly no notes)')
    result = validate(mid.with_suffix('.sev'), expected)
    if abs(result['duration_ms']-round(parsed.length*1000)) > 1:
        raise ValueError('SEV duration differs from MIDI duration')
    result['independent_mido_timing_comparison'] = 'passed (1 ms tolerance)'
    return result
