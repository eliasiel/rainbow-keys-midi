"""Polish a selected MIDI accompaniment while preserving other instrument parts."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_sev.variants import polish_accompaniment
from audio_sev.music import read_midi, write_midi, validate_song, Song
from audio_sev.pipeline import digest, write_json
from audio_sev.audio import preview
from audio_sev.sev import convert


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('midi', type=Path)
    parser.add_argument('--rhythm-report', type=Path, required=True)
    parser.add_argument('--part', default='other')
    parser.add_argument('--minimum-pitch', type=int, default=36)
    parser.add_argument('--max-hold-beats', type=float, default=3)
    parser.add_argument('--weak-velocity', type=int, default=55)
    parser.add_argument('--weak-duration', type=float, default=.23)
    parser.add_argument('--output-dir', type=Path, default=Path('output_medium_clean'))
    args = parser.parse_args()
    folder = args.output_dir/args.midi.stem
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f'Output exists: {folder}; select a new output directory')
    source = read_midi(args.midi)
    beats = json.loads(args.rhythm_report.read_text(encoding='utf-8'))['rhythm']['beats']
    result, report = polish_accompaniment(source, beats, args.part, args.minimum_pitch,
                                          args.max_hold_beats, args.weak_velocity, args.weak_duration)
    report.update(source_midi=str(args.midi.resolve()), source_sha256=digest(args.midi))
    if [p for p in source.parts if p.name != args.part] != [p for p in result.parts if p.name != args.part]:
        raise ValueError('Other instrument parts were modified')
    folder.mkdir(parents=True, exist_ok=True)
    midi = folder/(args.midi.stem+'_clean.mid')
    write_midi(result, midi)
    restored = read_midi(midi)
    for before in source.parts:
        if before.name == args.part:
            continue
        after = next(p for p in restored.parts if p.name == before.name)
        if len(before.notes) != len(after.notes):
            raise ValueError('Other tracks lost notes during MIDI serialization')
        for a, b in zip(before.notes, after.notes):
            if (a.pitch, a.velocity) != (b.pitch, b.velocity) or max(abs(a.start-b.start), abs(a.end-b.end)) > .001:
                raise ValueError('Other tracks changed during MIDI serialization')
    report['music'] = validate_song(restored)
    report['sev_validation'] = convert(midi)
    preview(result, folder/'preview.wav')
    preview(Song([next(p for p in result.parts if p.name == args.part)], result.duration, result.tempos), folder/'piano_only.wav')
    report['other_parts_verified_unchanged'] = True
    report['status'] = 'passed'
    write_json(folder/'report.json', report)
    print(json.dumps(report, indent=2))
    print(midi)


if __name__ == '__main__':
    main()
