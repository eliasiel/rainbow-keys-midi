# Project-wide event log for the Kid MIDI toy.
# Serial: lines starting with LOG
# Flash:  /log.txt  (ring-trimmed)  /crash.txt  (last exception)
#
# Dump after a freeze:
#   python -m mpremote connect COM3 run src/log_dump.py

import sys
import time

LOG_PATH = "/log.txt"
CRASH_PATH = "/crash.txt"
_MAX_RAM = 48
_MAX_FILE = 12288
_ring = []
_count = 0


def _now():
    return time.ticks_ms()


def _fmt(tag, args):
    parts = [str(_now()), str(tag)]
    for a in args:
        parts.append(str(a))
    return " ".join(parts)


def event(tag, *args):
    """Record a normal event (mode, boot, song, drum, audio)."""
    global _count
    line = _fmt(tag, args)
    print("LOG", line)
    _ring.append(line)
    if len(_ring) > _MAX_RAM:
        del _ring[0]
    _count += 1
    if tag in ("boot", "mode", "ERR", "EXC", "CRASH", "song", "drum", "sd", "oled", "audio", "hw"):
        _append_file(line)


def err(tag, *args):
    event("ERR", tag, *args)


def exc(where, e):
    """Log an exception + traceback to serial and /crash.txt."""
    name = type(e).__name__
    event("EXC", where, name, e)
    try:
        sys.print_exception(e)
    except Exception:
        pass
    _write_crash(where, e)


def dump():
    print("--- toy_log ram %d ---" % len(_ring))
    for line in _ring:
        print(line)
    print("--- /log.txt ---")
    _print_file(LOG_PATH)
    print("--- /crash.txt ---")
    _print_file(CRASH_PATH)


def last_crash():
    try:
        with open(CRASH_PATH, "r") as f:
            return f.read()
    except OSError:
        return ""


def _append_file(line):
    try:
        try:
            st = __import__("os").stat(LOG_PATH)
            size = st[6]
        except OSError:
            size = 0
        if size > _MAX_FILE:
            _rotate()
        with open(LOG_PATH, "a") as f:
            f.write(line)
            f.write("\n")
    except Exception:
        pass


def _rotate():
    try:
        with open(LOG_PATH, "r") as f:
            data = f.read()
        keep = data[-(_MAX_FILE // 2):]
        with open(LOG_PATH, "w") as f:
            f.write(keep)
    except Exception:
        try:
            __import__("os").remove(LOG_PATH)
        except OSError:
            pass


def _write_crash(where, e):
    try:
        with open(CRASH_PATH, "w") as f:
            f.write("%s %s %s %s\n" % (_now(), where, type(e).__name__, e))
            if hasattr(sys, "print_exception"):
                sys.print_exception(e, f)
    except Exception:
        pass


def _print_file(path):
    try:
        with open(path, "r") as f:
            any_text = False
            while True:
                chunk = f.read(256)
                if not chunk:
                    break
                any_text = True
                print(chunk, end="")
            print("" if any_text else "(empty)")
    except OSError:
        print("(missing)")
