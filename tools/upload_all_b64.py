"""Upload all kid-toy modules via base64+run (more reliable than mpremote cp on Windows).

Usage:
  1. Close Thonny / MicroPico
  2. Unplug Pico 5s if COM is stuck, plug back in
  3. python tools/upload_all_b64.py COM3
"""
from __future__ import annotations

import base64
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
    "midi_looper_lcd.py",
    "midi_bar_looper.py",
    "kid_midi_toy.py",
    "song_mode.py",
    "song_engine.py",
    "icons.py",
    "loading.py",
    "picokeypad.py",
]


def put_one(port: str, name: str) -> None:
    data = (SRC / name).read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    chunks = [b64[i : i + 160] for i in range(0, len(b64), 160)]
    lines = ["import ubinascii, os, gc", "gc.collect()", "parts=[]"]
    for c in chunks:
        lines.append("parts.append(%r)" % c)
    lines += [
        "data=ubinascii.a2b_base64(''.join(parts))",
        "f=open(%r,'wb')" % name,
        "f.write(data)",
        "f.close()",
        "print(%r, len(data), os.stat(%r)[6])" % (name, name),
        "gc.collect()",
    ]
    script = ROOT / ("_put_%s" % name.replace(".", "_"))
    script.write_text("\n".join(lines) + "\n", encoding="ascii")
    try:
        r = subprocess.run(
            [sys.executable, "-u", "-m", "mpremote", "connect", port, "run", str(script)],
            check=False,
        )
        if r.returncode != 0:
            raise SystemExit("FAIL %s (exit %s)" % (name, r.returncode))
    finally:
        script.unlink(missing_ok=True)
    time.sleep(0.4)


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
    print("Port:", port)
    # soft interrupt / ping
    r = subprocess.run(
        [sys.executable, "-u", "-m", "mpremote", "connect", port, "exec", "print('ping')"],
        check=False,
    )
    if r.returncode != 0:
        print("Cannot open", port, "- close Thonny, unplug Pico 5s, try again")
        return 1
    for name in FILES:
        print(">>>", name)
        put_one(port, name)
    subprocess.run(
        [
            sys.executable,
            "-u",
            "-m",
            "mpremote",
            "connect",
            port,
            "exec",
            "import os; print([(n,os.stat(n)[6]) for n in sorted(os.listdir()) if n.endswith('.py')]); import picokeypad; from midi_parser import MidiBed; print('READY')",
        ],
        check=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
