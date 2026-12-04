#!/usr/bin/env python3
"""Upload toy_anims + all src/anims/*.olbm to the Pico.

Uses mpremote cp for .olbm (put_b64 OOMs on ~90KB files).

Usage:
  python tools/upload_anims_pico.py
  python tools/upload_anims_pico.py COM3
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUT = ROOT / "tools" / "put_b64.py"
SRC = ROOT / "src"
ANIMS = SRC / "anims"


def run(args: list[str]) -> int:
    print("+", " ".join(str(a) for a in args))
    return subprocess.run(args).returncode


def put_small(port: str, src: Path, dest: str) -> int:
    """Text/small files via put_b64."""
    return run([sys.executable, str(PUT), port, str(src), dest])


def cp(port: str, src: Path, dest: str) -> int:
    """Binary/large files via mpremote cp."""
    return run([
        sys.executable, "-m", "mpremote", "connect", port,
        "cp", str(src), ":" + dest,
    ])


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
    olbms = sorted(ANIMS.glob("*.olbm"))
    if not olbms:
        print("no .olbm in", ANIMS)
        return 1

    run([sys.executable, "-m", "mpremote", "connect", port, "reset"])

    mk = (
        "import os\n"
        "try:\n"
        " os.mkdir('anims')\n"
        " print('mkdir anims')\n"
        "except OSError:\n"
        " print('anims exists')\n"
        "print(os.listdir('anims'))\n"
    )
    r = run([sys.executable, "-m", "mpremote", "connect", port, "exec", mk])
    if r != 0:
        print("COM busy? Close Thonny and retry.")
        return r

    for path in (
        SRC / "anims" / "__init__.py",
        SRC / "anims" / "catalog.py",
        SRC / "toy_anims.py",
        SRC / "test_toy_anims.py",
        SRC / "ssd1306.py",
    ):
        if path.is_file():
            dest = ("anims/" + path.name) if path.parent.name == "anims" else path.name
            r = put_small(port, path, dest)
            if r != 0:
                return r

    for olbm in olbms:
        dest = "anims/" + olbm.name
        print("cp", olbm.name, "(%d bytes)" % olbm.stat().st_size)
        r = cp(port, olbm, dest)
        if r != 0:
            return r

    verify = (
        "import os, gc, toy_anims\n"
        "print('anims', sorted(os.listdir('anims')))\n"
        "print('ids', toy_anims.list_ids())\n"
        "for i in toy_anims.list_ids():\n"
        "  gc.collect()\n"
        "  a=toy_anims.load(i)\n"
        "  print('ok', a.id, a.n, 'frames')\n"
        "  toy_anims.unload()\n"
        "  gc.collect()\n"
    )
    return run([sys.executable, "-m", "mpremote", "connect", port, "exec", verify])


if __name__ == "__main__":
    raise SystemExit(main())
