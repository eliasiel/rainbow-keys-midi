# Band Builder (experimental mode)

A child builds a whole song by tapping instruments on and off. One looping
8-bar arrangement (8 parts, pads 0-7) is loaded silent. The first tap starts
bar 1; later taps join the same clock. No recording, no count-in, no menus.

## Use
| Input | Action |
|---|---|
| Open the mode (OLED Up/Down, after Easy Loop) | Rock loaded, silent, 8 dim distinct colours |
| Pad 0-7 | That instrument on (first one starts the song); tap again = only that part off |
| Pads 8-15 (two bottom rows) | **Bar equalizer** (display only, pressing does nothing; still reserved for future variation/fill). 4 columns x 2 LEDs |
| OLED `#` / `*` | Next / previous of 9 songs: Rock, Funk, Dance, Space, Jungle, Pirate, Disco, Reggae, Dream. Stops safely, loads, shows instruments |
| OLED Up/Down | Change mode (silences all parts, frees the song buffer) |
| Hold `*` 2.5 s | Restart (unchanged, global) |

Pads: 0 drums, 1 bass, 2 guitar, 3 piano, 4 lead, 5 strings, 6 keys, 7 bells.
LEDs: dim = available, medium = on, flashes toward white on each note-on.

Equalizer: column c (pads 8+c on top, 12+c on the bottom) listens to the two
instrument pads above it, pad c and pad c+4 (drums+lead, bass+strings,
guitar+keys, piano+bells). Each note-on kicks its column (drums hardest,
bells softest, repeated notes stack up); bars fall to empty in ~300 ms, so
beats read as pulses. The bottom LED wears pad c's colour, the top LED pad
c+4's. Resting bars show the faint idle glow (never black); bars snap to rest
when every part is off. Tunables: `EQ_*` in `src/toy_band.py`.

## Switches (src/config.py)
- `BAND_BUILDER = True`  - `False` hides the mode; firmware behaves as before.
- `BAND_REPLACES_EASY_LOOP = False` - `True` puts Band Builder in the Easy Loop
  slot of the mode cycle. The Easy Loop code stays in the firmware. Flip this
  only after the mode is proven on hardware.

## Files changed
| File | Change |
|---|---|
| `src/toy_band.py` | **new** - mode logic, LED painter, OLED page (no hardware imports) |
| `src/song_engine.py` | `loop_exact` (drift-free wrap, tail note-offs, no all-notes-off) and `setup_fallback` (late-joining part gets its t=0 program/volume). Both default off and are reset by `clear()`, so Songs mode is unchanged. Also `set_pool` / `POOL_SIZE` (permanent song buffer) |
| `src/kid_midi_toy.py` | `MODE_BAND` entry in `apply_mode`; pad toggle; `*`/`#` song switch; polling; LED refresh; OLED frozen while parts sound; `band.leave()` on exit |
| `src/toy_const.py` | `MODE_BAND`, name, colour, `MODE_CYCLE` (config-driven) |
| `src/toy_ui.py` | OLED branch for `MODE_BAND` (calls `toy_band.draw_screen`) |
| `src/config.py` | `BAND_BUILDER`, `BAND_REPLACES_EASY_LOOP` |
| `src/main.py` | reserves the 72 KB song buffer first at boot |
| `tools/prep_song.py` | `--loop-end` (loop length = MIDI end-of-track = exact 8 bars) |
| `assets/songs/{rock_builder,funk_factory,dance_lights}.sev` | **new**, generated from the `.mid` files |
| `assets/songs/{space_quest,jungle_parade,pirate_adventure,disco_parade,sunny_reggae,dream_clouds}.sev` | **new**, copied from `assets/Rainbow Band/songs/` (no `.mid` exists for them) |
| `upload_to_pico.ps1` | uploads `toy_band.py` and the nine band `.sev` to `:songs/`; preflight checks all nine |
| `tools/sim_test_band.py`, `tools/sim_test_band_main_loop.py` | **new** desktop tests |

## About the .sev files
The pack's own `.sev` files and the CAT1 catalog were **not in the workspace**
(only the three `.mid`). The `.sev` files were regenerated with:

    python tools/prep_song.py assets/songs/<name>.mid --force --loop-end

Result (v3, 8 parts, one MIDI channel per pad, sorted, balanced notes):
rock 869 events / 17143 ms / 112 BPM, funk 1175 / 18462 / 104, dance 923 / 15484 / 124.
Without `--loop-end` the loop length is the last note-off (148-316 ms short of
8 bars), which shifts the groove at every wrap. Do not rebuild without it.

The six extra songs come from `assets/Rainbow Band/songs/` (the pack also holds
`catalog.cat` and its own copies of the first three). They were checked, not
rebuilt: v3, 8 parts, one MIDI channel per pad (same map), exactly 8 bars at
their BPM, balanced notes, note-ons on a clean 16th grid (so no timing drift).
The pack's rock/funk/dance match the regenerated ones within 1 ms.
Space 795 ev / 16271 ms / 118 BPM, Jungle 935 / 17778 / 108, Pirate 739 / 16000 / 120,
Disco 955 / 15738 / 122, Reggae 859 / 20000 / 96, Dream 523 / 21818 / 88.
`catalog.cat` is NOT uploaded (the toy lists `/songs` by scanning the folder).

Plain songs (`assets/songs/*.mid` other than the three above) are rebuilt with
`python tools/prep_song.py <file> --force` (no `--loop-end`). `ChopSuey.mid` is a
RIFF/RMID-wrapped MIDI and gives "no events" (it has no `.sev`).
Flash `/songs` also holds those plain songs; re-copy them with
`python -m mpremote connect COM3 cp assets\songs\<name>.sev :songs/<name>.sev`.

## Tested
**On the real Pico (hardware):**
- Files uploaded; toy boots to READY.
- The firmware's own `load_sev()` loads all three (8 parts, event counts and
  lengths match the table above), also after the review fixes.
- On the Pico's MicroPython: 480 one-tick steps now total 500 ms and a SysEx
  followed by a note keeps both events. Boot log shows `boot song_pool ok`.

**Mock-tested only (desktop CPython, fake clock + recording synth + fake OLED/keypad):**
- Engine with the real `.sev`: silent entry; first tap sounds at once; independent
  on/off per pad; joining does not move or retrigger other parts (event streams
  identical with/without the join); loop wrap within 4 ms for 3 loops, no
  all-notes-off, no stuck notes; late join gets its instrument; song switch;
  exit frees the buffer; Songs-mode wrap behaviour unchanged.
- Real `kid_midi_toy.main()` loop: same checks through the buttons, zero OLED
  pushes while parts play, Funk loads after `#`, other modes still work.

**NOT tested (needs you on the toy):** real VS1053 sound of all 8 instruments,
audio glitches from LED updates (SoftSPI), loop-seam audibility, pad feel,
OLED layout on the real screen, that the three `.sev` songs behave in the
normal Songs list (they now appear there too: the list is a directory scan).

## Review fixes (after a code review; each has a regression test)
| Bug | Fix | Test |
|---|---|---|
| SysEx (`F0`/`F7`) in a MIDI swallowed the next events (`midi_parser.py`) | step past the status byte before reading the length | `test_regressions.py` #1 |
| Per-interval `//` dropped fractional ms: events ran up to 124-287 ms early by the end of each Band loop (`song_engine._parse_midi_events`) | carry the remainder between intervals, round once per event; **the three `.sev` were regenerated with `--loop-end`** | #2 (every event within 0.5 ms of exact) |
| Late-joining part restored the OLDEST volume/pan/sustain; fallback could overwrite newer values (`_catchup_setup`) | newest value per (channel, controller) only; fallback only fills gaps | #3 |
| Muting a pad cut other pads on the same MIDI channel (CC123 per channel) | engine tracks held notes per pad; shared channel -> release only that pad's notes. (Program changes on a shared channel still conflict; Band songs use one channel per pad.) | #4 |
| Premature EOF accepted: the unread tail of the reused pool still held the previous song | `load_sev` returns `None` on a short read | #5 |
| 8000-event cut could leave a note-on without its note-off | `truncate_events` cuts at a safe boundary, appends note-offs, ends the loop shortly after | #7 |
| Holding a pad while changing mode left a stale hold timer; entering Drums later fired a bogus SD drum bed (`kid_midi_toy.py`) | hold tracking resets on every mode change (found by the new mode-hop test) | `sim_test_mode_hops.py` |
| `upload_to_pico.ps1` skipped missing files and still said "Done" | preflight (all sources + `.sev` magic) before any transfer; reset exit code checked | run with a `.sev` renamed: exits 1, nothing uploaded |

The other `.sev` files in `assets/songs/` (Songs mode, SD card) were built with
the old timing; rebuild them with `tools/prep_song.py --force` to get the fix.

## Deploy
1. `.\upload_to_pico.ps1` (preflight, then code and the three songs; retry if COM3 is busy).
2. Open the mode: OLED Down from Easy Loop.
3. Run the tests any time (all desktop, mock hardware):
   `python tools/test_regressions.py`, `python tools/sim_test_band.py`,
   `python tools/sim_test_band_main_loop.py`, `python tools/sim_test_mode_hops.py`.
   `sim_test_band*.py` now install the 72 KB boot pool like `main.py` does.
