# Song Maker

Inspired by [Chrome Music Lab Song Maker](https://musiclab.chromeexperiments.com/Song-Maker/): columns advance through time, cells toggle sounds, and the pattern repeats.

Select Song Maker with OLED Up/Down. From Piano, Up twice reaches it through Simon.

- Top row of pads (0–3): beat one — left to right, E5 cyan, C5 amber, kick red, snare purple.
- Second row (4–7): beat two; third row (8–11): beat three; bottom row (12–15): beat four.

Each column is one beat. The four-column loop plays at 120 BPM (500 ms per beat, 2 seconds per loop).
Playback starts automatically when entering the mode. Empty pads glow white. Tap a cell to add it and switch to its row color; tap again to erase it and restore white. Added sounds play when the moving beat next reaches their column.
Multiple rows in a column play together. Edits during playback apply on the next visit to that column.

There is no play/pause control; OLED `#` has no action in this mode. Short `*` clears the pattern while the beat keeps running.
Hold `*` for 2.5 seconds to reboot, as in other modes. Up/Down changes modes and stops all Maker notes.
The pattern survives mode changes in RAM and resumes automatically on re-entry; reboot clears it. This version has two fixed melody pitches and four steps, with no save or tempo controls.

Selected cells glow; the current beat column brightens in the row's own color. On entry the OLED briefly shows `assets/icons/new/Song Maker Pixel Interface.png`, converted to 128x64 monochrome, for one second. It then switches automatically to the live editor grid. Tapping a pad or starting playback skips the remaining splash time. During playback an animated column highlight and underline follow the beat. The display reuses the startup's incremental OLED pump: at most one small I2C transaction between MIDI polls, with no full-screen pushes during playback. Auditions still freeze OLED traffic until their note ends. Rebuild the packed splash art with `python -B tools/build_maker_icon.py`.

Implementation: `src/toy_maker.py`; mode 7 in `src/toy_const.py`; input/lifecycle in `src/kid_midi_toy.py`; OLED in `src/toy_ui.py`. Full uploads include the new module via `upload_to_pico.ps1`.

Checks: `python -B tools/test_song_maker.py` and `python -B tools/sim_test_song_maker.py`.
