#!/usr/bin/env python3
"""Convert local audio or MIDI into playable Rainbow Keys SEV files."""
from __future__ import annotations
import argparse
import json
import logging
from pathlib import Path
import sys
import os


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input', type=Path)
    p.add_argument('--config', type=Path, help='JSON configuration; CLI options take precedence')
    p.add_argument('--quality', choices=['fast', 'balanced', 'high', 'melody'])
    p.add_argument('--device', choices=['auto', 'cpu', 'cuda'])
    p.add_argument('--quantize', choices=['off', 'auto', '1', '2', '4', '8'])
    p.add_argument('--output-dir')
    for name in ['midi-only', 'stems', 'batch', 'skip-separation', 'resume', 'overwrite', 'preview', 'verbose', 'normalize-velocity']:
        p.add_argument('--'+name, action='store_true', default=None)
    p.add_argument('--keep-intermediates', action=argparse.BooleanOptionalAction, default=None)
    p.add_argument('--engine', action='append', metavar='STEM=ENGINE')
    p.add_argument('--program', action='append', metavar='STEM=GM_PROGRAM', help='Zero-based GM program (0..127)')
    p.add_argument('--instruments', help='Comma-separated stems or MIDI track names')
    p.add_argument('--separation-model')
    p.add_argument('--reprocess', action='store_true', default=None, help='Input is a previous audio conversion folder; reuse raw cached notes')
    p.add_argument('--rhythm-source', choices=['mix', 'drums', 'bass', 'other', 'vocals'])
    p.add_argument('--overflow', choices=['simplify', 'error'])
    for name in ['confidence', 'min-note', 'merge-gap']:
        p.add_argument('--'+name, type=float)
    for name in ['min-pitch', 'max-pitch', 'max-polyphony', 'max-events']:
        p.add_argument('--'+name, type=int)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        from audio_sev.pipeline import DEFAULTS, AUDIO_EXTENSIONS, convert, write_json
        cfg = dict(DEFAULTS, engines={}, programs={}, instruments=[], part_settings={})
        if args.config:
            loaded = json.loads(args.config.read_text(encoding='utf-8'))
            unknown = set(loaded)-set(cfg)
            if unknown:
                raise ValueError(f'Unknown configuration keys: {sorted(unknown)}')
            cfg.update(loaded)
        cfg.update({k: v for k, v in vars(args).items() if k in cfg and v is not None})
        for opt, field in [('engine', 'engines'), ('program', 'programs')]:
            for value in getattr(args, opt) or []:
                key, val = value.split('=', 1)
                cfg[field][key] = int(val) if field == 'programs' else val
        if isinstance(cfg['instruments'], str):
            cfg['instruments'] = cfg['instruments'].split(',')
        if cfg['quality'] not in ('fast', 'balanced', 'high', 'melody') or cfg['device'] not in ('auto', 'cpu', 'cuda') or cfg['quantize'] not in ('off', 'auto', '1', '2', '4', '8'):
            raise ValueError('Invalid quality, device, or quantize configuration')
        if cfg['quality'] == 'melody' and not cfg['max_polyphony']:
            cfg['max_polyphony'] = 8  # Musical preset, not a claimed hardware limit.
        if not (0 <= cfg['confidence'] <= 1 and 0 <= cfg['min_note'] and 0 <= cfg['merge_gap'] and
                0 <= cfg['min_pitch'] <= cfg['max_pitch'] <= 127 and 0 <= cfg['max_polyphony'] and
                4 <= cfg['max_events'] <= 8000 and all(0 <= v <= 127 for v in cfg['programs'].values())):
            raise ValueError('Invalid numeric configuration range')
        if any(v not in ('pyin', 'crepe', 'basic-pitch', 'spectral', 'drums') for v in cfg['engines'].values()):
            raise ValueError('Unknown engine; choose pyin, crepe, basic-pitch, spectral, or drums')
        if cfg['batch'] and cfg['stems']:
            raise ValueError('--batch and --stems are mutually exclusive')
        if cfg['reprocess'] and (cfg['batch'] or cfg['stems']):
            raise ValueError('--reprocess cannot be combined with --batch or --stems')
        from audio_sev.processing import validate_part_settings
        validate_part_settings(cfg['part_settings'])
        if cfg['device'] == 'cpu':
            os.environ['CUDA_VISIBLE_DEVICES'] = '-1'
        logging.basicConfig(level=logging.DEBUG if cfg['verbose'] else logging.INFO,
                            format='%(asctime)s %(levelname)s %(name)s: %(message)s')
        if cfg['batch']:
            if not args.input.is_dir():
                raise ValueError('--batch requires a directory')
            paths = sorted(p for p in args.input.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS | {'.mid', '.midi'})
            if not paths:
                raise ValueError('No supported files in batch directory')
            if len({p.stem.casefold() for p in paths}) != len(paths):
                raise ValueError('Batch contains duplicate output names (e.g. song.mid and song.mp3); use separate output directories')
        else:
            paths = [args.input]
        results = []
        for path in paths:
            try:
                target = convert(path, cfg)
                print(f'SUCCESS: {target}')
                results.append({'input': str(path), 'output': str(target), 'status': 'passed'})
            except Exception as exc:
                logging.error('%s: %s', path, exc, exc_info=bool(cfg['verbose']))
                results.append({'input': str(path), 'status': 'failed', 'error': str(exc)})
        if cfg['batch']:
            out = Path(cfg['output_dir'])
            out.mkdir(parents=True, exist_ok=True)
            write_json(out/'batch_report.json', {'results': results})
        return int(any(r['status'] == 'failed' for r in results))
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
