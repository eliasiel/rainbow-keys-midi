# Standalone audio quality listening test

For normal toy operation with only reverb disabled for the current session:

```powershell
.\upload_to_pico.ps1 src\normal_no_reverb_test.py
python -B tools/listen_audio_test.py --script normal_no_reverb_test.py --ready "boot READY" --output normal_no_reverb_test.txt
```

This launcher runs the unchanged kid_midi_toy.main() and temporarily wraps the
RT-MIDI loader to disable global reverb after each reload. All normal modes,
SPI speed, visuals and audio levels remain as before. The script reads back
reverb and checks that its hook did not change SCI_VOL. Reset restores normal
main.py behavior; no production firmware is overwritten.

This test does not edit or deploy changes to main.py, the application, config,
the production VS1053 driver, startup code, songs or the SD card. Only
src/audio_quality_test.py is copied to internal flash. Its settings apply to
its own player instance and are restored before returning to the regular toy.

It automatically plays the same 5.22-second intro three ways, then waits for
pad selections for the remainder of a five-minute session:

- Pad 0, red: current settings and the normal synchronized OLED/RGB intro.
- Pad 1, green: proposed clean profile, still with synchronized OLED/RGB.
- Pad 2, blue: the same clean profile, but OLED and RGB bus traffic paused
  while the tune plays, to isolate display/LED interference.
- Pad 15, white: exit, restore settings and reboot the unchanged main toy.

Pad selections work between tune playbacks. The script also exits after five
minutes. It does not stay installed as an automatic boot path.

The clean profile disables the chip's automatic MIDI reverb (config1 at WRAM
0x1e03, low nibble 1), clears bass/treble enhancement, sends SPI at 500 kHz,
and checks DREQ before every MIDI write. A DREQ timeout refuses the write
rather than sending data to a chip that is not ready. Chip-select is released
even after a failed SPI write. No undocumented DSP addresses are written.

SCI_VOL is checked unchanged before and after each playback. MIDI CC7 and
CC11 are not reduced, and the original note velocities, notes, instruments
and event times are retained. Reverb removal can change the perceived sound;
this is not a loudness-matched listening study. Flat tone controls are already
the reset default, so that part may make no difference on this board.

Reverb behavior, effects/polyphony, WRAM access and DREQ requirements are
documented in the manufacturer's [VS1053 datasheet](https://www.vlsi.fi/fileadmin/datasheets/vs1053.pdf),
sections 8.9, 9.6, and 10.11.4. This test uses the existing ROM RT-MIDI entry
code; it does not install a new synth or DSP plugin.

## Run

```powershell
python -B tools/test_audio_quality_profile.py
.\upload_to_pico.ps1 src\audio_quality_test.py
python -B tools/listen_audio_test.py
```

The host launcher starts the script without following the interpreter, then
passively captures the first comparison cycle until AUDIO_TEST_READY. It
closes the serial port while the test continues running on the board.

Host capture: logs/audio_quality_test.txt. On-device diagnostic log:
/audio_quality_test.log. Results include volume readback, reverb readback,
note counts, skipped events, driver errors, and DREQ timeout counts.

Interpretation: if green improves red, the dry/transport profile helps. If
blue improves green, display/LED activity is contributing. If all distort,
these software changes have not resolved the cause; amplifier clipping,
power or grounding can still be involved. Successful driver counters cannot
certify audible sound quality.
