# Safe Pico upload - avoids PowerShell eating mpremote args
# Usage:  python tools/safe_upload.py

import subprocess
import sys
import time
from pathlib import Path

PORT = "COM3"
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

FILES = [
    "config.py",
    "midi_keypad_demo.py",
    "midi_bar_looper.py",
    "ssd1306.py",
    "display.py",
    "sd_card.py",
    "sd_reader.py",
    "rtmidi_plugin.py",
    "midi_parser.py",
    "midi_player.py",
    "midi_sd_browser.py",
]


def run(args):
    print("+", " ".join(args))
    r = subprocess.run(args)
    return r.returncode


def cp_with_retry(port, local, remote, tries=4):
    for attempt in range(1, tries + 1):
        rc = run(
            [sys.executable, "-m", "mpremote", "connect", port, "cp", local, ":" + remote]
        )
        if rc == 0:
            return True
        print("  retry %d/%d for %s" % (attempt, tries, remote))
        time.sleep(2)
    return False


def main():
    # Probe
    for i in range(15):
        if run([sys.executable, "-m", "mpremote", "connect", PORT, "exec", "print(1)"]) == 0:
            break
        print("Waiting for", PORT, i + 1)
        time.sleep(2)
    else:
        print("COM3 locked. Unplug Pico, close other serial tools, retry.")
        return 1

    for name in FILES:
        path = SRC / name
        if not path.exists():
            print("MISSING", path)
            return 1
        # Force LF content to a temp copy for picky transfers
        text = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        tmp = ROOT / "tools" / ("_up_" + name)
        tmp.write_bytes(text)
        ok = cp_with_retry(PORT, str(tmp), name)
        tmp.unlink(missing_ok=True)
        if not ok:
            print("FAILED", name)
            return 1

    print("OK - run MIDI keypad:")
    print("  python -m mpremote connect COM3 run src/midi_keypad_demo.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
