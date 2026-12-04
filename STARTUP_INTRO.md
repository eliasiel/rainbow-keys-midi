# Rainbow Keys startup

OLED animation, music and RGB now run together on one 5220 ms presentation
clock. The sparkle opening is shortened to 180 ms. Visual source frames are
sampled as needed, with the final title held through the end.

## Implementation

The boot uses the existing player, SongEngine, keypad and streaming OLBM
loader. It never mounts the SD card or changes the Songs/Rainbow Band catalog.
Boot-only files stay at the root of internal flash:

- /rainbow_keys_intro.olbm: the supplied 87-frame source animation.
- /rainbow_keys_intro.sev: four parts, 122 MIDI records, 5220 ms.
- /startup_rgb.py: 87 RGB frames, 60 ms/frame.

Local deployment originals are in assets/intro. Preview media, MIDI files and
generator scripts stay on the desktop.

The OLED remains at its existing 50 kHz SoftI2C setting. Full-screen show()
would block MIDI for about 260 ms, so boot uses OledPump instead. It compares
the framebuffer with a 1 KB shadow and writes only changed bytes, at most
16 data bytes in one transaction. Address and data transactions are separate.
MIDI is polled between operations; the scheduler waits for a gap before the
next MIDI event, RGB deadline, or presentation endpoint. Flash/framebuffer
rendering also waits for an adequate gap.

The introductory sparkles occupy only the first 180 ms. The keypad, unicorn
and title follow, with the finale targeted at 4320 ms to reserve transfer time.
The scheduler advances by elapsed time and skips visual source frames when
busy. RGB and music keep their original timing. No animation plays first.

Normal OLED pushes remain inhibited during music. Only the bounded boot
transactions use the bus. I2C failures, skipped MIDI events or excessive MIDI
lag disable further OLED work while music/RGB finish on time; diagnostics
are written after sound stops. A missing/invalid boot asset retains the
previous intro fallback.

All four parts are armed before polling; RGB uses the engine's first activation
timestamp. SongEngine looping is disabled for boot. Cleanup clears notes and
restores the original player and normal song looping before entering Piano.
One watchdog is fed throughout. There are no flash writes or console timing
prints inside the presentation loop.

## Measured on the actual Pico, 23 October 2026

The uploaded shared-clock implementation produced:

- Presentation, music and RGB: 5220 ms.
- OLED: 40 completed updates, including final source frame 86.
- First OLED transfer: 13 ms after the shared clock started.
- Final title completely transferred: 4424 ms; held through 5220 ms.
- Longest individual OLED operation: 5 ms.
- OLED data transferred: 2327 bytes, 590 command/data transactions.
- MIDI: 59 successful note-ons, 59 successful note-offs, zero driver errors,
  zero skipped events; maximum scheduler lag 22 ms.
- RGB: all 87 frames.
- Setup plus presentation and cleanup: 5739 ms, excluding earlier board boot.
- Boot reached READY and the watchdog did not reset.

These counters verify timing and successful driver calls, not an independent
audio recording. Earlier board/module initialization still precedes the
5.22-second presentation.

The full serial capture is logs/startup_sync_measurement.txt and parsed data
is logs/startup_sync_measurement.json. The earlier sequential measurement is
preserved separately in logs/startup_measurement.*: OLED 22582 ms followed
by music/RGB 5220 ms, for 28304 ms in the intro function.

## Upload and tests

Upload boot code/assets without touching songs:

~~~powershell
.\upload_to_pico.ps1 -IntroOnly
~~~

The uploader preserves an existing /rainbow_keys_intro.olbm and copies the
local pack only when absent. A normal full upload also includes boot assets.

Desktop validation:

~~~powershell
python -B tools/test_startup.py
python -B tools/sim_test_band_main_loop.py --startup
python -B tools/test_regressions.py
python -B tools/sim_test_band.py
powershell -NoProfile -File tools/test_intro_upload.ps1
~~~

The startup suite uses real SEV/RGB/OLBM assets, the real loader and engine,
a wrapping clock, a physical-framebuffer/I2C emulator and recording synth.
It checks one shared deadline, all notes, final physical pixels, bounded
transfers across page boundaries, missing assets, display failures, cleanup,
clock wrap and endpoint stalls.

For an actual-board measurement after uploading:

~~~powershell
python -B tools/measure_startup.py --output logs/startup_sync_measurement.txt
~~~

The tool resets the Pico, handles USB re-enumeration, and passively captures
serial until the timing record and READY appear. It sends no REPL interrupts
during music. The latest successful metrics also remain in
toy_startup.LAST_TIMING and the on-device /log.txt as a boot intro_timing event.

