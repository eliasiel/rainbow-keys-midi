"""Conservative block-chord arrangement with explicit estimated harmony.

This is an arrangement, not a claim to recover a recording's exact chord chart.
"""
from __future__ import annotations
from copy import deepcopy
from itertools import product
from pathlib import Path
import numpy as np
from .music import Note, Song


def chordify(song: Song, beats: list[float], part_name: str = 'other',
             beats_per_chord: int = 4, audio_path: Path | None = None) -> tuple[Song, dict]:
    if beats_per_chord < 1:
        raise ValueError('beats_per_chord must be positive')
    out = deepcopy(song)
    part = next((p for p in out.parts if p.name == part_name), None)
    if part is None or part.drum:
        raise ValueError(f'No pitched part named {part_name}')
    valid_beats = sorted(set(float(t) for t in beats if np.isfinite(t) and 0 <= t < song.duration))
    boundaries = sorted(set([0.0, *valid_beats[::beats_per_chord], song.duration]))
    if len(valid_beats) < 2:
        raise ValueError('A detected beat grid is required for chord accompaniment')
    # Avoid a tiny pickup chord before the first full detected beat.
    if len(boundaries) > 2 and boundaries[1] < .35:
        boundaries.pop(1)
    windows = list(zip(boundaries, boundaries[1:]))
    evidence = np.zeros((len(windows), 12))
    energy = np.zeros(len(windows))
    if audio_path is not None:
        import librosa
        y, sr = librosa.load(audio_path, sr=22050, mono=True)
        spectrum = np.abs(librosa.stft(y, n_fft=4096, hop_length=512))
        harmonic, _ = librosa.decompose.hpss(spectrum)
        chroma = librosa.feature.chroma_stft(S=harmonic**2, sr=sr, n_fft=4096,
                                            hop_length=512, tuning=0, norm=None)
        times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=512)
        for i, (start, end) in enumerate(windows):
            mask = (times >= start) & (times < end)
            if mask.any():
                evidence[i] = np.mean(chroma[:, mask], axis=1)
                energy[i] = float(np.mean(harmonic[:, mask]**2))
    else:
        for i, (start, end) in enumerate(windows):
            for n in part.notes:
                overlap = max(0, min(end, n.end)-max(start, n.start))
                evidence[i, n.pitch % 12] += overlap*n.confidence*n.velocity/127
            energy[i] = evidence[i].sum()
    # Every emitted block is a complete major/minor triad. Smoothing discourages
    # chord changes caused by a passing tone or brief separation artifact.
    labels = [(root, quality, (root, (root+third) % 12, (root+7) % 12))
              for root in range(12) for quality, third in [('major', 4), ('minor', 3)]]
    profiles = np.sqrt(np.maximum(evidence, 0))
    norms = np.linalg.norm(profiles, axis=1, keepdims=True)
    profiles /= np.maximum(norms, 1e-12)
    scores = np.array([[sum(row[list(pcs)])/np.sqrt(3) for _, _, pcs in labels] for row in profiles])
    bass = next((p for p in song.parts if p.name == 'bass'), None)
    if bass:
        for i, (start, end) in enumerate(windows):
            weights = np.zeros(12)
            for n in bass.notes:
                weights[n.pitch % 12] += max(0, min(end, n.end)-max(start, n.start))
            if weights.sum():
                for j, (root, _, _) in enumerate(labels):
                    scores[i, j] += .06*weights[root]/weights.sum()
    costs = scores[0].copy()
    parents = []
    for row in scores[1:]:
        candidates = costs[:, None] - .10*(1-np.eye(len(labels)))
        parent = candidates.argmax(axis=0)
        parents.append(parent)
        costs = row+candidates[parent, np.arange(len(labels))]
    path = [int(costs.argmax())]
    for parent in reversed(parents):
        path.append(int(parent[path[-1]]))
    path.reverse()
    threshold = float(np.max(energy, initial=0))*.002
    segments = []
    for i, ((start, end), label) in enumerate(zip(windows, path)):
        if energy[i] <= max(threshold, 1e-12):
            continue
        if segments and segments[-1]['label'] == label and abs(segments[-1]['end']-start) < 1e-6:
            segments[-1]['end'] = end
        else:
            segments.append({'start': start, 'end': end, 'label': label})
    original_count = len(part.notes)
    part.notes = []
    previous = (48, 55, 60)
    names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    for segment in segments:
        root, quality, pcs = labels[segment.pop('label')]
        choices = [[p for p in range(48, 73) if p % 12 == pc] for pc in pcs]
        voicings = {tuple(sorted(v)) for v in product(*choices) if max(v)-min(v) <= 12}
        voicing = min(voicings, key=lambda v: sum(abs(a-b) for a, b in zip(v, previous)) + .15*abs(np.mean(v)-59))
        previous = voicing
        segment.update(chord=names[root]+('m' if quality == 'minor' else ''), pitches=list(voicing))
        for pitch in voicing:
            part.notes.append(Note(segment['start'], segment['end'], pitch, 62))
    part.program = 0
    # Retain non-program controllers supplied by the original piano part.
    part.controls = [c for c in part.controls if c[1] != 'program_change']
    return out, {'method': 'beat-window chroma, major/minor templates, transition smoothing, close triad voicing',
                 'harmony_verified': False, 'source': str(audio_path) if audio_path else 'MIDI notes',
                 'part': part_name, 'notes_before': original_count, 'notes_after': len(part.notes),
                 'chord_changes': len(segments), 'beats_per_window': beats_per_chord, 'chords': segments}
