"""Create three non-chord piano simplifications from retained transcription."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_sev.variants import PRESETS, simplify_accompaniment
from audio_sev.music import Song, read_midi, write_midi, validate_song
from audio_sev.pipeline import Cache, DEFAULTS, digest, write_json
from audio_sev.sev import convert
from audio_sev.audio import preview


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('conversion', type=Path, help='Existing conversion folder whose other parts will be retained')
    parser.add_argument('--transcription-source', type=Path, required=True, help='Original conversion folder with raw confidence cache')
    parser.add_argument('--part', default='other')
    parser.add_argument('--output-dir', type=Path, default=Path('output_piano_variants'))
    args = parser.parse_args()
    source_midi = args.conversion/(args.conversion.name+'.mid')
    source = read_midi(source_midi)
    rhythm = json.loads((args.conversion/'conversion_report.json').read_text(encoding='utf-8'))['rhythm']
    meta = json.loads((args.transcription_source/'metadata.json').read_text(encoding='utf-8'))
    value = Cache(args.transcription_source/'intermediate', True).get('transcribe_'+args.part, meta['signature'])
    if value is None:
        raise ValueError('Original raw transcription cache missing or failed integrity check')
    raw = Song.from_dict(value).parts[0]
    root = args.output_dir/source_midi.stem
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f'Output already exists: {root}; select another output directory')
    summary = {'source_midi': str(source_midi.resolve()), 'source_sha256': digest(source_midi),
               'raw_transcription_source': str(args.transcription_source.resolve()),
               'part': args.part, 'variants': {}, 'quality_verified_by_listening': False}
    for name, settings in PRESETS.items():
        result, report = simplify_accompaniment(source, raw, rhythm['beats'], DEFAULTS, settings)
        folder = root/name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder/(source_midi.stem+'_'+name+'.mid')
        write_midi(result, path)
        report['music'] = validate_song(result)
        report['sev_validation'] = convert(path)
        restored = read_midi(path)
        for before, after in zip(source.parts, restored.parts):
            if before.name == args.part:
                continue
            if before.name != after.name or len(before.notes) != len(after.notes):
                raise ValueError('Unexpected changes to other tracks')
            for a, b in zip(before.notes, after.notes):
                if (a.pitch, a.velocity) != (b.pitch, b.velocity) or max(abs(a.start-b.start), abs(a.end-b.end)) > .001:
                    raise ValueError('Unexpected note changes to other tracks')
        preview(result, folder/'preview.wav')
        # A solo preview makes it easier to hear the piano rather than the lead.
        preview(Song([next(p for p in result.parts if p.name == args.part)], result.duration, result.tempos), folder/'piano_only.wav')
        report['unchanged_parts_verified'] = True
        report['status'] = 'passed'
        write_json(folder/'report.json', report)
        summary['variants'][name] = {'notes': report['final_notes'], 'settings': settings,
                                     'midi': str(path.resolve()), 'preview': str((folder/'preview.wav').resolve())}
        print(f'{name}: {report["final_notes"]} piano notes; validated {path}')
    write_json(root/'comparison.json', summary)


if __name__ == '__main__':
    main()
