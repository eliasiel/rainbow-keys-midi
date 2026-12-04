# Hardware bring-up tests for the Kid MIDI toy (run ON the Pico via mpremote).
#
#   python hw_tests/run.py              list tests
#   python hw_tests/run.py oled         one test
#   python hw_tests/run.py bringup      print recommended order
#
# Close any REPL on COM3 first. Override port: set PICO_PORT=COM5
#
# These are not PC unit tests — they need the real board, and some need
# you to press buttons / listen for beeps.

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = os.environ.get("PICO_PORT", "COM3")

# name: (script relative to repo, needs user, one-line purpose)
TESTS = {
    "oled": (
        "src/oled_wiring_test.py",
        False,
        "OLED I2C scan + paint OLED OK (SDA GP1, SCL GP0)",
    ),
    "oled-find": (
        "src/oled_find.py",
        False,
        "Scan GPIO pairs for 0x3c if wiring is unknown",
    ),
    "oled-menu": (
        "src/oled_menu_test.py",
        True,
        "OLED menu loop; UP/DOWN/#  * exits",
    ),
    "buttons": (
        "src/oled_button_test.py",
        True,
        "40s: press UP GP6, DOWN GP2, # GP8, * GP9",
    ),
    "button-find": (
        "src/button_find.py",
        True,
        "Mash one dead button; prints which GP went low",
    ),
    "keypad": (
        "src/keypad_test.py",
        True,
        "RGB keypad I2C 0x20 + LEDs; press pads 25s",
    ),
    "audio-pins": (
        "src/vs1053_pin_idle.py",
        False,
        "VS1053 pin idle levels (GP13 CS should not sit low)",
    ),
    "audio": (
        "src/vs1053_audio_test.py",
        False,
        "VS1053 chip v4 + RT-MIDI AUDATA; three notes",
    ),
    "sd": (
        "src/sd_mount_test.py",
        False,
        "Shield SD on shared SPI (GP13 + GP14-16); list /sd/songs",
    ),
    "sd-speed": (
        "src/sd_speed_bench.py",
        False,
        "Time mount/list/read at 100k-2M baud; shows handoff cost",
    ),
    "sd-audio-stress": (
        "src/sd_audio_stress_test.py",
        False,
        "12 full SD reads alternating with live VS1053 MIDI",
    ),
}

BRINGUP = ("oled", "buttons", "keypad", "audio", "sd")


def _run(name: str) -> int:
    if name not in TESTS:
        print("unknown test:", name)
        print("known:", ", ".join(TESTS))
        return 2
    rel, needs_user, purpose = TESTS[name]
    path = ROOT / rel
    if not path.is_file():
        print("missing", path)
        return 2
    print("=" * 50)
    print("TEST", name)
    print(purpose)
    if needs_user:
        print("(interact — press hardware while this runs)")
    print("mpremote", PORT, "run", rel)
    print("=" * 50)
    cmd = [sys.executable, "-m", "mpremote", "connect", PORT, "run", str(path)]
    return subprocess.call(cmd, cwd=str(ROOT))


def _list() -> None:
    print("Hardware tests (Pico %s)" % PORT)
    print("")
    print("Bring-up order:", " -> ".join(BRINGUP))
    print("")
    for name, (rel, needs_user, purpose) in TESTS.items():
        flag = " [hands]" if needs_user else ""
        print("  %-12s %s%s" % (name, purpose, flag))
        print("               %s" % rel)


def main() -> int:
    p = argparse.ArgumentParser(description="Kid MIDI toy hardware tests")
    p.add_argument(
        "name",
        nargs="?",
        help="test name, or 'list' / 'bringup'",
    )
    args = p.parse_args()
    if not args.name or args.name in ("list", "-l", "--list"):
        _list()
        return 0
    if args.name == "bringup":
        print("Recommended order (one at a time):")
        for i, name in enumerate(BRINGUP, 1):
            print("  %d. python hw_tests/run.py %s" % (i, name))
            print("     %s" % TESTS[name][2])
        return 0
    return _run(args.name)


if __name__ == "__main__":
    raise SystemExit(main())
