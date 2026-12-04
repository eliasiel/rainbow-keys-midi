"""Conservative cleanup and explicit, whole-song firmware budgeting."""
from __future__ import annotations
from copy import deepcopy
from collections import Counter
import numpy as np
from .music import Song


def validate_part_settings(settings: dict) -> None:
    if not isinstance(settings, dict):
        raise ValueError('part_settings must map part names to setting objects')
    allowed = {'confidence', 'min_note', 'merge_gap', 'max_polyphony', 'quantize'}
    for name, values in settings.items():
        if not isinstance(values, dict) or set(values)-allowed:
            raise ValueError(f'Invalid part settings for {name}; allowed: {sorted(allowed)}')
        if ('confidence' in values and not 0 <= values['confidence'] <= 1 or
                any(k in values and not 0 <= values[k] for k in ('min_note', 'merge_gap')) or
                'max_polyphony' in values and (not isinstance(values['max_polyphony'], int) or values['max_polyphony'] < 0) or
                'quantize' in values and values['quantize'] not in ('off', 'auto', '1', '2', '4', '8')):
            raise ValueError(f'Invalid part setting range for {name}')


def priority(name: str) -> int:
    return {'vocals': 4, 'melody': 4, 'bass': 3, 'drums': 2}.get(name.lower(), 1)


def cleanup(song: Song, config: dict, beats: list[float]) -> tuple[Song, dict]:
    out = deepcopy(song)
    counts = Counter()
    validate_part_settings(config.get('part_settings', {}))
    for part in out.parts:
        settings = dict(config, **config.get('part_settings', {}).get(part.name, {}))
        grid = np.array([])
        if settings['quantize'] != 'off' and len(beats) > 1:
            division = 4 if settings['quantize'] == 'auto' else int(settings['quantize'])
            grid = np.array([a+(b-a)*i/division for a, b in zip(beats, beats[1:]) for i in range(division)] + [beats[-1]])
        keep = []
        for n in sorted(part.notes, key=lambda n: (n.start, n.pitch)):
            if n.confidence < settings['confidence'] or n.end-n.start < settings['min_note'] or not config['min_pitch'] <= n.pitch <= config['max_pitch']:
                counts['filtered'] += 1
                continue
            if len(grid):
                for attr in ('start', 'end'):
                    value = getattr(n, attr)
                    nearest = float(grid[np.argmin(abs(grid-value))])
                    if settings['quantize'] != 'auto' or abs(nearest-value) <= .035:
                        if abs(nearest-value) > .000001:
                            counts['timing_edges_moved'] += 1
                        setattr(n, attr, nearest)
                n.end = max(n.start+.01, n.end)
                counts['quantized'] += 1
            if config['normalize_velocity']:
                n.velocity = min(120, max(35, round(80 + (n.velocity-80)*.65)))
            keep.append(n)
        by_pitch = {}
        part.notes = []
        for n in keep:
            prev = by_pitch.get(n.pitch)
            if prev and n.start < prev.end:
                prev.end = n.start
                counts['overlap_corrected'] += 1
            elif prev and not part.drum and 0 <= n.start-prev.end <= settings['merge_gap']:
                prev.end = n.end
                counts['fragments_merged'] += 1
                continue
            by_pitch[n.pitch] = n
            part.notes.append(n)
        part.notes = [n for n in part.notes if n.end > n.start]
        # A per-part cap simplifies accompaniment without spending the lead's
        # voices. Stronger notes win when their onsets coincide.
        limit = config.get('part_settings', {}).get(part.name, {}).get('max_polyphony', 0)
        if limit:
            active = []
            accepted = []
            for n in sorted(part.notes, key=lambda n: (n.start, -n.confidence, -n.velocity)):
                active = [end for end in active if end > n.start]
                if len(active) < limit:
                    accepted.append(n)
                    active.append(n.end)
                else:
                    counts['part_polyphony_dropped'] += 1
            part.notes = accepted
    return out, dict(counts)


def optimize(song: Song, config: dict, max_events: int) -> tuple[Song, dict]:
    out = deepcopy(song)
    counts = Counter()
    out.parts = [p for p in out.parts if p.notes]
    if len(out.parts) > 8:
        ranked = sorted(out.parts, key=lambda p: (priority(p.name), len(p.notes)), reverse=True)
        counts['parts_dropped'] = len(out.parts)-8
        counts['notes_in_dropped_parts'] = sum(len(p.notes) for p in ranked[8:])
        out.parts = ranked[:8]
    if sum(p.drum for p in out.parts) > 1:
        raise ValueError('Multiple drum parts share channel 10; combine them before conversion')
    if config['max_polyphony']:
        active = []
        accepted = set()
        for _, _, pi, ni, n in sorted((n.start, -priority(p.name), pi, ni, n)
                                      for pi, p in enumerate(out.parts) for ni, n in enumerate(p.notes)):
            active = [(end, key) for end, key in active if end > n.start]
            if len(active) >= config['max_polyphony']:
                counts['polyphony_dropped'] += 1
            else:
                active.append((n.end, (pi, ni)))
                accepted.add((pi, ni))
        for pi, p in enumerate(out.parts):
            p.notes = [n for ni, n in enumerate(p.notes) if (pi, ni) in accepted]
    overhead = sum(1+len(p.controls) for p in out.parts)
    budget = (min(max_events, config['max_events'])-overhead)//2
    notes = [(pi, ni, n) for pi, p in enumerate(out.parts) for ni, n in enumerate(p.notes)]
    if budget < len(notes):
        if config['overflow'] == 'error' or budget < 1:
            raise ValueError(f'Firmware event budget exceeded ({2*len(notes)+overhead}); use --overflow simplify')
        # Round-robin over chronological time bins preserves coverage through
        # the end of the song; each bin ranks melody/bass before accompaniment.
        bins = {}
        width = max(.25, out.duration/max(1, budget//4))
        for pi, ni, n in notes:
            bins.setdefault(int(n.start/width), []).append((pi, ni, n))
        for values in bins.values():
            values.sort(key=lambda item: (priority(out.parts[item[0]].name), item[2].confidence,
                                         item[2].velocity, item[2].end-item[2].start), reverse=True)
        last = max(notes, key=lambda item: item[2].end)
        selected = {(last[0], last[1])} if budget else set()
        depth = 0
        while len(selected) < budget:
            for key in sorted(bins):
                if depth < len(bins[key]) and len(selected) < budget:
                    pi, ni, _ = bins[key][depth]
                    selected.add((pi, ni))
            depth += 1
        for pi, p in enumerate(out.parts):
            p.notes = [n for ni, n in enumerate(p.notes) if (pi, ni) in selected]
        counts['event_budget_notes_dropped'] = len(notes)-len(selected)
    out.parts = [p for p in out.parts if p.notes]
    return out, dict(counts)
