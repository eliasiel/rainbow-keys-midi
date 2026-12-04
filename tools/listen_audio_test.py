"""Launch the standalone Pico audio test and capture its first A/B/C cycle.

The test keeps running on the board after this tool exits, with no host serial
lock. Only the test script is uploaded, via the normal upload script first.
"""
from pathlib import Path
import argparse
import os
import subprocess
import sys
import time

import serial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", default="audio_quality_test.py")
    parser.add_argument("--ready", default="AUDIO_TEST_READY")
    parser.add_argument("--output", default="audio_quality_test.txt")
    parser.add_argument("--timeout", type=float, default=65)
    args = parser.parse_args()
    if Path(args.script).name != args.script:
        parser.error("--script must be an on-device filename")
    root = Path(__file__).resolve().parents[1]
    port = os.environ.get("PICO_PORT", "COM3")
    subprocess.run([sys.executable, "-m", "mpremote", "connect", port, "exec",
                    "--no-follow", "exec(open(%r).read())" % ("/" + args.script)], check=True)
    output = root / "logs" / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    data = bytearray()
    ready = False
    connection = None
    try:
        with output.open("wb") as log:
            while time.monotonic() - start < args.timeout:
                try:
                    if connection is None:
                        connection = serial.Serial(port, 115200, timeout=0.2)
                    chunk = connection.read(connection.in_waiting or 1)
                except serial.SerialException:
                    if connection is not None:
                        connection.close()
                        connection = None
                    time.sleep(0.2)
                    continue
                if not chunk:
                    continue
                data.extend(chunk)
                log.write(chunk)
                log.flush()
                sys.stdout.write(chunk.decode("utf-8", errors="replace"))
                sys.stdout.flush()
                if args.ready.encode() in data:
                    ready = True
                    break
                if b"Traceback (most recent call last)" in data:
                    # Collect the rest of the traceback without interrupting it.
                    time.sleep(0.2)
                    tail = connection.read(connection.in_waiting or 1)
                    log.write(tail)
                    sys.stdout.write(tail.decode("utf-8", errors="replace"))
                    break
    finally:
        if connection is not None:
            connection.close()
    print("\nListening log:", output)
    if ready:
        print("Standalone test remains active on Pico. Serial port released.")
        return 0
    print("Test did not reach interactive mode; inspect the captured log.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
