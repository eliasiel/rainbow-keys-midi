"""Reset the Pico, passively capture a boot, and report its on-device timings.

Run after uploading toy_startup.py:
    python tools/measure_startup.py
No REPL interrupts are sent while the intro is running.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import serial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=os.environ.get("PICO_PORT", "COM3"))
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1]
                        / "logs" / "startup_measurement.txt")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-m", "mpremote", "connect", args.port, "reset"], check=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    connection = None
    data = bytearray()
    result = None
    print("Capturing real boot on %s (up to %gs)..." % (args.port, args.timeout), flush=True)
    with args.output.open("wb") as log:
        while time.monotonic() - start < args.timeout:
            # A hardware reset briefly removes/re-enumerates USB. Windows may
            # let us open the OLD COM handle before that disconnect happens.
            try:
                if connection is None:
                    connection = serial.Serial(args.port, 115200, timeout=0.2)
                chunk = connection.read(connection.in_waiting or 1)
            except serial.SerialException:
                if connection is not None:
                    connection.close()
                    connection = None
                time.sleep(0.2)
                continue
            if not chunk:
                continue
            log.write(chunk)
            log.flush()
            data.extend(chunk)
            sys.stdout.write(chunk.decode("utf-8", errors="replace"))
            sys.stdout.flush()
            if b"INTRO_TIMING " in data:
                for line in data.decode("utf-8", errors="replace").splitlines():
                    if line.startswith("INTRO_TIMING "):
                        try:
                            result = json.loads(line[len("INTRO_TIMING "):])
                        except ValueError:
                            pass
            if result is not None and b"boot READY" in data:
                break
    if connection is not None:
        connection.close()
    print("\nBoot capture saved to:", args.output)
    if result is None:
        print("No completed intro timing captured. Inspect the saved log for a fallback or boot failure.")
        return 1
    frames = result["oled_frames"]
    elapsed = result["oled_ms"]
    print("Measured OLED: %d frames in %d ms; %.2f ms/frame; %.2f FPS" % (
        frames, elapsed, elapsed / frames if frames else 0,
        frames * 1000 / elapsed if elapsed else 0))
    args.output.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
