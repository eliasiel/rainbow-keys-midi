"""Time-based musical representation and loss-aware MIDI serialization."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
import bisect
import math
import mido


@dataclass
class Note:
    start: float
    end: float
    pitch: int
    velocity: int = 90
    confidence: float = 1.0


@dataclass
class Part:
    name: str
    program: int = 0
    drum: bool = False
    notes: list[Note] = field(default_factory=list)
    # (seconds, type, value, value2), program changes and CCs
    controls: list[tuple] = field(default_factory=list)


@dataclass
class Song:
    parts: list[Part]
    duration: float
    tempos: list[tuple[float, int]] = field(default_factory=lambda: [(0.0, 500000)])
    warnings: list[str] = field(default_factory=list)
    discarded: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, obj: dict) -> Song:
        return cls([Part(p['name'], p['program'], p['drum'],
                         [Note(**n) for n in p['notes']], p['controls'])
                    for p in obj['parts']], obj['duration'], obj['tempos'],
                   obj.get('warnings', []), obj.get('discarded', {}))


def read_midi(path: Path) -> Song:
    mid = mido.MidiFile(path)
    if mid.type == 2 or mid.ticks_per_beat <= 0:
        raise ValueError('Asynchronous type-2 and SMPTE MIDI are not supported')
    events = []
    for ti, track in enumerate(mid.tracks):
        tick = 0
        for msg in track:
            tick += msg.time
            events.append((tick, ti, msg))
    events.sort(key=lambda e: e[0])
    parts: dict[tuple, Part] = {}
    held = defaultdict(deque)
    tempo, last_tick, seconds = 500000, 0, 0.0
    tempos = [(0.0, tempo)]
    discarded = Counter()
    warnings = []
    names = {}
    explicit_programs = set()
    for tick, ti, msg in events:
        seconds += mido.tick2second(tick-last_tick, mid.ticks_per_beat, tempo)
        last_tick = tick
        if msg.type == 'set_tempo':
            tempo = msg.tempo
            if tempos[-1][0] == seconds:
                tempos[-1] = (seconds, tempo)
            else:
                tempos.append((seconds, tempo))
            continue
        if msg.type == 'track_name':
            names[ti] = msg.name
        if msg.is_meta:
            continue
        if msg.type not in ('note_on', 'note_off', 'program_change', 'control_change'):
            discarded[msg.type] += 1
            continue
        key = (ti, msg.channel)
        part = parts.setdefault(key, Part(names.get(ti, f'track_{ti}_ch_{msg.channel}'), drum=msg.channel == 9))
        if msg.type == 'program_change':
            if seconds == 0:
                part.program = msg.program
                explicit_programs.add(key)
            else:
                part.controls.append((seconds, 'program_change', msg.program, 0))
        elif msg.type == 'control_change':
            part.controls.append((seconds, 'control_change', msg.control, msg.value))
        elif msg.type == 'note_on' and msg.velocity:
            held[(key, msg.note)].append((seconds, msg.velocity))
        else:
            queue = held[(key, msg.note)]
            if queue:
                start, velocity = queue.popleft()
                if seconds > start:
                    part.notes.append(Note(start, seconds, msg.note, velocity))
            else:
                discarded['unmatched_note_off'] += 1
    for (key, pitch), queue in held.items():
        for start, velocity in queue:
            parts[key].notes.append(Note(start, max(start+.01, seconds), pitch, velocity))
            warnings.append(f'Closed unterminated MIDI note {pitch} at end')
    # A conductor track may carry channel program/CC messages. Move these to
    # every note-bearing track on that channel, preserving their absolute times.
    for (ti, ch), part in list(parts.items()):
        if not part.notes:
            for (other_ti, other_ch), target in parts.items():
                if target.notes and ch == other_ch:
                    if (ti, ch) in explicit_programs:
                        target.program = part.program
                    target.controls.extend(part.controls)
    return Song([p for p in parts.values() if p.notes], seconds, tempos, warnings, dict(discarded))


def write_midi(song: Song, path: Path, allow_channel_reuse: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mid = mido.MidiFile(ticks_per_beat=9600)
    tempos = sorted(song.tempos)
    starts, ticks = [x[0] for x in tempos], [0.0]
    for i in range(1, len(tempos)):
        ticks.append(ticks[-1] + mido.second2tick(starts[i]-starts[i-1], 9600, tempos[i-1][1]))

    def tick(t: float) -> int:
        i = max(0, bisect.bisect_right(starts, t)-1)
        return round(ticks[i] + mido.second2tick(t-starts[i], 9600, tempos[i][1]))

    def append_track(events: list) -> None:
        track = mido.MidiTrack()
        last = 0
        for t, order, msg in sorted(events, key=lambda e: (e[0], e[1])):
            track.append(msg.copy(time=t-last))
            last = t
        track.append(mido.MetaMessage('end_of_track', time=max(0, tick(song.duration)-last)))
        mid.tracks.append(track)

    append_track([(tick(t), 0, mido.MetaMessage('set_tempo', tempo=tempo)) for t, tempo in tempos])
    available = [i for i in range(16) if i != 9]
    channel_index = 0
    for part in song.parts:
        if not part.notes:
            continue
        if not part.drum and channel_index >= len(available) and not allow_channel_reuse:
            raise ValueError('More than 15 pitched MIDI parts; select instruments first')
        ch = 9 if part.drum else available[channel_index % len(available)]
        channel_index += int(not part.drum)
        events = [(0, -2, mido.MetaMessage('track_name', name=part.name)),
                  (0, -1, mido.Message('program_change', channel=ch, program=part.program))]
        for t, kind, a, b in part.controls:
            kwargs = {'program': a} if kind == 'program_change' else {'control': a, 'value': b}
            events.append((tick(t), 0, mido.Message(kind, channel=ch, **kwargs)))
        for n in part.notes:
            events.extend([(tick(n.start), 2, mido.Message('note_on', channel=ch, note=n.pitch, velocity=n.velocity)),
                           (max(tick(n.start)+1, tick(n.end)), 1, mido.Message('note_off', channel=ch, note=n.pitch))])
        append_track(events)
    mid.save(path)


def validate_song(song: Song) -> dict:
    count = 0
    edges = []
    for p in song.parts:
        for n in p.notes:
            if not (math.isfinite(n.start) and math.isfinite(n.end) and 0 <= n.start < n.end
                    and 0 <= n.pitch <= 127 and 1 <= n.velocity <= 127):
                raise ValueError(f'Invalid note in {p.name}: {n}')
            edges.extend([(n.start, 1), (n.end, -1)])
            count += 1
    active = peak = 0
    for _, delta in sorted(edges):
        active += delta
        peak = max(peak, active)
    return {'notes': count, 'peak_polyphony': peak, 'duration_seconds': song.duration,
            'notes_per_instrument': {p.name: len(p.notes) for p in song.parts}}
