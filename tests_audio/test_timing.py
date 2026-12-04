from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pytest
from audio_sev.timing import attack_curve, propose_attack, align_to_stems
from audio_sev.music import Note, Part, Song


@pytest.mark.parametrize('pitch,drum', [(60, False), (40, False), (36, True)])
def test_measured_attack_on_synthetic_delayed_note(pitch, drum):
    sr = 22050
    t = np.arange(sr)/sr
    signal = np.sin(2*np.pi*(70 if drum else 440*2**((pitch-69)/12))*t)
    signal *= np.minimum(t/.01, 1)
    if drum:
        signal *= np.exp(-t*20)
    y = np.r_[np.zeros(sr), signal, np.zeros(sr)]
    proposal = propose_attack(1.05, *attack_curve(y, sr, pitch, drum))
    assert proposal['status'] == 'measured_attack'
    assert abs(proposal['attack']-1.0) < .025
    assert proposal['shift_ms'] < -20


def test_silence_and_sustained_tone_are_not_snapped():
    sr = 22050
    y = np.zeros(sr*3)
    assert propose_attack(1, *attack_curve(y, sr, 60))['status'] == 'silent'
    t = np.arange(sr*3)/sr
    y = np.sin(2*np.pi*440*t)
    assert propose_attack(1, *attack_curve(y, sr, 69))['status'] == 'no_clear_attack'


def test_alignment_improves_known_offsets_and_preserves_unselected_part(tmp_path):
    import soundfile as sf
    sr = 22050
    y = np.zeros(sr*5)
    ground_truth = [1., 2., 3.]
    pitches = [60, 64, 67]
    notes = []
    for start, pitch in zip(ground_truth, pitches):
        t = np.arange(int(sr*.6))/sr
        wave = np.sin(2*np.pi*440*2**((pitch-69)/12)*t)*np.minimum(t/.01, 1)
        y[int(start*sr):int(start*sr)+len(t)] = wave
        notes.append(Note(start+.05, start+.55, pitch, 85))
    path = tmp_path/'other.wav'
    sf.write(path, y, sr)
    lead = Part('vocals', notes=[Note(.5, 4, 72)])
    song = Song([Part('other', notes=notes), lead], 5)
    result, report = align_to_stems(song, {'other': path})
    assert report['parts']['other']['moved'] == 3
    assert np.mean([abs(n.start-t) for n, t in zip(result.parts[0].notes, ground_truth)]) < .025
    assert result.parts[1] == lead
    assert [n.start for n in song.parts[0].notes] == [1.05, 2.05, 3.05]
    assert all(abs((n.end-n.start)-.5) < 1e-6 for n in result.parts[0].notes)


def test_alignment_rejects_unbounded_shifts():
    with pytest.raises(ValueError):
        align_to_stems(Song([], 1), {}, max_shift=.5)
