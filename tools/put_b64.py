"""Upload a file to Pico via mpremote run + base64 (avoids flaky cp)."""
import base64
import pathlib
import subprocess
import sys

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM3"
SRC = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "src/ssd1306.py")
DEST = sys.argv[3] if len(sys.argv) > 3 else SRC.name

data = SRC.read_bytes()
b64 = base64.b64encode(data).decode("ascii")
chunks = [b64[i : i + 180] for i in range(0, len(b64), 180)]

lines = [
    "import ubinascii, os",
    "parts = []",
]
for c in chunks:
    lines.append("parts.append(%r)" % c)
lines += [
    "data = ubinascii.a2b_base64(''.join(parts))",
    "try:",
    "    os.remove(%r)" % DEST,
    "except OSError:",
    "    pass",
    "f = open(%r, 'wb')" % DEST,
    "f.write(data)",
    "f.close()",
    "print('wrote', len(data), os.stat(%r)[6])" % DEST,
]
script_path = pathlib.Path("_put_tmp.py")
script_path.write_text("\n".join(lines) + "\n", encoding="ascii")
try:
    r = subprocess.run(
        [sys.executable, "-u", "-m", "mpremote", "connect", PORT, "run", str(script_path)],
        check=False,
    )
    raise SystemExit(r.returncode)
finally:
    script_path.unlink(missing_ok=True)
