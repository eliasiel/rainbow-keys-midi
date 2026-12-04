# Fix botched rshell upload: remove .py directories, copy real files
import collections
import collections.abc

if not hasattr(collections, "Callable"):
    collections.Callable = collections.abc.Callable

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PORT = sys.argv[1] if len(sys.argv) > 1 else "COM3"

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

# rm -r each, then cp file to /pyboard/
cmds = []
for name in FILES:
    cmds.append("rm -r /pyboard/%s" % name)
for name in FILES:
    cmds.append("cp src/%s /pyboard/" % name)
cmds.append("ls /pyboard")

sys.argv = [
    "rshell",
    "-p",
    PORT,
    "-b",
    "115200",
    "--buffer-size",
    "512",
    " ; ".join(cmds),
]

from rshell.command_line import main

main()
