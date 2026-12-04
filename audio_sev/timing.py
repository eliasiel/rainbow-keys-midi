"""Bounded alignment to measured stem attacks, without straight-grid quantizing."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks
from scipy.ndimage import gaussian_filter1d
from .music import Song


def attack_curve(y: np.ndarray, sr: int, pitch: int, drum: bool = False,
                 spectrum: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pitch-local energy/rise curves. Returned times use centered STFT frames."""
    import librosa
    size, hop = (1024 if drum else 4096), 128
    if spectrum is None:
        spectrum = abs(librosa.stft(y, n_fft=size, hop_length=hop))**2
    frequencies = librosa.fft_frequencies(sr=sr, n_fft=size)
    if drum:
        lo, hi = (30, 220) if pitch in (35, 36) else ((3500, 10000) if pitch in (42, 44, 46, 49, 51) else (220, 3500))
        power = spectrum[(frequencies >= lo) & (frequencies <= hi)].sum(axis=0)
    else:
        fundamental = 440*2**((pitch-69)/12)
        power = np.zeros(spectrum.shape[1])
        for harmonic, weight in [(1, 1), (2, .35), (3, .15)]:
            hz = fundamental*harmonic
            width = max(sr/size, hz*.025)
            mask = abs(frequencies-hz) <= width
            power += weight*spectrum[mask].sum(axis=0)
    envelope = gaussian_filter1d(np.sqrt(power), .8)
    rise = np.maximum(0, np.gradient(envelope))
    times = librosa.frames_to_time(np.arange(len(envelope)), sr=sr, hop_length=hop)
    return times, envelope, rise


def propose_attack(start: float, times: np.ndarray, envelope: np.ndarray,
                   rise: np.ndarray, max_shift: float = .075) -> dict:
    nearby = np.flatnonzero(abs(times-start) <= .3)
    if not len(nearby):
        return {'status': 'no_audio'}
    local_level = float(envelope[nearby].max())
    if local_level < 1e-6:
        return {'status': 'silent'}
    peaks, properties = find_peaks(rise, prominence=local_level*.025, distance=4)
    options = []
    for peak, prominence in zip(peaks, properties['prominences']):
        t = float(times[peak])
        if abs(t-start) > max_shift:
            continue
        before = envelope[(times >= t-.06) & (times < t-.025)]
        after = envelope[(times > t+.025) & (times <= t+.06)]
        if not len(before) or not len(after):
            continue
        increase = (float(np.mean(after))-float(np.mean(before)))/local_level
        if increase >= .20:
            options.append((float(prominence), t, increase))
    if not options:
        return {'status': 'no_clear_attack'}
    options.sort(reverse=True)
    best = options[0]
    if len(options) > 1 and options[1][0] > .7*best[0] and abs(options[1][1]-best[1]) > .025:
        return {'status': 'ambiguous_attacks'}
    return {'status': 'measured_attack', 'attack': best[1], 'shift_ms': (best[1]-start)*1000,
            'relative_energy_rise': best[2]}


def align_to_stems(song: Song, stems: dict[str, Path], max_shift: float = .075,
                   min_shift: float = .012) -> tuple[Song, dict]:
    import librosa
    if not 0 <= min_shift < max_shift <= .15:
        raise ValueError('Invalid shift bounds (maximum 150 ms)')
    result = deepcopy(song)
    report = {'method': 'pitch-local stem energy attacks; no beat-grid snapping',
              'max_shift_ms': max_shift*1000, 'min_shift_ms': min_shift*1000,
              'human_verified': False, 'changes': [], 'parts': {},
              'limitations': 'Detected attacks are estimates; soft, sustained or ambiguous notes are left unchanged.'}
    for part in result.parts:
        if part.name not in stems:
            report['parts'][part.name] = {'status': 'unchanged (no alignment requested)'}
            continue
        print(f'Analyzing attacks: {part.name}', flush=True)
        y, sr = librosa.load(stems[part.name], sr=22050, mono=True)
        spectrum = abs(librosa.stft(y, n_fft=1024 if part.drum else 4096, hop_length=128))**2
        curves = {}
        counters = {}
        candidates = []
        for index, note in enumerate(part.notes):
            if note.pitch not in curves:
                curves[note.pitch] = attack_curve(y, sr, note.pitch, part.drum, spectrum)
            proposal = propose_attack(note.start, *curves[note.pitch], max_shift)
            status = proposal['status']
            counters[status] = counters.get(status, 0)+1
            if status == 'measured_attack' and abs(proposal['shift_ms']) >= min_shift*1000:
                candidates.append((index, proposal))
        changed = 0
        offsets = []
        for index, proposal in candidates:
            note = part.notes[index]
            delta = proposal['shift_ms']/1000
            start, end = note.start+delta, note.end+delta
            # Never overlap/reorder same-pitch notes or shift off-song.
            if start < 0 or end > song.duration or any(i != index and n.pitch == note.pitch and
                    start < n.end and end > n.start for i, n in enumerate(part.notes)):
                counters['collision_or_bounds_skipped'] = counters.get('collision_or_bounds_skipped', 0)+1
                continue
            report['changes'].append(dict(part=part.name, pitch=note.pitch,
                                           old_start=note.start, new_start=start,
                                           shift_ms=proposal['shift_ms'],
                                           relative_energy_rise=proposal['relative_energy_rise']))
            offsets.append(abs(delta)*1000)
            note.start, note.end = start, end
            changed += 1
        report['parts'][part.name] = dict(notes=len(part.notes), moved=changed, analysis=counters,
                                         mean_corrected_attack_offset_ms=float(np.mean(offsets)) if offsets else 0)
    return result, report
