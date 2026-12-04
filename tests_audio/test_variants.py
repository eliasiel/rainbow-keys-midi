from copy import deepcopy
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audio_sev.music import Note, Part, Song, validate_song
from audio_sev.pipeline import DEFAULTS
from audio_sev.variants import PRESETS, simplify_accompaniment, polish_accompaniment


def test_variants_keep_detected_pitches_and_other_parts():
    raw = Part('other', notes=[Note(i*.12, i*.12+.3, 48+i % 24, confidence=.7) for i in range(40)])
    lead = Part('vocals', notes=[Note(.23, 3.8, 75, 100)])
    source = Song([raw, lead], 6)
    original = deepcopy(source)
    counts = []
    for settings in PRESETS.values():
        result, report = simplify_accompaniment(source, raw, [i*.5 for i in range(12)], DEFAULTS, settings)
        assert result.parts[1] == lead
        assert {n.pitch for n in result.parts[0].notes} <= {n.pitch for n in raw.notes}
        assert not report['chord_generation']
        assert validate_song(Song([result.parts[0]], 6))['peak_polyphony'] <= settings['max_polyphony']
        counts.append(len(result.parts[0].notes))
    assert counts[0] > counts[1] > counts[2]
    assert source == original


def test_thinning_prefers_long_strong_note_over_short_weak_note():
    raw = Part('other', notes=[Note(.5, .7, 60, confidence=.45), Note(.53, 1, 64, confidence=.9)])
    result, _ = simplify_accompaniment(Song([raw], 2), raw, [0, .5, 1, 1.5], DEFAULTS, PRESETS['medium'])
    assert len(result.parts[0].notes) == 1
    assert result.parts[0].notes[0].pitch == 64


def test_polish_preserves_onsets_and_strong_leaps():
    piano = Part('other', notes=[Note(.1, 2, 60, 80), Note(.7, .9, 84, 90),
                                 Note(1, 1.1, 62, 52), Note(2, 2.8, 30, 80)])
    lead = Part('vocals', notes=[Note(.2, 2.8, 70, 95)])
    song = Song([piano, lead], 3)
    original = deepcopy(song)
    result, report = polish_accompaniment(song, [0, .4, .8, 1.2, 1.6, 2, 2.4, 2.8])
    assert song == original
    assert result.parts[1] == lead
    assert [(n.start, n.pitch) for n in result.parts[0].notes] == [(.1, 60), (.7, 84)]
    assert abs(result.parts[0].notes[0].end-1.3) < 1e-6
    assert report['changes']['long_holds_shortened'] == 1


def test_polish_removes_only_weak_brief_pitch_excursions():
    part = Part('other', notes=[Note(0, .4, 60, 70), Note(.5, .8, 84, 55), Note(1, 1.4, 62, 70)])
    result, report = polish_accompaniment(Song([part], 2), [0, .5, 1, 1.5])
    assert [n.pitch for n in result.parts[0].notes] == [60, 62]
    assert report['changes']['weak_isolated_pitch_excursions_removed'] == 1
