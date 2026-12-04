# Reliable Pico upload (Windows-safe).
# Does NOT chain commands — mpremote eats ":file" args when mixed with exec.
# Usage:  python tools/upload_once.py
#         python tools/upload_once.py COM5

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

FILES = [
    "config.py",
    "ssd1306.py",
    "display.py",
    "sd_card.py",
    "sd_reader.py",
    "rtmidi_plugin.py",
    "midi_parser.py",
    "midi_player.py",
    "midi_sd_browser.py",
    "midi_keypad_demo.py",
]


def run(args, timeout=120):
    print("+", " ".join(args))
    return subprocess.run(args, timeout=timeout).returncode


def find_port(preferred):
    if preferred:
        return preferred
    for p in ("COM3", "COM5", "COM4", "COM6"):
        if run([sys.executable, "-m", "mpremote", "connect", p, "exec", "print(1)"], timeout=20) == 0:
            return p
    return None


def cp(port, local, remote, tries=4):
    # Use relative path under src to avoid odd Windows path parsing
    for attempt in range(1, tries + 1):
        rc = run(
            [
                sys.executable,
                "-m",
                "mpremote",
                "connect",
                port,
                "cp",
                str(local),
                ":" + remote,
            ]
        )
        if rc == 0:
            return True
        print("  retry %d/%d %s" % (attempt, tries, remote))
        time.sleep(2)
    return False


def main():
    preferred = sys.argv[1] if len(sys.argv) > 1 else None
    print("Probing Pico...")
    port = find_port(preferred)
    if not port:
        print("No Pico found. Disconnect MicroPico/Thonny, unplug/replug, retry.")
        return 1
    print("Port:", port)

    for name in FILES:
        path = SRC / name
        if not path.exists():
            print("MISSING", path)
            return 1
        if not cp(port, path, name):
            print("FAILED", name)
            return 1
        time.sleep(0.4)

    run([sys.executable, "-m", "mpremote", "connect", port, "ls"])
    print("OK")
    print("  python -m mpremote connect %s run src/midi_sd_browser.py" % port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
