# Song-mode animation and rollback

**Current runtime: fully rolled back after the startup-noise report.** The
original OLED driver and playback path are restored. Songs now uses a dedicated
static playing card from `tools/build_song_playing_icon.py`, uploaded before the
count-in with no screen updates during music. The remainder records the saved
scrolling prototype and its failed acceptance gate; it is not an enabled feature.

Optional Song mode animation draws scrolling musical notes and sparkles.
**It is disabled by default because the strict on-device timing comparison did
not pass.** Existing static playback is retained. The SSD1306 display
controller moves a preloaded picture itself. This deliberately avoids a software
`.olbm` frame player during the song: there is no animation tick in the main
loop, no frame allocation, no file reads, and no OLED transfers while music is
active. MIDI polling and song data are unchanged.

The picture is drawn and the hardware scroll is armed **before the count-in**,
so there is no extra display upload between the count-in and the first note.
Pages 0–1 contain a fixed musical-note badge; pages 2–7 scroll left. The display's
own clock sets scrolling speed; it does not consume or follow the MIDI clock.
The original 5.22-second boot intro and Song Maker mode are unchanged.

The SSD1306 driver blocks command/data/frame writes while hardware scrolling
owns the screen. When all song parts stop, or the user leaves Songs, the engine
is silenced first, scrolling is stopped, display RAM is rewritten, and the normal
static song screen returns. Reinitializing the display also stops old scrolling
after a Pico-only reset. A missing display, old driver, or failed setup keeps
the existing playback path and disables animation.

## Quick rollback

Run from this project:

```powershell
.\set_song_animation.ps1
```

This creates `/disable_song_animation` and restarts the Pico. Song mode returns
to its original static display. It does not change songs, sounds, volume, modes,
or the startup intro. Re-enabling deliberately requires first setting
`SONG_PLAY_ANIMATION = True` in `src/config.py` and uploading that file, then
removing the rollback/recovery markers:

```powershell
.\set_song_animation.ps1 -Enable
```

Alternatively set `SONG_PLAY_ANIMATION = False` in `src/config.py`, upload that
file with `upload_to_pico.ps1`, and reset.

## Recorded hardware result

The final balanced run (`logs/song_animation_abba.txt`) played the full song in
static/animated/animated/static order. Every trial emitted the same 1175 MIDI
commands (signature 184008818), 584 note-ons and 584 note-offs, with zero skipped
events, zero MIDI-driver errors and zero OLED writes during playback. Maximum
lateness was 21/24/22/23 ms respectively. The animated worst case (24 ms) exceeded
the static worst case (23 ms), so the strict no-regression gate failed and the
test created the rollback marker. This does not establish that hardware scrolling
caused the timing variation; it does mean zero timing impact has not been certified.
The feature therefore remains disabled rather than relaxing the acceptance gate.

## Automatic recovery

Before setup, `/song_animation_pending` is written while audio is silent. It is
removed only after a clean stop and display restoration. A crash, failed setup,
failed cleanup, power interruption, or reset during a song leaves the marker;
the next session uses the static screen until `-Enable` clears it. Storage
failure also prevents animation from starting. No marker reads or writes occur
during music.

Source snapshots from before this change are in
`backups/song_animation_20261026_150944/`. The marker-based rollback is preferred
because it preserves subsequent source changes.

## Verification

- `python -B tools/test_song_animation.py`: real driver guards, command order,
  rollback, unsupported driver, interrupted run, setup and cleanup failure.
- `python -B tools/sim_test_song_animation.py`: real Songs main-loop playback
  with animation on/off must produce the same MIDI sequence; every display
  transfer during an active song is rejected by the test bus.
- `src/song_animation_test.py`: standalone on-Pico before/after test of the
  densest local song, Funk Factory (1175 events, 18.462 seconds), all eight parts,
  real keypad LED updates, command signature, note counts, skips and lateness.
  The balanced ABBA repeat is captured in `logs/song_animation_abba.txt` (use
  `tools/listen_audio_test.py --timeout 120` for this longer check). Test failure creates
  the rollback marker automatically. The test restarts the normal toy afterward.

The screen uses SSD1306 commands 27h/2Fh; stop uses 2Eh followed by a RAM rewrite,
as required by the [Solomon Systech SSD1306 datasheet, section 10.2](https://www.orientdisplay.com/wp-content/uploads/2020/11/SSD1306.pdf).
