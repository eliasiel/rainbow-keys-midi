"""Replace one MIDI accompaniment part with sustained, beat-aligned triads."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_sev.harmony import chordify
from audio_sev.music import read_midi, write_midi, validate_song
from audio_sev.audio import preview
from audio_sev.sev import convert
from audio_sev.pipeline import write_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('midi', type=Path)
    parser.add_argument('--rhythm-report', type=Path, required=True)
    parser.add_argument('--harmony-audio', type=Path)
    parser.add_argument('--part', default='other')
    parser.add_argument('--beats-per-chord', type=int, default=4)
    parser.add_argument('--output-dir', type=Path, default=Path('output_chords'))
    args = parser.parse_args()
    folder = args.output_dir/args.midi.stem
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f'Output already exists: {folder}; choose a new output directory')
    source = read_midi(args.midi)
    rhythm = json.loads(args.rhythm_report.read_text(encoding='utf-8'))['rhythm']
    result, report = chordify(source, rhythm['beats'], args.part, args.beats_per_chord, args.harmony_audio)
    # The transformation itself must leave every other part exactly intact.
    assert [p for p in source.parts if p.name != args.part] == [p for p in result.parts if p.name != args.part]
    folder.mkdir(parents=True, exist_ok=True)
    midi = folder/(args.midi.stem+'.mid')
    write_midi(result, midi)
    report['music'] = validate_song(result)
    report['sev_validation'] = convert(midi)
    restored = read_midi(midi)
    for before, after in zip(source.parts, restored.parts):
        if before.name == args.part:
            continue
        assert len(before.notes) == len(after.notes)
        for a, b in zip(before.notes, after.notes):
            assert (a.pitch, a.velocity) == (b.pitch, b.velocity)
            assert abs(a.start-b.start) <= .001 and abs(a.end-b.end) <= .001
    preview(result, folder/'preview.wav')
    report['unchanged_parts_verified'] = True
    report['status'] = 'passed'
    write_json(folder/'chord_report.json', report)
    print(json.dumps({k: v for k, v in report.items() if k not in ('chords', 'music')}, indent=2))
    print(midi)


if __name__ == '__main__':
    main()
