# Kid MIDI toy — main loop & mode glue
#
# Split modules:
#   toy_const.py  modes / drums / timing
#   toy_chords.py PLAY packs + colors
#   toy_audio.py  VS1053 init / recover
#   toy_ui.py     OLED + pad LEDs + intro
#
# Modes via OLED buttons:
#   UP/DOWN = change mode
#   In SONG pick: UP/DOWN browse, # load, * exit
#   In SONG play: * = song list again
#   Any mode: hold * ~2.5s = reboot
# PIANO: pads 0-15 chords; # /* = next/prev chord packs
# EASY: bar-quantized chord packs + software drums (can't play wrong)
# MANUAL: top 0-7 drums (hold=bed), bottom 8-15 piano record into bar
# DRUMS: pads 0-15 drum kit (tap = hit; hold = loop pattern from SD)
# SIMON: 4 center pads — repeat the pattern (UP/DOWN change mode)

import time
import gc
import picokeypad

from config import DEBUG, SD_SHARED_BUS, SONGS_ON_FLASH, SD_MOUNT_AT_BOOT
import toy_log
from display import Display

from toy_const import (
    MODE_PLAY, MODE_DRUMS, MODE_LOOP, MODE_MANUAL, MODE_SONG, MODE_SIMON,
    MODE_CYCLE, MODE_NAMES, USE_MODE_PADS,
    PAD_SONG, PAD_PLAY, PAD_DRUMS, PAD_LOOP,
    NOTES, VELOCITY, CHANNEL, INSTRUMENT,
    DRUM_CH, DRUM_HITS, NUM_DRUM_PADS, LOOP_DRUM_PADS, LOOP_PIANO_NOTES,
    BEAT_FLASH_MS, SONG_FLASH_MS, PATTERN_PATHS, HOLD_MS, STAR_RESTART_MS,
    BEATS, NOTE_MS, BAR_MS, MAX_EVENTS, NUM_CHORD_PADS, CHORD_MS,
    drum_note_to_pad, cycle_drum_set, MODE_BAND, MODE_MAKER,
)
from toy_audio import (
    dbg, init_player, init_player_retry, _vs1053_ok, all_notes_off,
    silence_melody, recover_midi_after_sd, prime_piano, prime_audio,
    prepare_sd_bus, wake_rtmidi,
)
import toy_chords as chords
from toy_chords import (
    CHORDS, cycle_play_chord_set,
)
from toy_loop import (
    jam_kit_name, enter_loop, exit_loop, on_pad_press as loop_pad_press,
    tick as loop_tick, led_masks as loop_led_masks, beat_index as loop_beat,
    consume_hit_pads as loop_hits, active_drum_pad, is_running as loop_running,
    drums_on as loop_drums_on, chords_on as loop_chords_on, cycle_jam_kit,
    chord_name as loop_chord_name, drum_name as loop_drum_name,
    pending_chord_pad as loop_pending_chord, silence_chords as loop_silence_chords,
)
import toy_loop as jam
from toy_volume import VolumeHold, PADS as VOLUME_PADS
from toy_maker import state as maker

from toy_ui import (
    ensure_oled, _oled_alive, _oled_scan, _oled_dbg, _clear_pads,
    draw_mode_icon, draw_pad_leds, show_chord_set_flash, show_jam_kit_flash,
    show_drum_set_flash, show_name_flash, invalidate_icon_page,
    show_song_splash, show_song_playing,
    load_song_with_bar, song_count_in, startup_show,
    mode_enter_pad_anim, draw_keypad_loading,
)

try:
    from sd_reader import mount as mount_sd, ensure_mounted as ensure_sd_mounted
    from midi_parser import MidiBed
except (ImportError, OSError) as e:
    print("SD/MidiBed import failed:", e)
    mount_sd = None
    ensure_sd_mounted = None
    MidiBed = None

try:
    from song_mode import list_songs, song_parts_from_engine, preview_midi_path, PREVIEW_MS
except ImportError:
    list_songs = None
    song_parts_from_engine = None
    preview_midi_path = None
    PREVIEW_MS = 3000

try:
    from song_engine import SongEngine
except ImportError:
    SongEngine = None

try:
    import toy_simon as simon
    from toy_simon import SIMON_PADS
    print("Simon OK")
except ImportError:
    simon = None
    SIMON_PADS = (5, 6, 9, 10)
    print("WARN: toy_simon.py missing - Simon disabled")

try:
    import toy_band as band  # Band Builder (experimental)
except ImportError:
    band = None

SONG_PREVIEW = False  # browse silently; keep per-song artwork


def _sd_kwargs(player):
    """Reuse VS1053 SoftSPI when the card sits in the shield slot."""
    if SD_SHARED_BUS and player is not None:
        return {"shared_spi": player.spi, "sd_cs": player.sd_cs}
    return {}


def acquire_sd(player):
    """Mount /sd and leave the bus with the card — caller must prime audio after.

    On the shared shield bus, priming audio hands SPI back to the VS1053, so any
    /sd read done afterwards returns garbage.
    """
    kw = _sd_kwargs(player)
    if ensure_sd_mounted is None:
        if mount_sd is None:
            return False
        try:
            return bool(mount_sd(**kw))
        except Exception:
            return False
    try:
        return bool(ensure_sd_mounted(**kw))
    except Exception as e:
        print("SD refresh fail", e)
        return False


def refresh_sd(player):
    """Remount SD, then give the bus back to the VS1053 (no /sd reads after)."""
    ok = acquire_sd(player)
    if player is not None:
        prime_audio(player, hard=True)
    print("SD", "ok" if ok else "no")
    return ok


def load_song_list(player):
    """List songs. Flash: no SPI handoff. SD: park, list, caller must prime."""
    if list_songs is None:
        return False, []
    if SONGS_ON_FLASH:
        songs = list_songs()
        print("flash songs", len(songs))
        toy_log.event("song", "list", len(songs), "flash")
        return True, songs
    ok = acquire_sd(player)
    songs = list_songs() if ok else []
    return ok, songs


def restart_device(disp, keypad, player):
    """Hard reboot — use when audio/SPI is stuck after Songs/SD."""
    toy_log.event("restart")
    print("restart (hold *)")
    try:
        all_notes_off(player)
    except Exception:
        pass
    try:
        _clear_pads(keypad)
    except Exception:
        pass
    try:
        oled = getattr(disp, "oled", None)
        if oled is not None:
            oled.fill(0)
            oled.text("Restarting", 16, 24, 1)
            oled.show()
    except Exception:
        pass
    time.sleep_ms(150)
    import machine
    machine.reset()


def stop_song_engine(engine, player=None):
    if engine is not None:
        engine.stop_preview()
        engine.clear()
    elif player is not None:
        all_notes_off(player)


def song_active_count(engine):
    if engine is None:
        return 0
    return engine.active_count()


def song_parts_mask(song_parts):
    n = min(8, len(song_parts))
    return (1 << n) - 1 if n else 0


def redraw_song(disp, mode, song_pick, song_list, song_cursor, song_name, song_parts, engine,
                song_elapsed_ms=0, song_len_ms=0):
    draw_mode_icon(
        disp, mode,
        song_pick=song_pick,
        song_list=song_list,
        song_cursor=song_cursor,
        song_name=song_name,
        song_nparts=len(song_parts),
        song_active=song_active_count(engine),
        song_elapsed_ms=song_elapsed_ms,
        song_len_ms=song_len_ms,
    )


_song_preview_until = 0
_song_preview_engine = False  # True when preview uses SongEngine not MidiBed
_last_mode = MODE_PLAY


def stop_song_preview(bed, player, engine=None, prime=True, fast=False, hard=False):
    """Stop browse preview. fast=True skips gc only (still re-primes audio)."""
    global _song_preview_until, _song_preview_engine
    _song_preview_until = 0
    _song_preview_engine = False
    if engine is not None:
        engine.stop_preview()
    if bed is not None:
        try:
            bed.stop()
        except Exception:
            pass
    if not fast:
        gc.collect()
    if prime and player is not None:
        prime_audio(player, hard=hard)


def start_song_preview(bed, player, engine, song_list, cursor, sd_ok):
    """Play 3s of the highlighted song immediately (all tracks)."""
    if not SONG_PREVIEW:
        return
    global _song_preview_until, _song_preview_engine
    stop_song_preview(bed, player, engine, prime=False, fast=True)
    if not song_list:
        return
    if not SONGS_ON_FLASH and not sd_ok:
        return
    if cursor < 0 or cursor >= len(song_list):
        return
    label, path, _isdir = song_list[cursor]
    # Fast path: first 3s from .sev (small RAM, starts immediately)
    if engine is not None:
        try:
            if engine.load_preview(path, PREVIEW_MS):
                prime_audio(player, hard=True)
                engine.play_start = time.ticks_ms()
                _song_preview_engine = True
                _song_preview_until = time.ticks_add(engine.play_start, PREVIEW_MS)
                print("song preview", label, "sev", engine.n_events, "ev")
                return
            print("song preview sev miss", label)
        except Exception as e:
            print("song preview sev fail", e)
            engine.stop_preview()
            prime_audio(player, hard=True)
    else:
        print("song preview no engine")
    # Fallback: full .mid via MidiBed
    if not (bed and preview_midi_path):
        return
    mid = preview_midi_path(path)
    if not mid:
        return
    gc.collect()
    try:
        bed.start(mid, loop=False, pad=-1)
        prime_audio(player, hard=True)
        _song_preview_until = time.ticks_add(time.ticks_ms(), PREVIEW_MS)
        print("song preview", label, "mid")
    except MemoryError as e:
        gc.collect()
        print("song preview fail", e)
        prime_audio(player, hard=True)
    except Exception as e:
        print("song preview fail", e)
        stop_song_preview(bed, player, engine, hard=True)


def tick_song_preview(bed, player, engine, now):
    """End preview after PREVIEW_MS or when the file finishes."""
    global _song_preview_until, _song_preview_engine
    if not _song_preview_until:
        return False
    if _song_preview_engine:
        if engine is None or not engine.preview_mode:
            stop_song_preview(bed, player, engine)
            return False
    elif bed is not None and not bed.active:
        stop_song_preview(bed, player, engine)
        return False
    if time.ticks_diff(now, _song_preview_until) >= 0:
        stop_song_preview(bed, player, engine, prime=True, fast=True)
        return False
    return True


def song_preview_active(now):
    if not _song_preview_until:
        return False
    return time.ticks_diff(_song_preview_until, now) > 0


def apply_mode(
    new_mode, disp, keypad, player, bed, engine, sd_ok,
    song_cursor, song_name, song_parts, events, pending_off,
    bar_started, last_beat, beat_flash_until,
):
    """Enter a mode. Returns (mode, song_pick, song_list, song_cursor,
    events, pending_off, bar_started, last_beat, last_buttons, sd_ok)."""
    global _last_mode
    leaving_song = (_last_mode == MODE_SONG)
    invalidate_icon_page()  # new mode: always (re)draw its icon page
    toy_log.event("mode", MODE_NAMES[new_mode] if 0 <= new_mode < len(MODE_NAMES) else new_mode)
    exit_loop(player, bed)
    if _last_mode == MODE_MAKER:
        maker.leave(player)
    if band is not None and _last_mode == MODE_BAND:
        band.leave(engine, player)  # silence all parts + free the SEVT buffer
    stop_song_engine(engine, player)
    stop_song_preview(bed, player, engine, prime=False)
    song_list = []
    song_pick = True

    if new_mode != MODE_SONG:
        prime_audio(
            player,
            hard=False,
            chirp=(new_mode == MODE_PLAY),
        )

    if new_mode == MODE_SONG:
        if bed:
            bed.stop()
        silence_melody(player)
        show_song_splash(disp)
        mode_enter_pad_anim(keypad, MODE_SONG)
        songs_ok, song_list = load_song_list(player)
        prime_audio(player, hard=True)
        if not SONGS_ON_FLASH:
            sd_ok = songs_ok
        print("SD", "ok" if sd_ok else "no", "songs", len(song_list))
        if song_list:
            song_cursor = min(song_cursor, len(song_list) - 1)
        else:
            song_cursor = 0
        redraw_song(
            disp, MODE_SONG, True, song_list, song_cursor,
            song_name, song_parts, engine,
        )
        draw_pad_leds(keypad, MODE_SONG, 0, 0, song_browse=True, now_ms=time.ticks_ms())
        start_song_preview(bed, player, engine, song_list, song_cursor, sd_ok)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_SONG
        return (
            MODE_SONG, True, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_PLAY:
        if bed:
            bed.stop()
        try:
            keypad.set_brightness(1.0)
        except Exception:
            pass
        mode_enter_pad_anim(keypad, MODE_PLAY)
        draw_mode_icon(disp, MODE_PLAY, bed_on=False)
        draw_pad_leds(keypad, MODE_PLAY, 0, 0)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_PLAY
        return (
            MODE_PLAY, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_DRUMS:
        silence_melody(player)
        mode_enter_pad_anim(keypad, MODE_DRUMS)
        draw_mode_icon(disp, MODE_DRUMS, bed_on=bool(bed and bed.active))
        draw_pad_leds(keypad, MODE_DRUMS, 0, 0)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_DRUMS
        return (
            MODE_DRUMS, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_LOOP:
        events = []
        pending_off = []
        bar_started = True
        last_beat = -1
        mode_enter_pad_anim(keypad, MODE_LOOP)
        enter_loop(player, bed, sd_ok, start_bed)
        draw_mode_icon(
            disp, MODE_LOOP, 0, 0, bed_on=False,
        )
        rec, inv = loop_led_masks(time.ticks_ms())
        draw_pad_leds(
            keypad, MODE_LOOP, rec, 0, bed_pad=-1,
            invite_mask=inv, now_ms=time.ticks_ms(),
        )
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_LOOP
        return (
            MODE_LOOP, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_BAND and band is not None and engine is not None:
        # Band Builder: no splash / no blocking animation - the child taps right away.
        events = []
        pending_off = []
        if bed:
            try:
                bed.stop()
            except Exception:
                pass
        silence_melody(player)
        for _i in range(len(beat_flash_until)):
            beat_flash_until[_i] = 0
        try:
            keypad.set_brightness(1.0)
        except Exception:
            pass
        band.enter(engine, player)  # Rock Builder, loaded and silent
        draw_mode_icon(disp, MODE_BAND)
        band.draw_leds(keypad, engine, time.ticks_ms(), beat_flash_until)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_BAND
        return (
            MODE_BAND, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_MAKER:
        events = []
        pending_off = []
        if bed:
            bed.stop()
        silence_melody(player)
        maker.enter(player, time.ticks_ms())
        for i in range(len(beat_flash_until)):
            beat_flash_until[i] = 0
        keypad.set_brightness(1.0)
        draw_mode_icon(disp, MODE_MAKER)
        maker.start(time.ticks_ms(), player, show_splash=True)
        maker.draw_leds(keypad)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_MAKER
        return (
            MODE_MAKER, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_MANUAL:
        if bed:
            try:
                bed.stop()
            except Exception:
                pass
        events = []
        pending_off = []
        bar_started = False
        last_beat = -1
        reset_manual_tempo()
        mode_enter_pad_anim(keypad, MODE_MANUAL)
        draw_mode_icon(disp, MODE_MANUAL, 0, 0, bed_on=False, manual_bpm=manual_bpm())
        draw_pad_leds(keypad, MODE_MANUAL, 0, 0)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_MANUAL
        return (
            MODE_MANUAL, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    if new_mode == MODE_SIMON:
        events = []
        pending_off = []
        silence_melody(player)
        if bed:
            try:
                bed.stop()
            except Exception:
                pass
        else:
            print("SIMON missing - upload toy_simon.py")
        mode_enter_pad_anim(keypad, MODE_SIMON)
        prime_audio(player, chirp=True, hard=(_last_mode == MODE_SONG))
        if simon is not None:
            simon.enter(time.ticks_ms())
        lvl, msg, best = simon.ui_state() if simon else (0, "no simon.py", 0)
        draw_mode_icon(
            disp, MODE_SIMON,
            simon_level=lvl, simon_msg=msg, simon_best=best,
        )
        if simon is not None:
            try:
                keypad.set_brightness(1.0)
            except Exception:
                pass
            simon.draw_leds(keypad, time.ticks_ms())
        else:
            draw_pad_leds(keypad, MODE_SIMON, 0, 0)
        last_buttons = keypad.get_button_states()
        _last_mode = MODE_SIMON
        return (
            MODE_SIMON, song_pick, song_list, song_cursor,
            events, pending_off, bar_started, last_beat, last_buttons, sd_ok,
        )

    # Fallback → PIANO
    return apply_mode(
        MODE_PLAY, disp, keypad, player, bed, engine, sd_ok,
        song_cursor, song_name, song_parts, events, pending_off,
        bar_started, last_beat, beat_flash_until,
    )


def cycle_mode(mode, delta):
    try:
        i = MODE_CYCLE.index(mode)
    except ValueError:
        i = 0
    return MODE_CYCLE[(i + delta) % len(MODE_CYCLE)]


# Manual Looper: bar length follows the kid's taps (default = toy_const BAR_MS)
_manual_bar_ms = BAR_MS


def reset_manual_tempo():
    global _manual_bar_ms
    _manual_bar_ms = BAR_MS


def manual_bpm():
    ms = _manual_bar_ms if _manual_bar_ms > 0 else BAR_MS
    return max(40, min(240, (60000 * BEATS) // ms))


def _estimate_manual_bar_ms(events, old_ms, now, bar_start):
    """Guess 4/4 bar length from gaps between recorded taps."""
    if not events:
        elapsed = time.ticks_diff(now, bar_start) if bar_start else 0
        if elapsed < 800:
            return old_ms
        return max(1200, min(4800, elapsed))

    offsets = sorted(ev[0] for ev in events)
    # Merge near-simultaneous hits (chords / doubles) into one onset
    uniq = [offsets[0]]
    for o in offsets[1:]:
        if o - uniq[-1] >= 60:
            uniq.append(o)

    if len(uniq) >= 2:
        gaps = [uniq[i + 1] - uniq[i] for i in range(len(uniq) - 1)]
        gaps.sort()
        mid = gaps[len(gaps) // 2]
        beat_ms = mid
        # Likely 8ths if very short; half-notes if very long
        if beat_ms < 280:
            beat_ms *= 2
        elif beat_ms > 900:
            beat_ms //= 2
        beat_ms = max(280, min(900, beat_ms))
        new_ms = beat_ms * BEATS
    else:
        elapsed = time.ticks_diff(now, bar_start)
        if elapsed < 800:
            elapsed = old_ms
        new_ms = elapsed

    return max(1200, min(4800, int(new_ms)))


def lock_manual_tempo(events, now, bar_start):
    """Long-press drum: set loop tempo from the kid's recorded taps."""
    global _manual_bar_ms
    old = _manual_bar_ms if _manual_bar_ms > 0 else BAR_MS
    new = _estimate_manual_bar_ms(events, old, now, bar_start)
    if new != old and events and old > 0:
        for ev in events:
            ev[0] = (ev[0] * new) // old
            if ev[0] >= new:
                ev[0] = new - 1
            ev[3] = False
    _manual_bar_ms = new
    print("manual tempo", manual_bpm(), "bpm bar", new)
    return new


def start_bed(bed, player, path, pad, sd_ok, restore_prog=True):
    toy_log.event("drum", "bed", pad, path)
    if bed is None:
        toy_log.err("drum", "no MidiBed")
        return False
    if SONGS_ON_FLASH and not sd_ok:
        toy_log.event("drum", "skip_sd", pad)
        return False
    if not sd_ok:
        sd_ok = acquire_sd(player)
        toy_log.event("sd", "acquire", sd_ok)
    if not sd_ok:
        toy_log.err("drum", "no_sd", path)
        return False
    try:
        bed.start(path, loop=True, pad=pad)
        if restore_prog:
            prime_audio(player, hard=True)
        toy_log.event("drum", "bed_ok", pad)
        return True
    except Exception as e:
        toy_log.exc("start_bed", e)
        if acquire_sd(player):
            try:
                bed.start(path, loop=True, pad=pad)
                if restore_prog:
                    prime_audio(player, hard=True)
                return True
            except Exception as e2:
                toy_log.exc("start_bed_retry", e2)
        return False


def main():
    dbg("Kid MIDI toy", "DEBUG" if DEBUG else "RELEASE")
    toy_log.event("boot", "toy", "flash" if SONGS_ON_FLASH else "sd")
    # Audio + keypad first (OLED can hang SoftI2C on bad wiring)
    try:
        import hw_startup_test
        hw_ok, hw_code, hw_msg = hw_startup_test.run()
    except Exception as e:
        toy_log.exc("hw_probe", e)
        hw_ok, hw_code, hw_msg = False, 11, str(e)

    # Create keypad AFTER the probe — idle GPIO scan must not steal LED SPI pins.
    keypad = picokeypad.PicoKeypad()
    keypad.set_brightness(0.5)
    dbg("keypad ok")
    if not hw_ok:
        toy_log.event("hw", "FATAL", "E%02d" % hw_code, hw_msg)
        import hw_startup_test as _hw
        _hw.fatal_hold(keypad, hw_code, hw_msg)

    player = init_player_retry(settle_ms=80, attempts=3)
    if not _vs1053_ok(player, log_fail=True, where="boot"):
        toy_log.event("audio", "DEAD")
        print("VS1053 not talking — retrying reset + RT-MIDI")
        try:
            recover_midi_after_sd(player, hard=True)
        except Exception as e:
            toy_log.exc("audio_recover", e)
        if _vs1053_ok(player, log_fail=True, where="boot_recover"):
            toy_log.event("audio", "recover_ok")
        else:
            toy_log.event("audio", "recover_still_dead")
            print("VS1053 still silent — check XRESET GP26 and SPI")
    else:
        toy_log.event("audio", "boot_ok")
    toy_log.event("boot", "audio")
    dbg("audio ok")

    disp = None
    try:
        toy_log.event("oled", "init")
        disp = Display()
        toy_log.event("oled", "ok" if getattr(disp, "oled", None) else "none")
    except Exception as e:
        toy_log.exc("oled", e)
        print("OLED skip:", e)

        class _NoDisp:
            oled = None

            def read_buttons(self):
                return {"UP": False, "DOWN": False, "*": False, "#": False,
                        "LEFT": False, "RIGHT": False}

            def keep_alive(self):
                pass

        disp = _NoDisp()

    bed = MidiBed(player) if MidiBed else None
    engine = SongEngine(player) if SongEngine else None
    if engine is not None:
        engine.debug = DEBUG

    sd_ok = False
    if mount_sd and SD_MOUNT_AT_BOOT and not SONGS_ON_FLASH:
        try:
            if SD_SHARED_BUS:
                prepare_sd_bus(player)
            sd_ok = bool(mount_sd(**_sd_kwargs(player)))
        except Exception:
            sd_ok = False
        recover_midi_after_sd(player, hard=True)
        _vs1053_ok(player, log_fail=True, where="boot_sd")
        toy_log.event("sd", "boot", "ok" if sd_ok else "no")
        print("SD", "ok" if sd_ok else "no")
    else:
        print("SD skip boot mount")
        toy_log.event("sd", "skip_boot")

    # --- General boot: load Piano as part of startup (not a separate mode) ---
    print("boot...")
    try:
        keypad.set_brightness(1.0)
    except Exception:
        pass

    def _boot_ui(frac, msg="Loading"):
        """Shared boot progress: OLED bar + keypad fill."""
        draw_keypad_loading(keypad, frac)
        if getattr(disp, "oled", None) is None:
            ensure_oled(disp, force=False)
        oled = getattr(disp, "oled", None)
        if oled is None:
            return
        try:
            oled.fill(0)
            oled.text("Kid MIDI", 32, 4, 1)
            oled.text(msg[:16], 0, 20, 1)
            pct = int(frac * 100 + 0.5)
            oled.text("%d%%" % pct, 48, 32, 1)
            oled.rect(8, 48, 112, 10, 1)
            w = int(108 * frac + 0.5)
            if w > 0:
                oled.fill_rect(10, 50, w, 6, 1)
            oled.show()
        except Exception:
            pass

    _boot_ui(0.5, "Piano ready")
    print("piano chords baked")
    if not SONGS_ON_FLASH:
        recover_midi_after_sd(player, hard=True)
    prime_piano(player)
    _boot_ui(1.0, "Ready")
    time.sleep_ms(80)

    # Release: defer song list until Songs mode (SD walk is slow)
    song_list = list_songs() if (DEBUG and list_songs and (SONGS_ON_FLASH or sd_ok)) else []
    song_cursor = 0
    song_pick = True
    song_name = ""
    song_parts = []
    song_data_cache = {}
    song_path = ""
    song_len_ms = 0
    song_counted_in = False
    last_song_ui = 0
    last_led_ui = 0
    last_led_sig = -1
    last_simon_ui = (-1, "", -1)
    last_oled_btn = {"UP": False, "DOWN": False, "*": False, "#": False,
                     "LEFT": False, "RIGHT": False}

    # The safe two-phase intro is longer than eight seconds overall. Start
    # the watchdog here and feed the SAME instance throughout boot and play.
    try:
        from machine import WDT
        _wdt = WDT(timeout=8000)
    except Exception:
        _wdt = None
    try:
        startup_show(disp, keypad, player, engine=engine, watchdog=_wdt)
    except Exception as e:
        print("startup skip:", e)
        toy_log.exc("intro", e)
        _clear_pads(keypad)
    try:
        keypad.set_brightness(1.0)
    except Exception:
        pass

    # Boot lands in Piano — chords already loaded above
    mode = MODE_PLAY
    events = []
    pending_off = []
    last_buttons = 0
    volume_hold = VolumeHold()
    from config import MIDI_CC_VOLUME
    midi_volume = MIDI_CC_VOLUME
    bar_started = False
    bar_start = time.ticks_ms()
    last_beat = -1
    last_loop_ui = None
    press_start = {}
    hold_fired = set()
    hold_mode = -1  # mode the hold tracking belongs to
    beat_flash_until = [0] * NUM_CHORD_PADS

    # Diagnostic: preserve the running synth after the intro instead of
    # reloading RT-MIDI. The pre-intro initialization remains unchanged.
    toy_log.event("audio", "post_intro_reload_skipped")
    ensure_oled(disp, force=True)
    draw_mode_icon(disp, mode)
    draw_pad_leds(keypad, mode, 0, 0)
    print("READY")
    toy_log.event("boot", "READY")
    dbg("OLED", "ok" if _oled_alive(disp) else "off", "scan=", _oled_scan(disp))
    # Ignore pads held through the intro so the first post-boot press is clean
    last_buttons = keypad.get_button_states()

    was_song_playing = False
    star_hold_start = 0
    star_long_fired = False
    while True:
        if _wdt is not None:
            _wdt.feed()
        now = time.ticks_ms()
        if mode == MODE_MAKER:
            maker.tick(now, player)
        # SoftI2C OLED stalls MIDI — freeze display while a picked song plays.
        song_playing = bool(
            mode == MODE_SONG and (not song_pick)
            and engine is not None and engine.any_active()
        )
        if was_song_playing and not song_playing:
            toy_log.event("song", "end", song_name)
            prime_audio(player, hard=True)
            ensure_oled(disp, force=True)
            el = engine.elapsed_ms(now) if engine else 0
            redraw_song(
                disp, mode, song_pick, song_list, song_cursor,
                song_name, song_parts, engine,
                song_elapsed_ms=el, song_len_ms=song_len_ms,
            )
        was_song_playing = song_playing

        loop_busy = mode == MODE_LOOP and (loop_drums_on() or loop_chords_on())
        # Band Builder: any part sounding = OLED frozen (SoftI2C stalls MIDI)
        band_playing = bool(
            mode == MODE_BAND and band is not None and band.playing(engine)
        )
        keys_sounding = bool(pending_off)
        # Piano: never SoftI2C — that is what mutes RT-MIDI after a few keys
        if (hasattr(disp, "keep_alive") and mode != MODE_PLAY
                and (not song_playing) and (not loop_busy) and (not keys_sounding)
                and not song_preview_active(now)
                and (not band_playing) and not (mode == MODE_MAKER and maker.busy())):
            was_off = disp.oled is None
            disp.keep_alive()
            if was_off and disp.oled is not None:
                prime_audio(player, hard=True)
                if mode == MODE_SONG:
                    el = engine.elapsed_ms(now) if engine else 0
                    redraw_song(
                        disp, mode, song_pick, song_list, song_cursor,
                        song_name, song_parts, engine,
                        song_elapsed_ms=el, song_len_ms=song_len_ms,
                    )
                else:
                    draw_mode_icon(
                        disp, mode,
                        beat=last_beat if mode in (MODE_LOOP, MODE_MANUAL) else -1,
                        n_events=len(events),
                        bed_on=bool(bed and bed.active),
                    )

        preview_on = SONG_PREVIEW and mode == MODE_SONG and song_pick and song_preview_active(now)
        if preview_on:
            if _song_preview_engine and engine is not None and engine.preview_mode:
                engine.poll(budget=200)
            elif bed is not None:
                bed.poll(budget=200)
            tick_song_preview(bed, player, engine, now)
        elif bed is not None and bed.active and not song_playing and mode not in (MODE_LOOP, MODE_SIMON):
            bed.poll(budget=12)
            if bed.active and hasattr(bed, "consume_hits"):
                for note in bed.consume_hits():
                    pad = drum_note_to_pad(note)
                    if pad >= 0:
                        beat_flash_until[pad] = time.ticks_add(now, BEAT_FLASH_MS)

        # Song engine: MIDI first. OLED frozen while playing (SoftI2C = lag).
        if engine is not None and mode == MODE_SONG and (not song_pick):
            engine.poll(budget=200 if song_playing else 96)
            flash_ms = SONG_FLASH_MS
            bpm = getattr(engine, "bpm", 0) or 0
            if bpm >= 40:
                # ~1/4 of a beat, clamped so dense tracks still flicker
                flash_ms = max(45, min(90, 15000 // bpm))
            for pad in engine.consume_hit_pads():
                beat_flash_until[pad] = time.ticks_add(now, flash_ms)

        # Band Builder: same engine clock for every part; flash pads on note-ons.
        if engine is not None and mode == MODE_BAND and band is not None and band.loaded():
            engine.poll(budget=200 if band_playing else 96)
            band.on_hits(engine, engine.consume_hit_pads(), now, beat_flash_until)

        if mode == MODE_SIMON and simon is not None:
            simon.tick(now, player)
            lvl, msg, best = simon.ui_state()
            ui = (lvl, msg, best)
            if ui != last_simon_ui:
                draw_mode_icon(
                    disp, MODE_SIMON,
                    simon_level=lvl, simon_msg=msg, simon_best=best,
                )
                last_simon_ui = ui

        buttons = keypad.get_button_states()
        pressed = buttons & ~last_buttons
        released = last_buttons & ~buttons
        last_buttons = buttons

        volume_delta = volume_hold.poll(buttons, now)
        if volume_delta:
            new_volume = max(0, min(127, midi_volume + volume_delta))
            if new_volume != midi_volume:
                midi_volume = player.set_midi_volume(new_volume)
                print("MIDI volume", midi_volume)

        bed_on = bool(bed and bed.active)
        bed_pad = bed.pad if bed_on else -1

        # --- OLED screen buttons (primary UI; mode pads off) ---
        if hasattr(disp, "read_buttons"):
            ob = disp.read_buttons()
            o_up = ob.get("UP", False) and not last_oled_btn.get("UP", False)
            o_dn = ob.get("DOWN", False) and not last_oled_btn.get("DOWN", False)
            o_hash = (
                (ob.get("#", False) or ob.get("RIGHT", False))
                and not (last_oled_btn.get("#", False) or last_oled_btn.get("RIGHT", False))
            )
            # * short = mode action on release; hold ~2.5s = reboot
            star_now = ob.get("*", False) or ob.get("LEFT", False)
            star_was = (
                last_oled_btn.get("*", False) or last_oled_btn.get("LEFT", False)
            )
            if star_now and not star_was:
                star_hold_start = now
                star_long_fired = False
            elif star_now and star_hold_start and not star_long_fired:
                if time.ticks_diff(now, star_hold_start) >= STAR_RESTART_MS:
                    star_long_fired = True
                    restart_device(disp, keypad, player)
            o_star = False
            if star_was and not star_now and star_hold_start and not star_long_fired:
                if time.ticks_diff(now, star_hold_start) < STAR_RESTART_MS:
                    o_star = True
            if not star_now:
                star_hold_start = 0
                star_long_fired = False
            last_oled_btn = ob

            want_cycle = False
            cycle_delta = 0

            if mode == MODE_SONG and song_pick:
                if o_hash:
                    toy_log.event("song", "confirm_button", "cursor", song_cursor,
                                  "songs", len(song_list), "engine", engine is not None,
                                  "up", o_up, "down", o_dn)
                if o_up and song_list:
                    stop_song_preview(bed, player, engine, prime=False, fast=True)
                    song_cursor = (song_cursor - 1) % len(song_list)
                    redraw_song(
                        disp, mode, True, song_list, song_cursor,
                        song_name, song_parts, engine,
                    )
                    start_song_preview(bed, player, engine, song_list, song_cursor, sd_ok)
                elif o_dn and song_list:
                    stop_song_preview(bed, player, engine, prime=False, fast=True)
                    song_cursor = (song_cursor + 1) % len(song_list)
                    redraw_song(
                        disp, mode, True, song_list, song_cursor,
                        song_name, song_parts, engine,
                    )
                    start_song_preview(bed, player, engine, song_list, song_cursor, sd_ok)
                elif o_hash and song_list and engine:
                    stop_song_preview(bed, player, engine, prime=False)
                    gc.collect()
                    if not SONGS_ON_FLASH:
                        sd_ok = acquire_sd(player)
                        print("SD", "ok" if sd_ok else "no")
                    label, path, _isdir = song_list[song_cursor]
                    stop_song_engine(engine, player)
                    song_data_cache.clear()
                    song_name = label
                    song_path = path
                    song_pick = False
                    print("song load", song_name, "...")
                    toy_log.event("song", "load", song_name, path)
                    ok = load_song_with_bar(
                        disp, engine, [], song_data_cache, path,
                        keypad=keypad,
                    )
                    prime_audio(player, hard=True)
                    if ok:
                        song_parts = song_parts_from_engine(path, engine) if song_parts_from_engine else []
                    else:
                        song_parts = []
                    song_len_ms = engine.length_ms if engine else 0
                    print(
                        "song", song_name, "ok" if ok else "FAIL",
                        "parts", len(song_parts), "len_ms", song_len_ms,
                        "events", engine.n_events if engine else 0,
                        "src", engine.source if engine else "?",
                    )
                    toy_log.event(
                        "song", "ok" if ok else "FAIL", song_name,
                        engine.n_events if engine else 0,
                    )
                    redraw_song(
                        disp, mode, False, song_list, song_cursor,
                        song_name, song_parts, engine,
                        song_elapsed_ms=0, song_len_ms=song_len_ms,
                    )
                    if ok:
                        start_pad = engine.pick_start_pad()
                        kind = "?"
                        try:
                            from song_engine import IK_NAMES
                            k = (
                                engine.kinds[start_pad]
                                if start_pad < len(engine.kinds) else 0
                            )
                            kind = IK_NAMES[k] if k < len(IK_NAMES) else "?"
                        except Exception:
                            pass
                        print(
                            "song start pad", start_pad, kind,
                            "first_ms",
                            engine.first_ms[start_pad]
                            if start_pad < len(engine.first_ms) else -1,
                            "bpm", getattr(engine, "bpm", 100),
                        )
                        _clear_pads(keypad)
                        show_song_playing(disp, engine)
                        song_count_in(
                            player, keypad,
                            bpm=getattr(engine, "bpm", 100),
                            start_pad=start_pad,
                            song_engine=engine,
                        )
                        prime_audio(player, hard=True)
                        song_counted_in = True
                        engine.set_pad(start_pad, True)
                        draw_pad_leds(
                            keypad, MODE_SONG, engine.active_mask(), 0,
                            song_mask=engine.parts_mask(),
                            invite_mask=engine.invite_mask(now),
                            now_ms=now,
                            song_engine=engine,
                        )
                        last_led_sig = -1
                        last_buttons = keypad.get_button_states()
                    else:
                        song_pick = True
                        prime_audio(player, hard=True)
                        draw_pad_leds(keypad, MODE_SONG, 0, 0, song_engine=engine)
                elif o_star:
                    (
                        mode, song_pick, song_list, song_cursor,
                        events, pending_off, bar_started, last_beat,
                        last_buttons, sd_ok,
                    ) = apply_mode(
                        MODE_PLAY, disp, keypad, player, bed, engine, sd_ok,
                        song_cursor, song_name, song_parts, events, pending_off,
                        bar_started, last_beat, beat_flash_until,
                    )
            elif mode == MODE_SONG and (not song_pick):
                if o_star:
                    stop_song_engine(engine, player)
                    song_pick = True
                    songs_ok, song_list = load_song_list(player)
                    prime_audio(player, hard=True)
                    if not SONGS_ON_FLASH:
                        sd_ok = songs_ok
                    print("SD", "ok" if sd_ok else "no", "songs", len(song_list))
                    redraw_song(
                        disp, mode, True, song_list, song_cursor,
                        song_name, song_parts, engine,
                    )
                    start_song_preview(bed, player, engine, song_list, song_cursor, sd_ok)
                elif o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
            elif mode == MODE_PLAY:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif o_hash or o_star:
                    # * / # cycle chord packs + recolor pads
                    silence_melody(player)
                    pending_off = []
                    for i in range(NUM_CHORD_PADS):
                        beat_flash_until[i] = 0
                    name = cycle_play_chord_set(1 if o_hash else -1, sd_ok, player)
                    show_chord_set_flash(disp, keypad, name)
                    draw_mode_icon(disp, MODE_PLAY)
                    draw_pad_leds(keypad, MODE_PLAY, 0, 0)
                    last_led_sig = -1
            elif mode == MODE_LOOP:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif o_hash or o_star:
                    name = cycle_jam_kit(1 if o_hash else -1, player=player)
                    show_jam_kit_flash(disp, keypad, name)
                    draw_mode_icon(
                        disp, MODE_LOOP, loop_beat(), 0,
                        bed_on=loop_drums_on(),
                    )
                    last_led_sig = -1
                    last_loop_ui = None
            elif mode == MODE_DRUMS:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif o_hash or o_star:
                    # # = next percussion set, * = previous
                    name = cycle_drum_set(1 if o_hash else -1)
                    show_drum_set_flash(disp, keypad, name)
                    draw_mode_icon(
                        disp, MODE_DRUMS, bed_on=bool(bed and bed.active),
                    )
                    # Audition the new set with its first pad
                    hit = DRUM_HITS[0]
                    player.note_on(hit, 100, DRUM_CH)
                    pending_off.append(
                        (time.ticks_add(time.ticks_ms(), 200), hit, DRUM_CH)
                    )
                    last_led_sig = -1
            elif mode == MODE_BAND:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif (o_hash or o_star) and band is not None:
                    # # = next song, * = previous. Stops all parts first, loads
                    # the new arrangement silent, then (silent) redraws the OLED.
                    band.change(engine, player, 1 if o_hash else -1)
                    for _i in range(len(beat_flash_until)):
                        beat_flash_until[_i] = 0
                    # Silent here (change() stopped everything): name card, then the icon
                    show_name_flash(
                        disp, "Band Builder", band.song_label(),
                        band.song_index(), band.song_count(),
                    )
                    draw_mode_icon(disp, MODE_BAND)
                    band.draw_leds(keypad, engine, now, beat_flash_until)
                    last_led_sig = -1
            elif mode == MODE_MAKER:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif o_star:
                    maker.clear(player)
                    draw_mode_icon(disp, MODE_MAKER)
                    last_led_sig = -1
            elif mode == MODE_MANUAL:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif o_star:
                    events = []
                    silence_melody(player)
                    pending_off = []
                    bar_started = False
                    last_beat = -1
                    reset_manual_tempo()
                    draw_mode_icon(
                        disp, MODE_MANUAL, 0, 0,
                        bed_on=False, manual_bpm=manual_bpm(),
                    )
                    last_led_sig = -1
            elif mode == MODE_SIMON:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1
                elif o_star and simon is not None:
                    simon.restart(now)
                    lvl, msg, best = simon.ui_state()
                    draw_mode_icon(
                        disp, MODE_SIMON,
                        simon_level=lvl, simon_msg=msg, simon_best=best,
                    )
                    last_simon_ui = (lvl, msg, best)
                    last_led_sig = -1
            else:
                if o_up or o_dn:
                    want_cycle = True
                    cycle_delta = -1 if o_up else 1

            if want_cycle:
                nxt = cycle_mode(mode, cycle_delta)
                (
                    mode, song_pick, song_list, song_cursor,
                    events, pending_off, bar_started, last_beat,
                    last_buttons, sd_ok,
                ) = apply_mode(
                    nxt, disp, keypad, player, bed, engine, sd_ok,
                    song_cursor, song_name, song_parts, events, pending_off,
                    bar_started, last_beat, beat_flash_until,
                )

        # Mode pads optional (USE_MODE_PADS=False for now)
        if USE_MODE_PADS:
            pad_mode = None
            if pressed & (1 << PAD_SONG):
                pad_mode = MODE_SONG
            elif pressed & (1 << PAD_PLAY):
                pad_mode = MODE_PLAY
            elif pressed & (1 << PAD_DRUMS):
                pad_mode = MODE_DRUMS
            elif pressed & (1 << PAD_LOOP):
                pad_mode = MODE_LOOP
            if pad_mode is not None:
                (
                    mode, song_pick, song_list, song_cursor,
                    events, pending_off, bar_started, last_beat,
                    last_buttons, sd_ok,
                ) = apply_mode(
                    pad_mode, disp, keypad, player, bed, engine, sd_ok,
                    song_cursor, song_name, song_parts, events, pending_off,
                    bar_started, last_beat, beat_flash_until,
                )

        # A pad held while the mode changed is never released in the new mode, so
        # its old press time would later fire a bogus long-press (e.g. a drum bed).
        if mode != hold_mode:
            press_start.clear()
            hold_fired.clear()
            hold_mode = mode

        # Track holds: DRUMS=all 16, MANUAL=drums 0-7, EASY=chords 8-15
        hold_n = 0
        hold_base = 0
        if mode == MODE_DRUMS:
            hold_n = NUM_DRUM_PADS
            hold_base = 0
        elif mode == MODE_MANUAL:
            hold_n = LOOP_DRUM_PADS
            hold_base = 0
        elif mode == MODE_LOOP:
            hold_n = 8
            hold_base = LOOP_DRUM_PADS
        for j in range(hold_n):
            i = hold_base + j
            bit = 1 << i
            if pressed & bit:
                press_start[i] = now
                hold_fired.discard(i)
            if released & bit:
                press_start.pop(i, None)

        # Hold: DRUMS = SD bed; MANUAL = lock tempo; EASY = chord off
        if mode == MODE_DRUMS:
            for i in range(NUM_DRUM_PADS):
                if i in press_start and i not in hold_fired and i not in VOLUME_PADS:
                    if time.ticks_diff(now, press_start[i]) >= HOLD_MS:
                        hold_fired.add(i)
                        path = PATTERN_PATHS[i % len(PATTERN_PATHS)]
                        ok = start_bed(bed, player, path, i, sd_ok)
                        if not ok:
                            hit = DRUM_HITS[i % len(DRUM_HITS)]
                            player.note_on(hit, 127, DRUM_CH)
                            pending_off.append(
                                (time.ticks_add(now, 200), hit, DRUM_CH)
                            )
                        else:
                            draw_mode_icon(disp, mode, bed_on=True)
        elif mode == MODE_MANUAL:
            for i in range(LOOP_DRUM_PADS):
                if i in press_start and i not in hold_fired and i not in VOLUME_PADS:
                    if time.ticks_diff(now, press_start[i]) >= HOLD_MS:
                        hold_fired.add(i)
                        # Stop any leftover SD bed; tempo comes from taps
                        if bed:
                            try:
                                bed.stop()
                            except Exception:
                                pass
                        if events or bar_started:
                            lock_manual_tempo(events, now, bar_start)
                            bar_start = now
                            for ev in events:
                                ev[3] = False
                            # Confirm click
                            player.note_on(76, 100, DRUM_CH)
                            pending_off.append(
                                (time.ticks_add(now, 80), 76, DRUM_CH)
                            )
                            beat_flash_until[i] = time.ticks_add(now, 200)
                            draw_mode_icon(
                                disp, MODE_MANUAL,
                                beat=0, n_events=len(events),
                                bed_on=False, manual_bpm=manual_bpm(),
                            )
                            last_beat = -1
                            last_led_sig = -1
                        else:
                            # Nothing recorded yet — soft tip click
                            player.note_on(DRUM_HITS[i], 90, DRUM_CH)
                            pending_off.append(
                                (time.ticks_add(now, 120), DRUM_HITS[i], DRUM_CH)
                            )
        elif mode == MODE_LOOP:
            for j in range(8):
                i = LOOP_DRUM_PADS + j
                if i in press_start and i not in hold_fired and i not in VOLUME_PADS:
                    if time.ticks_diff(now, press_start[i]) >= HOLD_MS:
                        hold_fired.add(i)
                        if loop_chords_on():
                            loop_silence_chords(player)
                            beat_flash_until[i] = time.ticks_add(now, 180)
                            last_loop_ui = None
                            last_led_sig = -1

        # --- SONG: white until pressed; press turns that part on ---
        if mode == MODE_SONG and (not song_pick) and engine and engine.n_parts > 0:
            for i in range(min(8, engine.n_parts)):
                bit = 1 << (i + 4)  # Song instruments use middle rows, pads 4..11.
                if not (pressed & bit):
                    continue
                label = "?"
                if song_parts and i < len(song_parts):
                    label = song_parts[i].get("label", "?")
                if engine.active[i]:
                    engine.set_pad(i, False)
                    print("inst off", i, label)
                    if not engine.any_active():
                        song_counted_in = False
                else:
                    # After every part is off, count in once, then only this key.
                    starting = not engine.any_active()
                    if starting and not song_counted_in:
                        _clear_pads(keypad)
                        show_song_playing(disp, engine)
                        song_count_in(
                            player, keypad,
                            bpm=getattr(engine, "bpm", 100),
                            start_pad=i,
                            song_engine=engine,
                        )
                        prime_audio(player)
                        song_counted_in = True
                        last_buttons = keypad.get_button_states()
                    engine.set_pad(i, True)
                    print(
                        "inst on", i, label,
                        "t=", engine.elapsed_ms(),
                        "bpm", getattr(engine, "bpm", 100),
                    )
                    draw_pad_leds(
                        keypad, MODE_SONG, engine.active_mask(), 0,
                        song_mask=engine.parts_mask(),
                        invite_mask=engine.invite_mask(now),
                        now_ms=now,
                        song_engine=engine,
                    )
                    last_led_sig = -1
                if not engine.any_active():
                    redraw_song(
                        disp, mode, False, song_list, song_cursor,
                        song_name, song_parts, engine,
                        song_elapsed_ms=0, song_len_ms=song_len_ms,
                    )

        # --- BAND BUILDER: pads 0-7 toggle instruments; 8-15 reserved (no action) ---
        elif mode == MODE_BAND and band is not None:
            for i in range(8):
                if pressed & (1 << i):
                    if band.press(engine, i, now):
                        beat_flash_until[i] = time.ticks_add(now, 140)
                        last_led_sig = -1

        elif mode == MODE_MAKER:
            for i in range(16):
                if pressed & (1 << i):
                    maker.press(i, time.ticks_ms(), player)
                    last_led_sig = -1

        # --- PIANO: 16 scale notes (one key; * / # cycles scale) ---
        elif mode == MODE_PLAY:
            for i in range(NUM_CHORD_PADS):
                bit = 1 << i
                if not (pressed & bit):
                    continue
                chord = CHORDS[i]
                toy_log.event("audio", "pad", i, player.dreq.value())
                for note in chord:
                    player.note_on(note, VELOCITY, CHANNEL)
                    pending_off.append(
                        (time.ticks_add(now, CHORD_MS), note, CHANNEL)
                    )
                beat_flash_until[i] = time.ticks_add(now, CHORD_MS)

        # --- DRUMS: full board one-shot hits (press, like Piano) ---
        elif mode == MODE_DRUMS:
            for i in range(NUM_DRUM_PADS):
                bit = 1 << i
                if pressed & bit and i not in hold_fired:
                    hit = DRUM_HITS[i]
                    player.note_on(hit, VELOCITY, DRUM_CH)
                    pending_off.append(
                        (time.ticks_add(now, 120), hit, DRUM_CH)
                    )
                    beat_flash_until[i] = time.ticks_add(now, BEAT_FLASH_MS)

        # --- EASY looper: bar-quantized chord packs + software drums ---
        elif mode == MODE_LOOP:
            for i in range(16):
                if pressed & (1 << i):
                    loop_pad_press(player, i)
                    beat_flash_until[i] = time.ticks_add(now, 100)
            if loop_tick(player, bed, buttons, now, sd_ok, start_bed):
                last_led_sig = -1
                last_beat = -1
            # Short pad react on each software-drum hit
            for pad in loop_hits():
                beat_flash_until[pad] = time.ticks_add(now, 90)

        # --- MANUAL looper: tap drums+keys, hold drum = lock tempo ---
        elif mode == MODE_MANUAL:
            mbar = _manual_bar_ms if _manual_bar_ms > 0 else BAR_MS
            if bar_started:
                while time.ticks_diff(now, bar_start) >= mbar:
                    bar_start = time.ticks_add(bar_start, mbar)
                    for ev in events:
                        ev[3] = False

            # Drum taps on pads 0-7 (short release) → live + loop
            for i in range(LOOP_DRUM_PADS):
                bit = 1 << i
                if released & bit and i not in hold_fired:
                    hit = DRUM_HITS[i]
                    if not bar_started:
                        bar_started = True
                        bar_start = now
                        offset = 0
                    else:
                        offset = time.ticks_diff(now, bar_start) % mbar
                    player.note_on(hit, VELOCITY, DRUM_CH)
                    pending_off.append(
                        (time.ticks_add(now, 120), hit, DRUM_CH)
                    )
                    if len(events) < MAX_EVENTS:
                        events.append([offset, hit, i, True])
                    beat_flash_until[i] = time.ticks_add(now, BEAT_FLASH_MS)

            # Piano on pads 8-15 → live + loop
            for j in range(8):
                i = LOOP_DRUM_PADS + j
                bit = 1 << i
                if released & bit:
                    note = LOOP_PIANO_NOTES[j]
                    if not bar_started:
                        bar_started = True
                        bar_start = now
                        offset = 0
                    else:
                        offset = time.ticks_diff(now, bar_start) % mbar
                    player.note_on(note, VELOCITY, CHANNEL)
                    pending_off.append(
                        (time.ticks_add(now, NOTE_MS), note, CHANNEL)
                    )
                    if len(events) < MAX_EVENTS:
                        events.append([offset, note, i, True])
                    beat_flash_until[i] = time.ticks_add(now, NOTE_MS)

            if bar_started:
                pos = time.ticks_diff(now, bar_start)
                for ev in events:
                    if not ev[3] and pos >= ev[0]:
                        pad = ev[2]
                        note = ev[1]
                        if pad < LOOP_DRUM_PADS:
                            ch = DRUM_CH
                            dur = 120
                        else:
                            ch = CHANNEL
                            dur = NOTE_MS
                        player.note_on(note, VELOCITY, ch)
                        pending_off.append(
                            (time.ticks_add(now, dur), note, ch)
                        )
                        ev[3] = True
                        beat_flash_until[pad] = time.ticks_add(now, dur)

        elif mode == MODE_SIMON and simon is not None:
            for pad in SIMON_PADS:
                bit = 1 << pad
                if pressed & bit:
                    if simon.on_press(pad, player):
                        lvl, msg, best = simon.ui_state()
                        last_simon_ui = (lvl, msg, best)
                        draw_mode_icon(
                            disp, MODE_SIMON,
                            simon_level=lvl, simon_msg=msg, simon_best=best,
                        )
                if released & bit:
                    simon.on_release(pad, player)

        # Note offs (melody / one-shot drums only)
        still = []
        for deadline, note, ch in pending_off:
            if time.ticks_diff(now, deadline) >= 0:
                player.note_off(note, ch)
            else:
                still.append((deadline, note, ch))
        pending_off = still

        recorded = 0
        for ev in events:
            recorded |= 1 << ev[2]
        if mode in (MODE_SONG, MODE_BAND) and engine is not None:
            recorded |= engine.active_mask()
        if mode == MODE_LOOP:
            rec, inv = loop_led_masks(now)
            recorded |= rec
        sounding = 0
        for _, note, ch in pending_off:
            if ch == CHANNEL:
                if mode == MODE_MANUAL:
                    try:
                        sounding |= 1 << (
                            LOOP_DRUM_PADS + LOOP_PIANO_NOTES.index(note)
                        )
                    except ValueError:
                        pass
                else:
                    try:
                        sounding |= 1 << NOTES.index(note)
                    except ValueError:
                        pass
            elif ch == DRUM_CH:
                try:
                    sounding |= 1 << DRUM_HITS.index(note)
                except ValueError:
                    pass
        for i in range(NUM_CHORD_PADS):
            if time.ticks_diff(beat_flash_until[i], now) > 0:
                sounding |= 1 << i

        bed_on = bool(bed and bed.active) or (mode == MODE_LOOP and loop_drums_on())
        # Easy Loop: don't lock groove pad full-bright — hits flash via sounding
        if mode == MODE_LOOP:
            bed_pad = -1
        else:
            bed_pad = bed.pad if (bed and bed.active) else -1
        if mode == MODE_SONG and (not song_pick) and engine is not None:
            s_mask = engine.parts_mask()
            inv_mask = engine.invite_mask(now)
        elif mode == MODE_LOOP:
            s_mask = 0
            _rec2, inv_mask = loop_led_masks(now)
        else:
            s_mask = 0
            inv_mask = 0

        if mode == MODE_LOOP:
            beat = loop_beat(now)
            # Redraw when beat OR current/pending chord/drum label changes
            loop_ui = (
                beat // 4,
                jam.jam_kit_index(),
                loop_chords_on(),
                loop_chord_name() if loop_chords_on() else "",
                loop_pending_chord(),
                loop_drums_on(),
                loop_drum_name() if loop_drums_on() else "",
            )
            if loop_ui != last_loop_ui:
                oled_was = getattr(disp, "oled", None) is not None
                draw_mode_icon(disp, mode, beat, 0, bed_on=bed_on)
                last_beat = beat
                last_loop_ui = loop_ui
                if oled_was and getattr(disp, "oled", None) is None:
                    toy_log.event("oled", "loop_drop")
                    prime_audio(player, hard=True)
        elif mode == MODE_MANUAL and bar_started:
            mbar = _manual_bar_ms if _manual_bar_ms > 0 else BAR_MS
            beat = (time.ticks_diff(now, bar_start) * BEATS) // mbar
            if beat >= BEATS:
                beat = BEATS - 1
            if beat != last_beat:
                draw_mode_icon(
                    disp, mode, beat, len(events), bed_on=False,
                    manual_bpm=manual_bpm(),
                )
                last_beat = beat

        if mode == MODE_MAKER:
            maker.display_tick(getattr(disp, "oled", None), time.ticks_ms())
            if maker.oled_dirty and not maker.busy():
                draw_mode_icon(disp, MODE_MAKER)

        # Keypad LEDs: song loading sweep needs ~20fps refresh.
        led_sig = (recorded << 16) | sounding | (s_mask << 8) | inv_mask
        if mode == MODE_SONG and (not song_pick):
            led_iv = 20 if (song_playing or recorded) else 50
            need_led = (
                led_sig != last_led_sig
                or inv_mask
                or time.ticks_diff(now, last_led_ui) >= led_iv
            )
        elif mode == MODE_SONG and song_pick:
            need_led = time.ticks_diff(now, last_led_ui) >= 50
        elif mode == MODE_SIMON:
            need_led = time.ticks_diff(now, last_led_ui) >= 40
        elif mode == MODE_BAND:
            # Fast refresh while music plays so note-on flashes read as pulses
            need_led = (
                led_sig != last_led_sig
                or time.ticks_diff(now, last_led_ui) >= (
                    20 if (band_playing or (band is not None and band.eq_busy())) else 80)
            )
        elif mode == MODE_MAKER:
            need_led = last_led_sig == -1 or time.ticks_diff(now, last_led_ui) >= 20
        elif mode == MODE_LOOP:
            # Fast refresh so drum hit flashes read as short pulses
            led_iv = 35 if loop_drums_on() else 80
            need_led = (
                led_sig != last_led_sig
                or time.ticks_diff(now, last_led_ui) >= led_iv
            )
        elif song_playing:
            need_led = led_sig != last_led_sig
        else:
            need_led = (
                led_sig != last_led_sig
                or time.ticks_diff(now, last_led_ui) >= 80
            )
        if need_led:
            if mode == MODE_SIMON and simon is not None:
                simon.draw_leds(keypad, now)
            elif mode == MODE_BAND and band is not None:
                band.draw_leds(keypad, engine, now, beat_flash_until)
            elif mode == MODE_MAKER:
                maker.draw_leds(keypad)
            else:
                draw_pad_leds(
                    keypad, mode, recorded, sounding, bed_pad=bed_pad,
                    song_mask=s_mask, invite_mask=inv_mask, now_ms=now,
                    song_engine=engine if mode == MODE_SONG else None,
                    song_browse=(mode == MODE_SONG and song_pick),
                )
            last_led_ui = now
            last_led_sig = led_sig
        # Double-poll when playing so MIDI catches SoftSPI stalls
        if song_playing and engine is not None:
            engine.poll(budget=120)
            flash_ms = SONG_FLASH_MS
            bpm = getattr(engine, "bpm", 0) or 0
            if bpm >= 40:
                flash_ms = max(45, min(90, 15000 // bpm))
            for pad in engine.consume_hit_pads():
                beat_flash_until[pad] = time.ticks_add(now, flash_ms)
            engine.poll(budget=80)
            time.sleep_ms(0)
        elif mode == MODE_BAND and band is not None and band.playing(engine):
            # Second poll catches SoftSPI stalls (LED push). No blocking sleep.
            engine.poll(budget=120)
            band.on_hits(engine, engine.consume_hit_pads(), time.ticks_ms(), beat_flash_until)
            time.sleep_ms(0)
        elif mode == MODE_MAKER:
            maker.tick(time.ticks_ms(), player)
            time.sleep_ms(1)
        elif mode == MODE_LOOP:
            time.sleep_ms(1)
        elif mode == MODE_SONG and engine and engine.any_active():
            time.sleep_ms(0)
        else:
            time.sleep_ms(5)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        toy_log.exc("toy", e)
        raise
