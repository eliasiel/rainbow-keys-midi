# Rainbow Keys

A tactile MIDI instrument with a 4x4 RGB keypad, OLED interface, and VS1053 synthesis. Built with MicroPython on a Pimoroni Pico Plus 2 W, with Python audio tools and a custom Blender enclosure.

![Rainbow Keys keypad and OLED display](docs/images/rainbow-keys-top.jpg)

## Features

- **Hands-on music:** chord play, drum pads, quantized looping, song-part controls, Song Maker, and a Simon-style memory game.
- **Synchronized feedback:** illuminated pads and OLED menus coordinated with MIDI playback.
- **Compact playback engine:** packed nine-byte events and a preallocated 72,058-byte song buffer supporting up to 8,000 events.
- **Audio preparation:** MIDI/audio conversion, note cleanup, event-budget optimization, SEV validation, resumable processing, and synthesized previews.
- **Mechanical design:** parameterized case, shelves, component mounts, and STL export scripts.

This is a hardware/software prototype. Band Builder and autonomous OLED scrolling are experimental. Transcription quality depends on the input and selected engine.

## Design

The firmware separates mode logic, event scheduling, audio control, and display updates. A shared SD/codec SPI bus and limited heap space make timing and memory management central constraints: song events use a reusable packed buffer, and display/storage operations are coordinated with playback.

```mermaid
flowchart LR
    Input[Local MIDI or audio] --> CLI[Python conversion pipeline]
    CLI --> SEV[Validated SEV timeline]
    SEV --> Storage[Pico flash or optional SD]
    Keys[RGB keypad and menu buttons] --> App[MicroPython modes and event loop]
    Storage --> Engine[SongEngine]
    App --> Engine
    Engine --> Codec[VS1053 synthesizer]
    App --> UI[OLED and RGB feedback]
```

## Repository layout

| Directory | Contents |
| --- | --- |
| `src/` | MicroPython firmware and board diagnostics |
| `audio_sev/` | Desktop audio/MIDI conversion pipeline |
| `enclosure/` | Blender generation, export scripts, and mechanical documentation |
| `tools/` | Conversion utilities, host simulations, and development tools |
| `tests_audio/` | Audio pipeline tests |
| `hw_tests/` | Physical hardware checks |
| `requirements/` | Python dependency manifests |
| `docs/` | Wiring, modes, assets, and testing guides |

## Quick start: desktop tools

Use Python 3.10 and run commands from the repository root:

```powershell
python -m venv .venv-audio
.\.venv-audio\Scripts\Activate.ps1
python -m pip install -r requirements/requirements-audio-test.txt
python audio_to_sev.py my-song.mid --output-dir output --preview
```

On Linux/macOS, activate with `source .venv-audio/bin/activate`. Use `audio_to_sev.example.json` for configuration and `python audio_to_sev.py --help` for options.

Optional Demucs/Basic Pitch transcription requires `requirements/requirements-audio-ml.txt` and model downloads. Base dependencies support MIDI and lightweight transcription paths. See the [audio guide](docs/AUDIO_TO_SEV.md) for batch processing, engine selection, and stem alignment.

## Hardware

The prototype combines a Pimoroni Pico Plus 2 W, Pimoroni RGB Keypad, HW-261 VS1053 shield, SSD1306 128x64 OLED, four menu buttons, and PAM8403 amplification.

![Rainbow Keys enclosure and speakers](docs/images/rainbow-keys-front.jpg)

Pin assignments and timing options live in `src/config.py`. Songs currently load from Pico flash; optional SD storage shares SPI with the codec. Band Builder uses a separate `/band_songs` catalog.

Start with the [hardware guide](docs/HARDWARE.md), [wiring](docs/WIRING.md), and [mode reference](docs/MODES.md). Firmware requires a board-compatible MicroPython image and the [local media/vendor prerequisites](docs/ASSETS.md). Device-specific upload helpers and third-party media are not included.

## Enclosure

[Enclosure documentation](enclosure/README.md) covers Blender generation, STL export, and M3 insert dimensions. Source scripts are grouped in `enclosure/`; binary reference models and generated files remain local. Confirm component fit and printer tolerances before assembly.

## Testing

```powershell
python -m pytest tests_audio -q
python tools/test_regressions.py
python tools/test_song_maker.py
python tools/test_song_animation.py
python tools/test_audio_quality_profile.py
python tools/test_easy_loop_timing.py
```

Run firmware simulations in separate processes because they substitute MicroPython APIs. See [testing](docs/TESTING.md) for recorded results, optional fixtures, and hardware checks.

## Current limitations

- A source checkout needs local music/animation files and the vendor MIDI patch before device deployment.
- Host tests do not establish physical bus timing, audio quality, electrical ratings, or enclosure fit.
- Autonomous scrolling and Band Builder need further testing on the assembled device.
- Some legacy development tools depend on local fixtures or a connected board.

## License

Original software is licensed under [MIT](LICENSE). Derived drivers retain their upstream notices in `LICENSES/`; see [third-party notices](docs/THIRD_PARTY_NOTICES.md). Music, external artwork, model weights, and vendor firmware are not included or relicensed.
