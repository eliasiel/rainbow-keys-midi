# Kid MIDI toy — VS1053 init / recover
import time
from machine import Pin, SoftSPI

from config import config, DEBUG, SD_MOUNT_ONCE, SD_SHARED_BUS, AUDIO_MASTER_VOL, MIDI_CC_VOLUME
try:
    import toy_log
except ImportError:
    toy_log = None
from midi_keypad_demo import VS1053
from toy_const import CHANNEL, INSTRUMENT, DRUM_CH


def dbg(*args):
    if DEBUG:
        print(*args)


def _alog(*args):
    """Persist audio diagnostics to serial + /log.txt."""
    if toy_log:
        try:
            toy_log.event("audio", *args)
        except Exception:
            pass


def _dreq(player):
    if player is None:
        return -1
    try:
        return player.dreq.value()
    except Exception:
        return -1


def _vs1053_probe(player, wait_ms=400):
    """Return (ok, reason, status, audata, dreq). reason empty when ok."""
    if player is None:
        return False, "none", 0, 0, -1
    dreq = _dreq(player)
    try:
        if not player.wait_ready(timeout_ms=wait_ms):
            status = audata = 0
            try:
                status = player.read_reg(player.REG_STATUS)
                audata = player.read_reg(player.REG_AUDATA)
            except Exception:
                pass
            return False, "dreq", status, audata, dreq
        status = player.read_reg(player.REG_STATUS)
        mode = (status >> 4) & 0x0F
        if mode != 4:
            audata = player.read_reg(player.REG_AUDATA)
            return False, "mode" + str(mode), status, audata, _dreq(player)
        audata = player.read_reg(player.REG_AUDATA)
        if audata in (0, 0xFFFF):
            return False, "audata", status, audata, _dreq(player)
        return True, "", status, audata, _dreq(player)
    except Exception as e:
        return False, "exc:" + type(e).__name__, 0, 0, dreq


def _make_spi():
    a = config.audio
    return SoftSPI(
        baudrate=1000000, polarity=0, phase=0,
        sck=Pin(a.SCLK), mosi=Pin(a.MOSI), miso=Pin(a.MISO),
    )


def _vs1053_ok(player, log_fail=False, where=""):
    """True when STATUS/AUDATA look like a live VS1053 with RT-MIDI."""
    ok, reason, status, audata, dreq = _vs1053_probe(player)
    if not ok and log_fail:
        tag = "fail_" + where if where else "fail"
        _alog(tag, reason or "?", hex(status), hex(audata), "dreq", dreq)
    return ok


def audio_quick_ok(player):
    """Cheap STATUS peek — no DREQ wait. For the main-loop watchdog."""
    if player is None:
        return False
    try:
        status = player.read_reg(player.REG_STATUS)
        return status not in (0, 0xFFFF) and ((status >> 4) & 0x0F) == 4
    except Exception:
        return False


def init_player(settle_ms=0):
    _alog("init_begin", "settle", settle_ms)
    if settle_ms > 0:
        time.sleep_ms(settle_ms)
    a = config.audio
    sd_cs = Pin(config.sd.CS, Pin.OUT, value=1)
    spi = _make_spi()
    p = VS1053(
        spi,
        Pin(a.XCS, Pin.OUT, value=1),
        Pin(a.XDCS, Pin.OUT, value=1),
        Pin(a.DREQ, Pin.IN, Pin.PULL_UP),
        Pin(a.XRESET, Pin.OUT, value=1),
        sd_cs,
    )
    _alog("init_pins", "dreq", _dreq(p))
    dbg("VS1053 reset...")
    try:
        p.reset()
    except Exception as e:
        _alog("init_reset_exc", type(e).__name__, e)
        raise
    status_pre = 0
    try:
        status_pre = p.read_reg(p.REG_STATUS)
    except Exception as e:
        _alog("init_status_pre_exc", type(e).__name__, e)
    _alog("init_post_reset", hex(status_pre), "dreq", _dreq(p))
    dbg("STATUS", hex(status_pre))
    try:
        p.load_rtmidi()
    except Exception as e:
        _alog("init_rtmidi_exc", type(e).__name__, e)
        raise
    status = p.read_reg(p.REG_STATUS)
    audata = p.read_reg(p.REG_AUDATA)
    ok, reason, _, _, dreq = _vs1053_probe(p, wait_ms=200)
    _alog("init", hex(status), hex(audata), "dreq", dreq, "ok" if ok else reason)
    dbg("AUDATA", hex(audata))
    _apply_master_volume(p)
    try:
        p.program_change(INSTRUMENT, CHANNEL)
    except Exception as e:
        _alog("init_prog_exc", type(e).__name__, e)
    return p


def init_player_retry(settle_ms=200, attempts=2):
    """Init VS1053 with settle + retry — main.py cold boot is flakier than mpremote run."""
    attempts = max(1, attempts)
    _alog("init_retry", "attempts", attempts, "settle", settle_ms)
    player = None
    for attempt in range(attempts):
        if attempt:
            time.sleep_ms(120)
            _alog("init_retry_wait", attempt + 1)
            dbg("VS1053 init retry", attempt + 1)
        player = init_player(settle_ms=settle_ms if attempt == 0 else 0)
        ok, reason, status, audata, dreq = _vs1053_probe(player)
        if ok:
            _alog("init_retry_ok", attempt + 1, hex(status), hex(audata))
            return player
        _alog("init_retry_fail", attempt + 1, reason, hex(status), hex(audata), "dreq", dreq)
    _alog("init_retry_exhausted", attempts)
    return player


def _apply_master_volume(player):
    try:
        player.write_reg(player.REG_VOL, AUDIO_MASTER_VOL)
    except Exception:
        pass
    for ch in (CHANNEL, DRUM_CH):
        try:
            player.midi_control_change(ch, 7, MIDI_CC_VOLUME)
            player.midi_control_change(ch, 11, MIDI_CC_VOLUME)
        except Exception:
            pass


def all_notes_off(player):
    for ch in (CHANNEL, DRUM_CH):
        try:
            player.midi_bytes(0xB0 | ch, 120, 0)
            player.midi_bytes(0xB0 | ch, 123, 0)
        except Exception:
            pass
    _apply_master_volume(player)


def silence_melody(player):
    try:
        player.midi_bytes(0xB0 | CHANNEL, 123, 0)
    except Exception:
        pass


def _deinit_spi(spi):
    if spi is None:
        return
    try:
        spi.deinit()
    except Exception:
        pass


def wake_shared_spi_for_sd(player):
    """Slow shared SoftSPI + idle clocks before SD init (VS1053 runs at 1 MHz)."""
    if player is None:
        return
    try:
        cs = player.sd_cs
        spi = player.spi
        cs.value(1)
        spi.init(baudrate=100_000, polarity=0, phase=0)
        for _ in range(24):
            spi.write(b"\xff")
        cs.value(1)
    except Exception as e:
        dbg("wake_shared_spi_for_sd", e)


def prepare_sd_bus(player):
    """Park VS1053 in reset for SD — HW-261 otherwise interferes with MISO."""
    _alog("sd_prep", "shared" if SD_SHARED_BUS else "dedicated")
    try:
        import sd_reader
        sd_reader.mark_bus_touched()
    except Exception as e:
        _alog("sd_prep_mark_exc", type(e).__name__)
    if player is not None:
        try:
            all_notes_off(player)
            player.sd_cs.value(1)
            player.xcs.value(1)
            player.xdcs.value(1)
            player.xreset.value(0)
            _alog("sd_prep_park", "xreset", 0, "dreq", _dreq(player))
        except Exception as e:
            dbg("prepare_sd_bus", e)
            _alog("sd_prep_exc", type(e).__name__, e)
        wake_shared_spi_for_sd(player)
    delay = 100 if SD_SHARED_BUS else 5
    time.sleep_ms(delay)
    _alog("sd_prep_done", "ms", delay)


def rebind_spi(player):
    """SD SoftSPI reclaims the same pins — rebuild or reinit the player's SoftSPI."""
    if player is None:
        return
    try:
        player.sd_cs.value(1)
        player.xcs.value(1)
        player.xdcs.value(1)
    except Exception:
        pass
    spi = getattr(player, "spi", None)
    if SD_MOUNT_ONCE and spi is not None:
        try:
            spi.init(baudrate=1_000_000, polarity=0, phase=0)
            player._spi_ok = True
            _alog("spi_rebind", "reinit")
            return
        except Exception as e:
            _alog("spi_rebind_reinit_fail", type(e).__name__)
    _deinit_spi(spi)
    try:
        player.spi = _make_spi()
        player._spi_ok = True
        _alog("spi_rebind", "new")
    except Exception as e:
        print("spi rebind fail", e)
        _alog("spi_rebind_fail", e)


def _refresh_midi_state(player):
    """Light VS1053 refresh when SPI was never handed to SD."""
    try:
        player.xreset.value(1)
    except Exception:
        pass
    _apply_master_volume(player)
    for ch in range(16):
        try:
            player.midi_control_change(ch, 121, 0)
        except Exception:
            pass
    try:
        player.program_change(INSTRUMENT, CHANNEL)
    except Exception:
        pass


def recover_midi_after_sd(player, hard=False):
    """Give SPI to VS1053; reload RT-MIDI if SD parked the codec in reset."""
    spi = getattr(player, "spi", None) if player else None
    sd_reader = None
    try:
        import sd_reader as _sd_reader
        sd_reader = _sd_reader
    except ImportError:
        pass

    if player is None:
        _alog("recover_skip", "no_player")
        return

    codec_was_parked = False
    bus_owner = "?"
    if sd_reader is not None:
        try:
            codec_was_parked = bool(sd_reader.bus_was_touched())
            bus_owner = sd_reader.bus_owner()
        except Exception:
            codec_was_parked = False
    _alog("recover_enter", "hard" if hard else "soft", "parked" if codec_was_parked else "live", "owner", bus_owner)
    if not codec_was_parked and not hard:
        _alog("recover_skip", "no_sd_touch")
        return

    # Hard prime without SD must not tear down SoftSPI — that mutes a live chip.
    if not codec_was_parked:
        if hard and not _vs1053_ok(player):
            _alog("recover_dead_reset", "no_sd_touch")
            try:
                player.reset()
                player.load_rtmidi()
            except Exception as e:
                _alog("recover_reset_exc", type(e).__name__, e)
        _alog("recover_soft", "refresh_only")
        _refresh_midi_state(player)
        _apply_master_volume(player)
        all_notes_off(player)
        ok, reason, status, audata, dreq = _vs1053_probe(player)
        _alog("recover_soft_done", "ok" if ok else reason, hex(status), hex(audata), "dreq", dreq)
        return

    if sd_reader is not None:
        try:
            if SD_SHARED_BUS:
                sd_reader.handoff_to_audio(spi)
                _alog("recover_handoff", "shared")
            else:
                sd_reader.release_bus(spi)
                _alog("recover_handoff", "release")
        except Exception as e:
            _alog("recover_handoff_exc", type(e).__name__, e)

    rebind_spi(player)
    try:
        player.xreset.value(1)
    except Exception as e:
        _alog("recover_xreset_exc", type(e).__name__)
    time.sleep_ms(3)
    _alog("recover_unpark", "dreq", _dreq(player))

    if _vs1053_ok(player):
        _alog("recover_live", "refresh")
        _refresh_midi_state(player)
    else:
        ok, reason, status, audata, dreq = _vs1053_probe(player, wait_ms=100)
        _alog("recover_dead", reason, hex(status), hex(audata), "dreq", dreq)
        dbg("reload RT-MIDI after SD/reset")
        try:
            player.reset()
            player.load_rtmidi()
            ok2, reason2, st2, au2, dr2 = _vs1053_probe(player)
            _alog("recover_reset", "ok" if ok2 else reason2, hex(st2), hex(au2), "dreq", dr2)
        except Exception as e:
            print("audio recover fail", e)
            _alog("recover_fail", type(e).__name__, e)
    _apply_master_volume(player)
    all_notes_off(player)
    try:
        sd_reader.clear_bus_touched()
    except Exception:
        pass


def prime_audio(player, chirp=False, hard=False):
    """Re-prime VS1053 after mode change or any SD bus use."""
    if player is None:
        _alog("prime_skip", "no_player")
        return
    _alog("prime", "hard" if hard else "soft", "chirp" if chirp else "no_chirp")
    recover_midi_after_sd(player, hard=hard)
    if hard:
        all_notes_off(player)
        _apply_master_volume(player)
    try:
        player.program_change(INSTRUMENT, CHANNEL)
    except Exception:
        pass
    ok, reason, status, audata, dreq = _vs1053_probe(player, wait_ms=200)
    _alog("prime_done", "ok" if ok else reason, hex(status), hex(audata), "dreq", dreq)
    if chirp:
        # Wake RT-MIDI on melody + drum channels (first user hit was getting lost)
        try:
            player.note_on(60, 1, CHANNEL)
            time.sleep_ms(10)
            player.note_off(60, CHANNEL)
            player.note_on(36, 1, DRUM_CH)
            time.sleep_ms(10)
            player.note_off(36, DRUM_CH)
            _alog("prime_chirp_ok")
        except Exception as e:
            _alog("prime_chirp_exc", type(e).__name__, e)


def prime_piano(player, chirp=False):
    """Backward-compatible alias — use prime_audio for all modes."""
    prime_audio(player, chirp=chirp)


def wake_rtmidi(player):
    """Reload RT-MIDI after OLED I2C — no XRESET, no SoftSPI rebuild."""
    if player is None:
        _alog("wake_skip", "no_player")
        return
    ok_before, _, st_b, au_b, dr_b = _vs1053_probe(player, wait_ms=100)
    _alog("wake_before", "ok" if ok_before else "bad", hex(st_b), hex(au_b), "dreq", dr_b)
    try:
        player.load_rtmidi()
    except Exception as e:
        print("wake_rtmidi", e)
        _alog("wake_exc", type(e).__name__, e)
        return
    _apply_master_volume(player)
    try:
        player.program_change(INSTRUMENT, CHANNEL)
    except Exception:
        pass
    ok, reason, status, audata, dreq = _vs1053_probe(player)
    _alog("wake", "ok" if ok else reason, hex(status), hex(audata), "dreq", dreq)
