#!/usr/bin/env python3
"""Unstick a hung anim_sound.py upload on the Pico, then push the slim pair.

The old embedded anim_sound.py was ~140KB of hex and hangs MicroPython
uploads. New layout:
  anim_sound.py  (~1.6KB loader)
  sound.olbm      (~23KB binary frames)

Usage:
  # Close Thonny / other serial tools first
  python tools/fix_anim_sound_pico.py
  python tools/fix_anim_sound_pico.py COM3
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / "src" / "anim_sound.py"
OLBM = ROOT / "src" / "sound.olbm"
PUT = ROOT / "tools" / "put_b64.py"


def run(args: list[str]) -> int:
    print("+", " ".join(args))
    return subprocess.run(args).returncode


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
    if not PY.is_file() or not OLBM.is_file():
        print("missing src/anim_sound.py or src/sound.olbm")
        print("regenerate: python tools/lottie_to_bitmap.py assets/animations-lottie/sound.json --no-png")
        print("then copy into src/")
        return 1

    print("py size", PY.stat().st_size, "olbm size", OLBM.stat().st_size)
    if PY.stat().st_size > 10_000:
        print("ERROR: anim_sound.py still looks embedded/huge; regenerate without --embed")
        return 1

    # Soft reset often frees a stuck soft-REPL mid-upload.
    run([sys.executable, "-m", "mpremote", "connect", port, "reset"])

    # Delete any stuck / partial copies (ignore failures).
    rm = (
        "import os\n"
        "for n in ('anim_sound.py','sound.olbm'):\n"
        "  try:\n"
        "    os.remove(n); print('removed', n)\n"
        "  except OSError as e:\n"
        "    print('skip', n, e)\n"
        "print('ls', os.listdir())\n"
    )
    r = run([sys.executable, "-m", "mpremote", "connect", port, "exec", rm])
    if r != 0:
        print("COM port busy? Close Thonny/rshell and retry.")
        return r

    # Binary first (put_b64), then tiny loader.
    r = run([sys.executable, str(PUT), port, str(OLBM), "sound.olbm"])
    if r != 0:
        return r
    r = run([sys.executable, str(PUT), port, str(PY), "anim_sound.py"])
    if r != 0:
        return r

    verify = (
        "import os\n"
        "print('anim_sound.py', os.stat('anim_sound.py')[6])\n"
        "print('sound.olbm', os.stat('sound.olbm')[6])\n"
        "import anim_sound\n"
        "print('frames', anim_sound.SOUND_N, 'w', anim_sound.SOUND_W)\n"
        "b=anim_sound.sound_frame(0)\n"
        "print('frame0', len(b), 'ok')\n"
    )
    return run([sys.executable, "-m", "mpremote", "connect", port, "exec", verify])


if __name__ == "__main__":
    raise SystemExit(main())
