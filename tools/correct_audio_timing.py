"""Audit/correct MIDI attack alignment against its original separated stems."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio_sev.music import read_midi, write_midi, validate_song
from audio_sev.timing import align_to_stems
from audio_sev.pipeline import digest, write_json
from audio_sev.sev import convert
from audio_sev.audio import preview


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('midi', type=Path)
    p.add_argument('--stems', type=Path, required=True)
    p.add_argument('--parts', default='other,bass,drums')
    p.add_argument('--max-shift-ms', type=float, default=75)
    p.add_argument('--output-dir', type=Path, default=Path('output_timing_corrected'))
    args = p.parse_args()
    out = args.output_dir/args.midi.stem
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f'Output exists: {out}')
    stems = {name: args.stems/(name+'.wav') for name in args.parts.split(',')}
    if not all(path.is_file() for path in stems.values()):
        raise ValueError('Requested audio stems are missing')
    source = read_midi(args.midi)
    revised, report = align_to_stems(source, stems, args.max_shift_ms/1000)
    report['source_midi'] = str(args.midi.resolve())
    report['source_hash'] = digest(args.midi)
    report['audio_sources'] = {name: {'path': str(path.resolve()), 'sha256': digest(path)} for name, path in stems.items()}
    out.mkdir(parents=True, exist_ok=True)
    dest = out/(args.midi.stem+'_timed.mid')
    write_midi(revised, dest)
    restored = read_midi(dest)
    for a, b in zip(source.parts, restored.parts):
        if a.name != b.name or Counter((n.pitch, n.velocity) for n in a.notes) != Counter((n.pitch, n.velocity) for n in b.notes):
            raise ValueError('Timing correction changed note identities')
        if a.name not in stems and any(abs(x.start-y.start) > .001 or abs(x.end-y.end) > .001 for x, y in zip(a.notes, b.notes)):
            raise ValueError('An unrequested part changed')
    report['music'] = validate_song(restored)
    report['sev_validation'] = convert(dest)
    preview(revised, out/'preview.wav')
    preview(source, out/'before.wav')
    if report['changes']:
        with (out/'timing_changes.csv').open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(report['changes'][0]))
            writer.writeheader()
            writer.writerows(report['changes'])
        # An identical excerpt before/after, separated by one second of silence.
        import numpy as np
        import soundfile as sf
        weighted = Counter()
        for change in report['changes']:
            weighted[int(change['old_start']//10)] += abs(change['shift_ms'])
        start = weighted.most_common(1)[0][0]*10
        before, sr = sf.read(out/'before.wav', start=start*22050, stop=(start+10)*22050)
        after, _ = sf.read(out/'preview.wav', start=start*22050, stop=(start+10)*22050)
        sf.write(out/'before_after_excerpt.wav', np.r_[before, np.zeros(sr), after], sr)
        report['comparison_excerpt'] = {'song_start_seconds': start, 'length_seconds': 10,
                                         'order': 'before, one second silence, after'}
    report['status'] = 'passed'
    write_json(out/'timing_report.json', report)
    print(json.dumps({k: v for k, v in report.items() if k not in ('changes', 'audio_sources')}, indent=2))
    print(dest)


if __name__ == '__main__':
    main()
