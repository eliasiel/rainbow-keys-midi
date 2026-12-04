# Local assets and device prerequisites

The repository contains source code and prototype photographs. Music, animation packs, model weights, reference models, and vendor firmware remain local and are excluded from Git.

## Firmware assets

- `assets/intro/startup_rgb.py`, `rainbow_keys_intro.sev`, and optional `rainbow_keys_intro.olbm`: startup sequence and its integration tests.
- `assets/Rainbow Band/songs/`: local Band Builder arrangements mapped to the title-cased names in `src/toy_band.py`, under `/band_songs` on the device.
- `assets/songs/`: additional local song files used by development tools.
- `src/anims/*.olbm`: binary OLED animation packs.
- `src/vs1053_patch.py`: local VS1053b real-time MIDI start patch, defining `RTMIDI_PLUGIN`. Obtain it from the vendor under the applicable terms; both MIDI loaders import it when needed. No payload is downloaded automatically.

The device-specific uploader and animation configuration helper are local tools, not part of a source checkout. The optional deployment-manifest tests skip when the uploader is absent.

## Enclosure assets

Blender scripts use reference models and artwork under `old/model/`. Keep those files in place when working with an existing local setup. See the [enclosure guide](../enclosure/README.md) for commands and output paths.

## Test fixtures

Song-engine regressions generate temporary MIDI/SEV fixtures. Startup integration tests need the original intro assets; other host suites can reuse the fake clock/display without them. Legacy simulations may require additional local song files.

## Media rights

Use music, artwork, models, and vendor code under their applicable licenses. Document sources and retain required notices before distributing derived media. The two photographs in `docs/images/` show the assembled prototype; no video is included. Third-party marks visible on hardware retain their respective ownership.
