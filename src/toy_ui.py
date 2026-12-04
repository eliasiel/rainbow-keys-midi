# Kid MIDI toy — OLED, keypad LEDs, splashes, boot intro
import gc
import time
import math

# Song count-in: red, amber, green, then blue for longer count-ins.
_METRO_COLORS = ((255, 0, 0), (255, 140, 0), (0, 255, 0), (0, 80, 255))

from toy_const import (
    MODE_PLAY, MODE_DRUMS, MODE_LOOP, MODE_MANUAL, MODE_SONG, MODE_SIMON,
    MODE_NAMES, MODE_COLOR, MODE_SPLASH_MS, MODE_CYCLE,
    USE_MODE_PADS, PAD_SONG, PAD_PLAY, PAD_DRUMS, PAD_LOOP, PAD_METRO,
    METRO_NOTE, METRO_CH, METRO_CLICKS,
    CHANNEL, BEATS, LOOP_DRUM_PADS, NUM_CHORD_PADS,
    DRUM_SETS, drum_set_name, drum_set_index, MODE_BAND, MODE_MAKER,
)
import toy_chords as chords
import toy_loop as jam
from toy_loop import jam_kit_name, chord_name, drum_name, LOOP_PACKS

try:
    from icons import (
        blit_song_note, blit_song_note_full,
        blit_loop_icon, blit_loop_icon_full,
        blit_play_icon, blit_play_icon_full,
        blit_drums_icon, blit_drums_icon_full,
        blit_simon_icon, blit_simon_icon_full,
        blit_maker_icon, blit_maker_icon_full,
        blit_icon_scaled,
        ICON_PLAY, ICON_PLAY_W, ICON_PLAY_H,
        ICON_DRUMS, ICON_DRUMS_W, ICON_DRUMS_H,
        ICON_LOOP, ICON_LOOP_W, ICON_LOOP_H,
        ICON_SONG, ICON_SONG_W, ICON_SONG_H,
        ICON_SIMON, ICON_SIMON_W, ICON_SIMON_H,
        ICON_MAKER, ICON_MAKER_W, ICON_MAKER_H,
    )
except ImportError:
    blit_song_note = None
    blit_song_note_full = None
    blit_loop_icon = None
    blit_loop_icon_full = None
    blit_play_icon = None
    blit_play_icon_full = None
    blit_drums_icon = None
    blit_drums_icon_full = None
    blit_simon_icon = None
    blit_simon_icon_full = None
    blit_maker_icon = None
    blit_maker_icon_full = None
    blit_icon_scaled = None
    ICON_PLAY = ICON_DRUMS = ICON_LOOP = ICON_SONG = ICON_SIMON = ICON_MAKER = None
    ICON_PLAY_W = ICON_DRUMS_W = ICON_LOOP_W = ICON_SONG_W = ICON_SIMON_W = ICON_MAKER_W = 16
    ICON_PLAY_H = ICON_DRUMS_H = ICON_LOOP_H = ICON_SONG_H = ICON_SIMON_H = ICON_MAKER_H = 16

try:
    from icons import blit_band_icon_full  # separate: an older icons.py must not break the rest
except ImportError:
    blit_band_icon_full = None

try:
    from icons import blit_song_playing_full
except ImportError:
    blit_song_playing_full = None

try:
    from icons import blit_manual_icon_full
except ImportError:
    blit_manual_icon_full = None

try:
    from loading import show_loading
except ImportError:
    show_loading = None

try:
    from song_mode import short as song_short
except ImportError:
    song_short = None

# SSD1306 font is 8px tall; keep each text row inside one band (no half invert).
OLED_FONT_H = 8
OLED_ROW_H = 10
OLED_HEADER_CHARS = 13  # leave 16px for mode icon at x=112

try:
    import toy_anims
except ImportError:
    toy_anims = None

try:
    import oled_watch
except ImportError:
    oled_watch = None

try:
    from config import OLED_SPI_SETTLE_MS
except ImportError:
    OLED_SPI_SETTLE_MS = 30

try:
    from config import OLED_CHANGE_FLASH_MS
except ImportError:
    OLED_CHANGE_FLASH_MS = 500

# Icon-only mode pages: which mode page is on the glass right now. Any other
# OLED push (flash text, picker, song screens) clears it, so the page is only
# re-sent when it is really missing (a redraw is ~200 ms of SoftI2C).
_icon_on_screen = -1
_icon_oled = None

# --- OLED helpers ---
OLED_DEBUG = False  # SoftI2C spam + redraws cause song audio stutter
_oled_pause_depth = 0
_oled_pause_since = 0
OLED_BUS_STUCK_MS = 4000


def _oled_dbg(msg, *args):
    if OLED_DEBUG:
        if args:
            print("OLEDDBG", msg % args)
        else:
            print("OLEDDBG", msg)


def _oled_alive(disp):
    return getattr(disp, "oled", None) is not None


def oled_bus_paused():
    return _oled_pause_depth > 0


def oled_bus_pause(disp):
    """Stop SoftI2C while SD/VS1053 uses shared wiring — prevents OLED glitch-off."""
    global _oled_pause_depth, _oled_pause_since
    if disp is None:
        return
    _oled_pause_depth += 1
    if _oled_pause_depth == 1:
        _oled_pause_since = time.ticks_ms()
        i2c = getattr(disp, "i2c", None)
        if i2c is not None and hasattr(i2c, "stop"):
            try:
                i2c.stop()
            except OSError:
                pass


def oled_bus_force_resume(disp):
    """Recover if pause depth leaked after an SD/SPI exception."""
    global _oled_pause_depth, _oled_pause_since
    if _oled_pause_depth <= 0:
        return False
    _oled_pause_depth = 0
    _oled_pause_since = 0
    time.sleep_ms(OLED_SPI_SETTLE_MS)
    return True


def oled_bus_stuck():
    if _oled_pause_depth <= 0:
        return False
    return time.ticks_diff(time.ticks_ms(), _oled_pause_since) >= OLED_BUS_STUCK_MS


def oled_bus_resume(disp):
    """Re-enable OLED I2C after SPI settles (caller redraws — no auto show)."""
    global _oled_pause_depth, _oled_pause_since
    if disp is None or _oled_pause_depth <= 0:
        return
    _oled_pause_depth -= 1
    if _oled_pause_depth == 0:
        _oled_pause_since = 0
        time.sleep_ms(OLED_SPI_SETTLE_MS)


def oled_spi_guard(disp, fn):
    """Pause SoftI2C while fn() hammers VS1053/SD SPI (prevents ENODEV blanking)."""
    oled_bus_pause(disp)
    try:
        return fn()
    finally:
        oled_bus_resume(disp)


def _watch_call(fn, *args, **kwargs):
    """Never let oled_watch API mismatches crash the display path."""
    if oled_watch is None:
        return
    try:
        fn(*args, **kwargs)
    except TypeError:
        try:
            fn(*args)
        except Exception:
            pass
    except Exception:
        pass


def _oled_scan(disp):
    """Return hex list of I2C devices, or None."""
    i2c = getattr(disp, "i2c", None)
    if i2c is None:
        return None
    try:
        return [hex(d) for d in i2c.scan()]
    except Exception as e:
        return ["scan_err:%s" % e]


def oled_push(disp, mode=-1, song_playing=False):
    """Push framebuffer + wake panel (after SD/SPI can glitch display off)."""
    oled = getattr(disp, "oled", None)
    if oled is None:
        return False
    try:
        if hasattr(oled, "poweron"):
            oled.poweron()
        if hasattr(oled, "contrast"):
            oled.contrast(255)
        return oled_show(disp, mode=mode, song_playing=song_playing)
    except OSError as e:
        _oled_mark_dead(
            disp, "push_fail", errno=getattr(e, "errno", None),
            where="oled_push", mode=mode, song_playing=song_playing,
        )
        return False


def oled_wake(disp, mode=-1, song_playing=False):
    """Revive + push framebuffer after SD/SPI glitched the panel."""
    ensure_oled(disp, force=True)
    return oled_push(disp, mode=mode, song_playing=song_playing)


def ensure_oled(disp, force=False):
    """Make sure OLED is live. force=True retries now (ignore backoff)."""
    if _oled_alive(disp):
        return True
    _oled_dbg("ensure_oled dead force=%s scan=%s", force, _oled_scan(disp))
    if force and hasattr(disp, "revive_oled"):
        if hasattr(disp, "_oled_retry_at"):
            disp._oled_retry_at = 0
        ok = bool(disp.revive_oled())
        _oled_dbg("ensure_oled force revive -> %s alive=%s", ok, _oled_alive(disp))
        return ok
    if hasattr(disp, "keep_alive"):
        disp.keep_alive()
    ok = _oled_alive(disp)
    _oled_dbg("ensure_oled keep_alive -> alive=%s", ok)
    return ok


def _oled_mark_dead(disp, reason, errno=None, where="", mode=-1, song_playing=False):
    _watch_call(
        oled_watch.drop, reason, disp=disp, errno=errno, where=where,
        mode=mode, song_playing=song_playing,
    )
    disp.oled = None
    invalidate_icon_page()
    if hasattr(disp, "_oled_retry_at"):
        disp._oled_retry_at = time.ticks_add(time.ticks_ms(), 1500)


def invalidate_icon_page():
    """Forget which icon page is on the OLED (call when the screen changed behind our back)."""
    global _icon_on_screen
    _icon_on_screen = -1


def oled_show(disp, mode=-1, song_playing=False):
    """Push frame. On I2C timeout, one soft recover then park for keep_alive."""
    global _icon_on_screen
    _icon_on_screen = -1  # whatever was there is being replaced
    if oled_bus_paused():
        _oled_dbg("show skipped (oled bus paused for SD/SPI)")
        return False
    oled = getattr(disp, "oled", None)
    if oled is None:
        _oled_dbg("show skipped (oled=None)")
        return False
    try:
        oled.show()
        _watch_call(oled_watch.show_ok)
        return True
    except OSError as e:
        errno = getattr(e, "errno", None)
        _oled_dbg("show fail errno=%s args=%s scan=%s", errno, e.args, _oled_scan(disp))
        print("OLED show fail:", e)
        try:
            time.sleep_ms(10)
            if hasattr(oled, "poweron"):
                oled.poweron()
                _oled_dbg("soft recover poweron ok")
            oled.show()
            _oled_dbg("soft recover show ok")
            _watch_call(
                oled_watch.event, "show_recover", where="oled_show", disp=disp,
                mode=mode, song_playing=song_playing,
            )
            return True
        except OSError as e2:
            _oled_dbg("recover fail errno=%s args=%s", getattr(e2, "errno", "?"), e2.args)
            print("OLED recover fail:", e2)
            _watch_call(
                oled_watch.show_fail, disp, errno=getattr(e2, "errno", errno),
                where="oled_show", mode=mode, song_playing=song_playing,
            )
            _oled_mark_dead(disp, "show_fail", errno=getattr(e2, "errno", errno),
                            where="oled_show", mode=mode, song_playing=song_playing)
            return False



def show_mode_splash(disp, blit_fn, hold_ms=MODE_SPLASH_MS):
    """Fill OLED with a full-screen icon, then pause briefly."""
    if not blit_fn:
        return
    if not _oled_alive(disp):
        if not ensure_oled(disp, force=True):
            return
    oled = disp.oled
    if oled is None:
        return
    try:
        blit_fn(oled)
        oled_show(disp)
        if hold_ms > 0:
            time.sleep_ms(hold_ms)
    except OSError as e:
        print("OLED splash fail:", e)
        _oled_mark_dead(disp, "splash", errno=getattr(e, "errno", None),
                        where="show_mode_splash")


def show_song_splash(disp, hold_ms=MODE_SPLASH_MS):
    show_mode_splash(disp, blit_song_note_full, hold_ms)


def show_song_playing(disp, engine):
    """Preload once while silent, before count-in; no updates during music."""
    if engine is None or engine.any_active():
        return
    from toy_song_art import paint
    if ensure_oled(disp) and paint(disp.oled, getattr(engine, "art_name", "")):
        oled_show(disp, mode=MODE_SONG)
        return
    show_mode_splash(disp, blit_song_playing_full or blit_song_note_full, 0)


def show_loop_splash(disp, hold_ms=MODE_SPLASH_MS):
    show_mode_splash(disp, blit_loop_icon_full, hold_ms)


def show_manual_splash(disp, hold_ms=MODE_SPLASH_MS):
    show_mode_splash(disp, blit_manual_icon_full or blit_loop_icon_full, hold_ms)


def show_play_splash(disp, hold_ms=MODE_SPLASH_MS):
    show_mode_splash(disp, blit_play_icon_full, hold_ms)


def show_drums_splash(disp, hold_ms=MODE_SPLASH_MS):
    show_mode_splash(disp, blit_drums_icon_full, hold_ms)


def show_simon_splash(disp, hold_ms=MODE_SPLASH_MS):
    show_mode_splash(disp, blit_simon_icon_full, hold_ms)


def _pad_fill(keypad, r, g, b):
    n = keypad.get_num_pads()
    for i in range(n):
        keypad.illuminate(i, r, g, b)
    keypad.update()


def mode_enter_pad_anim(keypad, mode):
    """Short unique keypad animation when entering a mode (~0.5s)."""
    if keypad is None:
        return
    try:
        keypad.set_brightness(1.0)
    except Exception:
        pass
    n = keypad.get_num_pads()
    cr, cg, cb = MODE_COLOR.get(mode, (80, 80, 80))

    if mode == MODE_PLAY:
        # Piano: rainbow cascade left→right, then settle dim
        for col in range(4):
            for row in range(4):
                i = row * 4 + col
                if i < n:
                    h = (col * 40 + row * 15) % 360
                    # simple hue approx without import cost — use mode blue + sparkle
                    keypad.illuminate(
                        i,
                        min(255, 40 + col * 50),
                        min(255, 80 + row * 40),
                        220,
                    )
            keypad.update()
            time.sleep_ms(45)
        time.sleep_ms(80)
        _clear_pads(keypad)
        for i in range(min(n, 16)):
            r, g, b = chords.PAD_COLORS[i % len(chords.PAD_COLORS)]
            keypad.illuminate(i, r >> 2, g >> 2, b >> 2)
        keypad.update()

    elif mode == MODE_DRUMS:
        # Drums: big pulse x2 (kick feel), then checker flash
        for _ in range(2):
            _pad_fill(keypad, cr, cg, cb)
            time.sleep_ms(70)
            _clear_pads(keypad)
            time.sleep_ms(50)
        for i in range(n):
            if (i + (i // 4)) & 1:
                keypad.illuminate(i, cr, cg, cb)
            else:
                keypad.illuminate(i, cr >> 3, cg >> 3, cb >> 3)
        keypad.update()
        time.sleep_ms(120)
        for i in range(n):
            keypad.illuminate(i, cr >> 2, cg >> 2, cb >> 2)
        keypad.update()

    elif mode == MODE_LOOP:
        # Easy Looper: top row chase, then bottom row chase (drums → chords)
        _clear_pads(keypad)
        for i in range(min(8, n)):
            r, g, b = jam.PAD_COLORS[i % len(jam.PAD_COLORS)]
            keypad.illuminate(i, r, g, b)
            keypad.update()
            time.sleep_ms(35)
        for i in range(8, min(16, n)):
            r, g, b = jam.PAD_COLORS[i % len(jam.PAD_COLORS)]
            keypad.illuminate(i, r, g, b)
            keypad.update()
            time.sleep_ms(35)
        time.sleep_ms(60)

    elif mode == MODE_MANUAL:
        # Manual Looper: same chase, chord-pack colors
        _clear_pads(keypad)
        for i in range(min(8, n)):
            r, g, b = chords.PAD_COLORS[i % len(chords.PAD_COLORS)]
            keypad.illuminate(i, r, g, b)
            keypad.update()
            time.sleep_ms(35)
        for i in range(8, min(16, n)):
            r, g, b = chords.PAD_COLORS[i % len(chords.PAD_COLORS)]
            keypad.illuminate(i, r, g, b)
            keypad.update()
            time.sleep_ms(35)
        time.sleep_ms(60)

    elif mode == MODE_SONG:
        # Blank — real load animation runs in _fetch_song_list().
        _clear_pads(keypad)

    elif mode == MODE_SIMON:
        try:
            from toy_simon import SIMON_PADS, SIMON_RGB
        except ImportError:
            SIMON_PADS = (5, 6, 9, 10)
            SIMON_RGB = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0))
        _pad_fill(keypad, 255, 255, 255)
        for si, pad in enumerate(SIMON_PADS):
            if pad >= n:
                continue
            r, g, b = SIMON_RGB[si]
            keypad.illuminate(pad, r, g, b)
            keypad.update()
            time.sleep_ms(130)
        time.sleep_ms(80)
        _pad_fill(keypad, 255, 255, 255)

    else:
        _pad_fill(keypad, cr, cg, cb)
        time.sleep_ms(100)
        _clear_pads(keypad)

    try:
        keypad.set_brightness(0.5)
    except Exception:
        pass


def draw_keypad_loading(keypad, frac):
    """Fill keypad pads like a progress bar (4x4, left→right, top→bottom)."""
    if keypad is None:
        return
    if frac < 0:
        frac = 0.0
    elif frac > 1:
        frac = 1.0
    try:
        keypad.set_brightness(1.0)
    except Exception:
        pass
    n = keypad.get_num_pads()
    for i in range(n):
        r, g, b = chords.PAD_COLORS[i % len(chords.PAD_COLORS)]
        br = _loading_pad_brightness(i, frac=frac, n=n)
        if br > 0:
            keypad.illuminate(i, int(r * br), int(g * br), int(b * br))
        else:
            keypad.illuminate(i, 0, 0, 0)
    keypad.update()


LOAD_SWEEP_MS = 700       # one lap of the loading wave (ms)
LOAD_ANIM_FRAME_MS = 33   # ~30 FPS pad updates during SD read


def draw_keypad_loading_sweep(keypad, now_ms=None, frac=None, period_ms=LOAD_SWEEP_MS):
    """Cyclic purple sweep on pads 0–7 during song load (keypad SPI only)."""
    if keypad is None:
        return
    if now_ms is None:
        now_ms = time.ticks_ms()
    try:
        keypad.set_brightness(1.0)
    except Exception:
        pass
    cr, cg, cb = MODE_COLOR[MODE_SONG]
    n = keypad.get_num_pads()
    for i in range(n):
        if i < 8:
            br = _loading_pad_brightness(i, now_ms=now_ms, n=8, period_ms=period_ms)
            if frac is not None:
                fill = _loading_pad_brightness(i, frac=frac, n=8)
                if fill > br:
                    br = fill
            if br > 0:
                keypad.illuminate(i, int(cr * br), int(cg * br), int(cb * br))
            else:
                keypad.illuminate(i, 0, 0, 0)
        else:
            keypad.illuminate(i, 0, 0, 0)
    keypad.update()


def make_pad_load_pump(keypad):
    """Throttled sweep callback for blocking SD work. Returns on_tick(frac=None)."""
    state = {"frac": 0.0, "last": 0}

    def on_tick(frac=None, force=False):
        if keypad is None:
            return
        if frac is not None:
            state["frac"] = frac
        now = time.ticks_ms()
        if not force and time.ticks_diff(now, state["last"]) < LOAD_ANIM_FRAME_MS:
            return
        state["last"] = now
        draw_keypad_loading_sweep(keypad, now_ms=now, frac=state["frac"])

    return on_tick


def sleep_pad_anim(ms, on_tick):
    """Keep pad sweep moving during a blocking delay."""
    if ms <= 0 or on_tick is None:
        if ms > 0:
            time.sleep_ms(ms)
        return
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        try:
            on_tick()
        except Exception:
            pass
        time.sleep_ms(LOAD_ANIM_FRAME_MS)


def draw_keypad_loading_complete(keypad, mode=MODE_SONG):
    """All pads lit when song-mode load finishes."""
    if keypad is None:
        return
    try:
        keypad.set_brightness(1.0)
    except Exception:
        pass
    cr, cg, cb = MODE_COLOR.get(mode, (200, 80, 160))
    n = keypad.get_num_pads()
    for i in range(n):
        keypad.illuminate(i, cr, cg, cb)
    keypad.update()


PAD_IDLE_SHIFT = 3  # ~12.5% — unpressed pad base glow

# Song play: unavailable off, available blinks white, pressed flashes on its own notes.

def _pad_idle_rgb(r, g, b, shift=PAD_IDLE_SHIFT):
    return r >> shift, g >> shift, b >> shift


def _loading_pad_brightness(pad_i, now_ms=None, frac=None, n=16, period_ms=900):
    """Loading sweep brightness 0..1 (static frac or cyclic now_ms)."""
    if n <= 0 or pad_i < 0 or pad_i >= n:
        return 0.0
    if frac is not None:
        filled = frac * n
    else:
        if period_ms < 100:
            period_ms = 100
        t = (now_ms % period_ms) / period_ms
        filled = t * n
    lit = int(filled)
    tip = filled - lit
    if pad_i < lit:
        return 1.0
    if pad_i == lit and tip > 0.02:
        return tip
    return 0.0


# Song pick: one color paints every pad, then the next color starts on the
# pad the previous color finished on (forward, then back, and so on).
_SONG_BROWSE_COLORS = (
    (180, 0, 220),
    (0, 90, 255),
    (0, 210, 210),
    (0, 210, 70),
    (255, 200, 0),
    (255, 70, 0),
    (255, 0, 50),
    (255, 0, 150),
)


def _song_browse_pad_color(pad_i, n, now_ms, period_ms):
    """RGB while waiting for a song. A pad keeps its color until the next one arrives."""
    colors = _SONG_BROWSE_COLORS
    nc = len(colors)
    if n <= 0 or pad_i < 0 or pad_i >= n:
        return 0, 0, 0
    if period_ms < 100:
        period_ms = 100
    t = now_ms % (period_ms * nc)
    color_i = t // period_ms
    into = t - color_i * period_ms
    painted_q = (into * n * 256) // period_ms
    lit = painted_q // 256
    tip = painted_q - (lit * 256)
    prev = colors[(color_i - 1) % nc]
    cur = colors[color_i]
    if (color_i & 1) == 0:
        dist = pad_i
    else:
        dist = (n - 1) - pad_i
    if dist < lit:
        return cur
    if dist == lit and tip > 0:
        pr, pg, pb = prev
        cr, cg, cb = cur
        return (
            pr + ((cr - pr) * tip) // 256,
            pg + ((cg - pg) * tip) // 256,
            pb + ((cb - pb) * tip) // 256,
        )
    return prev


def show_load_progress(disp, frac):
    """OLED loading bar (safe when I2C bus is not paused for SD/SPI)."""
    if show_loading is None or not _oled_alive(disp):
        return
    try:
        show_loading(disp, frac, oled_show)
    except Exception:
        pass


def _loading_progress(disp, frac, keypad=None, use_oled=True):
    if use_oled and show_loading:
        show_loading(disp, frac, oled_show)
    draw_keypad_loading(keypad, frac)


def load_song_with_bar(disp, engine, song_parts, song_data_cache, path, keypad=None,
                       use_oled=False):
    """Load song into engine. Default: keypad sweep during SD read (no OLED I2C)."""
    import gc
    if toy_anims is not None:
        try:
            toy_anims.unload()
        except Exception:
            pass
    if engine is not None:
        engine.clear()
    if song_data_cache is not None:
        song_data_cache.clear()
    gc.collect()
    if use_oled:
        ensure_oled(disp)

    load_frac = [0.0]
    last_anim = [0]

    def pump_anim():
        if keypad is None:
            return
        now = time.ticks_ms()
        if time.ticks_diff(now, last_anim[0]) < LOAD_ANIM_FRAME_MS:
            return
        last_anim[0] = now
        draw_keypad_loading_sweep(keypad, now_ms=now, frac=load_frac[0])
        if use_oled and show_loading:
            show_loading(disp, load_frac[0], oled_show)

    def on_progress(frac):
        load_frac[0] = frac
        pump_anim()

    def on_tick(frac=None):
        if frac is not None:
            load_frac[0] = frac
        pump_anim()

    load_frac[0] = 0.0
    pump_anim()
    gc.collect()

    try:
        ok = engine.load(
            song_parts or [], song_data_cache, song_path=path,
            on_progress=on_progress, on_tick=on_tick,
        )
    except MemoryError as e:
        print("song load MemoryError", e)
        gc.collect()
        ok = False
    load_frac[0] = 1.0 if ok else 0.0
    pump_anim()
    if keypad is not None and ok:
        draw_keypad_loading(keypad, 1.0)
    print("song load done ok=", ok, "free", gc.mem_free())
    return ok


def _blit_mode_icon(oled, mode, x, y, scale=1):
    """Mode badge for the picker list (scale=2 -> 32x32 from 16x16 art)."""
    if mode == MODE_MAKER and ICON_MAKER is not None:
        blit_icon_scaled(oled, ICON_MAKER, ICON_MAKER_W, ICON_MAKER_H, x, y, scale)
        return
    if blit_icon_scaled is None:
        return
    if mode == MODE_PLAY and ICON_PLAY is not None:
        blit_icon_scaled(oled, ICON_PLAY, ICON_PLAY_W, ICON_PLAY_H, x, y, scale)
    elif mode == MODE_DRUMS and ICON_DRUMS is not None:
        blit_icon_scaled(oled, ICON_DRUMS, ICON_DRUMS_W, ICON_DRUMS_H, x, y, scale)
    elif mode == MODE_LOOP and ICON_LOOP is not None:
        blit_icon_scaled(oled, ICON_LOOP, ICON_LOOP_W, ICON_LOOP_H, x, y, scale)
    elif mode == MODE_SONG and ICON_SONG is not None:
        blit_icon_scaled(oled, ICON_SONG, ICON_SONG_W, ICON_SONG_H, x, y, scale)
    elif mode == MODE_SIMON and ICON_SIMON is not None:
        blit_icon_scaled(oled, ICON_SIMON, ICON_SIMON_W, ICON_SIMON_H, x, y, scale)


def draw_mode_picker(disp, cursor, current_mode=-1):
    """Scrollable mode list — icons only, no text."""
    if not ensure_oled(disp, force=False):
        return
    oled = disp.oled
    if oled is None:
        return
    try:
        n = len(MODE_CYCLE)
        if cursor < 0:
            cursor = 0
        elif cursor >= n:
            cursor = n - 1
        oled.fill(0)
        ix16 = (128 - 16) // 2
        ix32 = (128 - 32) // 2
        y_prev, y_sel, y_next = 0, 16, 48
        for row, off in enumerate((-1, 0, 1)):
            idx = cursor + off
            if idx < 0 or idx >= n:
                continue
            m = MODE_CYCLE[idx]
            if off == 0:
                _blit_mode_icon(oled, m, ix32, y_sel, scale=2)
            elif off < 0:
                _blit_mode_icon(oled, m, ix16, y_prev, scale=1)
            else:
                _blit_mode_icon(oled, m, ix16, y_next, scale=1)
        oled_show(disp)
    except OSError as e:
        print("OLED mode pick fail:", e)
        _oled_mark_dead(disp, "mode_picker", errno=getattr(e, "errno", None),
                        where="draw_mode_picker")


def _icon_page_fn(mode):
    """Full-screen icon painter for a mode (None -> fall back to the text page)."""
    if mode == MODE_PLAY:
        return blit_play_icon_full
    if mode == MODE_DRUMS:
        return blit_drums_icon_full
    if mode == MODE_LOOP:
        return blit_loop_icon_full
    if mode == MODE_MANUAL:
        return blit_manual_icon_full or blit_loop_icon_full
    if mode == MODE_SIMON:
        return blit_simon_icon_full
    if mode == MODE_BAND:
        return blit_band_icon_full
    if mode == MODE_MAKER:
        return blit_maker_icon_full
    return None


def show_name_flash(disp, title, name, idx=0, total=0, hold_ms=None):
    """Brief name card after */# changes a choice (scale, song...), then the icon returns.

    Only call while nothing is playing. hold_ms=0 / OLED_CHANGE_FLASH_MS=0 -> icon only.
    """
    hold = OLED_CHANGE_FLASH_MS if hold_ms is None else hold_ms
    if hold <= 0 or disp is None or not ensure_oled(disp, force=False):
        return
    oled = disp.oled
    if oled is None:
        return
    try:
        oled.fill(0)
        oled.text(title[:16], 0, 8, 1)
        oled.text((name or "?")[:16], 0, 28, 1)
        if total:
            oled.text("%d/%d  */#" % (idx + 1, total), 0, 48, 1)
        if oled_show(disp):
            time.sleep_ms(hold)
    except OSError:
        disp.oled = None


def draw_mode_icon(disp, mode, beat=-1, n_events=0, bed_on=False,
                song_pick=False, song_list=None, song_cursor=0,
                song_name="", song_nparts=0, song_active=0,
                song_elapsed_ms=0, song_len_ms=0, manual_bpm=0,
                simon_level=0, simon_msg="", simon_best=0):
    """Text menu / status on OLED."""
    if mode == MODE_MAKER:
        from toy_maker import state as maker
        if maker.busy():
            return  # SoftI2C must not interrupt the sequencer or an audition.
    if not _oled_alive(disp):
        _oled_dbg("draw_mode: oled None, forcing revive")
        if not ensure_oled(disp, force=True):
            _oled_dbg("draw_mode: revive failed, abort")
            return
    oled = disp.oled
    if oled is None:
        _oled_dbg("draw_mode: still None after ensure")
        return
    global _icon_on_screen, _icon_oled
    try:
        if mode == MODE_MAKER:
            maker.paint(oled)
            if oled_show(disp, mode=mode):
                maker.display_synced(oled, time.ticks_ms())
            return
        if mode != MODE_SONG:
            # Every mode except Songs: just its big icon, nothing else.
            fn = _icon_page_fn(mode)
            if fn is not None:
                if _icon_on_screen == mode and _icon_oled is oled:
                    return  # already showing it: no OLED traffic at all
                fn(oled)
                if oled_show(disp, mode=mode):
                    _icon_on_screen = mode
                    _icon_oled = oled
                return
        oled.fill(0)
        if mode == MODE_SONG:
            from toy_song_art import paint
            art_name = song_name
            if song_pick and song_list and 0 <= song_cursor < len(song_list):
                art_name = song_list[song_cursor][0]
            if paint(oled, art_name):
                oled_show(disp, mode=mode)
                return
            if blit_song_note:
                blit_song_note(oled, 112, 0)
            if song_pick:
                oled.text("Pick a song", 0, 0, 1)
                entries = song_list or []
                list_y0 = 10
                list_text_h = OLED_FONT_H
                list_gap = 4
                list_row_h = list_text_h + list_gap
                max_rows = (64 - list_y0) // list_row_h
                if not entries:
                    oled.text("(no songs)", 0, list_y0 + 1, 1)
                else:
                    n = len(entries)
                    start = song_cursor - max_rows // 2
                    if start < 0:
                        start = 0
                    if start + max_rows > n:
                        start = max(0, n - max_rows)
                    for row in range(max_rows):
                        idx = start + row
                        if idx >= n:
                            break
                        label, _, isdir = entries[idx]
                        mark = "/" if isdir else " "
                        line = song_short(mark + label, 15) if song_short else (mark + label)[:15]
                        y = list_y0 + row * list_row_h
                        if idx == song_cursor:
                            oled.fill_rect(0, y, 128, list_text_h, 1)
                            oled.text(line, 0, y, 0)
                        else:
                            oled.text(line, 0, y, 1)
            else:
                # Silent/ready state; the playing card is preloaded separately.
                # No frozen progress bar, part count or timer left on the screen.
                if blit_song_note_full:
                    blit_song_note_full(oled)
        elif mode == MODE_PLAY:
            name = MODE_NAMES[mode] if 0 <= mode < len(MODE_NAMES) else "?"
            oled.text(name[:OLED_HEADER_CHARS], 0, 0, 1)
            if blit_play_icon:
                blit_play_icon(oled, 112, 0)
            oled.text(chords.chord_set_name()[:14], 0, 16, 1)
            oled.text("* / # = scale", 0, 28, 1)
            oled.text("%d/%d" % (chords._chord_set_i + 1, len(chords.CHORD_SETS)), 0, 40, 1)
        elif mode == MODE_DRUMS:
            name = MODE_NAMES[mode] if 0 <= mode < len(MODE_NAMES) else "?"
            oled.text(name[:OLED_HEADER_CHARS], 0, 0, 1)
            if blit_drums_icon:
                blit_drums_icon(oled, 112, 0)
            oled.text(drum_set_name()[:14], 0, 16, 1)
            if bed_on:
                oled.text("BED ON hold", 0, 28, 1)
            else:
                oled.text("Tap / Hold=pat", 0, 28, 1)
            oled.text("%d/%d  */# = set" % (drum_set_index() + 1, len(DRUM_SETS)), 0, 40, 1)
        elif mode == MODE_LOOP:
            name = MODE_NAMES[mode] if 0 <= mode < len(MODE_NAMES) else "?"
            oled.text(name[:OLED_HEADER_CHARS], 0, 0, 1)
            if blit_loop_icon:
                blit_loop_icon(oled, 112, 0)
            oled.text(jam_kit_name()[:10], 0, 16, 1)
            oled.text(
                "%d/%d" % (jam.jam_kit_index() + 1, len(LOOP_PACKS)),
                96, 16, 1,
            )
            # Current chord — big label for kids
            if jam.chords_on():
                cn = chord_name()
                oled.text(cn[:12], 0, 28, 1)
                pend = jam.pending_chord_pad()
                if pend >= 0:
                    nxt = chord_name(pend - LOOP_DRUM_PADS)
                    oled.text(">" + nxt[:6], 80, 28, 1)
            else:
                oled.text("press chord", 0, 28, 1)
            # Beat boxes + drum groove name
            for i in range(BEATS):
                x = 4 + i * 14
                if i == beat:
                    oled.fill_rect(x, 40, 12, 10, 1)
                    oled.text(str(i + 1), x + 2, 40, 0)
                else:
                    oled.rect(x, 40, 12, 10, 1)
                    oled.text(str(i + 1), x + 2, 40, 1)
            if jam.drums_on():
                oled.text(drum_name()[:6], 68, 40, 1)
            else:
                oled.text("drums?", 68, 40, 1)
            oled.text("hold chord=off", 0, 52, 1)
        elif mode == MODE_MANUAL:
            name = MODE_NAMES[mode] if 0 <= mode < len(MODE_NAMES) else "?"
            oled.text(name[:OLED_HEADER_CHARS], 0, 0, 1)
            if blit_loop_icon:
                blit_loop_icon(oled, 112, 0)
            oled.text("tap notes+drums", 0, 16, 1)
            bpm = manual_bpm if manual_bpm > 0 else 100
            oled.text("Ev:%d  %dBPM" % (n_events, bpm), 0, 28, 1)
            for i in range(BEATS):
                x = 4 + i * 14
                if i == beat:
                    oled.fill_rect(x, 40, 12, 10, 1)
                    oled.text(str(i + 1), x + 2, 40, 0)
                else:
                    oled.rect(x, 40, 12, 10, 1)
                    oled.text(str(i + 1), x + 2, 40, 1)
            oled.text("hold=tempo", 64, 40, 1)
            oled.text("*=clear", 72, 52, 1)
        elif mode == MODE_BAND:
            try:
                import toy_band
                toy_band.draw_screen(oled)
            except ImportError:
                oled.text("Band Builder", 0, 0, 1)
                oled.text("toy_band.py missing", 0, 16, 1)
        elif mode == MODE_SIMON:
            name = MODE_NAMES[mode] if 0 <= mode < len(MODE_NAMES) else "?"
            oled.text(name[:OLED_HEADER_CHARS], 0, 0, 1)
            if blit_simon_icon:
                blit_simon_icon(oled, 112, 0)
            oled.text("Level %d" % simon_level, 0, 16, 1)
            oled.text(simon_msg[:14], 0, 28, 1)
            oled.text("Best: %d" % simon_best, 0, 40, 1)
            oled.text("center 4 pads", 0, 52, 1)
            oled.text("U/D=modes *=retry", 0, 56, 1)

        if mode != MODE_SONG and mode != MODE_SIMON:
            oled.text("U/D=modes hold*=rst", 0, 56, 1)
            if bed_on and mode not in (MODE_LOOP, MODE_MANUAL):
                oled.text("*", 120, 56, 1)
        oled_show(disp, mode=mode)
        _oled_dbg("draw_mode ok mode=%s alive=%s", mode, _oled_alive(disp))
    except OSError as e:
        _oled_dbg("draw_mode OSError errno=%s args=%s", getattr(e, "errno", "?"), e.args)
        print("OLED draw fail:", e)
        _oled_mark_dead(disp, "draw_mode", errno=getattr(e, "errno", None),
                        where="draw_mode_icon", mode=mode)
        if hasattr(disp, "_oled_retry_at"):
            disp._oled_retry_at = time.ticks_add(time.ticks_ms(), 2000)


def _circle(oled, cx, cy, r, col):
    r2 = r * r
    for y in range(-r, r + 1):
        for x in range(-r, r + 1):
            if x * x + y * y <= r2:
                oled.pixel(cx + x, cy + y, col)


def draw_pad_leds(keypad, mode, recorded, sounding, bed_pad=-1, song_mask=0,
                invite_mask=0, now_ms=0, song_engine=None, metro_on=False,
                song_browse=False):
    n = keypad.get_num_pads()
    # Song browse: color chase across every pad (until a song is picked).
    loading_period = 900
    if mode == MODE_SONG and song_engine is not None:
        bpm = getattr(song_engine, "bpm", 0) or 0
        if bpm >= 40:
            loading_period = max(500, min(1200, 240000 // bpm))
    blink_period = 280
    if mode == MODE_SONG and song_engine is not None:
        bpm = getattr(song_engine, "bpm", 0) or 0
        if bpm >= 40:
            blink_period = max(60, 30000 // bpm)
    blink_on = ((now_ms // blink_period) & 1) == 0

    if mode == MODE_SONG:
        # Logical instrument 0..7 maps to physical pads 4..11 (middle rows).
        for physical in range(n):
            part = physical - 4
            r = g = b = 0
            if 0 <= part < 8:
                bit = 1 << part
                if song_browse:
                    r, g, b = _song_browse_pad_color(part, 8, now_ms, loading_period)
                elif song_engine is not None:
                    if recorded & bit and sounding & bit:
                        r, g, b = song_engine.pad_rgb(part)
                    elif not recorded & bit and invite_mask & bit and blink_on:
                        r, g, b = (song_engine.pad_rgb(part)
                                   if getattr(song_engine, "_frozen_rgb", False)
                                   else (255, 255, 255))
            keypad.illuminate(physical, r, g, b)
        keypad.update()
        return

    for i in range(n):
        bit = 1 << i
        if mode == MODE_SONG and song_engine is not None and i < 8:
            r, g, b = song_engine.pad_rgb(i)
        else:
            r, g, b = chords.PAD_COLORS[i % len(chords.PAD_COLORS)]

        if mode == MODE_PLAY:
            # Full board chords — dim idle, bright when sounding
            if sounding & bit:
                keypad.illuminate(i, r, g, b)
            else:
                ir, ig, ib = _pad_idle_rgb(r, g, b)
                keypad.illuminate(i, ir, ig, ib)
            continue

        if mode == MODE_DRUMS:
            # Full board drum kit
            if i == bed_pad or (sounding & bit):
                keypad.illuminate(i, r, g, b)
            else:
                keypad.illuminate(i, r >> 2, g >> 2, b >> 2)
            continue

        if mode == MODE_LOOP:
            r, g, b = jam.PAD_COLORS[i % len(jam.PAD_COLORS)]
            # Top half drums (0-7), bottom half chords (8-15)
            if i < LOOP_DRUM_PADS:
                if sounding & bit:
                    # Short hit react — punch white so groove pulse is obvious
                    keypad.illuminate(
                        i,
                        min(255, r + 100),
                        min(255, g + 100),
                        min(255, b + 100),
                    )
                elif recorded & bit:
                    # Selected groove — medium so hits pop
                    keypad.illuminate(i, r >> 1, g >> 1, b >> 1)
                elif invite_mask & bit:
                    if blink_on:
                        keypad.illuminate(i, 255, 255, 255)
                    else:
                        keypad.illuminate(i, r >> 3, g >> 3, b >> 3)
                else:
                    keypad.illuminate(i, r >> 3, g >> 3, b >> 3)
            else:
                if sounding & bit or (recorded & bit):
                    keypad.illuminate(i, r, g, b)
                elif invite_mask & bit:
                    if blink_on:
                        keypad.illuminate(i, min(255, r + 40), min(255, g + 40), min(255, b + 40))
                    else:
                        keypad.illuminate(i, r >> 3, g >> 3, b >> 3)
                else:
                    keypad.illuminate(i, r >> 3, g >> 3, b >> 3)
            continue

        if mode == MODE_MANUAL:
            # Top half drums, bottom half piano — both show in loop
            if i < LOOP_DRUM_PADS:
                if i == bed_pad or (sounding & bit) or (recorded & bit):
                    keypad.illuminate(i, r, g, b)
                else:
                    keypad.illuminate(i, r >> 2, g >> 3, b >> 3)
            else:
                if sounding & bit:
                    keypad.illuminate(i, r, g, b)
                elif recorded & bit:
                    keypad.illuminate(i, r >> 1, g >> 1, b >> 1)
                else:
                    keypad.illuminate(i, r >> 3, g >> 3, b >> 3)
            continue

        if mode == MODE_SIMON:
            try:
                from toy_simon import SIMON_PADS, SIMON_RGB
            except ImportError:
                SIMON_PADS = (5, 6, 9, 10)
                SIMON_RGB = ((255, 48, 48), (48, 255, 64), (48, 96, 255), (255, 220, 48))
            lit = False
            for si, spad in enumerate(SIMON_PADS):
                if i == spad:
                    cr, cg, cb = SIMON_RGB[si]
                    if sounding & bit:
                        keypad.illuminate(i, cr, cg, cb)
                    else:
                        keypad.illuminate(i, cr >> 1, cg >> 1, cb >> 1)
                    lit = True
                    break
            if not lit:
                keypad.illuminate(i, 255, 255, 255)
            continue

        if i < 8:
            if mode == MODE_SONG:
                if recorded & bit:
                    # This pad's own notes only — not a shared blink.
                    if sounding & bit:
                        keypad.illuminate(i, r, g, b)
                    else:
                        keypad.illuminate(i, 0, 0, 0)
                elif invite_mask & bit:
                    if blink_on:
                        if getattr(song_engine, "_frozen_rgb", False):
                            keypad.illuminate(i, r, g, b)
                        else:
                            keypad.illuminate(i, 255, 255, 255)
                    else:
                        keypad.illuminate(i, 0, 0, 0)
                else:
                    keypad.illuminate(i, 0, 0, 0)
            elif i == bed_pad:
                keypad.illuminate(i, 255, 255, 255)
            elif sounding & bit:
                keypad.illuminate(i, r, g, b)
            elif recorded & bit:
                keypad.illuminate(i, r >> 1, g >> 1, b >> 1)
            elif mode == MODE_DRUMS:
                keypad.illuminate(i, r >> 2, g >> 2, b >> 2)
            else:
                keypad.illuminate(i, 0, 0, 0)
        elif mode == MODE_SONG:
            # Bottom row off in song play (metro only during count-in)
            if i == PAD_METRO and metro_on:
                r, g, b = _METRO_COLORS[(now_ms // (blink_period * 2)) % len(_METRO_COLORS)]
                keypad.illuminate(i, r, g, b)
            else:
                keypad.illuminate(i, 0, 0, 0)
        elif not USE_MODE_PADS:
            keypad.illuminate(i, 0, 0, 0)
        elif i == PAD_PLAY:
            c = MODE_COLOR[MODE_PLAY]
            v = 1 if mode == MODE_PLAY else 4
            keypad.illuminate(i, c[0] // v, c[1] // v, c[2] // v)
        elif i == PAD_SONG:
            c = MODE_COLOR[MODE_SONG]
            v = 1 if mode == MODE_SONG else 4
            keypad.illuminate(i, c[0] // v, c[1] // v, c[2] // v)
        elif i == PAD_DRUMS:
            c = MODE_COLOR[MODE_DRUMS]
            v = 1 if mode == MODE_DRUMS else 4
            keypad.illuminate(i, c[0] // v, c[1] // v, c[2] // v)
        elif i == PAD_LOOP:
            c = MODE_COLOR[MODE_LOOP]
            v = 1 if mode == MODE_LOOP else 4
            keypad.illuminate(i, c[0] // v, c[1] // v, c[2] // v)
        else:
            keypad.illuminate(i, 0, 0, 0)
    keypad.update()


def song_count_in(player, keypad, bpm=100, clicks=METRO_CLICKS, disp=None,
                  start_pad=-1, song_engine=None):
    """Metronome beeps at song BPM with a different color on each beat."""
    bpm = int(bpm) if bpm else 100
    if bpm < 40:
        bpm = 40
    elif bpm > 200:
        bpm = 200
    beat_ms = 60000 // bpm
    click_ms = min(70, beat_ms // 3)
    gap = max(0, beat_ms - click_ms)
    print("song count-in", clicks, "bpm", bpm, "beat_ms", beat_ms)
    n = keypad.get_num_pads()
    # Drop any leftover anim pack so .sev + MIDI have RAM/SPI
    if toy_anims is not None:
        try:
            toy_anims.unload()
        except Exception:
            pass

    def _clicks():
        available = 0
        if song_engine is not None:
            available = song_engine.invite_mask()
        for beat in range(clicks):
            r, g, b = _METRO_COLORS[beat % len(_METRO_COLORS)]
            if getattr(song_engine, "_frozen_rgb", False):
                r, g, b = song_engine.pad_rgb(0)
            for i in range(n):
                if 4 <= i < 12 and (available & (1 << (i - 4))):
                    keypad.illuminate(i, r, g, b)
                else:
                    keypad.illuminate(i, 0, 0, 0)
            keypad.illuminate(4, r, g, b)
            keypad.update()
            try:
                player.note_on(METRO_NOTE, 110, METRO_CH)
            except Exception:
                pass
            time.sleep_ms(click_ms)
            try:
                player.note_off(METRO_NOTE, METRO_CH)
            except Exception:
                pass
            for i in range(4, min(12, n)):
                keypad.illuminate(i, 0, 0, 0)
            keypad.update()
            if gap:
                time.sleep_ms(gap)

    if disp is not None:
        oled_spi_guard(disp, _clicks)
    else:
        _clicks()


def _clear_pads(keypad):
    for i in range(keypad.get_num_pads()):
        keypad.illuminate(i, 0, 0, 0)
    keypad.update()


# Smiley on 4x4 (from rgb_demo): eyes 1,2 | mouth 8,11,13,14
_SMILEY = (1, 2, 8, 11, 13, 14)

# Cute intro: (midi_note, duration_ms, pad_to_light)
# Little "ta-da" in C major - short and cheerful
_INTRO_TUNE = (
    (60, 90, 0),  
    (64, 90, 2),   # E
    (67, 90, 4),   # G
    (72, 140, 7),  # high C
    (67, 70, 4),   # G
    (71, 70, 6),   # B
    (72, 220, 7),  # high C hold
)


def _play_intro_tune(keypad, player, watchdog=None):
    """Play a short cute melody with matching pad lights."""
    n = keypad.get_num_pads()
    for note, ms, pad in _INTRO_TUNE:
        if watchdog is not None:
            watchdog.feed()
        for i in range(n):
            keypad.illuminate(i, 0, 0, 0)
        if 0 <= pad < 8:
            cr, cg, cb = chords.PAD_COLORS[pad]
            keypad.illuminate(pad, cr, cg, cb)
        # soft glow on smiley during last note
        if note == 72 and ms >= 200:
            for i in _SMILEY:
                if i != pad:
                    keypad.illuminate(i, 20, 60, 30)
        keypad.update()
        player.note_on(note, 100, CHANNEL)
        time.sleep_ms(ms)
        player.note_off(note, CHANNEL)
        time.sleep_ms(15)
    _clear_pads(keypad)


def _boot_pads_frame(keypad, n, elapsed_ms, total_ms, r=0, g=180, b=80):
    """One keypad frame for boot intro — same clock as the OLED song anim."""
    if keypad is None or n <= 0 or total_ms <= 0:
        return
    # Phase boundaries as fractions of the shared intro length
    p = elapsed_ms / total_ms if total_ms else 1.0
    if p < 0.0:
        p = 0.0
    elif p > 1.0:
        p = 1.0

    if p < 0.14:
        # Flash all twice
        on = ((elapsed_ms // 90) % 2) == 0
        for i in range(n):
            if on:
                keypad.illuminate(i, r, g, b)
            else:
                keypad.illuminate(i, 0, 0, 0)
        keypad.update()
        return

    if p < 0.48:
        # Wave across the board
        local = elapsed_ms - int(total_ms * 0.14)
        span = max(1, int(total_ms * 0.34))
        frame = (local * 16) // span
        for i in range(n):
            wave = abs(math.sin((frame + i * 3) * 0.35))
            keypad.illuminate(i, int(r * wave), int(g * wave), int(b * wave))
        keypad.update()
        return

    if p < 0.68:
        # Smiley (blink eyes once mid-phase)
        local = elapsed_ms - int(total_ms * 0.48)
        span = max(1, int(total_ms * 0.20))
        eyes_off = (span // 3) <= local < (span // 3 + span // 5)
        for i in range(n):
            keypad.illuminate(i, 0, 0, 0)
        for i in _SMILEY:
            if eyes_off and i in (1, 2):
                continue
            keypad.illuminate(i, r, g, b)
        keypad.update()
        return

    if p < 0.88:
        # Mode-pad color chase
        local = elapsed_ms - int(total_ms * 0.68)
        span = max(1, int(total_ms * 0.20))
        pads = (
            (PAD_PLAY, MODE_COLOR[MODE_PLAY]),
            (PAD_DRUMS, MODE_COLOR[MODE_DRUMS]),
            (PAD_LOOP, MODE_COLOR[MODE_LOOP]),
            (PAD_SONG, MODE_COLOR[MODE_SONG]),
        )
        idx = min(len(pads) - 1, (local * len(pads)) // span)
        _clear_pads(keypad)
        pad, color = pads[idx]
        if pad < n:
            keypad.illuminate(pad, color[0], color[1], color[2])
        keypad.update()
        return

    # Soft hold before the ta-da tune
    for i in range(n):
        keypad.illuminate(i, r >> 2, g >> 2, b >> 2)
    keypad.update()


def play_song_intro_anim(disp, hold_ms=None, keypad=None, watchdog=None):
    """Play Song Animation on OLED, optionally synced with keypad lights."""
    import gc
    n = 0
    if keypad is not None:
        try:
            keypad.set_brightness(1.0)
            n = keypad.get_num_pads()
        except Exception:
            n = 0

    anim = None
    if toy_anims is not None and ensure_oled(disp, force=False):
        gc.collect()
        try:
            if gc.mem_free() < 90000:
                print("intro anim skip: low RAM", gc.mem_free())
            else:
                anim = toy_anims.load("song")
        except Exception as e:
            print("intro anim skip:", e)
            anim = None

    if hold_ms is None:
        if anim is not None:
            fps = anim.fps if anim.fps >= 1 else 30
            hold_ms = int((anim.n * 1000) / fps)
            if hold_ms > 2500:
                hold_ms = 2500
        else:
            hold_ms = 1800

    if anim is None and disp is not None:
        _oled_boot_msg(disp, "Kid MIDI", "hello!")

    t_start = time.ticks_ms()
    t0 = None
    last_i = -1
    last_pad_ms = -999
    end = time.ticks_add(t_start, hold_ms)
    oled = getattr(disp, "oled", None) if disp is not None else None
    try:
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            if watchdog is not None:
                watchdog.feed()
            now = time.ticks_ms()
            elapsed = time.ticks_diff(now, t_start)
            if elapsed < 0:
                elapsed = 0

            # OLED + pads share the same clock — start together
            if anim is not None and oled is not None:
                try:
                    i, t0 = toy_anims.blit_timed(oled, "song", t0)
                    if i != last_i:
                        oled_show(disp)
                        last_i = i
                    if last_i == anim.n - 1 and time.ticks_diff(now, t0) > 200:
                        # Keep pads running until hold_ms even if anim finished
                        anim = None
                except Exception as e:
                    print("intro anim err:", e)
                    anim = None

            if keypad is not None and n > 0:
                # ~30 FPS pad updates (OLED may be slower)
                if time.ticks_diff(now, last_pad_ms) >= 30:
                    _boot_pads_frame(keypad, n, elapsed, hold_ms)
                    last_pad_ms = now

            time.sleep_ms(5)
    finally:
        if toy_anims is not None:
            try:
                toy_anims.unload()
            except Exception:
                pass
        try:
            import gc as _gc
            _gc.collect()
        except Exception:
            pass
    return True


def song_play_anim_begin():
    """No software frame player; autonomous scrolling lives in toy_song_anim."""
    return


def song_play_anim_end(disp=None, redraw_fn=None):
    """Ensure anim RAM is free; optional UI restore."""
    if toy_anims is not None:
        try:
            toy_anims.unload()
        except Exception:
            pass
    if redraw_fn is not None:
        try:
            redraw_fn()
        except Exception:
            pass


def song_play_anim_tick(disp, now_ms=None):
    """No-op: hardware scrolling needs no tick or SoftI2C during music."""
    return False


def _oled_boot_msg(disp, line1, line2=""):
    """Tiny OLED paint during intro so the bus stays awake."""
    _oled_dbg("boot_msg '%s'/'%s' alive=%s scan=%s", line1, line2, _oled_alive(disp), _oled_scan(disp))
    if not ensure_oled(disp, force=False):
        _oled_dbg("boot_msg skipped (no oled)")
        return
    oled = disp.oled
    try:
        oled.fill(0)
        oled.text(line1, 0, 20, 1)
        if line2:
            oled.text(line2, 0, 36, 1)
        ok = oled_show(disp)
        _oled_dbg("boot_msg show=%s", ok)
    except OSError as e:
        _oled_dbg("boot_msg OSError %s", e)
        disp.oled = None


def startup_show(disp, keypad, player, engine=None, watchdog=None):
    """Rainbow Keys: chunked OLED, SEV and RGB on one 5.22-second clock."""
    keypad.set_brightness(1.0)
    try:
        import toy_startup
        from toy_audio import wake_rtmidi
        if toy_startup.run(
                engine, keypad, toy_anims, getattr(disp, "oled", None),
                show=lambda: oled_show(disp), watchdog=watchdog,
                prepare_audio=lambda: wake_rtmidi(player),
                audio_guard=lambda fn: oled_spi_guard(disp, fn)):
            return True
    except ImportError as e:
        print("Rainbow Keys intro unavailable:", e)
        try:
            import toy_log
            toy_log.event("boot", "intro_fallback", e)
        except Exception:
            pass

    # Missing/invalid boot assets keep the previous animation and ta-da.
    _oled_dbg("intro start alive=%s scan=%s", _oled_alive(disp), _oled_scan(disp))

    # Shared timeline: OLED frames + pad flash/wave/smiley/mode chase
    play_song_intro_anim(disp, keypad=keypad, watchdog=watchdog)

    # Short ta-da after the synced intro (pads follow the notes)
    _oled_dbg("intro before tune alive=%s scan=%s", _oled_alive(disp), _oled_scan(disp))
    _oled_boot_msg(disp, "Kid MIDI", "ta-da...")
    # VS1053 MIDI uses SoftSPI — must not touch SoftI2C OLED during the tune
    oled_spi_guard(disp, lambda: _play_intro_tune(keypad, player, watchdog=watchdog))
    _oled_dbg("intro after tune alive=%s scan=%s", _oled_alive(disp), _oled_scan(disp))
    keypad.set_brightness(1.0)
    return False



def show_chord_set_flash(disp, keypad, name):
    """Brief OLED + keypad color preview when changing packs."""
    if keypad is not None:
        try:
            keypad.set_brightness(1.0)
        except Exception:
            pass
        for i in range(min(keypad.get_num_pads(), NUM_CHORD_PADS)):
            r, g, b = chords.PAD_COLORS[i]
            keypad.illuminate(i, r, g, b)
        keypad.update()


def show_drum_set_flash(disp, keypad, name):
    """Brief OLED + keypad preview when changing the Drums percussion set."""
    if keypad is not None:
        try:
            keypad.set_brightness(1.0)
        except Exception:
            pass
        for i in range(min(keypad.get_num_pads(), NUM_CHORD_PADS)):
            r, g, b = chords.PAD_COLORS[i]
            keypad.illuminate(i, r, g, b)
        keypad.update()


def show_jam_kit_flash(disp, keypad, name):
    """Brief OLED + keypad preview when changing LOOP chord pack."""
    if keypad is not None:
        try:
            keypad.set_brightness(1.0)
        except Exception:
            pass
        for i in range(min(keypad.get_num_pads(), NUM_CHORD_PADS)):
            r, g, b = jam.PAD_COLORS[i]
            keypad.illuminate(i, r, g, b)
        keypad.update()
