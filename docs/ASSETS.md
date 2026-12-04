# Local asset policy

The entire `assets/` directory is ignored and retained locally. Audio examples, generated conversion output, deploy song libraries, binary animation packs, Blender binaries, spreadsheets, archives, and firmware images are also excluded. No files were deleted. There was no project Git history before preparation, so these files have not been committed here.

Ignoring assets does not make a full firmware checkout self-contained. Do not force-add them to work around deployment failures.

## Required for the existing local workflows

- `assets/intro/startup_rgb.py`, `rainbow_keys_intro.sev`, and optional `rainbow_keys_intro.olbm`: startup upload/tests.
- `assets/songs/`: local song and Band Builder fixtures used by preparation and regression scripts.
- `assets/Rainbow Band/`: additional local arrangements and artwork.
- `src/anims/*.olbm`: binary animation packs, separately ignored even though outside `assets/`.
- Local song art, animation source files, previews, and MIDI libraries: optional visual/music development workflows.

`tools/test_startup.py` imports Python from the ignored intro folder only when its startup tests run; other suites can reuse its fake clock/display without those assets. Some additional legacy simulations require local song fixtures. Those checks cannot be advertised as portable tests until the fixtures are replaced or cleared for redistribution.

## Before restoring any publication asset

Record its author, exact source, license or explicit permission, required notices, and any modifications. Confirm that derived MIDI/SEV/artwork can also be distributed. Remove identifying metadata where appropriate. Add only specifically cleared paths; keep the default exclusions.

The upload manifest maps six local snake-case Band Builder files from `assets/Rainbow Band/songs` to the title-cased runtime names under `/band_songs`; an offline contract test verifies the mapping.

The owner approved original source publication and MIT licensing. Embedded original bitmap code is covered by that approval; it does not license third-party media. Vendor MIDI words formerly duplicated in two source files now live only in ignored `src/vs1053_patch.py`, preserved byte-for-byte locally. Both loaders import that module when loading MIDI. The full uploader requires it; a source-only checkout will report it missing. Obtain the correct VS1053b real-time MIDI start patch from the vendor under its applicable terms and provide a local `RTMIDI_PLUGIN` sequence before deployment. No firmware payload is downloaded automatically.
