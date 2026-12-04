from copy import deepcopy
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audio_sev.harmony import chordify
from audio_sev.music import Song, Part, Note


def test_complete_chord_blocks_and_other_parts_unchanged():
    piano = Part('other', notes=[Note(start, start+2, pitch) for start, pitches in
                                 [(0, [60, 64, 67]), (2, [57, 60, 64])] for pitch in pitches])
    lead = Part('vocals', notes=[Note(.2, 1.7, 72)])
    source = Song([piano, lead], 4)
    original = deepcopy(source)
    result, report = chordify(source, [0, .5, 1, 1.5, 2, 2.5, 3, 3.5])
    assert source == original
    assert result.parts[1] == lead
    assert [c['chord'] for c in report['chords']] == ['C', 'Am']
    assert len(result.parts[0].notes) == 6
    for start in [0, 2]:
        notes = [n for n in result.parts[0].notes if n.start == start]
        assert len(notes) == 3 and len({n.end for n in notes}) == 1
        assert all(48 <= n.pitch <= 72 for n in notes)


def test_silence_does_not_generate_chords():
    result, report = chordify(Song([Part('other')], 3), [0, .5, 1, 1.5, 2, 2.5])
    assert result.parts[0].notes == []
    assert report['chord_changes'] == 0
