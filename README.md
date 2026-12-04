# Rainbow Keys

A colorful MIDI instrument built around a Pico-class microcontroller, a 4×4 RGB keypad, a VS1053 synthesizer, and an OLED display. Includes a Python audio/MIDI preparation pipeline and a parameterized Blender enclosure.

**Status:** personal hardware/software prototype. Firmware and desktop tools are implemented. Selected host checks pass; vendor payloads and media remain local prerequisites excluded from publication. No release or hardware validation was performed during publication preparation. See [publication readiness](docs/PUBLICATION_READINESS.md).

![Rainbow Keys prototype with illuminated 4�4 keypad and OLED display](docs/images/rainbow-keys-top.jpg)

## Why this project

Rainbow Keys explores making music through tactile, illuminated controls. The engineering work spans constrained-memory MIDI scheduling, shared SPI bus ownership, display updates that must not interrupt audio, offline transcription, and mechanical integration.

## Implemented features

- Chord play, drum pads, quantized Easy Loop, manual looping, song playback, Simon-style memory play, and Song Maker modes.
- Packed song timelines with per-part pad controls and RGB feedback. A preallocated 72,058-byte buffer supports up to 8,000 nine-byte events plus metadata.
- OLED menus and mode icons; shared SD/codec bus coordination and diagnostic scripts.
- Experimental Band Builder code with upload mappings checked against the runtime catalog.
- Desktop MIDI/audio conversion, note cleanup, event-budget optimization, SEV validation, resumable processing, and synthesized previews.
- Optional source separation/transcription using Demucs and Basic Pitch; lightweight spectral, pYIN, and drum paths are also present.
- Blender enclosure generation and STL export with centralized M3 insert dimensions.

These are implementation claims, not a claim of production readiness or measured transcription accuracy. Autonomous song scrolling remains experimental; its display-guard and recovery host tests pass, but physical validation is outstanding.

## Architecture

```mermaid
flowchart LR
    Input[Local MIDI or audio] --> CLI[audio_to_sev.py]
    CLI --> Pipeline[audio_sev: transcription and cleanup]
    Pipeline --> Prep[tools/prep_song.py and SEV validation]
    Prep --> SEV[Local SEV song files]
    SEV --> Storage[Pico flash or optional SD]
    Boot[src/main.py: allocate song pool] --> App[kid_midi_toy: event loop and modes]
    Keys[RGB keypad and menu buttons] --> App
    Storage --> Engine[SongEngine: packed event scheduler]
    App --> Engine
    Engine --> Codec[VS1053 real-time MIDI]
    App --> UI[OLED and keypad LEDs]
    CAD[encloser.py and m3_hardware.py] --> Export[export_print.py: printable parts]
```

Supporting guides are in `docs/`, dependency manifests in `requirements/`, and upstream notices in `LICENSES/`. Run the following shell commands from the repository root.

`src/` contains MicroPython firmware and bench diagnostics. `audio_sev/` and `audio_to_sev.py` implement desktop conversion. `tools/` includes offline utilities, host simulations, and device-writing utilities; inspect a tool before running it. `tests_audio/` contains host pytest tests. `hw_tests/` operates physical hardware. Root Blender scripts generate the enclosure.

## Desktop setup

Python 3.10 is recommended for the pinned numerical dependencies. Firmware uses MicroPython; ordinary CPython cannot run its hardware imports.

```powershell
python -m venv .venv-audio
.\.venv-audio\Scripts\Activate.ps1
python -m pip install -r requirements/requirements-audio-test.txt
python audio_to_sev.py --help
python audio_to_sev.py my-song.mid --output-dir output --preview
```

On Linux/macOS, activate with `source .venv-audio/bin/activate`. Install `requirements/requirements-audio-ml.txt` only for ML transcription. Model downloads and model access terms are separate prerequisites. Existing Windows CPU lockfiles are environment snapshots, not cross-platform guarantees. See [audio conversion](docs/AUDIO_TO_SEV.md) for engines, stem alignment, batch operation, and limitations.

Use `audio_to_sev.example.json` as a configuration template:

```powershell
python audio_to_sev.py my-song.wav --config audio_to_sev.example.json
```

Only use inputs you have permission to process and distribute. Media, model files, and generated outputs are ignored by Git.

## Firmware configuration and deployment

The documented target is a **Pimoroni Pico Plus 2 W**, with an HW-261 VS1053 shield, Pimoroni RGB Keypad, SSD1306 128×64 I2C display, menu buttons, and audio amplification. See [hardware and assembly](docs/HARDWARE.md) and [wiring](docs/WIRING.md).

Pin assignments and timing options are in `src/config.py`. Current settings use flash songs (`SONGS_ON_FLASH=True`, `SONGS_ROOT="/songs"`), with SD startup mounting disabled. Band Builder separately expects `/band_songs`. OLED uses SoftI2C on GP0/GP1; the keypad uses I2C0 on GP4/GP5.

Install `mpremote` in your chosen host environment. Set `PICO_PORT` to the actual device port. The local-only, Git-ignored `upload_to_pico.ps1` transfers files and resets the device; it is **not a fresh-checkout deployment recipe yet**. Required local media and the vendor MIDI patch are deliberately excluded. The Band Builder upload map matches the runtime names and `/band_songs` destination. Supply the documented local prerequisites before a full upload. Do not run the legacy nuke/restore utilities as installation steps.

Local asset requirements and the restoration checklist are in [asset policy](docs/ASSETS.md). No UF2 version is certified by this preparation pass. Use a board-compatible MicroPython image and verify the wiring before device operation.

## Tests

Run the portable host checks in separate processes to avoid firmware mock contamination:

```powershell
python -m pytest tests_audio -q
python tools/test_song_maker.py
python tools/test_audio_quality_profile.py
python tools/test_easy_loop_timing.py
python tools/test_regressions.py
python tools/test_song_animation.py
python tools/test_deployment_manifest.py
```

With the original local assets available, `tools/test_startup.py` passes 16 checks. `tools/test_maker_display.py` passes without assets. `tools/test_song_animation.py` passes all 6 tests. `tools/test_regressions.py` uses temporary generated fixtures and passes independently of the song library. `tools/test_deployment_manifest.py` checks the upload/runtime contract when the local uploader is available and explicitly skips its two checks in source-only clones. See [recorded results](docs/PUBLICATION_READINESS.md) rather than assuming every script named `test` is a desktop test.

`python hw_tests/run.py` lists hardware checks without selecting one. Device tests require the assembled board and may produce sound or change GPIO state. They were not run in this audit.

## Enclosure

Use Blender to run `encloser.py`, then export with `export_print.py` or `export_bezel.py`. Scripts locate the project through the script path, saved blend path, then current directory. Generated models remain under ignored `old/model/`. See [M3 hardware](docs/M3_HARDWARE.md) for bore and insert dimensions. Blender execution and print fit have not been verified in this pass.

## Demonstration

Owner-provided photographs show the assembled prototype: the top view above shows the RGB keypad and OLED; the front view below shows the enclosure and two speakers. These photos document the build but do not replace functional hardware validation.

![Front of the Rainbow Keys enclosure with two speakers](docs/images/rainbow-keys-front.jpg)

No demonstration video is included yet. Suggested captures and a video outline are in [portfolio copy](docs/PORTFOLIO.md).

## Limitations and next steps

- Obtain the excluded vendor patch and original media locally before hardware deployment.
- Validate guarded scrolling and Band Builder deployment on the assembled device.
- Replace remaining asset-dependent startup fixtures with redistributable fixtures if those tests must run in CI.
- Verify board firmware version, physical playback, power budget, and enclosure fit.
- Add CI after the publication set and dependency/licensing review are finalized.

## License

Owner-authored software is available under the [MIT License](LICENSE), approved by the owner. Bundled drivers retain the notices in `LICENSES/`. The vendor MIDI patch, model weights, music, and external media are not included or relicensed. See [third-party review](docs/THIRD_PARTY_REVIEW.md).
