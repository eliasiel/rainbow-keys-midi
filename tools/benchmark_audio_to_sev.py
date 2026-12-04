"""Generate original synthetic fixtures, measure note accuracy, and make sample SEVs.

Run from repo root: python tools/benchmark_audio_to_sev.py
No songs or other copyrighted recordings are downloaded.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import sys
import time
import subprocess
import numpy as np
import soundfile as sf
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_sev.music import Note, Part, Song, write_midi, read_midi
from audio_sev.pipeline import DEFAULTS, convert, write_json
from audio_sev.audio import transcribe
from audio_sev.processing import cleanup


def metrics(truth: list[Note], predicted: list[Note]) -> dict:
    costs = np.full((len(truth), len(predicted)), 1000.0)
    for i, a in enumerate(truth):
        for j, b in enumerate(predicted):
            if a.pitch == b.pitch and abs(a.start-b.start) <= .1:
                costs[i, j] = abs(a.start-b.start)
    rows, cols = linear_sum_assignment(costs)
    matched = [(i, j) for i, j in zip(rows, cols) if costs[i, j] < 1000]
    tp = len(matched)
    precision = tp/max(1, len(predicted))
    recall = tp/max(1, len(truth))
    # Frame pitch-set intersection/union avoids ambiguous onset-only matching
    # between notes of a simultaneous chord. Silent frames are excluded.
    overlap = total = 0
    for t in np.arange(0, max([n.end for n in truth+predicted], default=0), .01):
        a = {n.pitch for n in truth if n.start <= t < n.end}
        b = {n.pitch for n in predicted if n.start <= t < n.end}
        overlap += len(a & b)
        total += len(a | b)
    return {'truth_notes': len(truth), 'predicted_notes': len(predicted), 'precision': precision,
            'recall': recall, 'f1': 2*precision*recall/max(1e-9, precision+recall),
            'frame_pitch_accuracy': overlap/max(1, total),
            'mean_onset_error_ms': float(np.mean([costs[i, j]*1000 for i, j in matched])) if matched else None,
            'mean_offset_error_ms': float(np.mean([abs(truth[i].end-predicted[j].end)*1000 for i, j in matched])) if matched else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, default=ROOT/'audio_examples')
    ap.add_argument('--neural', action='store_true', help='Also benchmark Basic Pitch on the chord fixture')
    ap.add_argument('--full', action='store_true', help='Run Demucs plus all default transcription engines on a synthetic MP3 mix (may download weights)')
    args = ap.parse_args()
    inputs = args.output/'inputs'
    inputs.mkdir(parents=True, exist_ok=True)
    sr, duration = 22050, 6
    cases = [('melody', 'vocals', 'pyin', [[60], [64], [67], [72]]),
             ('bass', 'bass', 'pyin', [[36], [40], [43], [36]]),
             ('chords', 'other', 'spectral', [[60, 64, 67], [62, 65, 69], [60, 64, 67], [59, 62, 67]]),
             ('percussion', 'drums', 'drums', [[36], [38], [42], [36]])]
    if args.neural:
        cases.append(('chords_neural', 'other', 'basic-pitch', cases[2][3]))
    report = {'scope': 'Synthetic signals only; not evidence of accuracy on real mixed recordings',
              'matching': 'One-to-one same MIDI pitch, onset within 100 ms; offsets reported separately', 'cases': {}}
    for name, stem, engine, groups in cases:
        rng = np.random.default_rng(42)
        y = np.zeros(sr*duration)
        notes = []
        for index, group in enumerate(groups):
            start = .5+index*1.2
            length = .1 if stem == 'drums' else .8
            t = np.arange(round(sr*length))/sr
            for pitch in group:
                env = np.minimum(t/.01, 1)*np.minimum((length-t)/.02, 1)
                if stem == 'drums':
                    from scipy.signal import butter, sosfilt
                    if pitch == 36:
                        wave = np.sin(2*np.pi*70*t)
                    else:
                        band = [400, 2500] if pitch == 38 else [5000, 10000]
                        wave = sosfilt(butter(4, band, btype='bandpass', fs=sr, output='sos'), rng.normal(size=len(t)))
                    wave *= np.exp(-t*30)
                else:
                    wave = np.sin(2*np.pi*440*2**((pitch-69)/12)*t)
                y[round(start*sr):round(start*sr)+len(t)] += .18*wave*env
                notes.append(Note(start, start+length, pitch))
        path = inputs/(name+'.wav')
        sf.write(path, y, sr)
        write_midi(Song([Part(stem, drum=stem == 'drums', notes=notes)], duration), inputs/(name+'_truth.mid'))
        cfg = dict(DEFAULTS, output_dir=str(args.output/'converted'), skip_separation=True, overwrite=True,
                   engines={stem: engine}, programs={}, instruments=[stem], preview=True)
        start_clock = time.perf_counter()
        part = transcribe(path, stem, engine, cfg)
        cleaned, _ = cleanup(Song([part], duration), cfg, [])
        report['cases'][name] = dict(metrics(notes, cleaned.parts[0].notes), engine=engine,
                                     seconds=time.perf_counter()-start_clock)
        convert(path, cfg)
    import imageio_ffmpeg
    mp3 = inputs/'melody_mp3.mp3'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-y', '-i', str(inputs/'melody.wav'), str(mp3)], check=True)
    convert(mp3, dict(DEFAULTS, output_dir=str(args.output/'converted'), skip_separation=True,
                      overwrite=True, instruments=['vocals'], engines={}, programs={}, preview=True))
    if args.full:
        names = ['melody', 'bass', 'chords', 'percussion']
        mixed = sum(sf.read(inputs/(name+'.wav'))[0] for name in names)*.6
        sf.write(inputs/'mixed.wav', mixed, sr)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-y', '-i', str(inputs/'mixed.wav'), str(inputs/'mixed.mp3')], check=True)
        begin = time.perf_counter()
        target = convert(inputs/'mixed.mp3', dict(DEFAULTS, output_dir=str(args.output/'full_pipeline'),
                                                overwrite=True, engines={}, programs={}, preview=True))
        reference = [n for name in names for part in read_midi(inputs/(name+'_truth.mid')).parts for n in part.notes]
        prediction = [n for part in read_midi(target.with_suffix('.mid')).parts for n in part.notes]
        report['cases']['full_mix'] = dict(metrics(reference, prediction),
                                           engine='Demucs + pyin + Basic Pitch + drum heuristic',
                                           seconds=time.perf_counter()-begin,
                                           note='Cross-stem note matching; instrument attribution not scored')
    write_json(args.output/'benchmark.json', report)
    print(args.output/'benchmark.json')


if __name__ == '__main__':
    main()
