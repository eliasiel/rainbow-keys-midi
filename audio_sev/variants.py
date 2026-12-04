"""Simplify detected accompaniment without inferring or generating chords."""
from __future__ import annotations
from copy import deepcopy
from collections import Counter
import bisect
import math
from .music import Part, Song
from .processing import cleanup


PRESETS = {
    'light': dict(confidence=.35, min_note=.12, max_polyphony=3, onset_window=.12, notes_per_group=2),
    'medium': dict(confidence=.40, min_note=.16, max_polyphony=2, onset_window=.22, notes_per_group=1),
    'sparse': dict(confidence=.45, min_note=.20, max_polyphony=1, onset_window=.35, notes_per_group=1),
}


def polish_accompaniment(source: Song, beats: list[float], part_name: str = 'other',
                         minimum_pitch: int = 36, max_hold_beats: float = 3,
                         weak_velocity: int = 55, weak_duration: float = .23) -> tuple[Song, dict]:
    """Conservatively polish a listener-selected arrangement, without new notes.

    These are musical editing choices, not proof that discarded notes are wrong.
    Pitches/onsets are retained; only the selected part can be changed.
    """
    if not 0 <= minimum_pitch <= 127 or not math.isfinite(max_hold_beats) or max_hold_beats <= 0:
        raise ValueError('Invalid pitch or hold limit')
    if not 0 <= weak_velocity <= 127 or not math.isfinite(weak_duration) or weak_duration < 0:
        raise ValueError('Invalid weak-note thresholds')
    result = deepcopy(source)
    part = next((p for p in result.parts if p.name == part_name), None)
    if part is None or part.drum:
        raise ValueError(f'No pitched part named {part_name}')
    grid = sorted(set(t for t in beats if math.isfinite(t) and 0 <= t <= source.duration))
    if len(grid) < 2:
        raise ValueError('At least two beats are needed for duration limits')
    counts = Counter()
    notes = sorted(part.notes, key=lambda n: (n.start, n.pitch))
    kept = []
    for i, n in enumerate(notes):
        duration = n.end-n.start
        if n.pitch < minimum_pitch:
            counts['very_low_notes_removed'] += 1
            continue
        if n.velocity <= weak_velocity and duration < weak_duration:
            counts['weak_short_notes_removed'] += 1
            continue
        # Only flag a quiet, brief excursion when neighboring pitches return
        # close together. Large leaps alone are valid and must be preserved.
        if 0 < i < len(notes)-1 and duration < .31 and n.velocity <= weak_velocity+1:
            before, after = notes[i-1], notes[i+1]
            if (after.start-before.start < 1.6 and abs(before.pitch-after.pitch) <= 5 and
                    min(abs(n.pitch-before.pitch), abs(n.pitch-after.pitch)) >= 12):
                counts['weak_isolated_pitch_excursions_removed'] += 1
                continue
        index = min(len(grid)-2, max(0, bisect.bisect_right(grid, n.start)-1))
        local_beat = grid[index+1]-grid[index]
        hold_limit = max_hold_beats*local_beat
        if duration > hold_limit:
            n.end = n.start+hold_limit
            counts['long_holds_shortened'] += 1
        original_velocity = n.velocity
        n.velocity = max(1, min(127, round(60+(n.velocity-65)*.7)))
        counts['velocities_smoothed'] += int(n.velocity != original_velocity)
        kept.append(n)
    part.notes = kept
    if not kept:
        raise ValueError('Polish settings removed all accompaniment notes')
    return result, {'settings': {'minimum_pitch': minimum_pitch, 'max_hold_beats': max_hold_beats,
                                 'weak_velocity': weak_velocity, 'weak_duration': weak_duration,
                                 'velocity_formula': 'round(60 + (velocity - 65) * 0.7)'},
                    'changes': dict(counts), 'previous_notes': len(notes), 'final_notes': len(kept),
                    'retained_pitches_and_onsets_unchanged': True,
                    'chord_generation': False, 'quality_verified_by_listening': False}


def simplify_accompaniment(source: Song, raw_part: Part, beats: list[float],
                          base_config: dict, settings: dict) -> tuple[Song, dict]:
    """Filter a raw detected part and replace only its named part in a song."""
    result = deepcopy(source)
    index = next((i for i, p in enumerate(result.parts) if p.name == raw_part.name), None)
    if index is None or raw_part.drum:
        raise ValueError('Selected accompaniment must match a pitched source track')
    if settings['onset_window'] < 0 or settings['notes_per_group'] < 1:
        raise ValueError('Invalid onset thinning settings')
    # Merge only near-contiguous fragments; never introduce a new pitch or
    # extend notes to fit a chord progression. Gentle snapping is bounded to 35ms.
    config = dict(base_config, confidence=settings['confidence'], min_note=settings['min_note'],
                  quantize='auto', merge_gap=.025, part_settings={})
    cleaned, counts = cleanup(Song([raw_part], source.duration, source.tempos), config, beats)
    part = cleaned.parts[0]
    notes = sorted(part.notes, key=lambda n: n.start)
    candidates = []
    pos = 0
    while pos < len(notes):
        end = pos+1
        while end < len(notes) and notes[end].start-notes[pos].start < settings['onset_window']:
            end += 1
        group = notes[pos:end]
        strongest = sorted(group, key=lambda n: (n.confidence * min(1.0, n.end-n.start)**.5,
                                                n.velocity), reverse=True)[:settings['notes_per_group']]
        candidates.extend(strongest)
        pos = end
    counts['onset_density_dropped'] = len(notes)-len(candidates)
    accepted = []
    active = []
    for n in sorted(candidates, key=lambda n: (n.start, -n.confidence)):
        active = [end for end in active if end > n.start]
        if len(active) >= settings['max_polyphony']:
            counts['polyphony_dropped'] = counts.get('polyphony_dropped', 0)+1
        else:
            accepted.append(n)
            active.append(n.end)
    part.notes = accepted
    if not accepted:
        raise ValueError('Settings removed all accompaniment notes')
    result.parts[index] = part
    return result, {'settings': settings, 'changes': counts,
                    'raw_detected_notes': len(raw_part.notes),
                    'previous_notes': len(source.parts[index].notes), 'final_notes': len(accepted),
                    'chord_generation': False, 'max_quantization_shift_ms': 35}
