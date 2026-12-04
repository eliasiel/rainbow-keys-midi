"""Audio decoding, separation, transcription adapters, rhythm and preview."""
from __future__ import annotations
from pathlib import Path
import logging
import subprocess
import sys
import os
import numpy as np
from .music import Note, Part, Song

LOG = logging.getLogger(__name__)
PROGRAMS = {'vocals': 53, 'bass': 33, 'drums': 0, 'other': 0, 'piano': 0, 'guitar': 24}


def decode(source: Path, target: Path) -> dict:
    import soundfile as sf
    import imageio_ffmpeg
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-nostdin', '-y', '-i', str(source),
               '-vn', '-ar', '44100', '-ac', '2', '-c:a', 'pcm_f32le', str(target)]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f'Audio decoding failed: {result.stderr[-2000:]}')
    info = sf.info(target)
    if info.frames == 0:
        raise ValueError('Audio input has no samples')
    return {'sample_rate': info.samplerate, 'channels': info.channels, 'duration_seconds': info.duration}


def device(requested: str) -> str:
    try:
        import torch
        cuda = torch.cuda.is_available()
    except ImportError:
        cuda = False
    if requested == 'cuda' and not cuda:
        raise ValueError('CUDA requested but a CUDA-enabled PyTorch installation/device is unavailable')
    return ('cuda' if cuda else 'cpu') if requested == 'auto' else requested


def separate(path: Path, directory: Path, config: dict, selected_device: str) -> dict[str, Path]:
    shifts = {'fast': 0, 'balanced': 1, 'high': 4, 'melody': 2}[config['quality']]
    cmd = [sys.executable, '-m', 'demucs', '-n', config['separation_model'], '-d', selected_device,
           '--shifts', str(shifts), '--float32', '-o', str(directory), str(path)]
    LOG.info('Running Demucs (%s); first run may download open model weights', selected_device)
    env = dict(os.environ)
    env.setdefault('TORCH_HOME', str(Path(config['output_dir']).resolve()/'.models'))
    subprocess.run(cmd, check=True, env=env)
    folder = directory / config['separation_model'] / path.stem
    stems = {p.stem: p for p in folder.glob('*.wav')}
    if not {'vocals', 'bass', 'drums', 'other'}.issubset(stems):
        raise ValueError('Demucs did not produce all four required stems')
    return stems


def load_mono(path: Path):
    import librosa
    return librosa.load(path, sr=22050, mono=True)


def _frame_notes(pitches: np.ndarray, confidence: np.ndarray, hop: float, duration: float) -> list[Note]:
    notes = []
    start = 0
    for i in range(1, len(pitches)+1):
        if i < len(pitches) and pitches[i] == pitches[start]:
            continue
        if pitches[start] >= 0 and i*hop > start*hop:
            c = float(np.mean(confidence[start:i]))
            notes.append(Note(start*hop, min(duration, i*hop), int(pitches[start]),
                              int(np.clip(50+60*c, 1, 127)), c))
        start = i
    return [n for n in notes if n.end > n.start]


def transcribe(path: Path, name: str, engine: str, config: dict) -> Part:
    import librosa
    y, sr = load_mono(path)
    part = Part(name, config['programs'].get(name, PROGRAMS.get(name, 0)), name == 'drums')
    if not np.isfinite(y).all():
        raise ValueError(f'Non-finite audio samples in {path}')
    if len(y) < 256 or np.max(np.abs(y)) < 1e-5:
        return part
    hop = 256
    duration = len(y)/sr
    if engine == 'basic-pitch':
        try:
            from basic_pitch.inference import predict
        except ImportError as exc:
            raise RuntimeError('Install requirements/requirements-audio-ml.txt for Basic Pitch, or select --engine other=spectral') from exc
        _, _, events = predict(str(path), minimum_note_length=config['min_note']*1000)
        part.notes = [Note(float(s), float(e), int(p), int(np.clip(a*127, 1, 127)), float(a))
                      for s, e, p, a, _ in events]
    elif engine in ('pyin', 'crepe'):
        if engine == 'pyin':
            low, high = (24, 72) if name == 'bass' else (45, 96)
            f0, voiced, probs = librosa.pyin(y, fmin=librosa.midi_to_hz(low), fmax=librosa.midi_to_hz(high),
                                           sr=sr, frame_length=2048, hop_length=hop)
            pitches = np.full(len(f0), -1, dtype=int)
            good = voiced & np.isfinite(f0)
            pitches[good] = np.rint(librosa.hz_to_midi(f0[good])).astype(int)
            part.notes = _frame_notes(pitches, np.nan_to_num(probs), hop/sr, duration)
        else:
            try:
                import crepe
            except ImportError as exc:
                raise RuntimeError('CREPE requires an optional separate installation: pip install crepe==0.0.16') from exc
            times, f0, probs, _ = crepe.predict(y, sr, viterbi=True, step_size=10, verbose=0)
            pitches = np.rint(librosa.hz_to_midi(np.maximum(f0, 1))).astype(int)
            pitches[probs < config['confidence']] = -1
            part.notes = _frame_notes(pitches, probs, .01, duration)
    elif engine == 'spectral':
        # Explicit lightweight baseline, not a replacement for a learned model.
        pitches, magnitudes = librosa.piptrack(y=y, sr=sr, n_fft=4096, hop_length=hop, threshold=.12)
        energy = np.max(magnitudes, axis=0)
        threshold = max(float(energy.max())*.08, 1e-5)
        midi = np.rint(librosa.hz_to_midi(np.maximum(pitches, 1))).astype(int)
        for pitch in range(config['min_pitch'], config['max_pitch']+1):
            strengths = np.max(np.where(midi == pitch, magnitudes, 0), axis=0)
            conf = strengths/np.maximum(energy, 1e-8)
            active = (strengths >= threshold) & (conf > .18)
            part.notes.extend(_frame_notes(np.where(active, pitch, -1), conf, hop/sr, duration))
    elif engine == 'drums':
        frames = librosa.onset.onset_detect(y=y, sr=sr, hop_length=hop, backtrack=False)
        frequencies = np.fft.rfftfreq(2048, 1/sr)
        for frame in frames:
            start = int(frame*hop)
            segment = y[start:start+2048]
            # Spectral flux can fire on a release discontinuity. Require
            # actual post-onset energy so a note ending is not a second hit.
            if np.max(abs(segment), initial=0) < np.max(abs(y))*.02:
                continue
            spectrum = abs(np.fft.rfft(segment*np.hanning(len(segment)), n=2048))**2
            bands = [spectrum[(frequencies >= lo) & (frequencies < hi)].sum()
                     for lo, hi in [(30, 220), (220, 3500), (3500, 11025)]]
            pitch = [36, 38, 42][int(np.argmax(bands))]
            t = max(0, start/sr-.012)
            part.notes.append(Note(t, min(duration, t+.09), pitch, 100, .8))
    else:
        raise ValueError(f'Unknown transcription engine: {engine}')
    return part


def rhythm(path: Path) -> dict:
    import librosa
    y, sr = load_mono(path)
    if np.max(abs(y), initial=0) < 1e-5:
        return {'bpm': None, 'beats': [], 'downbeats': [], 'downbeat_method': 'unavailable'}
    bpm, frames = librosa.beat.beat_track(y=y, sr=sr, trim=False)
    beats = librosa.frames_to_time(frames, sr=sr).tolist()
    # A meter/phase estimate only: label it explicitly, never call it measured truth.
    envelope = librosa.onset.onset_strength(y=y, sr=sr)
    scores = [sum(envelope[int(f)] for f in frames[i::4] if int(f) < len(envelope)) for i in range(4)]
    phase = int(np.argmax(scores))
    return {'bpm': float(np.asarray(bpm).reshape(-1)[0]), 'beats': beats,
            'downbeats': beats[phase::4], 'downbeat_method': 'heuristic strongest phase, assumed 4/4'}


def preview(song: Song, target: Path) -> None:
    """Bounded-memory oscillator preview; not a VS1053 soundfont emulation."""
    import soundfile as sf
    sr = 22050
    rng = np.random.default_rng(0)
    with sf.SoundFile(target, 'w', samplerate=sr, channels=1, subtype='PCM_16') as stream:
        for offset in range(0, int((song.duration+.25)*sr), sr):
            t = (np.arange(sr)+offset)/sr
            wave = np.zeros(sr)
            for p in song.parts:
                for n in p.notes:
                    if n.end < t[0] or n.start > t[-1]:
                        continue
                    mask = (t >= n.start) & (t < n.end)
                    local = t[mask]-n.start
                    envelope = np.minimum(local/.008, 1)*np.minimum((n.end-t[mask])/.025, 1)
                    tone = (rng.normal(0, .25, len(local))*np.exp(-local*25) if p.drum else
                            np.sin(2*np.pi*440*2**((n.pitch-69)/12)*local))
                    wave[mask] += tone*envelope*(n.velocity/127)*.14
            stream.write(np.tanh(wave))
