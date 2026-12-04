# Audio to Rainbow Keys SEV

`audio_to_sev.py` is a local Python CLI. Its primary output is a validated `.sev`
file, using the existing `tools/prep_song.py` and `src/song_engine.py`. It does
not alter firmware, the SEV format, the existing song library, or the device.

## Install

### MuScriptor alternative (existing Windows environment)

MuScriptor runs in `.venv-muscriptor`, separately from `.venv-audio`.
Accept the selected model's Hugging Face access terms and sign in locally with
`.\.venv-muscriptor\Scripts\hf auth login` before the first download.
Never put your access token into a script or chat.

```powershell
$env:PYTHONUTF8='1'
.\.venv-muscriptor\Scripts\muscriptor transcribe 'my-song.mp3' --model small --device cpu --detect-tempo false --output muscriptor_song.mid
.\.venv-audio\Scripts\python audio_to_sev.py muscriptor_song.mid --min-note 0 --merge-gap 0 --preview --output-dir output_muscriptor
```

`--detect-tempo false` bypasses the optional Beat This checkpoint download,
whose server returned an expired TLS certificate during setup. It preserves
absolute note times, using a default tempo rather than an estimated beat map.
Do not disable TLS verification to fetch the checkpoint. The raw MuScriptor
MIDI is retained; the SEV conversion may simplify it to fit device limits.
The generated preview uses simple synthesized tones/noise, not realistic GM
instrument sounds. CPU dependencies are recorded in
`requirements/requirements-muscriptor-windows-cpu.lock.txt`.

### Original transcription pipeline

Python 3.10 is recommended. Use an isolated environment because transcription
packages have substantial numerical/ML dependencies.

```powershell
python -m venv .venv-audio
.\.venv-audio\Scripts\Activate.ps1
python -m pip install -r requirements/requirements-audio-test.txt
python -m pip install -r requirements/requirements-audio-ml.txt
```

On Linux, activate with `source .venv-audio/bin/activate`. The base requirements
include FFmpeg through `imageio-ffmpeg` for MP3/FLAC/etc. decoding. No system
FFmpeg installation is required. The first Demucs run downloads model weights;
subsequent inference is local. Offline use requires these weights beforehand.
Weights are cached in `<output-dir>/.models` unless `TORCH_HOME` is already set.
Demucs uses the same Python environment as the CLI. GPU support requires a
compatible PyTorch CUDA build and NVIDIA driver. `--device auto` selects CUDA
when available; `--device cpu` hides CUDA from CLI transcription processes.
pYIN, spectral and drum processing run on CPU. CUDA selection applies to Demucs;
Basic Pitch's installed inference runtime controls its acceleration.

Base-only installation supports MIDI, pYIN, spectral and percussion conversion.
Balanced/high full-mix conversion requires the ML requirements. Missing models
fail explicitly; no hidden substitution with a less accurate engine occurs.

`requirements/requirements-audio-windows-cpu.lock.txt` records the exact installed Windows
Python 3.10 CPU environment. To reproduce it, install using
`python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements/requirements-audio-windows-cpu.lock.txt`.
Use the smaller requirements files on other platforms or for CUDA builds.

## Commands

```powershell
python audio_to_sev.py song.mp3
python audio_to_sev.py song.mp3 --quality high --device auto --quantize auto --output-dir output
python audio_to_sev.py song.mid
python audio_to_sev.py songs --batch
python audio_to_sev.py separated_stems --stems
python audio_to_sev.py song.wav --midi-only
python audio_to_sev.py song.mp3 --resume
python audio_to_sev.py song.mp3 --overwrite --preview
python audio_to_sev.py song.mp3 --config audio_to_sev.example.json
```

For already isolated monophonic audio:

```powershell
python audio_to_sev.py melody.wav --skip-separation --instruments vocals --engine vocals=pyin --preview
```

For a lightweight polyphonic baseline without ML dependencies:

```powershell
python audio_to_sev.py piano.mp3 --skip-separation --quality fast --preview
```

Separated files must be named `vocals`, `bass`, `drums`, `other`, `piano`, or
`guitar`, with a supported audio extension. They must share their original time
origin: do not trim leading silence individually. Different lengths are allowed
and reported. `--instruments vocals,bass,drums` selects stems; for MIDI, it selects
track names. `--program vocals=53` sets a zero-based GM program for audio stems.
Per-stem engines can be selected repeatedly, e.g. `--engine bass=pyin`.

Batch mode processes the immediate directory, continues after individual
failures, writes `batch_report.json`, and exits nonzero if any input fails. It
rejects duplicate output stems such as `song.mid` plus `song.mp3`. Batch mode and
stem-directory mode are mutually exclusive.

## Presets and cleanup

To reduce busy piano/accompaniment while retaining lead notes, use
`--config audio_to_sev.clean_accompaniment.json`. This filters the `other`/`piano`
parts more strongly, caps each at three concurrent notes, and gently quantizes
accompaniment/bass/drums to beats detected from the drum stem. Lead timing and
filtering retain the usual defaults. The `other` part contains all remaining
pitched instruments, even though its default sound is piano.

You can reuse an existing audio conversion's retained raw transcription and
confidence scores without running separation or transcription again:

```powershell
python audio_to_sev.py output/eden-ben-zaken --reprocess --config audio_to_sev.clean_accompaniment.json --output-dir output_refined
```

`--reprocess` requires the original successful report, metadata, transcription
cache and per-stem MIDI files. `--rhythm-source drums` also requires the retained
drum stem. It validates cached MIDI hashes and publishes into a separate folder.
JSON `part_settings` can override `confidence`, `min_note`, `merge_gap`,
`max_polyphony`, and `quantize` per part name. This is a listening comparison,
not a guarantee of improved accuracy; automatic snapping only moves edges
within 35 ms of the detected grid.

- **fast:** Demucs with zero random shifts; spectral baseline for polyphonic
  stems. Still uses pYIN for vocals/bass and drum onset classification.
- **balanced:** one Demucs shift; Basic Pitch polyphonic transcription.
- **high:** four Demucs shifts; same transcription adapters. More separation
  computation is not a measured guarantee of better note accuracy.
- **melody:** two Demucs shifts, melody/bass priority, eight-note musical
  polyphony cap. This cap is a preset choice, not a claimed hardware limit.

Defaults are deliberately mild: confidence/amplitude score ≥0.2, notes ≥60 ms,
fragment merge gap ≤25 ms, no quantization or velocity normalization, full MIDI
pitch range. These values can be changed with `--confidence`, `--min-note`,
`--merge-gap`, `--min-pitch`, `--max-pitch`, and `--normalize-velocity`.
Engine scores are not calibrated probabilities across models.

`--quantize auto` snaps only within 35 ms of detected beat subdivisions. Explicit
`1`, `2`, `4`, or `8` selects subdivisions per detected beat. Quantization uses
the beat phase and successive beat intervals, never trims stem starts, and is
skipped for existing MIDI to retain its tempo map. Audio downbeats are a labeled
strongest-phase **4/4 heuristic**, not a trained meter/downbeat detector.

Overlaps of the same pitch within a part are shortened to the next onset. MIDI
input also receives cleanup by default; to retain short articulations use
`--min-note 0 --merge-gap 0`. Its raw file is available before cleanup. Supplied
tempo changes, initial and later program changes, CCs and trailing silence are
serialized on an absolute time basis. Unsupported events (including pitch bend,
aftertouch, SysEx) are counted in the report. Unmatched note-offs are counted;
unterminated notes are closed and reported. MIDI type 2 and SMPTE are rejected.

## Actual device constraints

The inspected implementation uses `MAX_EVENTS=8000`, eight parts, 9 bytes per
event, a 16-byte header, 32-byte first-note table, 8 instrument-kind bytes and a
2-byte BPM footer. The full preallocated buffer is **72,058 bytes**. Version 3
stores uint32 milliseconds, notes on/off, programs and CCs. The footer BPM is
clamped to 40–240 by the existing writer; playback event timestamps still retain
the actual tempo map. It is not a tempo-map storage field.

The existing converter truncates excessive timelines. This wrapper budgets
whole notes across the entire duration instead, prioritizing melody, bass and
rhythm. `--overflow error` refuses reduction. `--max-events` may lower the budget
but cannot raise the firmware limit. Excess parts are ranked and discarded with
counts. For a crowded arrangement, select the desired parts explicitly. The
tool refuses to send a too-large final MIDI to the old converter. Dense CC data
that alone exceeds the budget fails rather than being silently stripped.

There is no explicit voice-count limit in the inspected Python player. The
[VS1053b datasheet, §8.9](https://www.vlsi.fi/fileadmin/datasheets/vs1053.pdf)
specifies 64 maximum/40 sustained voices, with actual polyphony dependent on
clock, instruments, reverb and effects. `--max-polyphony 24` is an optional
conservative musical cap; `0` leaves note polyphony uncapped. Key-down counts do
not include sustain/release tails. There is no measured project-wide event-rate
ceiling, so no guessed density cap is imposed. Dense files need device testing.
GM programs 0–127 are retained; drums use MIDI channel 10 (zero-based 9), with
the heuristic emitting kick 36, snare 38 and closed hi-hat 42. Multiple separate
MIDI drum parts must be combined first because they share channel 10.

## Outputs, caching and failure behavior

Each input produces `output/<name>/` containing:

- `<name>.sev` (unless explicitly MIDI-only) and `<name>.mid`.
- `metadata.json`: input hashes, effective settings, installed versions and
  output hashes.
- `conversion_report.json`: stages, timings, engines, rhythm estimates, note
  counts, modifications, unsupported events, constraints, warnings and validation.
- `intermediate/midi/`: per-stem files, `combined_raw.mid`, `combined_clean.mid`,
  and `rainbow_keys_optimized.mid`.
- `intermediate/decoded/`, separated `intermediate/stems/` when used, and cache
  manifest. Demucs also retains its native output layout in `intermediate/demucs/`.
- Optional `preview.wav`: a bounded-memory oscillator/noise rendering of the
  optimized MIDI. This is useful for pitches and timing, **not** VS1053 timbre,
  sustain pedal or controller emulation.

`--resume` verifies input, configuration, implementation and dependency hashes,
then reuses intact stage artifacts. Interrupted runs can resume after the last
completed stage. Corrupt cache files are regenerated. A completed result is
hash-checked and parsed again before reuse. `--overwrite` permits replacement;
otherwise existing outputs are protected. Different settings require overwrite
or a new directory. Do not run two conversions into the same output folder
concurrently. `--no-keep-intermediates` removes the owned intermediate directory
only after successful output generation, including the raw MIDI debug copies.

Success requires MIDI validation, a strict SEV size/order/bounds/paired-note
check, an independent comparison against mido's event times (1 ms tolerance),
and acceptance by the real `song_engine.load_sev` parser. The host adapter only
supplies MicroPython's missing heap diagnostic; firmware is unmodified. Output
files are published only after these checks. Silence/no detected notes fails
with a report rather than claiming a playable song. Physical hardware playback
is explicitly marked untested. Files from an older successful run can remain
after a failed overwrite; consult the report's final status.

## Engine evaluation and limits

- [Basic Pitch](https://github.com/spotify/basic-pitch): selected for pitched
  polyphonic stems; small instrument-agnostic model and a direct Python note
  event API. It does not identify instruments; stem labels determine programs.
  Scores are note amplitude estimates. Pure tones are not a representative
  benchmark for this learned model.
- [pYIN](https://librosa.org/doc/latest/generated/librosa.pyin.html): selected for
  monophonic vocals/bass, with no downloaded weights. It is CPU-intensive and
  cannot untangle multiple singers or bass chords. Current ranges are MIDI
  45–96 for voice and 24–72 for bass; `--min-pitch/--max-pitch` filter afterward.
- [CREPE](https://github.com/marl/crepe): optional adapter with Viterbi smoothing,
  requiring separate `pip install crepe==0.0.16`. Not enabled by default because
  of additional runtime/weight dependencies. No comparative accuracy claim.
- [MT3](https://github.com/magenta/mt3): considered for multitrack transcription;
  its research-oriented setup/model stack was not integrated into this Windows
  pipeline. There is no claimed MT3 benchmark or supported MT3 CLI engine.
- [Onsets and Frames](https://github.com/magenta/magenta/tree/main/magenta/models/onsets_frames_transcription):
  considered for piano. The legacy TensorFlow stack was not bundled. Piano
  currently uses Basic Pitch; a dedicated piano engine is a known gap.
- [ADTLib](https://github.com/CarlSouthall/ADTLib): investigated as a dedicated
  drum model. It was not integrated; the shipped drum adapter uses onset detection
  and three spectral bands. Simultaneous drums, cymbals, toms, brushes and timbre
  ambiguity remain substantial limitations.
- [Demucs](https://github.com/facebookresearch/demucs): pinned 4.0.1 with
  `htdemucs`. The upstream repository is archived, not actively maintained.
  Four-shift high mode is exposed without an unproven quality multiplier.

No engine is described as the best based on unperformed real-music benchmarks.
The pipeline accepts arbitrary recordings but transcription quality varies;
vocals, distortion, reverberation and dense accompaniment can produce wrong or
missing notes. Long audio can require considerable CPU time and RAM. There is
no song-specific recognition code, paid service, or automatic song download.

## Tests and reproducible synthetic benchmark

For several simplified piano versions that retain detected notes rather than
generate chords:

```powershell
python tools/make_piano_variants.py output_refined/eden-ben-zaken --transcription-source output/eden-ben-zaken
```

The light, medium and sparse settings progressively increase minimum confidence
and note duration, reduce concurrent notes, and retain stronger/longer notes
among closely spaced onsets. They use the original raw transcription scores and
gentle beat alignment (35 ms maximum snapping). Other parts come from the input
conversion and are verified unchanged within 1 ms after MIDI serialization.
No chord inference or new pitches are introduced. Each version contains MIDI,
validated SEV, full preview, piano-only preview, and a settings/change report in
`output_piano_variants/<song>/<variant>/`. The comparison JSON records input
provenance. Existing output folders are protected. These are listening options,
not a measured ranking of transcription accuracy; medium is a useful starting
point when the accompaniment sounds crowded.

To polish a chosen medium MIDI without replacing its piano pattern:

```powershell
python tools/polish_piano.py output_piano_variants/eden-ben-zaken/medium/eden-ben-zaken_medium.mid --rhythm-report output_refined/eden-ben-zaken/conversion_report.json
```

This keeps retained piano pitches and onsets, filters quiet short notes, very
low notes and quiet brief isolated octave excursions, caps long holds to three
local beats, and compresses piano velocity gently. Strong pitch jumps remain.
The lead, bass and drums are verified unchanged. Defaults are musical editing
choices, not proof that excluded notes were transcription mistakes. Thresholds
are exposed as `--minimum-pitch`, `--max-hold-beats`, `--weak-velocity`, and
`--weak-duration`. New MIDI, validated SEV, full and piano-only previews and the
change report are saved under `output_medium_clean/`; the source is preserved.

To audit and correct note attacks against retained separated audio:

```powershell
python tools/correct_audio_timing.py output_medium_clean/eden-ben-zaken_medium/eden-ben-zaken_medium_clean.mid --stems output/eden-ben-zaken/intermediate/stems
```

This analyzes pitch-local energy rises in piano/accompaniment, bass and drum
stems, using the audio time origin rather than straightening the rhythm onto
a fixed grid. It shifts complete notes by 12–75 ms only when a nearby clear
attack is found; ambiguous candidates, same-pitch collisions, out-of-bounds
shifts and vocals are left unchanged. No notes/pitches/velocities are added or
removed, and note durations are retained. `--parts` selects tracks and
`--max-shift-ms` bounds corrections (hard maximum 150 ms).

Outputs under `output_timing_corrected/` include MIDI, validated SEV, a full
preview, the unchanged before-preview, `timing_changes.csv`, `timing_report.json`
and a 10-second before/after excerpt from a heavily adjusted region. The excerpt
plays before, a one-second gap, then after. The report records its source time.
These are audio-attack alignment estimates, not a verified beat-accuracy score;
slow attacks, expressive timing, pitch overlap and source-separation artifacts
can make an attack estimate differ from the intended musical onset. The tests
measure alignment against synthetic known onsets and check sustained-tone and
silence handling. Listen to the comparison before choosing the new version.

For a chord-only piano arrangement of an existing result:

```powershell
python tools/chordify_midi.py output_refined/eden-ben-zaken/eden-ben-zaken.mid --rhythm-report output_refined/eden-ben-zaken/conversion_report.json --harmony-audio output/eden-ben-zaken/intermediate/stems/other.wav --output-dir output_chords
```

This replaces the `other` part (`--part piano` can select a different named part)
with softly voiced, sustained three-note major/minor chords. Harmonic evidence
is averaged over four detected beats (`--beats-per-chord`), and repeated chord
estimates are joined. It estimates harmony from the separated audio, with bass
support and transition smoothing; the chord labels are not a verified chord
chart. Without `--harmony-audio`, it uses the selected part's MIDI notes as
evidence. Other parts are checked for unchanged pitches, velocities and timing.
The new folder contains MIDI, validated SEV, preview and `chord_report.json`.
Existing output folders are protected from overwrite.

```powershell
python -m pytest tests_audio -q
python tools/benchmark_audio_to_sev.py
python tools/benchmark_audio_to_sev.py --neural
python tools/benchmark_audio_to_sev.py --neural --full
```

The benchmark generates original signals and ground-truth MIDI, writes sample
SEVs and previews under `audio_examples/`, and records precision, recall, F1,
frame pitch accuracy, mean onset error and mean offset error in
`audio_examples/benchmark.json`. Matching is one-to-one, exact MIDI pitch and
within 100 ms onset tolerance. Offset error is measured separately. These
fixtures exercise the implementation and do not establish accuracy on songs.
`--neural` adds Basic Pitch on the same synthetic chord fixture.
Frame pitch accuracy is the pitch-set intersection/union on 10 ms frames,
excluding frames in which both reference and prediction are silent.
`--full` runs the complete default pipeline on a synthetic mixed MP3, with
cross-stem note matching (instrument attribution is not scored). It can download
the Demucs weights. Its report exposes separation-related errors as well as the
isolated-signal results.

### Verified local run

On the Windows Python 3.10 CPU environment, 23 automated tests passed, dependency
checks passed, and the default full MP3 pipeline produced a firmware-parser-valid
four-part SEV. Completed-result resume was also exercised with the real output.
The saved synthetic mixed-input benchmark scored precision/recall/F1 of 0.75,
frame pitch accuracy of 0.8483, and mean matched-onset error of 11.0 ms. Isolated
fixtures achieved F1 1.0. These deliberately small signals are not a song-quality
claim. Demucs random shifts can change results between uncached runs. GPU and
physical-device playback were not tested.
