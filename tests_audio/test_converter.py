from copy import deepcopy
import json
from pathlib import Path
import struct
import subprocess
import sys

import mido
import numpy as np
import pytest
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_sev.music import Note, Part, Song, read_midi, write_midi
from audio_sev.pipeline import DEFAULTS, convert
from audio_sev.processing import cleanup, optimize
from audio_sev import audio, sev


def config(tmp_path, **kwargs):
    return dict(deepcopy(DEFAULTS), output_dir=str(tmp_path/'out'), **kwargs)


def example():
    return Song([Part('vocals', 53, notes=[Note(.5, 1, 60), Note(1.25, 2, 64)]),
                 Part('bass', 33, notes=[Note(.5, 2, 36)]),
                 Part('drums', drum=True, notes=[Note(.5, .6, 36)])],
                3, [(0, 500000), (1, 750000), (2, 400000)])


def test_midi_roundtrip_tempo_and_sync(tmp_path):
    path = tmp_path/'song.mid'
    write_midi(example(), path)
    loaded = read_midi(path)
    assert loaded.duration == pytest.approx(3, abs=.0001)
    assert [t[1] for t in loaded.tempos] == [500000, 750000, 400000]
    assert [p.notes[0].start for p in loaded.parts] == pytest.approx([.5]*3, abs=.0001)
    for original, restored in zip(example().parts, loaded.parts):
        assert [(n.pitch, n.velocity) for n in original.notes] == [(n.pitch, n.velocity) for n in restored.notes]
        assert [n.end for n in original.notes] == pytest.approx([n.end for n in restored.notes], abs=.0001)


def test_midi_sev_uses_firmware_parser(tmp_path):
    path = tmp_path/'song.mid'
    write_midi(example(), path)
    target = convert(path, config(tmp_path))
    data = sev.validate(target)
    assert data['parts'] == 3
    assert data['duration_ms'] == 3000
    events = [struct.unpack_from('<IBBBBB', target.read_bytes(), 48+i*9) for i in range(data['events'])]
    assert [(e[0], e[3]) for e in events if e[1] == 0] == [(500, 60), (500, 36), (500, 36), (1250, 64)]
    assert (tmp_path/'out/song/intermediate/midi/combined_raw.mid').exists()


def test_corrupt_sev_and_midi(tmp_path):
    bad = tmp_path/'bad.mid'
    bad.write_bytes(b'not midi')
    with pytest.raises(Exception):
        convert(bad, config(tmp_path))
    assert json.loads((tmp_path/'out/bad/conversion_report.json').read_text())['status'] == 'failed'
    bad = tmp_path/'bad.sev'
    bad.write_bytes(b'SEVT')
    with pytest.raises(ValueError):
        sev.validate(bad)


def test_strict_sev_stuck_notes(tmp_path):
    path = tmp_path/'bad.sev'
    path.write_bytes(sev.song_engine.write_sev_bytes([(0, 0, 0, 60, 90, 0)], 100, 1))
    with pytest.raises(ValueError, match='stuck'):
        sev.validate(path)


def test_cleanup_overlaps_fragments_filters(tmp_path):
    song = Song([Part('vocals', notes=[Note(0, .5, 60), Note(.51, 1, 60),
                                      Note(.9, 1.5, 60), Note(2, 2.01, 80), Note(3, 4, 90, confidence=.01)])], 4)
    result, counts = cleanup(song, config(tmp_path), [])
    assert counts == {'fragments_merged': 1, 'overlap_corrected': 1, 'filtered': 2}
    assert result.parts[0].notes[0].end == .9


def test_budget_keeps_song_end(tmp_path):
    song = Song([Part('vocals', notes=[Note(i, i+.5, 60) for i in range(100)])], 100)
    optimized, counts = optimize(song, config(tmp_path, max_events=60), 8000)
    assert len(optimized.parts[0].notes) <= 29
    assert max(n.start for n in optimized.parts[0].notes) >= 90
    assert optimized.duration == 100
    with pytest.raises(ValueError):
        optimize(song, config(tmp_path, max_events=60, overflow='error'), 8000)


def test_polyphony_priority(tmp_path):
    result, counts = optimize(example(), config(tmp_path, max_polyphony=1), 8000)
    assert [p.name for p in result.parts] == ['vocals']
    assert counts['polyphony_dropped'] == 2


def test_cache_resume_and_overwrite(tmp_path):
    path = tmp_path/'song.mid'
    write_midi(example(), path)
    target = convert(path, config(tmp_path))
    original = target.stat().st_mtime_ns
    assert convert(path, config(tmp_path, resume=True)) == target
    assert target.stat().st_mtime_ns == original
    with pytest.raises(FileExistsError):
        convert(path, config(tmp_path))
    with pytest.raises(FileExistsError):
        convert(path, config(tmp_path, resume=True, confidence=.5))
    target.write_bytes(b'corrupt')
    convert(path, config(tmp_path, resume=True))
    sev.validate(target)


def test_unsupported_events_reported(tmp_path):
    path = tmp_path/'song.mid'
    write_midi(example(), path)
    mid = mido.MidiFile(path)
    mid.tracks[1].insert(0, mido.Message('pitchwheel', pitch=1000))
    mid.save(path)
    convert(path, config(tmp_path))
    report = json.loads((tmp_path/'out/song/conversion_report.json').read_text())
    assert report['unsupported_events'] == {'pitchwheel': 1}


def synth(path, pitches, noise=0):
    sr = 22050
    y = np.random.default_rng(1).normal(0, noise, sr*3)
    t = np.arange(sr)/sr
    envelope = np.minimum(t/.02, 1)*np.minimum((1-t)/.02, 1)
    for pitch in pitches:
        y[sr//2:sr//2+sr] += .2*envelope*np.sin(2*np.pi*440*2**((pitch-69)/12)*t)
    sf.write(path, y, sr)


@pytest.mark.parametrize('name,engine,pitches', [('vocals', 'pyin', [69]), ('bass', 'pyin', [40]), ('other', 'spectral', [60, 64, 67])])
def test_transcription(tmp_path, name, engine, pitches):
    path = tmp_path/'tone.wav'
    synth(path, pitches)
    part = audio.transcribe(path, name, engine, config(tmp_path))
    clean, _ = cleanup(Song([part], 3), config(tmp_path), [])
    assert set(pitches).issubset({n.pitch for n in clean.parts[0].notes})
    assert all(abs(n.start-.5) < .12 for n in clean.parts[0].notes if n.pitch in pitches)


def test_silence_and_noise(tmp_path):
    path = tmp_path/'silence.wav'
    sf.write(path, np.zeros(22050), 22050)
    assert not audio.transcribe(path, 'vocals', 'pyin', config(tmp_path)).notes
    with pytest.raises(ValueError, match='No notes'):
        convert(path, config(tmp_path, skip_separation=True, quality='fast'))
    synth(path, [69], noise=.005)
    notes = audio.transcribe(path, 'vocals', 'pyin', config(tmp_path)).notes
    assert any(n.pitch == 69 and n.confidence > .5 for n in notes)


def test_percussion(tmp_path):
    sr = 22050
    y = np.zeros(sr*3)
    for sec in [.5, 1, 1.5, 2]:
        t = np.arange(sr//8)/sr
        y[int(sec*sr):int(sec*sr)+len(t)] += np.sin(2*np.pi*70*t)*np.exp(-t*40)
    path = tmp_path/'drums.wav'
    sf.write(path, y, sr)
    p = audio.transcribe(path, 'drums', 'drums', config(tmp_path))
    assert len(p.notes) == 4
    assert all(n.pitch == 36 for n in p.notes)


def test_audio_mp3_end_to_end_and_preview(tmp_path):
    import imageio_ffmpeg
    wav = tmp_path/'original.wav'
    synth(wav, [60, 64, 67])
    mp3 = tmp_path/'chord.mp3'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-y', '-i', str(wav), str(mp3)], check=True)
    target = convert(mp3, config(tmp_path, skip_separation=True, quality='fast', preview=True))
    assert sev.validate(target)['events'] > 0
    assert (target.parent/'preview.wav').exists()


def test_batch_cli(tmp_path):
    inputs = tmp_path/'inputs'
    inputs.mkdir()
    write_midi(example(), inputs/'one.mid')
    (inputs/'broken.mid').write_bytes(b'broken')
    result = subprocess.run([sys.executable, str(ROOT/'audio_to_sev.py'), str(inputs), '--batch', '--output-dir', str(tmp_path/'out')], capture_output=True, text=True)
    assert result.returncode == 1
    assert (tmp_path/'out/one/one.sev').exists()
    assert len(json.loads((tmp_path/'out/batch_report.json').read_text())['results']) == 2


def test_stems_synchronization(tmp_path):
    stems = tmp_path/'stems'
    stems.mkdir()
    synth(stems/'vocals.wav', [69])
    synth(stems/'bass.wav', [40])
    target = convert(stems, config(tmp_path, stems=True))
    notes = read_midi(target.with_suffix('.mid')).parts
    assert abs(notes[0].notes[0].start-notes[1].notes[0].start) < .05


def test_midi_only_and_remove_intermediates(tmp_path):
    path = tmp_path/'song.mid'
    write_midi(example(), path)
    target = convert(path, config(tmp_path, midi_only=True, keep_intermediates=False))
    assert target.suffix == '.mid'
    assert not target.with_suffix('.sev').exists()
    assert not (target.parent/'intermediate').exists()


def test_resume_failed_stage_reuses_transcription(tmp_path, monkeypatch):
    path = tmp_path/'tone.wav'
    synth(path, [69])
    cfg = config(tmp_path, skip_separation=True, quality='fast', resume=True)
    real = sev.convert
    monkeypatch.setattr(sev, 'convert', lambda path: (_ for _ in ()).throw(RuntimeError('interrupted')))
    with pytest.raises(RuntimeError, match='interrupted'):
        convert(path, cfg)
    monkeypatch.setattr(sev, 'convert', real)
    monkeypatch.setattr(audio, 'transcribe', lambda *args: (_ for _ in ()).throw(AssertionError('must use cache')))
    target = convert(path, cfg)
    assert sev.validate(target)['status'] == 'passed'


def test_cc_program_and_duration_preserved(tmp_path):
    song = example()
    song.parts[0].controls = [(1.1, 'program_change', 24, 0), (.2, 'control_change', 7, 95)]
    path = tmp_path/'controls.mid'
    write_midi(song, path)
    target = convert(path, config(tmp_path))
    report = sev.validate(target)
    events = [struct.unpack_from('<IBBBBB', target.read_bytes(), 48+i*9) for i in range(report['events'])]
    assert (0, 2, 0, 53, 0, 0) in events
    assert (1100, 2, 0, 24, 0, 0) in events
    assert (200, 3, 0, 7, 95, 0) in events
    assert target.read_bytes()[-10] == 5  # strings family, not a spurious piano


def test_part_limit_and_corrupt_event_bounds(tmp_path):
    song = Song([Part(str(i), notes=[Note(0, 1, 50+i)]) for i in range(10)], 2)
    optimized, counts = optimize(song, config(tmp_path), 8000)
    assert len(optimized.parts) == 8
    assert counts['parts_dropped'] == 2
    path = tmp_path/'invalid.sev'
    path.write_bytes(sev.song_engine.write_sev_bytes([(0, 0, 0, 60, 90, 0), (100, 1, 0, 60, 0, 0)], 50, 1))
    with pytest.raises(ValueError, match='Invalid SEV event'):
        sev.validate(path)


def test_quantize_uses_detected_beat_phase(tmp_path):
    song = Song([Part('vocals', notes=[Note(.49, .99, 60)])], 2)
    result, changes = cleanup(song, config(tmp_path, quantize='auto'), [.1, .6, 1.1, 1.6])
    assert result.parts[0].notes[0].start == pytest.approx(.475)
    assert changes['quantized'] == 1


def test_many_input_tracks_reduce_before_final_midi(tmp_path):
    song = Song([Part(str(i), notes=[Note(0, 1, 40+i)]) for i in range(20)], 2)
    path = tmp_path/'many.mid'
    write_midi(song, path, allow_channel_reuse=True)
    target = convert(path, config(tmp_path))
    assert sev.validate(target)['parts'] == 8
    assert (target.parent/'intermediate/midi/combined_raw.mid').read_bytes() == path.read_bytes()


def test_part_cleanup_preserves_lead_and_limits_accompaniment(tmp_path):
    lead = Part('vocals', notes=[Note(.49, .99, 72, confidence=.25)])
    other = Part('other', notes=[Note(.49, .99, 60+i, confidence=c) for i, c in enumerate([.2, .5, .6, .7, .8])])
    song = Song([lead, other], 2)
    cfg = config(tmp_path, part_settings={'other': {'confidence': .35, 'max_polyphony': 3, 'quantize': 'auto'}})
    result, counts = cleanup(song, cfg, [0, .5, 1, 1.5])
    assert result.parts[0].notes == lead.notes
    assert len(result.parts[1].notes) == 3
    assert all(n.start == .5 for n in result.parts[1].notes)
    assert counts['part_polyphony_dropped'] == 1
    assert counts['timing_edges_moved'] == 8


def test_reprocess_reuses_raw_confidence_and_protects_original(tmp_path, monkeypatch):
    path = tmp_path/'tone.wav'
    synth(path, [60, 64, 67])
    target = convert(path, config(tmp_path, skip_separation=True, quality='fast'))
    original = target.read_bytes()
    monkeypatch.setattr(audio, 'transcribe', lambda *args: (_ for _ in ()).throw(AssertionError('reprocess must not transcribe')))
    cfg = config(tmp_path, reprocess=True, part_settings={'other': {'max_polyphony': 2}})
    cfg['output_dir'] = str(tmp_path/'refined')
    refined = convert(target.parent, cfg)
    assert target.read_bytes() == original
    assert sev.validate(refined)['status'] == 'passed'
    assert len(read_midi(refined.with_suffix('.mid')).parts[0].notes) == 2
    cfg['output_dir'] = str(tmp_path/'out')
    with pytest.raises(ValueError, match='separate output'):
        convert(target.parent, cfg)


def test_invalid_part_settings():
    from audio_sev.processing import validate_part_settings
    with pytest.raises(ValueError):
        validate_part_settings({'other': {'max_polyphony': -1}})
    with pytest.raises(ValueError):
        validate_part_settings({'other': {'confidence': 2}})
