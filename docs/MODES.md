# Kid MIDI toy — mode implementation and usage

Songs uses a dedicated static pixel-art playing screen, preloaded before the
count-in by `toy_ui.show_song_playing`. It remains unchanged during music;
there are no playback-time screen updates. The scrolling experiment was rolled back.

Song Maker (mode 7) is now in the mode cycle between Songs and Simon. See
[SONG_MAKER.md](SONG_MAKER.md) for the four-column grid, two melody rows,
kick/snare rows, controls, and checks. Its implementation is `src/toy_maker.py`.
Maker uses small OLED transfers between notes for its beat animation; full-screen
pushes are suppressed during playback, and auditions freeze the OLED entirely.

Handoff for an agent editing this firmware. Runtime is MicroPython on a Pico with a 4×4 RGB keypad, OLED button board, and a VS1053 MIDI synth. Entry is `src/main.py` → `kid_midi_toy.main()`.

Pad numbering (row-major, top-left = 0):

```
 0  1  2  3
 4  5  6  7
 8  9 10 11
12 13 14 15
```

Top two rows are pads 0–7. Bottom two rows are pads 8–15. Simon’s inner 2×2 is pads 5, 6, 9, 10.

## Where the code lives

| Concern | File |
|---|---|
| Mode ids, names, colors, drum notes, timing | `src/toy_const.py` |
| Main loop, mode enter/exit, pad + OLED input | `src/kid_midi_toy.py` |
| OLED text, pad LEDs, splashes, song count-in | `src/toy_ui.py` |
| Piano scales | `src/toy_chords.py` |
| Easy Loop grooves + chord packs | `src/toy_loop.py` |
| Manual loop tempo helpers | `src/kid_midi_toy.py` (`reset_manual_tempo`, `lock_manual_tempo`) |
| Song list / `.sev` catalog | `src/song_mode.py` |
| Song timeline player | `src/song_engine.py` (`SongEngine`) |
| Simon game | `src/toy_simon.py` |
| SD MIDI drum beds | `src/midi_parser.py` (`MidiBed`) |
| VS1053 init / recover / prime | `src/toy_audio.py` |
| Songs-on-flash vs SD | `src/config.py` (`SONGS_ON_FLASH`, `SONGS_ROOT`) |

## Mode ids

Defined in `toy_const.py`. `MODE_NAMES` is indexed by id.

| Id | Constant | OLED name | In cycle? | Color RGB |
|---|---|---|---|---|
| 0 | `MODE_PLAY` | Piano | yes | `(0, 40, 180)` |
| 1 | `MODE_DRUMS` | Drums | yes | `(180, 140, 0)` |
| 2 | `MODE_LOOP` | Easy Loop | yes | `(0, 140, 40)` |
| 3 | `MODE_MANUAL` | Manual | **no** | `(0, 90, 120)` |
| 4 | `MODE_SONG` | Songs | yes | `(140, 0, 180)` |
| 5 | `MODE_SIMON` | Simon | yes | `(200, 60, 220)` |

`MODE_CYCLE = (PLAY, DRUMS, LOOP, SONG, SIMON)`. Manual is fully implemented and `apply_mode(MODE_MANUAL)` works, but OLED Up/Down never selects it. `USE_MODE_PADS` is `False`, so keypad pads 11–14 are not mode buttons either.

Boot always lands in Piano (`mode = MODE_PLAY` after the intro).

## How the user changes modes

OLED buttons are the only UI. Read in `kid_midi_toy.main` via `disp.read_buttons()`. `#` and `RIGHT` are the same edge. `*` and `LEFT` are the same edge.

- **Up / Down:** previous / next entry in `MODE_CYCLE`, via `cycle_mode` then `apply_mode`. Exception: while the song **list** is showing, Up/Down scroll songs and do not change mode.
- **Short `*`:** mode-specific (see each mode).
- **Hold `*` about 2.5 s** (`STAR_RESTART_MS`): `restart_device` — all notes off, “Restarting” on OLED, `machine.reset()`. This is the recovery for stuck VS1053 / SPI after Songs or SD.
- Entering any mode calls `apply_mode`, which always: `exit_loop`, `stop_song_engine`, `stop_song_preview`, then a splash (`show_*_splash`) and `mode_enter_pad_anim`.

Do not drive the OLED (`keep_alive`, `oled.show`) while Piano keys are sounding, a song is playing, or Easy Loop drums/chords are on. SoftI2C on the OLED stalls SoftSPI and mutes the VS1053. Song playback freezes the display on purpose.

`SONGS_ON_FLASH = True` and `SONGS_ROOT = "/songs"`. Song lists do not touch the SD card. Drum-bed patterns still live on SD (`/sd/drums/patterns/...`). SD shares SoftSPI with the VS1053 (`SD_SHARED_BUS`). After any `/sd` read, call `prime_audio(player, hard=True)` or later MIDI is garbage. `SD_MOUNT_AT_BOOT` is `False`.

## Shared loop rules (`kid_midi_toy.main`)

Each frame:

1. Feed the watchdog (8 s).
2. Poll the active audio source: `SongEngine.poll` while a song is loaded and not browsing; `MidiBed.poll` while a drum bed is running (not in Easy Loop or Simon); Easy Loop `loop_tick`; Simon `simon.tick`.
3. Sample keypad edges (`pressed` / `released`).
4. Handle OLED edges.
5. Handle holds (`HOLD_MS` = 450 ms) for Drums, Manual, and Easy Loop.
6. Handle pad presses for the current mode.
7. Fire `pending_off` note-offs. Tuple is `(deadline_ms, note, channel)`.
8. Redraw OLED on beat changes (Loop / Manual) and keypad LEDs from masks.

`pending_off` is only for one-shots (Piano notes, drum hits, Manual replay). Easy Loop chords and SongEngine parts are sustained and silenced by their own code, not this list.

Melody channel is `CHANNEL = 0`, program `INSTRUMENT = 0` (acoustic grand), velocity `VELOCITY = 110`. Drums are GM channel `DRUM_CH = 9`.

## Runtime mechanics

### Boot

`src/main.py` sleeps `AUDIO_BOOT_SETTLE_MS` (200 ms), logs `boot`, then calls `kid_midi_toy.main()`.

`main()` order:

1. `hw_startup_test.run()`. Failure calls `fatal_hold` and never reaches the toy loop.
2. Create `PicoKeypad` **after** the probe. The probe’s GPIO scan must not own the LED SPI pins. Brightness starts at 0.5.
3. `init_player_retry` (3 attempts, 80 ms settle). A dead VS1053 is logged and the toy still runs; pads will be silent.
4. `Display()`. If OLED init throws, a dummy display is installed: `read_buttons` always false, `oled is None`. Modes still run from the keypad.
5. `MidiBed(player)` and `SongEngine(player)`. Either import can fail; that subsystem is then `None` and its mode degrades.
6. SD is **not** mounted (`SD_MOUNT_AT_BOOT = False`). Songs are on flash.
7. Boot UI at 50% (“Piano ready”), `prime_piano`, boot UI at 100% (“Ready”). Chord tables are the baked `CHORD_SETS`; nothing is read from `/sd/chords`.
8. In `DEBUG` only, `list_songs()` runs now. Release defers the catalog until Songs is entered.
9. `startup_show`: OLED song animation shares one clock with a keypad sequence (all-pad flash, sine wave, smiley on pads 1, 2, 8, 11, 13, 14, mode-color chase), then a ta-da on channel 0 (`_INTRO_TUNE`: C E G C5 G B C5). OLED I2C is guarded off during the tune.
10. Mode is set to Piano, LEDs drawn, `last_buttons` sampled so pads held through the intro do not fire.

Watchdog is `machine.WDT(timeout=8000)`, fed once per frame. Anything that `sleep_ms` inside the frame (count-in, mode-enter animation, SD mount) counts against those 8 seconds. A count-in is 3 beats: at 40 BPM that is 4.5 s and still safe. A multi-second `.sev` read plus a count-in in the same frame can trip the watchdog and reboot.

Frame sleep at the bottom: 0 ms while a song is active, 1 ms in Easy Loop, 5 ms otherwise.

### Keypad edges and holds

`buttons = keypad.get_button_states()` is a bitmask, pad i = bit i.

```
pressed  = buttons & ~last_buttons
released = last_buttons & ~buttons
```

`apply_mode` stores a fresh `get_button_states()` into `last_buttons` so the transition frame is not also a note.

Holds exist only for Drums (pads 0–15), Manual (pads 0–7), and Easy Loop (pads 8–15). On `pressed`, `press_start[i] = now` and `hold_fired` drops that pad. On `released`, `press_start` drops it. Once `ticks_diff(now, press_start[i]) >= HOLD_MS` (450) and the pad is not yet in `hold_fired`, the hold action runs and the pad is added to `hold_fired`. A later release of a held pad must not also act as a short tap. Drums check `i not in hold_fired` on the **press** frame, which is always true at the moment of press, so a hold still plays the one-shot immediately and starts the bed 450 ms later.

### One-shot note-offs

`pending_off` is a list of `(deadline_ms, note, channel)`. Each frame, due entries call `player.note_off`. This is the only note-off path for Piano, Drums one-shots, and Manual. It does not stop Easy Loop chords or song parts.

The “sounding” LED mask is built two ways:

- Any pad with `beat_flash_until[i]` still in the future is lit. Every mode sets this on purpose.
- Separately, live `pending_off` notes are mapped back to a pad. Channel 0 uses `NOTES.index(note)` where `NOTES` is only the 8-note C major scale (60–72). Piano scale degrees outside that list miss the index and rely on `beat_flash_until` instead. Manual maps channel 0 through `LOOP_PIANO_NOTES` and channel 9 through `DRUM_HITS.index`.

### OLED versus SPI

The VS1053 and the shield SD slot share SoftSPI (SCK GP14, MOSI GP15, MISO GP16, SD CS GP13, codec reset GP26). The OLED is SoftI2C. Running I2C while MIDI bytes are in flight stalls the codec and the next notes vanish.

`disp.keep_alive()` is skipped when any of these is true: mode is Piano, a song part is active, Easy Loop drums or chords are on, or `pending_off` is non-empty. Song playback also skips progress-bar redraws until `any_active()` falls. The falling edge primes audio with `hard=True` and draws the bar once.

`prime_audio(player, chirp=False, hard=False)`:

- `recover_midi_after_sd`. If the SD driver marked the bus touched, it hands SPI back, releases codec reset, and reloads RT-MIDI when the chip does not answer. `hard=True` with no SD touch only refreshes volume, CC 121, program 0, and all-notes-off. It does not rebuild SoftSPI (that mutes a live chip).
- Always sends program change 0 on channel 0.
- `chirp=True` plays velocity-1 C4 and a velocity-1 kick for 10 ms each. The first real note after a mode change was getting lost without this. Piano enter and Simon enter chirp. Songs use `hard=True` and no chirp.

`all_notes_off` sends CC 120 and CC 123 on channels 0 and 9, then master volume. `silence_melody` is CC 123 on channel 0 only, so drums survive.

`prepare_sd_bus` (used by `acquire_sd` on the shared bus) holds the codec in reset, clocks 0xFF, and waits 100 ms. After that, `/sd` reads work and MIDI does not, until `prime_audio(hard=True)`.

### `apply_mode` order

Every enter does this before the mode-specific branch:

1. `exit_loop(player, bed)` — Easy Loop chords off, channel 9 CC 123, bed stopped, `_running` false.
2. `engine.stop_preview()` and `engine.clear()` (`stop_song_engine`).
3. `stop_song_preview` — also stops `MidiBed`, `gc.collect()` unless `fast`.
4. `song_list = []`, `song_pick = True` (local; only the Songs branch returns the new list).

Then, for every mode except Songs, `prime_audio(hard=False, chirp=(mode == PLAY))`. Songs primes later, after the catalog read, with `hard=True`.

Each branch shows a ~300 ms OLED splash (`MODE_SPLASH_MS`), runs `mode_enter_pad_anim` (~0.5 s of `sleep_ms`, so it blocks pads and the watchdog), draws the idle screen, samples `last_buttons`, and returns:

`(mode, song_pick, song_list, song_cursor, events, pending_off, bar_started, last_beat, last_buttons, sd_ok)`

An unknown id recurses into Piano.

Enter animations (`toy_ui.mode_enter_pad_anim`), then brightness back to 0.5:

| Mode | Animation |
|---|---|
| Piano | Column cascade in blue, then pads settle to `PAD_COLORS >> 2` |
| Drums | Two full-board gold pulses, then a checker, then dim gold |
| Easy Loop | Pads 0–7 chase, then 8–15, in jam colors |
| Manual | Same chase, using piano `PAD_COLORS` |
| Songs | Pads cleared. The real motion is the later load sweep |
| Simon | The four center pads light in order, 130 ms apart, then clear |

### Optional pad mode buttons

`USE_MODE_PADS = False`. If set true, a press on pad 12/13/14/11 enters Piano/Drums/Easy Loop/Songs (`PAD_PLAY`, `PAD_DRUMS`, `PAD_LOOP`, `PAD_SONG`). There is no Manual pad and no Simon pad. Those pads are also musical pads, so this flag steals them. Leave it false.

### Logging

`toy_log.event` / `toy_log.exc` write `/crash.txt`. Mode changes log the `MODE_NAMES` string. A crash in `main` is caught, logged, and printed as `CRASH logged to /crash.txt`. Dump with `src/log_dump.py`.

---

## Piano — `MODE_PLAY` (0)

**What it is.** Sixteen single notes of one scale. Each pad is one note, not a chord, despite the `CHORDS` name. `* / #` cycles the scale.

**User**

| Input | Action |
|---|---|
| Pad 0–15 press | Play that scale degree for `CHORD_MS` (420 ms), then note-off |
| `#` | Next scale |
| `*` | Previous scale |
| Up / Down | Leave to another mode |

**Scales** (`toy_chords.CHORD_SETS`): C Maj, A Minor, G Maj, Blues, C High, D Maj. Each is 16 MIDI notes from a root, two octaves of the scale (`_scale`). Blues uses a blues scale. `apply_chord_set` replaces `CHORDS` and recolors `PAD_COLORS` (hue per pack). `cycle_play_chord_set` is what the OLED buttons call. It does not load SD.

`_scale(root, steps)` is `root + steps[i % 7] + 12 * (i // 7)` for i in 0..15. Major steps are `(0, 2, 4, 5, 7, 9, 11)`, natural minor `(0, 2, 3, 5, 7, 8, 10)`, blues `(0, 3, 5, 6, 7, 10)`.

| Pack | Hue | Root | Pad 0 → pad 15 (MIDI) |
|---|---|---|---|
| C Maj | 0 | 60 | 60 62 64 65 67 69 71 72 74 76 77 79 81 83 84 86 |
| A Minor | 200 | 57 | 57 59 60 62 64 65 67 69 71 72 74 76 77 79 81 83 |
| G Maj | 28 | 55 | 55 57 59 60 62 64 66 67 69 71 72 74 76 78 79 81 |
| Blues | 265 | 60 | 60 63 65 66 67 70 72 75 77 78 79 82 84 87 89 90 |
| C High | 110 | 72 | 72 74 76 77 79 81 83 84 86 88 89 91 93 95 96 98 |
| D Maj | 330 | 62 | 62 64 66 67 69 71 73 74 76 78 79 81 83 85 86 88 |

`CHORDS` is a list of one-note tuples, mutated in place so `toy_ui` and the main loop share it. `PAD_COLORS` is also mutated in place. Hue step per pad is `18 + pack_index * 3.5` degrees, full saturation and value. Pack index is module global `_chord_set_i`.

**Audio.** On the press edge only (holding the pad does not retrigger):

```
for note in CHORDS[i]:
    player.note_on(note, 110, 0)
    pending_off.append((now + 420, note, 0))
beat_flash_until[i] = now + 420
```

There is no note-off on finger release. Overlapping presses stack note-ons; each schedules its own off. Changing scale calls `silence_melody` (CC 123 on channel 0) and clears `pending_off` and every flash timer before `cycle_play_chord_set`. `#` is delta +1, `*` is delta −1, wrapping the six packs. `show_chord_set_flash` paints the new colors on the keypad and the scale name on the OLED, then the idle Piano screen is drawn again. Entering Piano from `apply_mode` primes with a chirp and forces keypad brightness to 1.0.

**LEDs.** `draw_pad_leds` for Piano uses `chords.PAD_COLORS`. A pad in the `sounding` mask is full RGB. Idle pads go through `_pad_idle_rgb` (dimmer than a raw `>> 2`). The mask bit comes from `beat_flash_until`, not from matching the note against `NOTES`, so every pad lights for the 420 ms it sounds.

**OLED.** Header “Piano”, 16×16 play icon at x=112, scale name, `* / # = scale`, and `n/6`. Footer on y=56 is the shared `U/D=modes hold*=rst`. No beat display.

**SD chord files exist but are unused at runtime.** `CHORD_PAD_FILES` and `load_play_chords` can replace pad notes from `/sd/chords/<folder>/<stem>.mid` by scanning the file for `0x90` note-ons. `load_play_chords_step` loads one pad per idle call, and only while pack 0 is selected. Boot does not call either. The boot line “piano chords baked” is accurate. Wiring those loaders back in requires an SD mount and a `prime_audio(hard=True)` afterwards, and it will fight `apply_chord_set`, which overwrites `CHORDS[i]` from the baked tuple whenever the pack is not kept.

**Files.** Press handler is the `elif mode == MODE_PLAY` block in `kid_midi_toy.main`. Pack data is `toy_chords.py`. OLED is the `MODE_PLAY` branch of `draw_mode_icon`.

---

## Drums — `MODE_DRUMS` (1)

**What it is.** A 16-pad GM drum kit. Tap = one hit. Hold ≈ 450 ms = loop an SD MIDI pattern on that pad (`MidiBed`).

**User**

| Input | Action |
|---|---|
| Pad press | One-shot `DRUM_HITS[pad]`, velocity 110, channel 9, note-off after 120 ms. This fires on the press edge, before any hold |
| Pad still down at 450 ms | `start_bed` loops `PATTERN_PATHS[pad]`. OLED switches to “BED ON hold”. The one-shot already played |
| Up / Down | Change mode. Piano enter stops the bed. Other enters do not restart it |

There is no `*` clear and no “stop bed” control inside the mode. A second hold replaces the bed because `MidiBed.start` calls `stop()` first (CC 123 on every channel that bed has used). Leaving to Piano stops it in `apply_mode`. Leaving to Easy Loop also stops it inside `enter_loop`.

**Pad map** (`DRUM_HITS`, GM):

| Pads | Notes |
|---|---|
| 0–3 | kick 36, snare 38, closed hat 42, open hat 46 |
| 4–7 | low tom 41, low tom 45, mid tom 48, crash 49 |
| 8–11 | ride 51, sidestick 37, clap 39, tambourine 54 |
| 12–15 | cowbell 56, open hi conga 63, cabasa 69, maracas 70 |

`drum_note_to_pad` maps incoming bed notes back to a pad so the matching LED flashes (`BEAT_FLASH_MS` = 100).

**Patterns.** Eight files under `/sd/drums/patterns/`, listed twice so 16 pads share 8 grooves: basic_rock, four_on_floor, hiphop_boombap, funk_groove, trap_basic, reggae_onedrop, jazz_swing, fill_tom_roll. Pads 0 and 8 are the same file, and so on.

**`start_bed`.** Needs `MidiBed` and a mounted SD card. Songs-on-flash does not mount SD at boot, so the first hold calls `acquire_sd`. On success: `bed.start(path, loop=True, pad=pad)` then `prime_audio(hard=True)`. On failure: a loud one-shot of that pad’s drum (velocity 127, 200 ms) so the hold still makes a sound. Only one bed at a time; `bed.pad` is the pad whose pattern is looping and `draw_pad_leds` holds that pad bright.

**Polling.** While `bed.active`, the mode is not Easy Loop or Simon, and a song is not in the playing state, `bed.poll(budget=12)` runs every frame. Twelve events per frame is the cap; a dense pattern falls behind the wall clock and catches up in later frames. `consume_hits()` returns GM note numbers (not pad indexes). `drum_note_to_pad` maps them. The map’s explicit table covers the kit plus common aliases (35→kick, 40→snare, 44→closed hat, 43→low tom, 47→tom, 50→mid tom, crashes 49/51/52/55/57/59→pad 7). Anything else from 35–59 lands on `(note - 35) % 8`. Unmapped notes do not flash.

**How `MidiBed` plays a file.** `start` reads the whole `.mid` into RAM, checks `MThd`, and builds one `TrackStream` per track. State is the next event of each track in `pending`. `poll` picks the smallest tick, converts delta ticks to milliseconds with the running tempo (`delta * tempo / (tpb * 1000)`, default tempo 500000 µs/qn, tpb from the header), and fires the event when wall clock `play_start + virtual_ms` is due. Note-on, note-off, program change, CC, and tempo are handled. At end of file, `loop=True` calls `_restart` (new streams, tempo back to 120 BPM until the file’s tempo event). `loop=False` clears `active`. `stop` sends CC 123 on remembered channels, or channel 9 if none were remembered.

Drum beds call `start(path, loop=True, pad=pad)` with no track/channel filter, so the whole file plays. `only_track` / `only_channel` / `sync_clock` / `seek_to_clock` are song-era hooks. Current Songs mode does not use them; the `.sev` engine replaced that path. `seek_to_clock` fast-forwards setup events (tempo, program, CC) and skips notes, capped at 25000 steps.

`start_bed` logs `drum bed <pad> <path>`. With songs-on-flash and `sd_ok` false it returns false immediately (`drum skip_sd`) and the hold falls through to the loud one-shot. Otherwise it `acquire_sd` (shared SoftSPI, codec held in reset) and on success `prime_audio(hard=True)`, which is mandatory: the mount parked the codec. One retry after a fresh `acquire_sd`. Failure is logged via `toy_log`.

**LEDs.** Drums use `chords.PAD_COLORS` (the piano rainbow), not the gold `MODE_COLOR`. Idle is `>> 2`. The bed pad and any pad in `sounding` (hit flash or pending note) are full brightness. `bed_pad` stays full for as long as `bed.active`, so the looping pad reads as “this groove”.

**OLED.** “Drums”, drum icon, “16 drums kit”, then “Tap / Hold=pat” or “BED ON hold”.

**Files.** Press and hold are two separate blocks in `kid_midi_toy.main` (`mode == MODE_DRUMS`). Bed class is `midi_parser.MidiBed`. Paths are `toy_const.PATTERN_PATHS`. The pattern generator on the host is `tools/generate_drum_patterns.py`.

---

## Easy Loop — `MODE_LOOP` (2)

**What it is.** A kid-safe jam. Everything is quantized to a 100 BPM 4/4 bar (`toy_loop.BAR_MS` = 2400). The child cannot play “wrong” notes: chords are fixed voicings in one key, drums are baked grooves on the same 16th grid. No SD. `enter_loop` stops any `MidiBed`.

**Layout**

| Pads | Role |
|---|---|
| 0–7 | Drum grooves: Heart, March, Train, Clap, Shuffle, Toms, Dance, Fill |
| 8–15 | Chords in the current key, always I / V / vi / IV / ii / iii / Isus2 / V7 |

**User**

| Input | Action |
|---|---|
| First drum pad | Start that groove from the **current** 16th step (no catch-up burst) |
| Later drum pad | Queue it; it swaps at the next bar |
| Same drum pad again | Cancel the pending swap |
| First chord pad (8–15) | Start that chord immediately and sustain it |
| Later chord pad | Queue it; it swaps and retriggers at the next bar. Holding the pad across the bar wins over the queue |
| Hold a chord pad 450 ms | `silence_chords` — chord off, drums keep going |
| `#` / `*` | Next / previous key pack (`cycle_jam_kit`) |
| Up / Down | Leave mode (`exit_loop` on the way out) |

Enter is silent. Nothing sounds until a pad is pressed. `_drums_on` and `_chords_on` start false.

**Keys** (`LOOP_PACKS`): C Maj, A Min, G Maj, F Maj, D Maj, E Min. Each pack is `(name, hue, 8 chord names, 8 four-note voicings)`. `apply_jam_kit` swaps notes, recolors pads, and if a chord is already on, retriggers the same pad index in the new key.

**Clock.** `tick` walks bar boundaries (up to 4 per frame if the loop stalled). On each bar: retrigger the current or pending chord (`_start_chord` note-ons the new notes before note-offs the old ones, so there is no gap), apply a pending drum, reset the 16th step to -1. Then `poll_drums` fires every 16th that was crossed. Hits are `(step, gm_note, velocity)` in `LOOP_GROOVES`. Drum note-offs are **not** sent; the next hit on that GM note replaces it. Channel 9 all-notes-off (CC 123) runs on enter and exit.

**LEDs.** `led_masks(now)`: bit in `recorded` = current chord pad and current drum pad. `invite` blinks at 250 ms: all unused family pads until that family is on, then only the pending pad. Drum hits also flash the active drum pad for 90 ms via `consume_hit_pads`. `bed_pad` is forced to -1 in this mode so the groove pad is not locked full-bright.

**OLED.** Pack name and index, current chord (and `>next` if queued), four beat boxes, drum name or `drums?`, footer `hold chord=off`. Redraw is gated by the `loop_ui` tuple; a beat change alone does not refresh the boxes (see below).

**State lives in module globals** in `toy_loop.py` (`_active_chord`, `_pending_chord`, `_bar_start`, …), not in `main()`. `exit_loop` is called from every `apply_mode`, so leaving always silences chords and drums.

### Clock numbers

`BPM = 100`, `BEATS = 4`, `BAR_MS = 2400`, `STEPS = 16`, `STEP_MS = 150`. These are **not** `toy_const.BPM`. Editing the const file does not retune Easy Loop. Chord sustain length `NOTE_MS` in this file is the whole bar; the actual chord is not timed that way. It stays on until the next bar retrigger, a pack change, a long-press, or `exit_loop`.

`_bar_start` is set to `ticks_ms()` in `enter_loop` and advances by exactly `BAR_MS` when `tick` sees `elapsed >= BAR_MS`. Up to four missed bars are consumed per frame. Each consumed bar sets `_last_step = -1` before `poll_drums`, so the new bar’s step 0 fires on that same frame.

`poll_drums` computes `step = elapsed * 16 / 2400`, clamps to 0..15, then while `_last_step < step` increments and calls `_play_step`. A stall therefore catches up 16ths in one frame instead of skipping them. The exception is the first drum press: `queue_drum` sets `_last_step` to the current step and does not play the steps already passed, so the groove phase-locks without a burst.

Drum GM notes used by every groove: kick 36, snare 38, clap 39, closed hat 42, open hat 46, low tom 45, mid tom 47, high tom 50. No note-offs are sent. A hat that should be short simply gets hit again later; the VS1053 drum voice decays on its own. Exit and enter send channel 9 CC 123 so a stuck hat does not survive a mode change.

### Chord voicings (C Maj pack, the default)

Pad index on the bottom half is `pad - 8`. Notes are MIDI numbers, channel 0, velocity 110:

| Pad | Name | Notes |
|---|---|---|
| 8 | C | 48 55 60 64 |
| 9 | G | 43 50 55 59 |
| 10 | Am | 45 52 57 60 |
| 11 | F | 41 48 53 57 |
| 12 | Dm | 50 57 62 65 |
| 13 | Em | 52 59 64 67 |
| 14 | Csus2 | 48 55 60 62 |
| 15 | G7 | 43 50 55 58 |

The other five packs keep this Roman-numeral order and the same four-note shape, transposed. `apply_jam_kit` copies names into `LOOP_CHORD_NAMES` and notes into `LOOP_CHORDS` (both mutated in place). If `_chords_on`, it calls `_start_chord` for the same index so the sounding harmony changes key without a gap.

`_start_chord` note-ons the new chord first, then note-offs only the old notes that are not in the new chord. `_chord_on` remembers what is held. `silence_chords` note-offs that list, clears `_chords_on` and `_pending_chord`, and leaves drums running.

### Quantize rules inside `tick`

On a bar boundary, chord choice is:

1. Lowest held bottom-half pad (`priority_chord_from_buttons` scans pad 8 upward), if any button bit is still down.
2. Else `_pending_chord`, if a press queued one.
3. Else keep `_active_chord`.

The pending slot is cleared. The chord is always retriggered, even when the index did not change, because the VS1053 piano voice dies if it is not re-struck. Mid-bar, a held pad that is not the active chord only writes `_pending_chord`. It does not change the sound until the bar line.

Drum pending works the same, but a drum change does not retrigger early: the new groove starts at step 0 of the next bar. Pressing the already-active drum pad clears a pending swap (cancel). Pressing the already-active chord pad clears a pending chord swap.

`on_pad_press` routes `pad < 8` to `queue_drum` and `pad < 16` to `queue_chord`. The main loop calls it for every press bit, then `loop_tick`. Long-press of a chord pad is handled in `main` before that, via `loop_silence_chords`, and only if `_chords_on`.

### Colors

`_recolor_pads(hue)` paints pads 0–7 one hue and pads 8–15 hue+150°. Value steps 0.58, 0.68, 0.78, 0.88 across each group of four so neighbors are distinguishable. Pack hues: C Maj 40, A Min 200, G Maj 110, F Maj 28, D Maj 55, E Min 265.

`draw_pad_leds` does not use piano colors in this mode. Drum pad: hit flash is the pad color plus 100 (capped at 255) for 90 ms; selected groove is `>> 1`; invite blink is white / `>> 3` using the song blink period unless overridden; idle is `>> 3`. Chord pad: active or flashing is full; invite blink is color+40 / `>> 3`; idle is `>> 3`. `led_masks` invite bits toggle every 250 ms (`now // 250`).

### OLED redraw

`loop_ui` is `(beat // 4, pack index, chords_on, chord name or "", pending chord pad, drums_on, drum name or "")`. `beat_index` returns 0..3, so `beat // 4` stays 0 for the whole bar. The OLED is redrawn only when that tuple changes. `draw_mode_icon` is passed the real 0..3 beat, but a pure beat change with the same chord and drum never reaches it. The four boxes therefore jump when a chord, drum, or pack changes, and otherwise sit still. To make them tick, put the raw beat in `loop_ui` instead of `beat // 4`.

`#` / `*` call `cycle_jam_kit`, `show_jam_kit_flash`, then redraw and clear `last_loop_ui` / `last_led_sig` so the next frame paints the new pack. The kit cycle does not stop the drums.

---

## Manual — `MODE_MANUAL` (3)

**What it is.** A one-bar looper the child fills by tapping. Top half drums, bottom half a C major scale. Tempo is learned from the taps. **Not reachable from the OLED cycle.** Call `apply_mode(MODE_MANUAL, ...)` to enter it. UI code, splash, and the pad handler are already wired.

**Layout**

| Pads | Role |
|---|---|
| 0–7 | Same `DRUM_HITS[0:8]` as Drums (kick through crash). Recorded on **release** so a hold can mean “set tempo” instead |
| 8–15 | `LOOP_PIANO_NOTES`: C4 D4 E4 F4 G4 A4 B4 C5 (60, 62, 64, 65, 67, 69, 71, 72). Also on release |

**User (if the mode is entered)**

| Input | Action |
|---|---|
| Short tap, pads 0–15 | Sound now and append one event if under `MAX_EVENTS` (48) |
| Hold a drum pad (0–7) | `lock_manual_tempo`: set bar length from the recorded gaps, rescale existing event offsets, click (GM 76), restart the bar |
| `*` | Clear events, stop melody, `bar_started = False`, tempo back to default |
| Up / Down | Would leave, but this mode is not in `MODE_CYCLE`, so Up/Down from here jumps via `cycle_mode`’s `ValueError` path to index 0 (Piano) ± delta |

**Recording.** Events are `[offset_ms, note, pad, played_this_bar]`. The first tap starts the bar at offset 0. Later taps use `ticks_diff(now, bar_start) % bar_ms`. When the bar wraps, every event’s played flag is cleared and the loop replays them. Drum replay is 120 ms on channel 9; piano replay is `NOTE_MS` (160 ms) on channel 0.

**Tempo.** Default bar is `toy_const.BAR_MS` at `BPM = 100`, 4 beats → 2400 ms. `_estimate_manual_bar_ms` takes gaps between onsets (merging hits closer than 60 ms), uses the median gap as a beat, doubles it if under 280 ms (assumed eighth notes), halves it if over 900 ms, then clamps the beat to 280–900 ms and the bar to 1200–4800 ms. `manual_bpm()` is `(60000 * 4) // bar_ms`, clamped 40–240. OLED shows `Ev:N` and BPM plus `hold=tempo` and `*=clear`.

**Not a drum bed.** Hold does not start an SD pattern. If a bed was left running, the hold stops it.

### Record and replay

`events` is local to `main`, cleared on enter. Each event is a mutable list `[offset_ms, note, pad, played]`. `played` is the `ev[3]` flag. Cap is `MAX_EVENTS` (48). Extra taps still sound; they are not stored.

Taps are on the **release** edge, and a drum release is ignored when that pad is in `hold_fired`. Piano pads 8–15 have no hold, so every release records. The first release of either family sets `bar_started` and `bar_start = now`, offset 0. Later offsets are `ticks_diff(now, bar_start) % bar_ms`. The note is played immediately (drums 120 ms, piano `NOTE_MS` 160 ms), then appended.

While `bar_started`, the frame first wraps the clock:

```
while ticks_diff(now, bar_start) >= bar_ms:
    bar_start += bar_ms
    for ev in events:
        ev[3] = False
```

Then it plays any event with `played == False` and `pos >= offset`, and sets `played`. A tap in the same frame is appended with `played` True, so it will not double-fire until the next wrap. Replay uses the stored note and the stored pad to decide channel and duration: pad 0–7 → channel 9, 120 ms; pad 8–15 → channel 0, 160 ms.

### Tempo lock

`_manual_bar_ms` is a module global, reset to `toy_const.BAR_MS` (2400) on enter and on `*`.

`_estimate_manual_bar_ms`:

- No events: if less than 800 ms have passed, keep the old bar; else use elapsed time, clamped 1200–4800.
- Sort offsets. Collapse onsets closer than 60 ms (a chord or a double tap counts as one).
- One onset: use elapsed time since `bar_start`, or the old bar if elapsed < 800.
- Two or more: median gap. If the median is under 280 ms, treat it as eighth notes and double it. If over 900 ms, treat it as a half note and halve it. Clamp the beat to 280–900 ms. Bar = beat × 4, then clamp 1200–4800.

`lock_manual_tempo` rescales every stored offset with `(old_offset * new_bar) / old_bar`, clamps to `new_bar - 1`, clears `played`, stores the new bar, and returns it. The caller sets `bar_start = now` and `last_beat = -1`, so the next loop starts immediately at the new tempo. Confirmation is a high woodblock (note 76, channel 9, 80 ms) and a 200 ms flash on the held pad. A hold with nothing recorded and the bar not started plays that pad’s drum at velocity 90 for 120 ms and does not change tempo.

OLED beat boxes use `beat = (elapsed * 4) / bar_ms`, clamped to 0..3, and redraw when `beat != last_beat`. The line is `Ev:<count>  <bpm>BPM`, plus `hold=tempo` and `*=clear`. BPM is `(60000 * 4) / bar_ms`, clamped 40–240.

### LEDs

Manual uses piano `PAD_COLORS`. Top half (drums): full brightness if it is the bed pad, sounding, or present in any recorded event; otherwise a dim mix (`r>>2, g>>3, b>>3`). Bottom half: full while sounding, half if recorded, `>> 3` if empty. `recorded` is `1 << ev[2]` over the event list, so a pad stays “in the loop” for as long as any event names it.

### Reachability bug to know about

`cycle_mode` does `MODE_CYCLE.index(mode)`. Manual is not in the tuple, so the `ValueError` handler returns index 0. Up from Manual therefore goes to Drums (`0 + 1`), Down goes to Simon (`0 - 1` wrapped). It does not step to a neighbor of slot 3. Putting `MODE_MANUAL` into `MODE_CYCLE` is the whole fix; `apply_mode` and the OLED/`*` branches already exist.

---

## Songs — `MODE_SONG` (4)

**What it is.** Pick a song, then turn instrument parts on and off with pads 0–7. Audio is a prebuilt timeline (`.sev`), not live MIDI parsing, except a DEBUG-only fallback.

**Two screens**, flag `song_pick`:

1. **List** (`song_pick=True`). Entering the mode always opens this.
2. **Player** (`song_pick=False`). After `#` loads a song.

**User — list**

| Input | Action |
|---|---|
| Up / Down | Move `song_cursor` (does not change mode) |
| `#` | Load the highlighted song |
| `*` | Leave to Piano |
| Pads | Ignored (browse LED chase only) |

**User — player**

| Input | Action |
|---|---|
| Pad 0–7 press | Toggle that part. First part to turn on starts the timeline at t=0. Pressing an already-on pad mutes it (CC 123 on channels that part used). When the last part turns off, the timeline stops and resets |
| `*` | Back to the list (reloads the catalog, stops the engine) |
| Up / Down | Change mode |

After a successful load the firmware count-in clicks 3 beats (`METRO_CLICKS`, note 76 on channel 9) at the song BPM, blinking pads that `invite_mask` says are available, then the child plays. It does **not** auto-start audio. The child presses a pad. If every part is later turned off, the next press count-in again (`song_counted_in` goes false when `any_active()` becomes false).

**Where songs come from.** `song_mode.list_songs()` prefers `SONGS_ROOT/catalog.cat` (magic `CAT1`, built by `tools/deploy_songs.py`). Each entry is `(label, fullpath, is_dir)`. If the catalog is missing it scans for `*.sev` files and folders that contain `timeline.sev`. With `SONGS_ON_FLASH`, root is `/songs` and `load_song_list` does not mount SD.

**Load path.** `#` → `load_song_with_bar` in `toy_ui.py` → `SongEngine.load`. That looks up `find_sev_path(song_path)` and `load_sev`. Keypad LEDs sweep during the read; OLED I2C stays off (`use_oled=False`). Then `prime_audio(hard=True)`. Failure puts the UI back on the list. `song_parts_from_engine` labels pads from `engine.kinds` (`IK_NAMES`: other, drums, bass, guitar, piano, strings, brass, synth). Up to 8 parts.

`SongEngine.load` will build a timeline from raw MIDI only when `DEBUG` is true and the `.sev` is missing. Release builds return false on a missing `.sev`. Host-side prep is `tools/prep_song.py`.

**Playback.** `poll(budget)` walks packed events whose timestamp is `<= elapsed_ms`. Events for inactive pads are skipped. `set_pad(i, True)` when nothing else is active sets `play_start = now` and `idx = 0` (timeline starts at the beginning, not “join in the middle” of silence). `_catchup_setup` replays recent program-change / CC for that pad so the instrument is right. `consume_hit_pads` flashes the pad for ~45–90 ms, scaled from BPM. While playing, the main loop polls the engine twice per frame and `sleep_ms(0)`. OLED `keep_alive` is skipped so I2C cannot stall SPI. When playback ends (`was_song_playing` falling edge), it primes audio again and redraws the progress bar.

**Join hints.** `pad_available` / `invite_mask`: an off pad pulses when the playhead is within a lead window of that part’s `first_ms` (about a beat, clamped). Before anything is playing, only parts whose first note is near the start (or the lead-like `pick_start_pad` if `first_ms` is missing) pulse. `pick_start_pad` prefers the earliest note, and on a tie prefers guitar > piano > synth > brass > strings > other > bass > drums.

**Preview is off.** `SONG_PREVIEW = False` in `kid_midi_toy.py`. `start_song_preview` returns immediately. The code path (3 s `engine.load_preview` of the `.sev`, else `MidiBed` on a `.mid`) is intact but unused because SD + RAM was too fragile. Do not turn it on without retesting SPI handoff.

**OLED.** List: “Pick a song” and a scrolling highlight (`/` prefix if the entry is a directory). Player: title, `On:N/M sync`, a looping progress bar from `elapsed_ms % length_ms`. While audio is running the bar does not refresh (display frozen). It redraws when the song stops.

**LEDs.** Browse: color chase on all 16 pads (`_song_browse_pad_color`), period `loading_period` (900 ms, or `240000/bpm` clamped 500–1200 once a BPM is known). The main loop forces a redraw at least every 50 ms during browse.

Player pads 0–7 use `SongEngine.pad_rgb`, a fixed rainbow, **not** the instrument kind:

| Pad | Color |
|---|---|
| 0 | red `(255, 0, 0)` |
| 1 | orange `(255, 191, 0)` |
| 2 | yellow-green `(127, 255, 0)` |
| 3 | green `(0, 255, 63)` |
| 4 | cyan `(0, 255, 255)` |
| 5 | blue `(0, 63, 255)` |
| 6 | violet `(127, 0, 255)` |
| 7 | magenta `(255, 0, 191)` |

`draw_pad_leds` for an active song pad: full color while that pad is also in `sounding` (a note-on this frame), otherwise **black**. An invite pad blinks white / black. Everything else on the top half is black, including parts that exist but are not yet invitable. Pads 8–15 are black during play (`PAD_METRO` is pad 15 and only lights if `metro_on`, which the main loop does not pass). So a resting active part is dark between its own notes. The blink period is `30000/bpm` clamped to at least 60 ms.

LED refresh while a song is loaded and not browsing: every 20 ms if something is active or `recorded` is non-zero, else every 50 ms, and also whenever `invite_mask` is non-zero.

### `.sev` file layout

Magic `SEVT`. Built on the host by `tools/prep_song.py`. The Pico only reads it.

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `SEVT` |
| 4 | 2 | version, uint16 LE. Accepted: 1, 2, 3 |
| 6 | 2 | `n_parts` (1..8) |
| 8 | 4 | `length_ms` |
| 12 | 4 | `n_events` |
| 16 | 32 | v2+: eight uint32 `first_ms`. `0xFFFFFFFF` means “no note”. Absent in v1; the loader scans events instead |
| then | 9 × N | events |
| after events | 8 | instrument kind per pad, 0..7 |
| after kinds | 2 | v3: BPM uint16. Ignored if outside 40..240 |

Event, 9 bytes LE: `ms u32, kind u8, ch u8, a u8, b u8, pad u8`.

| kind | Meaning | a | b |
|---|---|---|---|
| 0 | note on | note | velocity |
| 1 | note off | note | unused |
| 2 | program change | program | unused |
| 3 | control change | cc | value |

`pad` is 0..7. `load_sev` keeps one `bytearray` (header + events). It does not build Python tuples. Alloc retries at full size, then at 12000 and 8192 bytes, and clamps `n_events` to what fit. Under 64 events after a clamp is treated as a bad file. `max_ms` (preview only) seeks event-by-event until `ms >= max_ms` and loads just that prefix.

`find_sev_path`: a directory → `timeline.sev`; `*.sev` unchanged; `*.mid` / `*.midi` → same stem with `.sev`; anything else → `path + ".sev"`.

`catalog.cat` (magic `CAT1`): uint16 count at offset 4, then records of `name_len u8, path_len u8, name, path, is_dir u8, n_parts u8, length_ms u32, bpm u16, sev_size u32`. The loader returns `(name, path, is_dir)` and skips the rest. `n_parts` in the catalog is not shown on the OLED.

### `SongEngine` playback

`load` clears, gc, and tries the `.sev`. On success `source = "sev"`, BPM from the footer, or from a nearby `.mid` if the footer BPM is missing. Release returns false if the `.sev` is missing (`song sev_miss` in the log). `DEBUG` then calls `build_timeline`, which parses MIDI in RAM (`MAX_EVENTS` 8000), sorts by millisecond, and packs the same 9-byte records (`source = "build"`). That path is too heavy for the device in normal use.

`set_pad(pad, True)`:

- If no part is active, set `play_start = now`, `idx = 0`, write `REG_VOL`, print `song timeline START`. The song starts at time 0, not at “now in the arrangement”.
- Mark the pad active and `_catchup_setup`: walk backward at most 400 events from `idx` and replay the latest program change per channel plus up to 16 CCs for this pad. Notes are not replayed, so a part joined late comes in on the next note.

`set_pad(pad, False)` sends CC 123 on every channel that pad has played (`_channels[pad]`), clears the flag, and if nothing remains active clears `play_start` and `idx` (`song timeline STOP`).

`poll`:

- No-op unless `play_start` is set, a buffer exists, and some pad is active.
- `elapsed >= length_ms`: CC 123 on active pads, `play_start = now`, `idx = 0`, print `song loop`. The song loops as long as at least one pad stays on. Looping does not re-run the count-in.
- Lag = how far `elapsed` is past the next event. Lag over 100 ms raises the budget to 400 and drops note-ons later than 60 ms. Lag over 40 ms uses budget 250 and drops note-ons later than 80 ms. Otherwise the caller’s budget is kept and note-ons later than 120 ms are dropped. Note-offs, program changes, and CCs are never dropped. This is what keeps a stalled frame from dumping a chord stack late.
- Inactive pads still advance `idx`; they count as skipped, not played.
- A note-on with velocity > 0 appends the pad to `_hit_pads`. `consume_hit_pads` is how the main loop gets flash targets. Flash length is `max(45, min(90, 15000 / bpm))` ms when BPM ≥ 40, else `SONG_FLASH_MS` (70).

Main-loop budgets: 200 while `song_playing`, else 96, then after LEDs another 120 and another 80 with `sleep_ms(0)` between them. `song_playing` means mode is Songs, not browsing, and `any_active()`.

`pad_available` for the white invite blink:

- Pad must exist, be inactive, and have a `first_ms`.
- Lead window is `max(400, min(900, 30000 / bpm))` ms (`JOIN_LEAD_MS` is 400).
- Nothing playing yet: the pad is invitable when `first_ms <= lead`. If `first_ms` is missing, only `pick_start_pad()` is invitable.
- Something playing: invitable when `elapsed + lead >= first_ms`.

`pick_start_pad` is lowest `first_ms`, tie broken by lead rank guitar, piano, synth, brass, strings, other, bass, drums. The count-in and the log line use it; the engine does not auto-enable that pad. The child still has to press.

### Count-in blocks the frame

`song_count_in` unloads `toy_anims` (RAM), then for 3 clicks: light invite pads and pad 15 white, note 76 velocity 110 channel 9, sleep `min(70, beat/3)` ms, note-off, clear those LEDs, sleep the rest of the beat. BPM is clamped 40..200. Beat = `60000 / bpm`. No OLED I2C during the clicks (`oled_spi_guard` if a display was passed; the call from `main` passes `disp=None` and just runs `_clicks`). Keypad state is resampled afterwards so the clicks are not seen as pad presses.

`load_song_with_bar` also unloads anims, `engine.clear()`, `gc.collect()`, then `engine.load` with a keypad sweep callback and `use_oled=False`. Do not turn the OLED on during this read.

### Browse preview (compiled out)

`SONG_PREVIEW` is false, so `start_song_preview` returns immediately and the list is silent. If it is enabled, the order is: stop any previous preview without priming, `engine.load_preview(path, 3000)` which sets every part active and `play_start = now` with `source = "preview"` and BPM forced to 100, then `prime_audio(hard=True)`. The main loop polls that engine at budget 200 until 3000 ms or the buffer ends. Fallback is `preview_midi_path` (the `.mid` itself, or the largest `.mid` in a folder) via `MidiBed.start(..., loop=False)`. Both paths allocate. That is why it is off.

### OLED list geometry

“Pick a song” at y=0, icon at (112, 0). Rows start at y=10, font height plus 4 px gap, as many as fit in 64 px. The window is centered on `song_cursor`. The selected row is inverted. Empty catalog prints `(no songs)`. Player screen: title truncated to 13 characters (icon eats the rest), `On:<active>/<n_parts> sync` at y=12, a 128×8 progress rect at y=28 filled by `(elapsed % length_ms) * 126 / length_ms`, and `m:ss` at y=42. The bar is frozen while parts are active.

---

## Simon — `MODE_SIMON` (5)

**What it is.** Simon Says on the inner four pads. The game shows a growing sequence twice, then waits for the child to repeat it.

**Pads and sounds** (`SIMON_PADS` / `SIMON_SOUNDS`)

| Pad | Color | Sound |
|---|---|---|
| 5 | red | kick, note 36, channel 9 |
| 6 | green | C4, note 60, channel 0 |
| 9 | blue | snare, note 38, channel 9 |
| 10 | yellow | C5, note 72, channel 0 |

Other pads are dark and ignored.

**User**

| Input | Action |
|---|---|
| Center pad during “Go!” | If it matches `sequence[input_i]`, advance. Full match → “Nice!” and a longer sequence. Wrong pad → “Oops!” (low tom 41), then a new game from length 1. Best score keeps the previous level |
| Center pad while the game is showing the pattern | Still sounds, OLED says “Wait!”. Not a miss |
| `*` | `simon.restart` — stores best, starts a fresh round |
| Up / Down | Change mode |

**Phases** (`SimonGame`): `WAIT` → `SHOW_ON` (680 ms, note on) → `SHOW_OFF` (320 ms gap) → next step. After the sequence, `demo_pass` increments; it shows the pattern `DEMO_PASSES` (2) times (`msg` “Again!” between passes) then `INPUT` (“Go!”). `FAIL` lasts 1400 ms, `WIN` 900 ms, then `start_round` appends one random slot 0–3.

**LEDs.** `simon.draw_leds` owns the keypad in this mode (the main loop does not call `draw_pad_leds`). Lit slot is full RGB; during input the four pads are half bright; during the demo they are quarter bright. Fail flashes all four red.

**OLED.** `Level N`, message (`Watch!`, `Again!`, `Go!`, `3/5`, `Nice!`, `Oops!`), `Best`, `center 4 pads`. Redraw only when `(level, msg, best)` changes.

**Audio on enter.** `apply_mode` clears `events` and `pending_off`, `silence_melody`, stops any bed, splash, pad animation, then `prime_audio(chirp=True, hard=True` only if the previous mode was Songs`)`. `simon.enter(now)` is `reset()` (level 0, empty sequence, best kept only by `restart`, not by `enter`) plus `start_round`. `enter` therefore drops `best` because `reset` sets `best = 0`. `restart` (`*` key) saves `max(best, level)` first. If `toy_simon` failed to import, the mode still opens, prints `SIMON missing`, shows “no simon.py”, and the pad block is skipped because `simon is None`.

### Phase machine

One `SimonGame` singleton, `_game`. `tick` is called every frame before edges are read, then presses.

| Phase | What `tick` does when the deadline is due |
|---|---|
| `WAIT` (0) | Turn on `sequence[show_i]`: light that slot, note-on, arm `SHOW_ON` for 680 ms |
| `SHOW_ON` (1) | Note-off, arm `SHOW_OFF` for 320 ms |
| `SHOW_OFF` (2) | `show_i += 1`. If the sequence is finished, `demo_pass += 1`. Under 2 passes: `show_i = 0`, message “Again!”, back to `WAIT` after 250 ms. Otherwise `INPUT`, message “Go!”, `input_i = 0` |
| `INPUT` (3) | `tick` does nothing. Presses are handled in `on_press` |
| `FAIL` (4) | After 1400 ms, note-off the fail tom, `level = 0`, empty sequence, `start_round` |
| `WIN` (5) | After 900 ms, `start_round` which appends one new step |

`start_round` increments `level`, appends `random.randint(0, 3)`, and waits `FIRST_GAP_MS` (250) on level 1 or `ROUND_GAP_MS` (500) otherwise before the first flash. Message is “Watch!”.

`on_press` during `INPUT`: note-on immediately, then compare to `sequence[input_i]`. Match increments `input_i` and sets the message to `n/len` until the last note, which calls `_win` (“Nice!”, best = max(best, level)). Mismatch calls `_fail`: best = max(best, level − 1) when level > 1, message “Oops!”, note-on 41 on channel 9 (no scheduled off; `tick` sends the off when FAIL ends). A press outside `INPUT` still note-ons that slot and sets “Wait!”; `on_release` note-offs if that slot is the lit one. Releases do not judge the answer. A correct press that is never released keeps the note held until a later release of that same pad.

`draw_leds` is the only LED writer while Simon is the mode (`main` calls it every 40 ms). Non-Simon pads are black. Fail toggles all four pads between `(255, 30, 30)` and `(50, 0, 0)` every 110 ms. Otherwise the lit slot is full `SIMON_RGB`, input-phase idle pads are `>> 1`, and demo-phase idle pads are `>> 2`.

OLED redraw is edge-triggered on `(level, msg, best)`. During input the message changes on every correct pad, so the screen updates per note. Footer text in `draw_mode_icon` writes `center 4 pads` at y=52 and `U/D=modes *=retry` at y=56, and the shared footer is skipped for Simon. y=56 is only 8 px above the bottom of a 64 px panel, so the retry line sits on the last pixel row.

### Best-score rules

| Event | `best` |
|---|---|
| Enter the mode | 0 (`reset`) |
| `*` restart | max(best, current level), then a new round at level 1 |
| Wrong answer | max(best, level − 1) if level > 1, else unchanged |
| Finished a round | max(best, level), then the next longer round |

Level on the OLED is the round currently being shown or played, including a round the child has not finished. A fail from level 4 records a best of 3.

---

## What to touch for a typical change

| Goal | Edit |
|---|---|
| Add or reorder modes in the menu | `MODE_CYCLE` in `toy_const.py`, plus an `apply_mode` branch and an OLED branch in `kid_midi_toy.main` |
| Expose Manual | Insert `MODE_MANUAL` into `MODE_CYCLE` (it already has enter, pads, and OLED) |
| New piano key | Add a tuple to `CHORD_SETS` in `toy_chords.py` |
| New Easy Loop key or groove | `LOOP_PACKS` or `LOOP_GROOVES` / `LOOP_DRUM_NAMES` in `toy_loop.py` (8 pads each; names, voicings, and grooves must stay the same length) |
| Drum kit note | `DRUM_HITS` and `_DRUM_NOTE_PAD` in `toy_const.py` |
| Song part behavior | `SongEngine.set_pad` / `poll` in `song_engine.py`; button policy stays in `kid_midi_toy.py` |
| Simon timing or pads | Constants at the top of `toy_simon.py`. If pads change, update `SIMON_PADS` only — the main loop imports it |

`apply_mode`’s return tuple is part of the contract. Every branch returns `(mode, song_pick, song_list, song_cursor, events, pending_off, bar_started, last_beat, last_buttons, sd_ok)`. A new mode must return the same shape and set `last_buttons = keypad.get_button_states()` so the press that entered the mode is not replayed as a note.
