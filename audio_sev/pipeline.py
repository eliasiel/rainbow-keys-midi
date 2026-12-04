"""Resumable orchestration; a successful run always validates its final artifact."""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import logging
import shutil
import time
import importlib.metadata
from contextlib import contextmanager
from . import audio
from .music import Song, read_midi, write_midi, validate_song
from .processing import cleanup, optimize
from . import sev

LOG = logging.getLogger(__name__)
AUDIO_EXTENSIONS = {'.wav', '.mp3', '.flac', '.ogg', '.m4a', '.aac', '.aiff', '.aif', '.wma', '.opus'}
DEFAULTS = dict(quality='balanced', device='auto', quantize='off', output_dir='output',
                midi_only=False, stems=False, batch=False, skip_separation=False, resume=False,
                overwrite=False, keep_intermediates=True, preview=False, confidence=.2,
                min_note=.06, merge_gap=.025, min_pitch=0, max_pitch=127,
                normalize_velocity=False, max_polyphony=0, max_events=8000, overflow='simplify',
                separation_model='htdemucs', engines={}, programs={}, instruments=[], verbose=False,
                part_settings={}, reprocess=False, rhythm_source='mix')


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, value: dict) -> None:
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf-8')
    temp.replace(path)


class Cache:
    def __init__(self, directory: Path, enabled: bool):
        self.directory = directory
        self.enabled = enabled
        self.path = directory / 'cache.json'
        try:
            self.entries = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.entries = {}

    def get(self, key: str, signature: str) -> dict | None:
        entry = self.entries.get(key)
        if not self.enabled or not entry or entry['signature'] != signature:
            return None
        for rel, sha in entry['files'].items():
            file = self.directory / rel
            if not file.is_file() or digest(file) != sha:
                return None
        LOG.info('Reusing cached %s', key)
        return entry['value']

    def put(self, key: str, signature: str, value: dict, files: list[Path]) -> None:
        self.entries[key] = {'signature': signature, 'value': value,
                             'files': {str(p.relative_to(self.directory)): digest(p) for p in files}}
        write_json(self.path, self.entries)


def convert(source: Path, config: dict) -> Path:
    source = source.resolve()
    if not source.exists():
        raise ValueError(f'Input does not exist: {source}')
    reprocess = config.get('reprocess', False)
    if reprocess:
        inputs = [source/'metadata.json', source/'conversion_report.json', source/'intermediate/cache.json']
        if config.get('rhythm_source', 'mix') != 'mix':
            inputs.append(source/'intermediate/stems'/(config['rhythm_source']+'.wav'))
    else:
        inputs = sorted(p for p in source.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS) if config['stems'] else [source]
    if not inputs or any(not p.is_file() for p in inputs):
        raise ValueError('No supported input files; use --stems for a directory of stems or --batch for songs')
    if config['stems'] and any(p.stem.lower() not in audio.PROGRAMS for p in inputs):
        raise ValueError('Stem names must be vocals, bass, drums, other, piano, or guitar')
    if not reprocess and len({p.stem.lower() for p in inputs}) != len(inputs):
        raise ValueError('Duplicate stem names')
    is_midi = source.suffix.lower() in ('.mid', '.midi') and not config['stems'] and not reprocess
    if not reprocess and not is_midi and not config['stems'] and source.suffix.lower() not in AUDIO_EXTENSIONS:
        raise ValueError(f'Unsupported input file extension: {source.suffix}')
    out = Path(config['output_dir']).resolve() / source.stem
    if reprocess and out == source:
        raise ValueError('Reprocessing requires a separate output directory to preserve its source cache')
    # Never publish over an input or an existing source library file.
    if any(out / (source.stem+suffix) == p for p in inputs for suffix in ('.mid', '.sev')):
        raise ValueError('Output would overwrite an input file; choose another output directory')
    fingerprint = {str(p): digest(p) for p in inputs}
    effective = {k: v for k, v in config.items() if k not in ('output_dir', 'resume', 'overwrite', 'verbose', 'batch')}
    code_hash = {p.name: digest(p) for p in Path(__file__).parent.glob('*.py')}
    code_hash.update({str(p): digest(p) for p in [sev.ROOT/'tools/prep_song.py', sev.ROOT/'src/song_engine.py', sev.ROOT/'src/midi_parser.py', sev.ROOT/'src/song_mode.py']})
    dependencies = {}
    for package in ('mido', 'numpy', 'librosa', 'demucs', 'torch', 'torchaudio', 'basic-pitch', 'soundfile'):
        try:
            dependencies[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            dependencies[package] = None
    signature = hashlib.sha256(json.dumps([fingerprint, effective, code_hash, dependencies], sort_keys=True).encode()).hexdigest()
    metadata_path = out/'metadata.json'
    existing = {}
    if metadata_path.exists():
        existing = json.loads(metadata_path.read_text(encoding='utf-8'))
    report_path = out/'conversion_report.json'
    target = out / (source.stem + ('.mid' if config['midi_only'] else '.sev'))
    if out.exists() and any(out.iterdir()):
        if config['resume'] and existing.get('signature') == signature and report_path.exists():
            report = json.loads(report_path.read_text(encoding='utf-8'))
            if report.get('status') == 'passed' and all((out/p).is_file() and digest(out/p) == h for p, h in existing.get('outputs', {}).items()) and existing.get('outputs'):
                if not config['midi_only']:
                    sev.validate(target)
                else:
                    validate_song(read_midi(target))
                LOG.info('Validated completed conversion: %s', target)
                return target
        if not config['overwrite'] and not (config['resume'] and existing.get('signature') == signature):
            raise FileExistsError(f'Output exists or configuration changed: {out}; choose --overwrite or a new output directory')
    out.mkdir(parents=True, exist_ok=True)
    work = out/'intermediate'
    work.mkdir(exist_ok=True)
    midi_dir = work/'midi'
    midi_dir.mkdir(exist_ok=True)
    cache = Cache(work, config['resume'])
    report = {'status': 'running', 'warnings': [], 'errors': [], 'stage_seconds': {}, 'engines': {},
              'accuracy': 'Not measured for this input; requires ground-truth MIDI',
              'constraints': {'max_parts': 8, 'max_events': sev.song_engine.MAX_EVENTS,
                              'buffer_bytes': sev.song_engine.POOL_SIZE, 'timing_resolution_ms': 1,
                              'polyphony_limit': config['max_polyphony'] or 'No software limit found; hardware workload-dependent'}}
    metadata = {'signature': signature, 'input_files': fingerprint, 'config': config, 'dependencies': dependencies}
    write_json(metadata_path, metadata)

    @contextmanager
    def stage(name: str):
        LOG.info('%s', name)
        start = time.perf_counter()
        try:
            yield
        finally:
            report['stage_seconds'][name] = round(time.perf_counter()-start, 3)

    try:
        beats = []
        if reprocess:
            with stage('reuse_transcription'):
                original = json.loads((source/'conversion_report.json').read_text(encoding='utf-8'))
                original_meta = json.loads((source/'metadata.json').read_text(encoding='utf-8'))
                if original.get('status') != 'passed' or not original.get('engines'):
                    raise ValueError('--reprocess needs a successful audio conversion with retained transcription cache')
                previous_cache = Cache(source/'intermediate', True)
                parts = []
                for name in original['engines']:
                    key = 'transcribe_'+name
                    entry = previous_cache.get(key, original_meta['signature'])
                    if entry is None:
                        raise ValueError(f'Missing or corrupt source transcription cache for {name}')
                    previous_song = Song.from_dict(entry)
                    parts.extend(previous_song.parts)
                    stem_mid = midi_dir/(name+'.mid')
                    write_midi(previous_song, stem_mid)
                    cache.put(key, signature, entry, [stem_mid])
                song = Song(parts, original['music']['duration_seconds'])
                report['engines'] = original['engines']
                report['input_audio'] = original['input_audio']
                report['warnings'].extend(original['warnings'])
                report['transcription_source'] = str(source)
            with stage('rhythm'):
                rhythm = original['rhythm']
                if config.get('rhythm_source', 'mix') != 'mix':
                    rhythm = audio.rhythm(source/'intermediate/stems'/(config['rhythm_source']+'.wav'))
                report['rhythm'] = rhythm
                beats = rhythm['beats']
                song.tempos = [(0.0, round(60_000_000/(rhythm['bpm'] or 120)))]
        elif is_midi:
            with stage('read_midi'):
                song = read_midi(source)
            report['input_audio'] = None
            report['rhythm'] = {'bpm': 60_000_000/song.tempos[0][1], 'tempo_changes': song.tempos,
                                'source': 'MIDI tempo map'}
            if config['quantize'] != 'off':
                report['warnings'].append('MIDI quantization is skipped to preserve the supplied tempo map')
        else:
            with stage('preprocess'):
                decoded = {}
                infos = {}
                for p in inputs:
                    dest = work/'decoded'/(p.stem+'.wav')
                    key = 'decode_'+p.stem
                    info = cache.get(key, signature)
                    if info is None:
                        info = audio.decode(p, dest)
                        cache.put(key, signature, info, [dest])
                    decoded[p.stem.lower()] = dest
                    infos[p.stem.lower()] = info
                report['input_audio'] = infos
            durations = [v['duration_seconds'] for v in infos.values()]
            if max(durations)-min(durations) > .05:
                report['warnings'].append('Stem lengths differ; start offsets are preserved and shorter stems end earlier. Stems must share an original time origin.')
            rhythm_source = next(iter(decoded.values()))
            if config['stems']:
                stems = decoded
                rhythm_source = stems.get('drums', rhythm_source)
            elif config['skip_separation']:
                name = config['instruments'][0] if len(config['instruments']) == 1 else 'other'
                stems = {name: rhythm_source}
            else:
                with stage('separate'):
                    selected_device = audio.device(config['device'])
                    report['separation_device'] = selected_device
                    stored = cache.get('stems', signature)
                    if stored:
                        stems = {k: work/v for k, v in stored.items()}
                    else:
                        stems = audio.separate(rhythm_source, work/'demucs', config, selected_device)
                        normalized = {}
                        for name, p in stems.items():
                            dest = work/'stems'/(name+'.wav')
                            dest.parent.mkdir(exist_ok=True)
                            shutil.copyfile(p, dest)
                            normalized[name] = dest
                        stems = normalized
                        cache.put('stems', signature, {k: str(v.relative_to(work)) for k, v in stems.items()}, list(stems.values()))
            with stage('rhythm'):
                if config.get('rhythm_source', 'mix') != 'mix':
                    if config['rhythm_source'] not in stems:
                        raise ValueError('Requested rhythm source is not available among stems')
                    rhythm_source = stems[config['rhythm_source']]
                rhythm = cache.get('rhythm', signature)
                if rhythm is None:
                    rhythm = audio.rhythm(rhythm_source)
                    cache.put('rhythm', signature, rhythm, [])
                report['rhythm'] = rhythm
                beats = rhythm['beats']
                report['warnings'].append('Audio downbeats are a 4/4 phase heuristic; meter is not inferred reliably')
            parts = []
            for name, p in stems.items():
                if config['instruments'] and name not in config['instruments']:
                    continue
                default = 'drums' if name == 'drums' else ('pyin' if name in ('vocals', 'bass') else 'basic-pitch')
                if config['quality'] == 'fast' and default == 'basic-pitch':
                    default = 'spectral'
                engine = config['engines'].get(name, default)
                report['engines'][name] = engine
                with stage('transcribe_'+name):
                    stored = cache.get('transcribe_'+name, signature)
                    if stored:
                        part = Song.from_dict(stored).parts[0]
                    else:
                        part = audio.transcribe(p, name, engine, config)
                        part_song = Song([part], max(durations))
                        stem_mid = midi_dir/(name+'.mid')
                        write_midi(part_song, stem_mid)
                        cache.put('transcribe_'+name, signature, part_song.to_dict(), [stem_mid])
                    parts.append(part)
            if 'drums' in report['engines'].values():
                report['warnings'].append('Drums use spectral onset classification (kick/snare/closed hat); simultaneous hits and timbre ambiguity are limitations')
            if 'spectral' in report['engines'].values():
                report['warnings'].append('Spectral baseline may transcribe harmonics as false notes')
            song = Song(parts, max(durations), [(0.0, round(60_000_000/(rhythm['bpm'] or 120)))])
        report['warnings'].extend(song.warnings)
        report['unsupported_events'] = song.discarded
        report['raw_music'] = validate_song(song)
        report['track_synchronization'] = 'Absolute source time retained; no per-stem trimming or normalization of start offsets'
        report['detected_instruments'] = [{'name': p.name, 'gm_program': p.program,
                                            'drums': p.drum, 'assignment': 'stem label or supplied MIDI (not instrument recognition)'} for p in song.parts]
        if config['instruments'] and is_midi:
            song.parts = [p for p in song.parts if p.name in config['instruments']]
        if not any(p.notes for p in song.parts):
            raise ValueError('No notes found (silence, filtering, or transcription failure); no playable SEV can be generated')
        with stage('cleanup'):
            if is_midi:
                shutil.copyfile(source, midi_dir/'combined_raw.mid')
            else:
                write_midi(song, midi_dir/'combined_raw.mid', allow_channel_reuse=True)
            clean, removed = cleanup(song, config, beats)
            report['cleanup'] = removed
            write_midi(clean, midi_dir/'combined_clean.mid', allow_channel_reuse=True)
        with stage('optimize'):
            optimized, changes = optimize(clean, config, sev.song_engine.MAX_EVENTS)
            report['optimization'] = changes
            report['music'] = validate_song(optimized)
            if report['music']['peak_polyphony'] > 40:
                report['warnings'].append('More than 40 concurrent key-down notes; VS1053 sustained polyphony is workload-dependent. Consider --max-polyphony 24. Sustain/release tails can increase actual voices.')
            if not report['music']['notes']:
                raise ValueError('No notes remain after cleanup/optimization')
            optimized_mid = midi_dir/'rainbow_keys_optimized.mid'
            write_midi(optimized, optimized_mid)
            reloaded = read_midi(optimized_mid)
            if validate_song(reloaded)['notes'] != report['music']['notes']:
                raise ValueError('MIDI round-trip lost notes')
            report['midi_validation'] = 'passed'
        if not config['midi_only']:
            with stage('sev_conversion_and_validation'):
                report['sev_validation'] = sev.convert(optimized_mid)
        if config['preview']:
            with stage('preview'):
                audio.preview(optimized, work/'preview.wav')
            report['warnings'].append('Preview uses simple oscillators/noise; it is not a VS1053 instrument emulation')
        with stage('publish'):
            outputs = [(optimized_mid, out/(source.stem+'.mid'))]
            if not config['midi_only']:
                outputs.append((optimized_mid.with_suffix('.sev'), target))
            if config['preview']:
                outputs.append((work/'preview.wav', out/'preview.wav'))
            for src, dest in outputs:
                temp = dest.with_suffix(dest.suffix+'.tmp')
                shutil.copyfile(src, temp)
                temp.replace(dest)
            metadata['outputs'] = {p.name: digest(p) for _, p in outputs}
            report['output_sizes'] = {p.name: p.stat().st_size for _, p in outputs}
        report['status'] = 'passed'
        write_json(metadata_path, metadata)
        write_json(report_path, report)
        if not config['keep_intermediates']:
            # Only remove this run's explicitly owned workspace, never source files.
            if work.resolve().parent != out.resolve() or source == work or work in source.parents:
                raise ValueError('Unsafe intermediate cleanup path')
            shutil.rmtree(work)
        return target
    except Exception as exc:
        report['status'] = 'failed'
        report['errors'].append(f'{type(exc).__name__}: {exc}')
        write_json(report_path, report)
        raise
