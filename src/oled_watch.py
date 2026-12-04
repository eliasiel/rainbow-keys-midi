# OLED watchdog — ring log + serial lines when the display drops or revives.
# Import from toy_ui / display / main loop. REPL: import oled_watch; oled_watch.dump()

import time

try:
    from config import OLED_WATCH, OLED_WATCH_INTERVAL_MS
except ImportError:
    OLED_WATCH = True
    OLED_WATCH_INTERVAL_MS = 45000

_MAX = 12
_log = []
_stats = {
    "drops": 0,
    "revives_ok": 0,
    "revives_fail": 0,
    "show_ok": 0,
    "show_fail": 0,
    "silent": 0,
}
_last_alive = True
_last_status_ms = 0
_boot_ms = time.ticks_ms()


def _scan(disp):
    i2c = getattr(disp, "i2c", None)
    if i2c is None:
        return None
    try:
        return [hex(d) for d in i2c.scan()]
    except Exception as e:
        return ["err:%s" % e]


def _alive(disp):
    return getattr(disp, "oled", None) is not None


def _sec_since(ms):
    return time.ticks_diff(time.ticks_ms(), ms) // 1000


def _push(tag, detail=""):
    global _log
    entry = (time.ticks_ms(), tag, detail)
    _log.append(entry)
    if len(_log) > _MAX:
        _log = _log[-_MAX:]


def _print(tag, detail=""):
    if not OLED_WATCH:
        return
    age = _sec_since(_boot_ms)
    if detail:
        print("OLED WATCH +%ds %s | %s" % (age, tag, detail))
    else:
        print("OLED WATCH +%ds %s" % (age, tag))


def event(tag, detail="", disp=None, mode=-1, song_playing=False, force=False, where="", **_ignored):
    """Record an OLED event. Critical tags always print when OLED_WATCH."""
    if where:
        detail = (detail + " " if detail else "") + "@" + where
    extra = []
    if mode >= 0:
        extra.append("mode=%d" % mode)
    if song_playing:
        extra.append("song=1")
    if disp is not None:
        scan = _scan(disp)
        if scan is not None:
            extra.append("scan=%s" % scan)
    if extra:
        detail = (detail + " " if detail else "") + " ".join(extra)
    _push(tag, detail)
    critical = (
        tag.startswith("drop")
        or tag.startswith("revive")
        or tag.startswith("silent")
        or tag == "show_fail"
        or tag == "clear_fail"
        or tag == "init_fail"
        or tag == "keep_alive_fail"
        or force
    )
    if OLED_WATCH and critical:
        _print(tag, detail)
        try:
            import toy_log
            toy_log.event("oled", tag, detail)
        except Exception:
            pass


def drop(reason, disp=None, errno=None, where="", mode=-1, song_playing=False):
    global _stats
    _stats["drops"] += 1
    parts = [reason]
    if where:
        parts.append("@" + where)
    if errno is not None:
        parts.append("errno=%s" % errno)
    event("drop", " ".join(parts), disp=disp, mode=mode, song_playing=song_playing)


def revive(ok, disp=None, where="", mode=-1, song_playing=False):
    global _stats
    if ok:
        _stats["revives_ok"] += 1
        event("revive_ok", where, disp=disp, mode=mode, song_playing=song_playing)
    else:
        _stats["revives_fail"] += 1
        event("revive_fail", where, disp=disp, mode=mode, song_playing=song_playing)


def show_ok():
    global _stats
    _stats["show_ok"] += 1


def show_fail(disp=None, errno=None, where="show", mode=-1, song_playing=False):
    global _stats
    _stats["show_fail"] += 1
    detail = where
    if errno is not None:
        detail += " errno=%s" % errno
    event("show_fail", detail, disp=disp, mode=mode, song_playing=song_playing)


def tick(disp, now=None, mode=-1, song_playing=False):
    """Call once per main-loop turn — detect silent drops + periodic status."""
    global _last_alive, _last_status_ms
    if now is None:
        now = time.ticks_ms()
    alive = _alive(disp)

    if _last_alive and not alive:
        _stats["silent"] += 1
        event(
            "silent_drop",
            "oled=None without logged drop",
            disp=disp,
            mode=mode,
            song_playing=song_playing,
        )
    _last_alive = alive

    if not OLED_WATCH:
        return alive

    if _last_status_ms == 0:
        _last_status_ms = now
    elif time.ticks_diff(now, _last_status_ms) >= OLED_WATCH_INTERVAL_MS:
        _last_status_ms = now
        st = _stats
        scan = _scan(disp)
        state = "ok" if alive else "DEAD"
        print(
            "OLED WATCH status %s drops=%d silent=%d revive=%d/%d show_fail=%d scan=%s"
            % (
                state,
                st["drops"],
                st["silent"],
                st["revives_ok"],
                st["revives_fail"],
                st["show_fail"],
                scan,
            )
        )
    return alive


def dump():
    """Print ring buffer (REPL debugging)."""
    print("OLED WATCH dump drops=%d revives=%d/%d show_fail=%d"
          % (_stats["drops"], _stats["revives_ok"], _stats["revives_fail"],
             _stats["show_fail"]))
    for ms, tag, detail in _log:
        print("  +%ds %-12s %s" % (_sec_since(ms), tag, detail))


def stats():
    return dict(_stats)
