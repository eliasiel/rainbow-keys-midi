# Upload via patched rshell (Python 3.12 compatible)
# Usage: python tools/upload_rshell.py
#        python tools/upload_rshell.py COM3

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
WRAPPER = ROOT / "tools" / "rshell_win.py"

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
    "main.py",
    "picokeypad.py",
]


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
    cmds = []
    for name in FILES:
        path = SRC / name
        if not path.exists():
            print("MISSING", path)
            return 1
        # Copy into /pyboard/ so destination is a directory (avoids creating foo.py/ dirs)
        cmds.append("cp src/%s /pyboard/" % name)
    cmds.append("ls /pyboard")
    batch = " ; ".join(cmds)

    args = [sys.executable, str(WRAPPER), port, batch]
    print("Port:", port)
    print("Uploading", len(FILES), "files via rshell...")
    r = subprocess.run(args)
    if r.returncode != 0:
        print("FAILED")
        return 1
    print("OK")
    print("  python -m mpremote connect %s run src/kid_midi_toy.py" % port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
